"""Products without a barcode in an Excel file (ADR-019, amendment of 30 Dec 2026), against the database.

Products are found by barcode, so a row without one was never found: the same file a second time added those
products again, with their opening stock. Now such a row is the product without a barcode that has its name (spaces
and letter case evened out, and the unit if the file gives it).

- The same file twice, from two tabs, and on another day: no second product, and stock, its value and the books
  as the first left them.
- The preview lists those rows, and the person can add them as new products. What he said holds only while as many
  products have the name as when he was asked.
- Two products with the name, or the name again in the file: the rows are left out until he says.
"""
import asyncio
import json
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest

from app.platform.tenancy import clock
from tests.test_import_undo import account, cleanup_db_connections, xlsx  # noqa: F401
from tests.test_ready_finance import _client, _one, _sql, _ws, pytestmark  # noqa: F401

D = Decimal
HEAD = ["الاسم", "الباركود", "السعر", "التكلفة", "الرصيد الافتتاحي"]
FILE = xlsx(HEAD, [["شاي", None, "45", "30", "10"], ["Blue Mug", None, "60", "40", "5"], ["قلم", "PEN1", "5", "2", "100"]])
WORTH = D("700")  # 10 at 30, 5 at 40, 100 at 2
OURS = "('شاي', 'Blue Mug', 'قلم')"


async def _send(c, env, content, step="run", key=None, **settings):
    r = await c.post(f"/products/import/{step}", files={"file": ("list.xlsx", content, "application/octet-stream")},
                     data={"settings": json.dumps(settings), **({"client_id": str(key)} if key else {})}, headers=env["h"]["admin"])
    assert r.status_code == 200, r.text
    return r.json()


async def _add(c, env, name, barcode=None, unit="قطعة") -> str:
    r = await c.post("/products", json={"name": name, "barcode": barcode, "unit": unit, "retail_price": "10"}, headers=env["h"]["admin"])
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


async def _state(env) -> dict:
    """Everything a second import must leave as it was."""
    row = (await _sql(env, f"""SELECT count(DISTINCT p.id) AS products, COALESCE(SUM(b.qty), 0) AS qty, COALESCE(SUM(b.qty * p.avg_cost), 0) AS worth
                               FROM products p LEFT JOIN stock_balances b ON b.product_id = p.id WHERE p.name IN {OURS}"""))[0]
    return {"products": row.products, "qty": D(row.qty), "worth": D(row.worth),
            "movements": await _one(env, "SELECT count(*) FROM stock_movements WHERE movement_type = 'opening_stock'"),
            "entries": await _one(env, "SELECT count(*) FROM acc_entries"),
            "books": await account(env, "inventory")}


def _did(out) -> tuple:
    c = out["counts"]
    return c["created"], c["updated"], c["skipped"], c["errors"]


async def _open_books(c, env):
    r = await c.post("/accounting/opening", json={}, headers=env["h"]["accountant"])
    assert r.status_code in (200, 201), r.text


async def _names(env, like="%") -> int:
    return await _one(env, "SELECT count(*) FROM products WHERE is_active AND name LIKE :n", n=like)


async def test_the_same_file_again_and_on_another_day_adds_nothing(monkeypatch):
    env = await _ws(accounting=True)
    async with _client() as c:
        await _open_books(c, env)
        before = await _state(env)
        first = await _send(c, env, FILE, key=uuid.uuid4())
        assert first["committed"] and _did(first) == (3, 0, 0, 0) and first["same_names"] == []
        after = await _state(env)
        assert (after["products"], after["qty"], after["worth"], after["movements"] - before["movements"]) == (3, D("115"), WORTH, 3)
        assert after["books"] - before["books"] == WORTH

        seen = await _send(c, env, FILE, "preview")
        assert (seen["counts"]["create"], seen["counts"]["update"]) == (0, 3)
        assert seen["same_names"] == [{"line": 2, "name": "شاي", "seen": 1, "unclear": False, "as_new": False},
                                      {"line": 3, "name": "Blue Mug", "seen": 1, "unclear": False, "as_new": False}]
        assert _did(await _send(c, env, FILE, key=uuid.uuid4())) == (0, 3, 0, 0)
        assert await _state(env) == after

        later = clock.now() + timedelta(days=1)
        monkeypatch.setattr(clock, "now", lambda: later)
        assert _did(await _send(c, env, FILE, key=uuid.uuid4())) == (0, 3, 0, 0)
        assert _did(await _send(c, env, FILE, options={"existing": "skip"})) == (0, 0, 3, 0)
        assert await _state(env) == after


@pytest.mark.parametrize("keys", [(uuid.uuid4(), uuid.uuid4()), (None, None)], ids=["two tabs", "a page from before"])
async def test_the_same_file_from_two_tabs_at_once_is_added_once(keys):
    """Before the books are open: the opening entry then has the stock once."""
    env = await _ws(accounting=True)
    async with _client() as c:
        both = await asyncio.gather(*(_send(c, env, FILE, key=k) for k in keys))
        assert sorted(_did(r) for r in both) == [(0, 3, 0, 0), (3, 0, 0, 0)]
        now = await _state(env)
        assert (now["products"], now["qty"], now["worth"], now["books"]) == (3, D("115"), WORTH, 0)
        rest = await _one(env, f"""SELECT COALESCE(SUM(b.qty * p.avg_cost), 0) FROM stock_balances b JOIN products p ON p.id = b.product_id
                                   WHERE p.name NOT IN {OURS}""")
        await _open_books(c, env)
    assert await account(env, "inventory") == WORTH + D(rest)


async def test_only_the_same_name_and_unit_without_a_barcode_is_the_same_product():
    env = await _ws()
    async with _client() as c:
        mug = await _add(c, env, "Blue Mug")
        await _add(c, env, "أرز", unit="كيلو")
        await _add(c, env, "سكر", barcode="SUG1")
        extra = await _add(c, env, "زيت")
        await _sql(env, "INSERT INTO product_barcodes (id, tenant_id, product_id, barcode, is_primary) "
                        "SELECT gen_random_uuid(), tenant_id, id, 'OIL1', false FROM products WHERE id = :p", p=extra)
        rows = [["  blue   MUG ", None, None], ["ارز", None, None], ["أرز", None, "شيكارة"], ["سكر", None, None], ["زيت", None, None]]
        out = await _send(c, env, xlsx(["الاسم", "الباركود", "الوحدة"], rows), "preview")
        assert [(r["line"], r["action"]) for r in out["sample"]] == [(2, "update"), (3, "create"), (4, "create"), (5, "create"), (6, "create")]
        assert [r["line"] for r in out["same_names"]] == [2]
        # The unit as the file has it, or none in the file.
        for unit in ("كيلو", None):
            out = await _send(c, env, xlsx(["الاسم", "الوحدة"], [["أرز", unit]]), "preview")
            assert out["counts"]["update"] == 1, (unit, out["same_names"])
        assert _did(await _send(c, env, xlsx(["الاسم", "السعر"], [["BLUE MUG", "75"]]))) == (0, 1, 0, 0)
    assert await _one(env, "SELECT retail_price FROM products WHERE id = :p", p=mug) == D("75")


async def test_the_person_can_say_they_are_new_products_and_it_holds_for_what_he_saw():
    env = await _ws()
    one = xlsx(HEAD, [["شاي", None, "45", "30", "10"], ["قهوة", None, "60", "40", "5"]])
    async with _client() as c:
        await _add(c, env, "شاي")
        assert (await _send(c, env, one, "preview", as_new={"2": 1}))["counts"]["create"] == 2
        out = await _send(c, env, one, key=uuid.uuid4(), as_new={"2": 1})
        assert out["committed"] and _did(out) == (2, 0, 0, 0)
        assert await _names(env, "شاي") == 2
        assert await _one(env, "SELECT count(*) FROM audit_log WHERE details LIKE '%\"same_name_added\": 1%'") == 1
        # Another tab said the same before this one was saved: two have the name now, so it is asked again.
        late = await _send(c, env, one, key=uuid.uuid4(), as_new={"2": 1})
        assert late["committed"] is False and late["counts"]["errors"] == 1
        assert late["same_names"][0] == {"line": 2, "name": "شاي", "seen": 2, "unclear": True, "as_new": False}
        assert (await _names(env, "شاي"), await _names(env, "قهوة")) == (2, 1)
        # Anything else in its place isn't an answer.
        for said in ([2], "yes", {"2": True}, {"2": "1"}, {"x": 1}, None):
            assert (await _send(c, env, one, "preview", as_new=said))["counts"]["errors"] == 1, said


async def test_two_products_with_the_name_leave_the_row_out_until_he_says():
    env = await _ws()
    sheet = xlsx(HEAD, [["شاي", None, "45", "30", "10"], ["قهوة", None, "60", "40", "5"]])
    async with _client() as c:
        for _ in range(2):
            await _add(c, env, "شاي")
        out = await _send(c, env, sheet)
        assert out["committed"] is False and [i["line"] for i in out["issues"] if i["kind"] == "error"] == [2]
        assert "شاي" in out["issues"][0]["message"] and "without a barcode" in out["issues"][0]["message_en"]
        assert out["same_names"] == [{"line": 2, "name": "شاي", "seen": 2, "unclear": True, "as_new": False}]
        out = await _send(c, env, sheet, mode="valid")
        assert _did(out) == (1, 0, 0, 1) and out["error_file"]
        assert await _names(env, "شاي") == 2
        out = await _send(c, env, sheet, as_new={"2": 2})
        assert _did(out) == (1, 1, 0, 0) and await _names(env, "شاي") == 3


async def test_a_name_twice_in_the_file_leaves_its_rows_out_until_he_says():
    env = await _ws()
    sheet = xlsx(HEAD, [["تيشيرت", None, "200", "90", "4"], [" تيشيرت", None, "250", "95", "6"], ["قهوة", None, "60", "40", "5"]])
    async with _client() as c:
        out = await _send(c, env, sheet, mode="valid")
        assert _did(out) == (1, 0, 0, 2)
        assert ["2، 3" in i["message"] and "2, 3" in i["message_en"] for i in out["issues"]] == [True, True]
        assert [(r["line"], r["seen"], r["unclear"]) for r in out["same_names"]] == [(2, 0, True), (3, 0, True)]
        said = {"2": 0, "3": 0}
        out = await _send(c, env, sheet, key=uuid.uuid4(), as_new=said)
        assert _did(out) == (2, 1, 0, 0) and await _names(env, "تيشيرت") == 2
        # The other tab with the same answer: they are there by now.
        assert (await _send(c, env, sheet, key=uuid.uuid4(), as_new=said))["committed"] is False
        assert await _names(env, "تيشيرت") == 2
        # Each with a unit of its own is a product of its own.
        out = await _send(c, env, xlsx(["الاسم", "الوحدة"], [["أرز", "كيلو"], ["أرز", "شيكارة"]]))
        assert _did(out) == (2, 0, 0, 0) and out["same_names"] == []
