"""The notifications page names whoever Mizan tells about each thing: the same people `notify_people` tells."""
import os
import uuid

import pytest

from app.platform.auth.models.user import User
from app.platform.notifications.write import names_told, people
from app.platform.permissions.access import set_access
from app.platform.tenancy.context import current_tenant_id
from tests.test_hr_ready import _client, _headers, _session, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _plain(names: str) -> str:
    return "".join(c for c in names if c not in "\u2066\u2067\u2068\u2069")


async def test_the_page_names_who_is_told():
    ws = await _workspace()
    async with _client() as c:
        seen = (await c.get("/settings/pages", headers=_headers(ws, "admin"))).json()
    told = {s["name"]: _plain(s["told"]["ar"]) for panel in seen["sections"] for s in panel["settings"] if s.get("told")}
    assert told["accounting.told_books"] == "accountant، admin"
    assert told["automation_worker.told_day"] == "accountant، admin"
    assert told["billing.told_end"] == "admin"
    assert "notifications" in {p["id"] for p in seen["pages"]}


async def test_whoever_has_no_say_sees_only_their_own_screen():
    ws = await _workspace()
    async with _client() as c:
        seen = (await c.get("/settings/pages", headers=_headers(ws, "cashier"))).json()
    assert [p["id"] for p in seen["pages"]] == ["me"]
    assert (seen["groups"], seen["checks"]) == ([], [])


async def test_two_of_one_name_are_told_apart_and_many_are_counted():
    ws = await _workspace()
    s, _ = await _session(ws)
    async with s:
        for name in ("سارة علي", "سارة حسن", "كريم سعد", "ليلى فؤاد", "هاني نور"):
            u = User(id=uuid.uuid4(), tenant_id=ws["tid"], username=f"n{uuid.uuid4().hex[:10]}", full_name=name, role="accountant", password_hash="x", is_active=True)
            s.add(u)
            await s.flush()
            await set_access(s, u, "accountant")
        await s.commit()
    s, _ = await _session(ws)
    async with s:
        names = await names_told(s, ws["tid"], {"accounting:view", "nobody:has"})
        assert len(await people(s, ws["tid"], "accounting:view")) == 7
    assert _plain(names["accounting:view"]["ar"]) == "accountant، admin، سارة حسن، سارة علي و3 كمان"
    assert _plain(names["accounting:view"]["en"]).endswith("and 3 more")
    assert names["nobody:has"] == {"ar": "", "en": ""}
