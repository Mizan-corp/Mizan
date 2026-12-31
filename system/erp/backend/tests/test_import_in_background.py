"""An Excel import carries on after its press is answered, and so does undoing one (ADR-019, platform/imports/jobs.py).

5,000 products take a minute and a half on the server, and the proxy cuts a request after 125 seconds: the window said
it failed, and the import went on. Now the press saves a job and is answered at once.

- However often the press is sent, or the page opened again, it is one import; the window finds it under way.
- One import at a time for the whole server; the next waits, and one of the same kind in the shop is refused.
- «done» comes with the records, in one transaction. What was refused, failed or was cut by a restart saved nothing,
  says so, and can be begun again.
"""
import asyncio
import json
import uuid
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.activities.general.modules.inventory.services.importing import ProductImporter
from app.platform.imports import engine, jobs
from tests.test_import_once import KINDS, _there
from tests.test_import_undo import account, cleanup_db_connections, xlsx  # noqa: F401
from tests.test_ready_finance import _client, _one, _ws, pytestmark  # noqa: F401

D = Decimal
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


async def _start(c, env, kind="products", key=None, sheet=None, who=None, settings=None):
    return await c.post(f"/{kind}/import/start", files={"file": ("list.xlsx", sheet or KINDS[kind].file, XLSX)},
                        data={"client_id": str(key or uuid.uuid4()), "settings": json.dumps(settings or {})}, headers=env["h"][who or KINDS[kind].who])


async def _state(c, env, job, kind="products") -> dict:
    r = await c.get(f"/{kind}/import/jobs/{job['id']}", headers=env["h"][KINDS[kind].who])
    assert r.status_code == 200, r.text
    return r.json()


async def _current(c, env, kind="products", who=None):
    r = await c.get(f"/{kind}/import/jobs/current", headers=env["h"][who or KINDS[kind].who])
    assert r.status_code == 200, r.text
    return r.json()["job"]


async def _end(c, env, job, kind="products") -> dict:
    async with asyncio.timeout(20):
        while (now := await _state(c, env, job, kind))["status"] in ("waiting", "running"):
            await asyncio.sleep(0.02)
    return now


class _Gate:
    """An importer that stops before its second row until it is let through."""
    def __init__(self, monkeypatch, importer=ProductImporter, ends_with: Exception | None = None):
        self.there, self.open, real = asyncio.Event(), asyncio.Event(), importer.apply

        async def apply(this, db, ctx, row):
            if row.line == 3:
                self.there.set()
                await asyncio.wait_for(self.open.wait(), 20)
                if ends_with:
                    raise ends_with
            return await real(this, db, ctx, row)

        monkeypatch.setattr(importer, "apply", apply)

    async def reached(self):
        await asyncio.wait_for(self.there.wait(), 20)


@pytest.mark.parametrize("kind", KINDS)
async def test_it_carries_on_after_the_press_and_so_does_its_undo(kind):
    env, k, key = await _ws(accounting=True), KINDS[kind], uuid.uuid4()
    books = await account(env, k.role)
    async with _client() as c:
        r = await _start(c, env, kind, key)
        assert r.status_code == 200 and r.json()["status"] == "waiting", r.text
        end = await _end(c, env, r.json(), kind)
        assert end["status"] == "done" and end["error"] is None, end
        done = end["result"]
        assert done["committed"] and done["counts"]["created"] == 2 and done["batch_id"], done
        assert await _there(env, kind) == (2, k.worth, 1)
        # Sent again, however late, it is the same one; another file isn't answered with it.
        assert (await _start(c, env, kind, key)).json() == end
        assert (await _start(c, env, kind, key, xlsx(["الاسم"], [["حد تاني"]]))).status_code == 422
        assert await _there(env, kind) == (2, k.worth, 1) and await _current(c, env, kind) is None

        undo = f"/{kind}/import/history/{done['batch_id']}/undo/start"
        pressed = await asyncio.gather(*(c.post(undo, headers=env["h"][k.who]) for _ in range(2)))
        assert [r.status_code for r in pressed] == [200, 200] and pressed[0].json()["id"] == pressed[1].json()["id"]
        end = await _end(c, env, pressed[0].json(), kind)
        assert (end["kind"], end["status"], end["undone"]["removed"], end["undone"]["status"]) == ("undo", "done", 2, "undone"), end
        assert await _there(env, kind) == (0, 0, 0) and await account(env, k.role) == books
        assert (await c.post(undo, headers=env["h"][k.who])).json() == end
        # The file is wanted again after that.
        end = await _end(c, env, (await _start(c, env, kind)).json(), kind)
        assert end["result"]["counts"]["created"] == 2 and await _there(env, kind) == (2, k.worth, 1)


async def test_the_page_opened_again_finds_it_and_how_far_it_got(monkeypatch):
    env, key, gate = await _ws(), uuid.uuid4(), _Gate(monkeypatch)
    async with _client() as c:
        first, second = await asyncio.gather(_start(c, env, key=key), _start(c, env, key=key))
        job = first.json()
        assert second.json()["id"] == job["id"]
        await gate.reached()
        now = await _current(c, env)
        assert (now["id"], now["status"], now["done"], now["total"], now["file_name"]) == (job["id"], "running", 2, 2, "list.xlsx")
        assert (await _start(c, env, key=key)).json()["id"] == job["id"]
        # Another file of the same kind waits its turn: what it was checked against is changing.
        other = await _start(c, env)
        assert other.status_code == 409 and other.json()["detail"] == jobs.ANOTHER[0] and other.json()["detail_en"] == jobs.ANOTHER[1]
        assert (await _there(env, "products"))[0] == 0  # nothing is there before all of it is
        gate.open.set()
        assert (await _end(c, env, job))["result"]["counts"]["created"] == 2
    assert await _there(env, "products") == (2, KINDS["products"].worth, 1)


async def test_one_import_at_a_time_for_the_whole_server(monkeypatch):
    a, b, gate = await _ws(), await _ws(), _Gate(monkeypatch)
    async with _client() as c:
        first = (await _start(c, a)).json()
        await gate.reached()
        second = (await _start(c, b, "customers")).json()
        await asyncio.sleep(0.3)
        assert (await _state(c, b, second, "customers"))["status"] == "waiting" and (await _there(b, "customers"))[0] == 0
        assert (await c.get(f"/products/import/jobs/{first['id']}", headers=b["h"]["admin"])).status_code == 404  # another shop's
        gate.open.set()
        assert (await _end(c, a, first))["result"]["committed"]
        assert (await _end(c, b, second, "customers"))["result"]["committed"]
    assert (await _there(b, "customers"))[0] == 2


@pytest.mark.parametrize("ends_with", [HTTPException(409, "السطر ده مرفوض"), RuntimeError("no")], ids=["refused", "a fault"])
async def test_what_saved_nothing_says_so_and_can_be_begun_again(ends_with, monkeypatch):
    env, key = await _ws(), uuid.uuid4()
    async with _client() as c:
        with monkeypatch.context() as m:
            gate = _Gate(m, ends_with=ends_with)
            gate.open.set()
            end = await _end(c, env, (await _start(c, env, key=key)).json())
        if isinstance(ends_with, HTTPException):
            assert end["status"] == "done" and end["result"]["committed"] is False and "السطر 3" in end["result"]["problems"][0]["message"], end
        else:
            assert (end["status"], end["result"], end["error"]) == ("stopped", None, jobs.FAULT.as_dict())
        assert await _there(env, "products") == (0, 0, 0)
        again = await _end(c, env, (await _start(c, env, key=key)).json())
        assert again["id"] == end["id"] and again["result"]["counts"]["created"] == 2 and again["error"] is None
    assert await _there(env, "products") == (2, KINDS["products"].worth, 1)


async def test_the_server_stops_in_the_middle(monkeypatch):
    env, key = await _ws(accounting=True), uuid.uuid4()
    books = await account(env, "inventory")
    async with _client() as c:
        with monkeypatch.context() as m:
            gate = _Gate(m)
            job = (await _start(c, env, key=key)).json()
            await gate.reached()
            # Seen from the server's other process it is being carried out: it holds its lock.
            m.setattr(jobs, "_going", {})
            assert (await _state(c, env, job))["status"] == "running"
            jobs._last.cancel()
            await asyncio.wait({jobs._last})
            m.undo()
            jobs._going.clear()
        end = await _current(c, env)
        assert (end["id"], end["status"], end["error"]) == (job["id"], "stopped", jobs.CUT.as_dict())
        assert await _there(env, "products") == (0, 0, 0) and await account(env, "inventory") == books
        assert await _current(c, env) is None and (await _state(c, env, job))["status"] == "stopped"
        assert (await _end(c, env, (await _start(c, env, key=key)).json()))["result"]["counts"]["created"] == 2


async def test_one_given_up_while_it_waited_never_begins(monkeypatch):
    a, b, gate = await _ws(), await _ws(), _Gate(monkeypatch)
    async with _client() as c:
        first = (await _start(c, a)).json()
        await gate.reached()
        second = (await _start(c, b, "customers")).json()
        mine = jobs._going.pop(uuid.UUID(second["id"]))  # as the process that took over sees it
        assert (await _state(c, b, second, "customers"))["status"] == "stopped"
        jobs._going[uuid.UUID(second["id"])] = mine
        gate.open.set()
        await _end(c, a, first)
        await asyncio.wait({jobs._last})
        assert (await _state(c, b, second, "customers"))["status"] == "stopped" and (await _there(b, "customers"))[0] == 0


async def test_a_file_too_long_is_refused_before_anything_begins():
    env = await _ws()
    rows = [[f"صنف {n}"] for n in range(engine.MAX_ROWS + 1)]
    async with _client() as c:
        r = await _start(c, env, sheet=xlsx(["الاسم"], rows))
        assert r.status_code == 400 and f"{engine.MAX_ROWS:,} سطر" in r.json()["detail"], r.text
        assert (await _start(c, env, who="cashier")).status_code == 403
    assert await _one(env, "SELECT count(*) FROM import_jobs") == 0
