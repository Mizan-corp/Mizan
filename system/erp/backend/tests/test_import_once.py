"""An Excel file is imported once (ADR-019), against the database.

A double click on «استورد N سطر» sent the same file twice, 0.09 seconds apart. Both runs read the
workspace before either had saved, so both found the names free and wrote them: every customer twice,
with his opening balance, and two imports in the history.

- The same key: the second gets the first one's answer, and nothing is written.
- Another key, or none (a page opened before the release, two tabs, two people): the second waits for
  the first, then finds its records there, as a second import always did.
- Undoing the one import leaves the workspace as it was, and the file can be imported again.
"""
import asyncio
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest

from tests.test_eta_codes import EGS, GTIN, _env, _file, _sheet, _used
from tests.test_eta_setup import switched_on  # noqa: F401
from tests.test_import_undo import account, cleanup_db_connections, xlsx  # noqa: F401
from tests.test_ready_finance import _client, _one, _sql, _ws, pytestmark  # noqa: F401

D = Decimal
KINDS = {
    "customers": SimpleNamespace(
        who="accountant", role="receivables", worth=D("350"),
        file=xlsx(["الاسم", "الهاتف", "الرصيد الافتتاحي"], [["عميل أ", "01011112222", "150"], ["عميل ب", None, "200"]]),
        there="SELECT count(*) AS n, COALESCE(SUM(balance), 0) AS worth FROM customers WHERE name IN ('عميل أ', 'عميل ب')"),
    "suppliers": SimpleNamespace(
        who="accountant", role="payables", worth=D("1500"),
        file=xlsx(["الاسم", "الهاتف", "الرصيد الافتتاحي"], [["مورد أ", "0111", "1000"], ["مورد ب", None, "500"]]),
        there="SELECT count(*) AS n, COALESCE(SUM(balance), 0) AS worth FROM suppliers WHERE name IN ('مورد أ', 'مورد ب')"),
    "products": SimpleNamespace(  # one without a barcode: found by its name
        who="admin", role="inventory", worth=D("15"),
        file=xlsx(["الاسم", "الباركود", "السعر", "التكلفة", "الرصيد الافتتاحي"], [["شاي", "N1", "45", "30", "10"], ["قهوة", None, "60", "40", "5"]]),
        there="""SELECT count(DISTINCT p.id) AS n, COALESCE(SUM(b.qty), 0) AS worth FROM products p
                 LEFT JOIN stock_balances b ON b.product_id = p.id WHERE p.name IN ('شاي', 'قهوة')"""),
}


def _run(c, env, kind: str, key=None, content=None):
    k = KINDS[kind]
    return c.post(f"/{kind}/import/run", files={"file": ("list.xlsx", content or k.file, "application/octet-stream")},
                  data={"settings": "{}", **({"client_id": str(key)} if key else {})}, headers=env["h"][k.who])


async def _there(env, kind: str) -> tuple:
    row = (await _sql(env, KINDS[kind].there))[0]
    batches = await _one(env, "SELECT count(*) FROM import_batches WHERE entity = :e AND status = 'done'", e=kind)
    return int(row.n), D(row.worth), batches


@pytest.mark.parametrize("kind", KINDS)
async def test_one_import_sent_twice_at_once_is_imported_once(kind):
    env, k, key = await _ws(accounting=True), KINDS[kind], uuid.uuid4()
    before, books = await _there(env, kind), await account(env, k.role)
    async with _client() as c:
        first, second = await asyncio.gather(_run(c, env, kind, key), _run(c, env, kind, key))
        assert (first.status_code, second.status_code) == (200, 200), (first.text, second.text)
        assert await _there(env, kind) == (2, k.worth, 1)
        assert first.json() == second.json() and first.json()["counts"]["created"] == 2
        # And once more, later: the answer was lost on the way.
        assert (await _run(c, env, kind, key)).json() == first.json()
        assert await _there(env, kind) == (2, k.worth, 1)
        # The key is this file's: another file isn't answered with this one's result.
        assert (await _run(c, env, kind, key, xlsx(["الاسم"], [["حد تاني"]]))).status_code == 422
        # Undoing it leaves the workspace as it was, the books too.
        r = await c.post(f"/{kind}/import/history/{first.json()['batch_id']}/undo", headers=env["h"][k.who])
        assert r.status_code == 200, r.text
        assert await _there(env, kind) == before == (0, 0, 0) and await account(env, k.role) == books
        # The same file, wanted again after that.
        again = await _run(c, env, kind, uuid.uuid4())
        assert again.status_code == 200 and again.json()["counts"]["created"] == 2, again.text
        assert await _there(env, kind) == (2, k.worth, 1)


@pytest.mark.parametrize("keys", [(uuid.uuid4(), uuid.uuid4()), (None, None)], ids=["two tabs", "a page from before"])
@pytest.mark.parametrize("kind", KINDS)
async def test_two_imports_at_once_take_turns_and_the_second_finds_what_the_first_made(kind, keys):
    env, k = await _ws(accounting=True), KINDS[kind]
    async with _client() as c:
        both = [r.json() for r in await asyncio.gather(*(_run(c, env, kind, key) for key in keys))]
        assert sorted((r["counts"]["created"], r["counts"]["updated"]) for r in both) == [(0, 2), (2, 0)], both
        assert (await _there(env, kind))[:2] == (2, k.worth)


async def test_an_import_that_wrote_nothing_leaves_its_key_free():
    env, key = await _ws(), uuid.uuid4()
    async with _client() as c:
        bad = await _run(c, env, "customers", key, xlsx(["الاسم", "الرصيد الافتتاحي"], [["عميل أ", "غالي"]]))
        assert bad.status_code == 200 and bad.json()["committed"] is False, bad.text
        good = await _run(c, env, "customers", key)
        assert good.status_code == 200 and good.json()["counts"]["created"] == 2, good.text


async def test_the_tax_codes_file_sent_twice_is_written_once():
    env, key = await _env(), str(uuid.uuid4())
    h = env["h"]["manager"]
    async with _client() as c:
        head, *rows = await _sheet(c, h)
        for row in rows:
            row[2], row[3] = (GTIN, None) if row[0] == "صنف آخر" else (EGS, "نعم")
        sheet = _file([head, *rows])
        first, second = await asyncio.gather(*(c.post("/eta/codes/import/run", files=sheet, data={"client_id": key}, headers=h) for _ in range(2)))
        assert first.status_code == 200 and first.json()["counts"]["updated"] == 2, first.text
        assert second.json() == first.json()
        assert await _used(env) == {"product": ("EGS", EGS, "EA"), "other": ("GS1", GTIN, "EA")}
