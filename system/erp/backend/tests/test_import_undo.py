"""«تراجع عن الاستيراد»: undoing an Excel import (ADR-019), against the database.

- Products: the opening stock is reversed (the ledger reverses its entries; balances, average cost
  and tracking go back), changed fields are put back, made products and categories are deleted.
- Customers and suppliers: opening balances reversed with reversing entries (not a write-off),
  changed fields put back unless changed again since, made records deleted.
- Not possible once a record has anything since (a sale, a payment, a movement), after the ledger's
  opening entry took the import in, twice, or without the permission; the reason is said.
- Audited; the history lists each import with whether it can be undone.
"""
import io
import json
from decimal import Decimal

import openpyxl
import pytest

from app.activities.general.modules.sales.schemas import SaleItemCreate
from app.platform.tenancy.context import current_tenant_id
from tests.test_ready_finance import _client, _one, _sale, _sql, _ws, pytestmark  # noqa: F401

D = Decimal
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(list(r))
    wb.save(buf := io.BytesIO())
    return buf.getvalue()


async def run(c, path, content, headers, settings=None):
    r = await c.post(f"{path}/run", files={"file": ("list.xlsx", content, XLSX)},
                     data={"settings": json.dumps(settings or {})}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["committed"], r.json()
    return r.json()


async def account(env, role: str) -> D:
    return await _one(env, """SELECT COALESCE(SUM(l.debit - l.credit), 0) FROM acc_lines l
                              JOIN acc_accounts a ON a.id = l.account_id WHERE a.role = :r""", r=role)


async def test_undoing_a_products_import_reverses_stock_restores_and_deletes():
    env = await _ws(accounting=True)
    h = env["h"]
    pid = env["product_id"]
    await _sql(env, "UPDATE products SET barcode = 'OLD1' WHERE id = :p", p=pid)
    async with _client() as c:
        assert (await c.post("/accounting/opening", json={}, headers=h["accountant"])).status_code in (200, 201)
    inventory_before = await account(env, "inventory")
    content = xlsx(["الاسم", "الباركود", "السعر", "التكلفة", "التصنيف", "التصنيف الفرعي", "الرصيد الافتتاحي"],
                   [["شاي", "N1", "45", "30", "مشروبات", "شاي", "10"],
                    ["قهوة", "N2", "60", "40", "مشروبات", None, "5"],
                    ["صنف معدل", "OLD1", "175", None, None, None, None]])
    async with _client() as c:
        out = await run(c, "/products/import", content, h["admin"], {"options": {"create_categories": True}})
        batch = out["batch_id"]
        assert await account(env, "inventory") == inventory_before + D("500")
        hist = (await c.get("/products/import/history", headers=h["admin"])).json()
        assert hist[0]["id"] == batch and hist[0]["can_undo"] and hist[0]["reasons"] == [], hist[0]["reasons"]
        assert (await c.get("/products/import/history", headers=h["cashier"])).status_code == 403

        r = await c.post(f"/products/import/history/{batch}/undo", headers=h["admin"])
        assert r.status_code == 200, r.text
        assert (r.json()["removed"], r.json()["restored"], r.json()["movements_reversed"]) == (2, 1, 2)
        assert r.json()["status"] == "undone"
        again = await c.post(f"/products/import/history/{batch}/undo", headers=h["admin"])
        assert again.status_code == 409 and "اتلغى قبل كده" in again.json()["detail"]

    assert await _one(env, "SELECT count(*) FROM products WHERE barcode IN ('N1', 'N2')") == 0
    row = (await _sql(env, "SELECT name, retail_price FROM products WHERE id = :p", p=pid))[0]
    assert (row.name, row.retail_price) == ("صنف", D("100.00"))
    assert await _one(env, "SELECT count(*) FROM categories") == 0
    assert await _one(env, "SELECT count(*) FROM subcategories") == 0
    # The books: inventory back where it was, through reversing entries (no loss, no write-off).
    assert await account(env, "inventory") == inventory_before
    assert await _one(env, "SELECT count(*) FROM acc_entries WHERE source_type = 'stock_movement' AND event = 'reverse'") == 2
    assert await account(env, "inventory_loss") == 0
    assert await _one(env, "SELECT count(*) FROM audit_log WHERE entity_type = 'import' AND action_type = 'undo'") == 1


async def test_a_products_import_cant_be_undone_after_a_sale_or_the_opening_entry():
    env = await _ws(accounting=True)
    h = env["h"]
    content = xlsx(["الاسم", "الباركود", "السعر", "التكلفة", "الرصيد الافتتاحي"], [["شاي", "N1", "45", "30", "10"]])
    async with _client() as c:
        out = await run(c, "/products/import", content, h["admin"])
        # The ledger's opening entry, posted after the import, took its stock in.
        assert (await c.post("/accounting/opening", json={}, headers=h["accountant"])).status_code in (200, 201)
        state = (await c.get(f"/products/import/history/{out['batch_id']}", headers=h["admin"])).json()
        assert not state["can_undo"] and "القيد الافتتاحي" in state["reasons"][0]["message"]
        assert (await c.post(f"/products/import/history/{out['batch_id']}/undo", headers=h["admin"])).status_code == 409

    env2 = await _ws()
    async with _client() as c:
        out = await run(c, "/products/import", content, env2["h"]["admin"])
        state = (await c.get(f"/products/import/history/{out['batch_id']}", headers=env2["h"]["accountant"])).json()
        assert "الرصيد الافتتاحي للمخزون" in state["reasons"][0]["message"]  # the accountant lacks inventory:opening
    new_id = await _one(env2, "SELECT id FROM products WHERE barcode = 'N1'")
    await _sale(env2, items=[SaleItemCreate(product_id=new_id, qty=D("1"), unit_price=D("45"))])
    async with _client() as c:
        state = (await c.get(f"/products/import/history/{out['batch_id']}", headers=env2["h"]["admin"])).json()
        assert not state["can_undo"]
        assert any("«شاي»" in m["message"] for m in state["reasons"]), state["reasons"]
        r = await c.post(f"/products/import/history/{out['batch_id']}/undo", headers=env2["h"]["admin"])
        assert r.status_code == 409 and "«شاي»" in r.json()["detail"]


async def test_undoing_a_customers_import_reverses_balances_and_keeps_later_edits():
    env = await _ws(accounting=True)
    h = env["h"]
    cid = env["customer_id"]  # «عميل», no history
    receivables_before = await account(env, "receivables")
    content = xlsx(["الاسم", "الهاتف", "العنوان", "الرصيد الافتتاحي"],
                   [["عميل جديد", "01011112222", "الدقي", "150"], ["عميل", "01099990000", "المعادي", "70"]])
    async with _client() as c:
        out = await run(c, "/customers/import", content, h["accountant"], {"options": {"match_by": "name"}})
        assert out["counts"]["created"] == 1 and out["counts"]["updated"] == 1
        assert await account(env, "receivables") == receivables_before + D("220")
        # Someone fixes the address of «عميل» after the import: undo leaves that edit alone.
        assert (await c.put(f"/customers/{cid}", json={"address": "مصر الجديدة"}, headers=h["admin"])).status_code == 200
        r = await c.post(f"/customers/import/history/{out['batch_id']}/undo", headers=h["accountant"])
        assert r.status_code == 200, r.text
        assert (r.json()["removed"], r.json()["restored"], r.json()["balances_reversed"]) == (1, 1, 2)
        assert any("اتعدّل بعد الاستيراد" in k["message"] for k in r.json()["kept"])
    row = (await _sql(env, "SELECT phone, address, balance FROM customers WHERE id = :c", c=cid))[0]
    assert (row.phone, row.address, row.balance) == (None, "مصر الجديدة", D("0.00"))
    assert await _one(env, "SELECT count(*) FROM customers WHERE name = 'عميل جديد'") == 0
    assert await account(env, "receivables") == receivables_before
    assert await account(env, "opening_equity") == 0
    assert await account(env, "other_expenses") == 0  # reversed, never written off
    assert await _one(env, "SELECT count(*) FROM acc_entries WHERE source_type = 'customer_adjustment' AND event = 'reverse'") == 2


async def test_a_customers_import_cant_be_undone_after_a_payment():
    env = await _ws()
    h = env["h"]
    content = xlsx(["الاسم", "الرصيد الافتتاحي"], [["عميل الدفعة", "300"]])
    async with _client() as c:
        out = await run(c, "/customers/import", content, h["accountant"])
        cid = (await c.get("/customers", params={"search": "الدفعة"}, headers=h["admin"])).json()[0]["id"]
        assert (await c.post(f"/customers/{cid}/payments", json={"amount": "100", "safe_id": str(env["safe_id"])},
                             headers=h["cashier"])).status_code == 200
        state = (await c.get(f"/customers/import/history/{out['batch_id']}", headers=h["accountant"])).json()
        assert not state["can_undo"] and "«عميل الدفعة»" in state["reasons"][0]["message"]
        # A cashier may import customers but not reverse balances.
        state = (await c.get(f"/customers/import/history/{out['batch_id']}", headers=h["cashier"])).json()
        assert any("المالية أو مدير" in m["message"] for m in state["reasons"])


async def test_undoing_a_suppliers_import_and_when_it_is_no_longer_possible():
    env = await _ws(accounting=True)
    h = env["h"]
    content = xlsx(["الاسم", "الهاتف", "الرصيد الافتتاحي"], [["مورد أ", "0111", "1000"], ["مورد ب", "0112", "500"]])
    async with _client() as c:
        first = await run(c, "/suppliers/import", content, h["accountant"])
        r = await c.post(f"/suppliers/import/history/{first['batch_id']}/undo", headers=h["accountant"])
        assert r.status_code == 200 and (r.json()["removed"], r.json()["balances_reversed"]) == (2, 2), r.text
        assert await account(env, "payables") == 0 and await account(env, "opening_equity") == 0
        second = await run(c, "/suppliers/import", content, h["accountant"])
        sid = (await c.get("/suppliers", params={"search": "مورد أ"}, headers=h["accountant"])).json()["items"][0]["id"]
        assert (await c.post(f"/suppliers/{sid}/transactions", json={"amount": 70, "type": "debit"},
                             headers=h["accountant"])).status_code == 201
        hist = (await c.get("/suppliers/import/history", headers=h["accountant"])).json()
    assert [(x["status"], x["can_undo"]) for x in hist] == [("done", False), ("undone", False)]
    assert hist[0]["id"] == second["batch_id"] and "«مورد أ»" in hist[0]["reasons"][0]["message"]
    assert hist[1]["reasons"][0]["message"] == "الاستيراد ده اتلغى قبل كده"
