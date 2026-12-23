"""Importing products from Excel or CSV (ADR-019), against the database.

- The template has the workspace's own columns (one opening stock column per warehouse).
- A preview counts new, updated and refused rows, says what is wrong in plain words, writes nothing.
- «All or nothing» refuses a file with any bad row; «valid rows only» imports the rest and hands
  back a file of the refused rows.
- Categories are made only when asked; opening stock goes through the opening-stock path (balances,
  average cost, the ledger after its opening entry) and is never doubled by a second import.
- Permissions (inventory; opening stock needs inventory:opening), workspace isolation, the limits.
"""
import base64
import io
from decimal import Decimal

import openpyxl
import pytest

from app.platform.tenancy.context import current_tenant_id
from tests.test_accounting_ledger import _lines
from tests.test_ready_finance import _client, _one, _sql, _ws, pytestmark  # noqa: F401

D = Decimal
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEADERS = ["الاسم", "الباركود", "سعر التجزئة", "التكلفة", "التصنيف", "التصنيف الفرعي", "الرصيد الافتتاحي"]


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


async def post(c, path, content, headers, settings=None, name="products.xlsx"):
    import json

    files = {"file": (name, content, XLSX)}
    data = {"settings": json.dumps(settings or {})}
    return await c.post(path, files=files, data=data, headers=headers)


def opening_column(env):
    return f"opening:{env['warehouse_id']}"


async def test_the_template_has_the_workspaces_columns_and_reads_back():
    env = await _ws()
    async with _client() as c:
        r = await c.get("/products/import/template", headers=env["h"]["admin"])
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith(XLSX)
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        assert wb.sheetnames == ["البيانات", "شرح الأعمدة"]
        heads = [c.value for c in wb["البيانات"][1]]
        assert heads[0] == "الاسم / Name *"
        assert "الرصيد الافتتاحي — فرع وسط البلد / Opening stock — فرع وسط البلد" in heads
        assert "الرصيد الافتتاحي — فرع ٢ / Opening stock — فرع ٢" in heads  # the admin works in every branch
        # The template itself, uploaded as it is, maps every column and its example row is valid.
        p = await post(c, "/products/import/preview", r.content, env["h"]["admin"],
                       {"options": {"create_categories": True}})
        assert p.status_code == 200, p.text
        out = p.json()
        assert all(v is not None for v in out["mapping"].values()), out["mapping"]
        assert out["counts"]["create"] == 1 and out["counts"]["errors"] == 0, out["issues"]
        assert (await c.get("/products/import/template", headers=env["h"]["cashier"])).status_code == 403


async def test_a_preview_counts_and_explains_and_writes_nothing():
    env = await _ws()
    await _sql(env, "UPDATE products SET barcode = '111' WHERE id = :p", p=env["product_id"])
    await _sql(env, "INSERT INTO categories (id, name) VALUES (gen_random_uuid(), 'مشروبات')")
    before = await _one(env, "SELECT count(*) FROM products")
    content = xlsx(HEADERS, [
        ["  شاي العروسة  ", "6221000012345", "٤٥٫٥٠", 30, "مشروبات ", None, "١٢"],  # new, Arabic digits
        ["صنف محدث", 111, "120", None, None, None, None],                       # existing by barcode
        [None, None, None, None, None, None, None],                                # empty row: skipped
        ["سكر", "222", "abc", None, None, None, None],                             # price not a number
        ["أرز", "333", "20", None, "حبوب", None, None],                            # unknown category
        ["مكرونة", "6221000012345", "10", None, None, None, None],                 # barcode twice in the file
        [None, "444", "10", None, None, None, None],                               # no name
    ])
    async with _client() as c:
        r = await post(c, "/products/import/preview", content, env["h"]["admin"])
        assert r.status_code == 200, r.text
        out = r.json()
    assert out["mapping"]["name"] == 0 and out["mapping"]["retail_price"] == 2
    assert out["mapping"][opening_column(env)] == 6  # «الرصيد الافتتاحي» alone is the first branch's
    assert out["counts"] == {"rows": 6, "create": 1, "update": 1, "skip": 0, "errors": 4, "warnings": 0}
    by_line = {}
    for i in out["issues"]:
        by_line.setdefault(i["line"], []).append(i["message"])
    assert by_line[5] == ["«سعر التجزئة» مش رقم: «abc»"]
    assert "التصنيف «حبوب» مش موجود" in by_line[6][0]
    assert "متكرر في الملف (السطر 2)" in by_line[7][0]
    assert by_line[8] == ["«الاسم» فاضي — لازم يتملى"]
    assert out["error_file"]
    errors = openpyxl.load_workbook(io.BytesIO(base64.b64decode(out["error_file"])))["البيانات"]
    assert [errors.cell(row=i, column=len(HEADERS) + 2).value for i in range(2, 6)] == [5, 6, 7, 8]
    assert await _one(env, "SELECT count(*) FROM products") == before


async def test_all_or_nothing_refuses_a_file_with_a_bad_row():
    env = await _ws()
    before = await _one(env, "SELECT count(*) FROM products")
    content = xlsx(HEADERS, [["شاي", "1", "10", None, None, None, None], ["سكر", "2", "غالي", None, None, None, None]])
    async with _client() as c:
        r = await post(c, "/products/import/run", content, env["h"]["admin"], {"mode": "all"})
    assert r.status_code == 200, r.text
    assert r.json()["committed"] is False and r.json()["counts"]["errors"] == 1
    assert await _one(env, "SELECT count(*) FROM products") == before


async def test_valid_rows_import_with_new_categories_and_opening_stock_in_the_ledger():
    env = await _ws(accounting=True)
    h = env["h"]
    async with _client() as c:
        r = await c.post("/accounting/opening", json={}, headers=h["accountant"])
        assert r.status_code in (200, 201), r.text
    wh = env["warehouse_id"]
    rows = [[f"صنف {i}", f"BC{i:03}", 10 + i, 5, "منظفات" if i % 2 else "ألبان", "سائل" if i % 2 else None, 3]
            for i in range(1, 11)]
    rows.append(["صنف تالف", "BCX", "-5", None, None, None, None])
    content = xlsx(HEADERS, rows)
    settings = {"mode": "valid", "options": {"create_categories": True}}
    async with _client() as c:
        r = await post(c, "/products/import/run", content, h["admin"], settings)
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["committed"] is True
        assert out["counts"]["created"] == 10 and out["counts"]["errors"] == 1
        assert out["issues"][0]["line"] == 12 and "صفر أو أكتر" in out["issues"][0]["message"]
        assert out["error_file"]
        cats = {x["name"] for x in (await c.get("/categories", headers=h["admin"])).json()}
        assert {"منظفات", "ألبان"} <= cats
        subs = (await c.get("/subcategories", headers=h["admin"])).json()
        assert [s["name"] for s in subs] == ["سائل"]
    p = (await _sql(env, "SELECT id, retail_price, cost_price, avg_cost, stock_status, category_id, subcategory_id "
                         "FROM products WHERE barcode = 'BC001'"))[0]
    assert (p.retail_price, p.cost_price, p.avg_cost, p.stock_status) == (D("11.00"), D("5.00"), D("5.0000"), "tracked")
    assert p.subcategory_id is not None and p.category_id is not None
    assert await _one(env, "SELECT qty FROM stock_balances WHERE product_id = :p AND warehouse_id = :w", p=p.id, w=wh) == D("3")
    mv = (await _sql(env, "SELECT id, movement_type, unit_cost FROM stock_movements WHERE product_id = :p", p=p.id))[0]
    assert (str(mv.movement_type).split(".")[-1], mv.unit_cost) == ("opening_stock", D("5.00"))
    lines = await _lines("stock_movement", mv.id)
    assert [(acc, d, cr) for acc, d, cr, _ in lines] == [("inventory", D("15.00"), D("0")), ("opening_equity", D("0"), D("15.00"))]
    audit = await _sql(env, "SELECT details FROM audit_log WHERE entity_type = 'import' AND action_type = 'products'")
    assert len(audit) == 1

    # The same file again: the products are updated, the stock is not doubled.
    async with _client() as c:
        again = (await post(c, "/products/import/run", content, h["admin"], settings)).json()
    assert again["committed"] is True and again["counts"]["created"] == 0 and again["counts"]["updated"] == 10
    assert any("اتجاهل" in i["message"] for i in again["issues"] if i["kind"] == "warning")
    assert await _one(env, "SELECT qty FROM stock_balances WHERE product_id = :p AND warehouse_id = :w", p=p.id, w=wh) == D("3")
    assert await _one(env, "SELECT count(*) FROM stock_movements WHERE product_id = :p", p=p.id) == 1


async def test_matching_by_name_updates_and_skip_leaves_alone():
    env = await _ws()
    h = env["h"]
    content = xlsx(["اسم الصنف", "السعر", "Unit"], [["صنف", "175", "كرتونة"]])
    async with _client() as c:
        skip = (await post(c, "/products/import/run", content, h["admin"],
                           {"options": {"match_by": "name", "existing": "skip"}})).json()
        assert skip["counts"]["skipped"] == 1
        assert await _one(env, "SELECT retail_price FROM products WHERE id = :p", p=env["product_id"]) == D("100")
        upd = (await post(c, "/products/import/run", content, h["admin"], {"options": {"match_by": "name"}})).json()
        assert upd["counts"]["updated"] == 1, upd
    row = (await _sql(env, "SELECT retail_price, unit, cost_price FROM products WHERE id = :p", p=env["product_id"]))[0]
    assert (row.retail_price, row.unit, row.cost_price) == (D("175.00"), "كرتونة", D("60.00"))  # empty cells keep values


async def test_categories_are_not_made_unless_asked_and_mapping_can_be_changed():
    env = await _ws()
    content = xlsx(["Product", "Price", "Group"], [["Tea", "10", "Drinks"]])
    async with _client() as c:
        out = (await post(c, "/products/import/preview", content, env["h"]["admin"])).json()
        assert out["mapping"]["name"] == 0 and out["mapping"]["category"] == 2
        assert out["counts"]["errors"] == 1
        # Not mapping the category column makes the row valid.
        out = (await post(c, "/products/import/preview", content, env["h"]["admin"],
                          {"mapping": {"category": None}})).json()
        assert out["counts"] == {"rows": 1, "create": 1, "update": 0, "skip": 0, "errors": 0, "warnings": 0}
        # A required column that isn't mapped stops the import with a plain reason.
        out = (await post(c, "/products/import/run", content, env["h"]["admin"], {"mapping": {"name": None}})).json()
        assert out["committed"] is False and "«الاسم» مطلوب" in out["problems"][0]["message"]


async def test_permissions_opening_stock_needs_its_own_and_the_cashier_none():
    env = await _ws()
    content = xlsx(HEADERS, [["صنف جديد", "N1", "10", "5", None, None, "4"]])
    async with _client() as c:
        assert (await post(c, "/products/import/preview", content, env["h"]["cashier"])).status_code == 403
        out = (await post(c, "/products/import/run", content, env["h"]["accountant"])).json()
        assert out["committed"] is False
        assert "الرصيد الافتتاحي للمخزون" in out["problems"][0]["message"]
        # Without the stock column the same user imports the product.
        out = (await post(c, "/products/import/run", content, env["h"]["accountant"],
                          {"mapping": {opening_column(env): None}})).json()
        assert out["committed"] is True and out["counts"]["created"] == 1


async def test_another_workspaces_products_are_never_matched():
    a, b = await _ws(), await _ws()
    await _sql(b, "UPDATE products SET barcode = 'SHARED' WHERE id = :p", p=b["product_id"])
    content = xlsx(["الاسم", "الباركود", "السعر"], [["صنف أ", "SHARED", "9"]])
    async with _client() as c:
        out = (await post(c, "/products/import/run", content, a["h"]["admin"])).json()
    assert out["counts"]["created"] == 1
    assert await _one(b, "SELECT name FROM products WHERE id = :p", p=b["product_id"]) == "صنف"
    assert await _one(a, "SELECT count(*) FROM products WHERE barcode = 'SHARED'") == 1


async def test_the_limits_and_unreadable_files_have_plain_messages():
    env = await _ws()
    h = env["h"]["admin"]
    async with _client() as c:
        big = xlsx(["الاسم"], [[f"صنف {i}"] for i in range(5001)])
        r = await post(c, "/products/import/preview", big, h)
        assert r.status_code == 400 and "5,000" in r.json()["detail"]
        r = await post(c, "/products/import/preview", b"x" * (5 * 1024 * 1024 + 1), h, name="big.csv")
        assert r.status_code == 400 and "5 ميجابايت" in r.json()["detail"]
        r = await post(c, "/products/import/preview", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest", h, name="old.xls")
        assert r.status_code == 400 and ".xls" in r.json()["detail"]
        csv = "الاسم;السعر\n\ufeffشاي;١٠\n".encode("utf-8-sig")
        r = await post(c, "/products/import/preview", csv, h, name="list.csv")
        assert r.status_code == 200 and r.json()["counts"]["create"] == 1, r.text


async def test_opening_stock_in_a_closed_month_is_refused():
    from app.platform.tenancy.clock import current_month

    env = await _ws()
    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')",
               t=env["tenant_id"], m=current_month())
    content = xlsx(HEADERS, [["صنف", "Z1", "10", "5", None, None, "4"]])
    async with _client() as c:
        out = (await post(c, "/products/import/run", content, env["h"]["admin"])).json()
    assert out["committed"] is False and "مغلق" in out["problems"][0]["message"]
