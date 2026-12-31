"""The import after the owner trial (23 Dec 2026), against the database.

- Opening stock turns «يتتبع المخزون» on: the preview and the result say so, with the products.
- The preview lists the rows that will be written (name, price, category, stock / phone, balance).
- A statement reads «رصيد افتتاحي — استيراد من ملف «…»», never an internal id; receipts are numbered
  on the customer's account.
- A supplier is edited from the list (address, kind, notes kept).
"""
import io
import json

import openpyxl
import pytest

from app.platform.tenancy.context import current_tenant_id
from tests.test_ready_finance import _client, _sql, _ws, pytestmark  # noqa: F401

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


async def post(c, path, content, headers, settings=None, name="list.xlsx"):
    return await c.post(path, files={"file": (name, content, XLSX)}, data={"settings": json.dumps(settings or {})}, headers=headers)


async def test_opening_stock_turning_tracking_on_is_said_and_the_rows_are_listed():
    env = await _ws()
    await _sql(env, "INSERT INTO categories (id, name) VALUES (gen_random_uuid(), 'مشروبات')")
    content = xlsx(["الاسم", "السعر", "التصنيف", "التكلفة", "الرصيد الافتتاحي"],
                   [["شاي", "45", "مشروبات", "30", "12"], ["سكر", "20", None, None, None], ["أرز", "100", None, None, "100"]])
    async with _client() as c:
        prev = (await post(c, "/products/import/preview", content, env["h"]["admin"])).json()
        assert [x["key"] for x in prev["preview_columns"]] == ["name", "retail_price", "category", "stock"]
        assert prev["sample"][0] == {"line": 2, "action": "create",
                                     "values": {"name": "شاي", "retail_price": "45.00", "category": "مشروبات", "stock": "12"}}
        assert prev["sample"][1]["values"]["stock"] is None and prev["sample"][2]["values"]["stock"] == "100"
        # Two new products get opening stock, so two turn tracking on; «سكر» has none and stays as it is.
        assert [s["action"] for s in prev["sample"]] == ["create", "create", "create"]
        assert prev["notes"][0]["message"].startswith("هيتفعّل تتبع المخزون في 2 منتج")
        out = (await post(c, "/products/import/run", content, env["h"]["admin"])).json()
    assert out["committed"] is True
    assert out["notes"][0]["message"] == "اتفعّل تتبع المخزون للمنتجات دي عشان ليها رصيد افتتاحي (2): شاي، أرز"
    rows = await _sql(env, "SELECT name, stock_status FROM products WHERE name IN ('شاي', 'سكر') ORDER BY name")
    assert [(r.name, r.stock_status) for r in rows] == [("سكر", "untracked"), ("شاي", "tracked")]
    note = (await _sql(env, "SELECT note FROM stock_movements m JOIN products p ON p.id = m.product_id WHERE p.name = 'شاي'"))[0].note
    assert note == "رصيد افتتاحي — استيراد من ملف «list.xlsx»"


async def test_a_statement_reads_like_a_statement_and_the_preview_shows_balances():
    env = await _ws()
    h = env["h"]
    content = xlsx(["الاسم", "الهاتف", "الرصيد الافتتاحي"], [["عميل المعرض", "01011112222", "150"], ["عميل بلا رصيد", "01033334444", None]])
    async with _client() as c:
        prev = (await post(c, "/customers/import/preview", content, h["accountant"], name="عملاء.xlsx")).json()
        assert [x["key"] for x in prev["preview_columns"]] == ["name", "phone", "opening_balance"]
        assert [s["values"] for s in prev["sample"]] == [
            {"name": "عميل المعرض", "phone": "01011112222", "opening_balance": "150.00"},
            {"name": "عميل بلا رصيد", "phone": "01033334444", "opening_balance": None}]
        assert (await post(c, "/customers/import/run", content, h["accountant"], name="عملاء.xlsx")).json()["committed"]
        cid = (await c.get("/customers", params={"search": "المعرض"}, headers=h["admin"])).json()[0]["id"]
        safe = str(env["safe_id"])
        assert (await c.post(f"/customers/{cid}/payments", json={"amount": "50", "safe_id": safe}, headers=h["cashier"])).status_code == 200
        lines = (await c.get(f"/customers/{cid}/ledger", headers=h["admin"])).json()["items"]
    assert [(x["type"], x["ref"], x["note"]) for x in lines] == [
        ("opening", "1", "استيراد من ملف «عملاء.xlsx»"), ("payment", "1", None)]


async def test_a_supplier_is_edited_with_its_address_kind_and_notes():
    env = await _ws()
    h = env["h"]
    async with _client() as c:
        sid = (await c.post("/suppliers", json={"name": "مورد", "type": "supplier"}, headers=h["admin"])).json()["id"]
        r = await c.put(f"/suppliers/{sid}", json={"name": "مورد معدل", "phone": "0111", "email": "s@x.eg", "tax_id": "77",
                                                   "address": "العاشر", "type": "manufacturer", "notes": "كل أسبوعين"},
                        headers=h["admin"])
        assert r.status_code == 200, r.text
        form = (await c.get("/settings/forms/supplier", headers=h["admin"])).json()
    row = r.json()
    assert (row["name"], row["address"], row["type"], row["notes"], row["email"]) == ("مورد معدل", "العاشر", "manufacturer", "كل أسبوعين", "s@x.eg")
    keys = [f["key"] for s in form["sections"] for f in s["fields"]]
    assert {"address", "type", "notes"} <= set(keys), keys
