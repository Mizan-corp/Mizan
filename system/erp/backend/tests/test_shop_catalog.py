"""Brands, specs, the previous price and extra photos (ADR-020 P2-D1), against the database.

- Brands: one spelling per workspace; a product carries one; deleting it leaves the product
  without; an unknown brand is refused in Arabic.
- The previous price is kept and cleared through the product form's fields.
- Specs: defined once (key from the English name), ordered, valued per product in two languages;
  an empty value takes it off; deleting a spec takes its values with it.
- Extra photos: up to 11 after the main picture, each its own product_image file owned by
  "<product>/<image, 12 hex>", reorderable; replacing the main picture leaves them; a 12th is refused.
- The Excel import fills the brand (made when missing), the previous price and the specs, and its
  undo removes the brand it made and puts the specs back.
"""
import io
import json
import uuid
from decimal import Decimal

import openpyxl
import pytest
from httpx import ASGITransport, AsyncClient

from app.platform.tenancy.context import current_tenant_id
from main import app
from tests.test_product_image_website_card import PNG, _workspace, pytestmark  # noqa: F401
from tests.test_ready_finance import _one, _sql

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_brands_and_the_previous_price_on_the_product():
    env = await _workspace()
    h, pid = env["h"], env["product"]
    async with _client() as c:
        made = await c.post("/brands", json={"name": "Logitech", "name_en": "Logitech"}, headers=h)
        assert made.status_code == 200, made.text
        brand = made.json()["id"]
        twice = await c.post("/brands", json={"name": "logitech"}, headers=h)
        assert twice.status_code == 409 and "ماركة بنفس الاسم" in twice.json()["detail"]
        r = await c.put(f"/products/{pid}", json={"brand_id": brand, "compare_at_price": "300"}, headers=h)
        assert r.status_code == 200, r.text
        assert (r.json()["brand_id"], Decimal(r.json()["compare_at_price"])) == (brand, Decimal("300"))
        listed = (await c.get("/brands", headers=h)).json()
        assert [(b["name"], b["products"]) for b in listed] == [("Logitech", 1)]
        # Null keeps them; the clear flags take them off.
        kept = await c.put(f"/products/{pid}", json={"name": "ماوس لوجيتك B100"}, headers=h)
        assert kept.json()["brand_id"] == brand
        cleared = await c.put(f"/products/{pid}", json={"clear_brand": True, "clear_compare_at": True}, headers=h)
        assert (cleared.json()["brand_id"], cleared.json()["compare_at_price"]) == (None, None)
        bad = await c.put(f"/products/{pid}", json={"brand_id": str(uuid.uuid4())}, headers=h)
        assert bad.status_code == 422 and "الماركة" in bad.json()["detail"]
        # A new product with its brand; deleting the brand leaves the product without one.
        new = await c.post("/products", json={"name": "كيبورد", "brand_id": brand, "compare_at_price": "500",
                                              "retail_price": "450"}, headers=h)
        assert new.status_code in (200, 201), new.text
        assert (await c.delete(f"/brands/{brand}", headers=h)).status_code == 204
        assert (await c.get(f"/products/{new.json()['id']}", headers=h)).json()["brand_id"] is None


async def test_specs_are_defined_once_and_valued_per_product():
    env = await _workspace()
    h, pid = env["h"], env["product"]
    async with _client() as c:
        ram = (await c.post("/product-specs", json={"name": "الرامات", "name_en": "RAM", "unit": "GB", "on_card": True},
                            headers=h)).json()
        screen = (await c.post("/product-specs", json={"name": "الشاشة", "name_en": "Screen size"}, headers=h)).json()
        arabic_only = (await c.post("/product-specs", json={"name": "اللون"}, headers=h)).json()
        assert (ram["key"], screen["key"]) == ("ram", "screen-size")
        assert arabic_only["key"].startswith("spec-")
        assert (await c.post("/product-specs", json={"name": "الرامات"}, headers=h)).status_code == 409
        ordered = await c.put("/product-specs/order", json={"ids": [screen["id"], ram["id"], arabic_only["id"]]}, headers=h)
        assert [s["key"] for s in ordered.json()][:2] == ["screen-size", "ram"]
        assert (await c.put("/product-specs/order", json={"ids": [ram["id"]]}, headers=h)).status_code == 422

        r = await c.put(f"/products/{pid}/specs", json={"values": [
            {"attribute_id": ram["id"], "value": "16", "value_en": "16"},
            {"attribute_id": screen["id"], "value": "15.6 بوصة", "value_en": "15.6 in"},
            {"attribute_id": arabic_only["id"], "value": "  "}]}, headers=h)
        assert r.status_code == 200, r.text
        assert [(v["key"], v["value"], v["value_en"]) for v in r.json()] == [
            ("screen-size", "15.6 بوصة", "15.6 in"), ("ram", "16", "16")]
        twice = await c.put(f"/products/{pid}/specs", json={"values": [
            {"attribute_id": ram["id"], "value": "8"}, {"attribute_id": ram["id"], "value": "16"}]}, headers=h)
        assert twice.status_code == 422
        # Writing the list again without a spec takes it off.
        r = await c.put(f"/products/{pid}/specs", json={"values": [{"attribute_id": ram["id"], "value": "32"}]}, headers=h)
        assert [(v["key"], v["value"]) for v in r.json()] == [("ram", "32")]
        assert (await c.delete(f"/product-specs/{ram['id']}", headers=h)).status_code == 204
        assert (await c.get(f"/products/{pid}/specs", headers=h)).json() == []


async def test_extra_photos_after_the_main_picture():
    env = await _workspace()
    h, pid = env["h"], env["product"]
    async with _client() as c:
        made = []
        for i in range(3):
            r = await c.post(f"/products/{pid}/images", headers=h, files={"file": (f"p{i}.jpg", PNG, "image/png")})
            assert r.status_code == 200, r.text
            made.append(r.json())
        assert [m["position"] for m in made] == [1, 2, 3]
        assert all(f"/product_image/{pid}/{uuid.UUID(m['id']).hex[:12]}" in m["image_url"] for m in made), made
        # Replacing the main picture leaves the extra ones and their files.
        assert (await c.post(f"/products/{pid}/image", headers=h, files={"file": ("main.png", PNG, "image/png")})).status_code == 200
        assert (await c.post(f"/products/{pid}/image", headers=h, files={"file": ("main2.png", PNG, "image/png")})).status_code == 200
        files = await _one(env, "SELECT count(*) FROM workspace_files WHERE kind = 'product_image' AND owner_id LIKE :o",
                           o=f"{pid}/%")
        assert files == 3
        order = [made[2]["id"], made[0]["id"], made[1]["id"]]
        r = await c.put(f"/products/{pid}/images/order", json={"ids": order}, headers=h)
        assert [i["id"] for i in r.json()] == order
        assert (await c.delete(f"/products/{pid}/images/{made[0]['id']}", headers=h)).status_code == 204
        assert [i["id"] for i in (await c.get(f"/products/{pid}/images", headers=h)).json()] == [made[2]["id"], made[1]["id"]]
        assert await _one(env, "SELECT count(*) FROM workspace_files WHERE owner_id = :o", o=f"{pid}/{uuid.UUID(made[0]['id']).hex[:12]}") == 0
        for i in range(9):
            assert (await c.post(f"/products/{pid}/images", headers=h,
                                 files={"file": ("x.png", PNG, "image/png")})).status_code == 200
        full = await c.post(f"/products/{pid}/images", headers=h, files={"file": ("x.png", PNG, "image/png")})
        assert full.status_code == 422 and "12" in full.json()["detail"]
        bad = await c.post(f"/products/{pid}/images", headers=h, files={"file": ("x.txt", b"hi", "text/plain")})
        assert bad.status_code == 400


def _xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(list(r))
    wb.save(buf := io.BytesIO())
    return buf.getvalue()


async def test_the_import_fills_brand_previous_price_and_specs_and_undo_puts_them_back():
    env = await _workspace()
    h, pid = env["h"], env["product"]
    await _sql(env, "UPDATE products SET barcode = 'B100' WHERE id = :p", p=pid)
    async with _client() as c:
        ram = (await c.post("/product-specs", json={"name": "الرامات", "name_en": "RAM", "unit": "GB"}, headers=h)).json()
        await c.put(f"/products/{pid}/specs", json={"values": [{"attribute_id": ram["id"], "value": "8"}]}, headers=h)
        cols = (await c.get("/products/import/columns", headers=h))
        if cols.status_code == 200:
            keys = [col["key"] for col in cols.json().get("columns", cols.json())] if isinstance(cols.json(), (dict, list)) else []
            assert "attr:ram" in keys and "brand" in keys and "compare_at_price" in keys
        content = _xlsx(["الاسم", "الباركود", "السعر", "الماركة", "السعر قبل الخصم", "الرامات (GB)"],
                        [["ماوس لوجيتك", "B100", "265", "Logitech", "300", "16"],
                         ["لابتوب لينوفو", "L1", "21000", "Lenovo", None, "16"]])
        r = await c.post("/products/import/run", files={"file": ("list.xlsx", content, XLSX)},
                         data={"settings": json.dumps({})}, headers=h)
        assert r.status_code == 200 and r.json()["committed"], r.text
        batch = r.json()["batch_id"]
    brands = dict(await _sql(env, "SELECT lower(name), id FROM brands"))
    assert set(brands) == {"logitech", "lenovo"}
    row = (await _sql(env, "SELECT brand_id, compare_at_price FROM products WHERE id = :p", p=pid))[0]
    assert (row.brand_id, row.compare_at_price) == (brands["logitech"], Decimal("300.00"))
    assert await _one(env, "SELECT value FROM product_attributes WHERE product_id = :p", p=pid) == "16"
    async with _client() as c:
        undo = await c.post(f"/products/import/history/{batch}/undo", headers=h)
        assert undo.status_code == 200, undo.text
    assert await _one(env, "SELECT count(*) FROM brands") == 0
    assert await _one(env, "SELECT value FROM product_attributes WHERE product_id = :p", p=pid) == "8"
    row = (await _sql(env, "SELECT brand_id, compare_at_price FROM products WHERE id = :p", p=pid))[0]
    assert (row.brand_id, row.compare_at_price) == (None, None)


async def test_the_preparation_time_when_sold_without_stock_through_the_form_and_the_import():
    # sf3 trial: «مدة التجهيز لو مش متوفر», from-to days; one number alone is that many days.
    env = await _workspace()
    h, pid = env["h"], env["product"]
    days = lambda j: (j["lead_days_min"], j["lead_days_max"])  # noqa: E731
    async with _client() as c:
        r = await c.put(f"/products/{pid}", json={"lead_days_min": 2, "lead_days_max": 4}, headers=h)
        assert r.status_code == 200 and days(r.json()) == (2, 4), r.text
        assert days((await c.put(f"/products/{pid}", json={"name": "ماوس"}, headers=h)).json()) == (2, 4)
        assert days((await c.put(f"/products/{pid}", json={"lead_days_max": 3}, headers=h)).json()) == (3, 3)
        assert (await c.put(f"/products/{pid}", json={"lead_days_min": 5, "lead_days_max": 2},
                            headers=h)).status_code == 422
        assert (await c.put(f"/products/{pid}", json={"lead_days_min": 91}, headers=h)).status_code == 422
        assert days((await c.put(f"/products/{pid}", json={"clear_lead_days": True}, headers=h)).json()) == (None, None)
        new = await c.post("/products", json={"name": "كيبورد", "retail_price": "500", "lead_days_min": 1},
                           headers=h)
        assert new.status_code in (200, 201) and days(new.json()) == (1, 1), new.text

        await _sql(env, "UPDATE products SET barcode = 'B100' WHERE id = :p", p=pid)
        bad = _xlsx(["الاسم", "الباركود", "السعر", "مدة التجهيز لو مش متوفر"],
                    [["ماوس لوجيتك", "B100", "265", "٢ لـ ٤"], ["سماعة", "S1", "300", "قريب"],
                     ["شاشة", "M1", "5000", "5-2"]])
        out = (await c.post("/products/import/preview", files={"file": ("list.xlsx", bad, XLSX)},
                            data={"settings": json.dumps({})}, headers=h)).json()
        assert out["counts"]["errors"] == 2, out
        assert all("«مدة التجهيز لو مش متوفر»" in i["message"] for i in out["issues"] if i["kind"] == "error")
        good = _xlsx(["الاسم", "الباركود", "السعر", "مدة التجهيز"], [["ماوس لوجيتك", "B100", "265", "٢ لـ ٤ أيام"],
                                                                 ["سماعة", "S1", "300", "3"]])
        r = await c.post("/products/import/run", files={"file": ("list.xlsx", good, XLSX)},
                         data={"settings": json.dumps({})}, headers=h)
        assert r.status_code == 200 and r.json()["committed"], r.text
        batch = r.json()["batch_id"]
    row = (await _sql(env, "SELECT lead_days_min, lead_days_max FROM products WHERE id = :p", p=pid))[0]
    assert tuple(row) == (2, 4)
    made = (await _sql(env, "SELECT lead_days_min, lead_days_max FROM products WHERE barcode = 'S1'"))[0]
    assert tuple(made) == (3, 3)
    async with _client() as c:
        assert (await c.post(f"/products/import/history/{batch}/undo", headers=h)).status_code == 200
    row = (await _sql(env, "SELECT lead_days_min, lead_days_max FROM products WHERE id = :p", p=pid))[0]
    assert tuple(row) == (None, None)


def test_the_import_reads_the_days_as_people_write_them():
    from app.activities.general.modules.inventory.services.importing import parse_lead_days

    for text, want in (("3", (3, 3)), ("2 لـ 4", (2, 4)), ("2-4", (2, 4)), ("٢ إلى ٤", (2, 4)), ("2–5 أيام", (2, 5)),
                       ("من 1 ل 3", (1, 3)), ("2 to 4 days", (2, 4)), ("0", (0, 0))):
        assert parse_lead_days(text) == want, text
    for text in ("قريب", "5-2", "91", "2 لـ 100", "", "-3"):
        with pytest.raises(ValueError):
            parse_lead_days(text)
