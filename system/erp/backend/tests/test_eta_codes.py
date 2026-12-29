"""The tax authority's code for each product (ETA slice R2), and for each unit it is sold in.

A product's own code wins: its factory barcode (GS1), or one the shop registered (EGS) once the authority
approved it. Until then its category's code stands in, which the authority allows. What has neither is
listed, never guessed.
"""
import io
import json
import os
import uuid

import openpyxl
import pytest

from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.integrations.eta_einvoice import codes
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_c_stock_pur import _client, _env, _exec, _rows, cleanup_db_connections  # noqa: F401
from tests.test_eta_setup import _ok, _steps, switched_on  # noqa: F401

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
GTIN, GPC, EGS = "6221031490958", "10001101", "EG-987654321-LAP1"


async def _codes(c, env) -> dict:
    return await _ok(c.get("/eta/codes", headers=env["h"]["manager"]))


async def _category(env):
    return (await _rows(env, "SELECT category_id FROM subcategories WHERE id = :s", s=env["sub"]))[0].category_id


async def _used(env) -> dict[str, tuple]:
    """What a receipt would say of each product."""
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        out = await codes.for_products(s, env["tenant_id"], [env["product"], env["other"]])
    current_tenant_id.set(None)
    return {("product" if i == env["product"] else "other"): (c.code_type, c.code, c.unit) for i, c in out.items()}


@pytest.mark.parametrize("given, found", [
    (GTIN, ("GS1", GTIN)), ("٦٢٢١٠٣١٤٩٠٩٥٨", ("GS1", GTIN)), (" 6221031 490958 ", ("GS1", GTIN)),
    ("012345678905", ("GS1", "0012345678905")),  # a 12-digit American barcode is the same code with a zero before it
    (GPC, ("GS1", GPC)), (EGS, ("EGS", EGS)), ("eg-987654321-lap1", ("EGS", "EG-987654321-lap1")),
    ("6221031490959", None),  # a wrong check digit
    ("2000000000015", None), ("0200000000011", None),  # a shop's own scale labels, no factory's
    ("1234567890", None), ("20001101", None), ("EG-12-LAP", None), ("EG-987654321-", None), ("", None), ("LAP1", None),
])
def test_a_code_is_known_by_its_form(given, found):
    assert codes.read(given) == found


@pytest.mark.parametrize("unit, code", [
    ("عدد", "EA"), ("قطعة", "EA"), ("كجم", "KGM"), ("كيلو", "KGM"), ("متر", "M"), ("لتر", "LTR"), ("علبة", None), ("Piece", "EA"), ("kg", "KGM"),
    ("حاجة", None),
])
def test_only_units_with_one_meaning_are_matched_by_themselves(unit, code):
    assert codes.usual_unit(unit) == code
    assert code is None or code in codes.UNITS


@needs_db
@pytest.mark.parametrize("filed", ["subcategory_id", "category_id"])
async def test_the_category_stands_in_until_the_product_has_its_own(filed):
    env = await _env()
    h, cat = env["h"]["manager"], await _category(env)
    under = {"subcategory_id": env["sub"], "category_id": cat}
    await _exec(env, "UPDATE products SET subcategory_id = NULL, category_id = NULL WHERE id = :o", o=env["other"])
    await _exec(env, f"UPDATE products SET {filed} = :s WHERE id = :o", s=under[filed], o=env["other"])
    async with _client() as c:
        now = await _codes(c, env)
        assert now["products"] == {"all": 2, "own": 0, "category": 0, "waiting": 0, "without": 2, "barcodes": 0}
        assert [(x["products"], x["without"]) for x in now["categories"] if x["id"] == str(cat)] == [(2, 2)]
        now = await _ok(c.put(f"/eta/codes/products/{env['product']}", json={"code": GPC}, headers=h))
        assert [(x["products"], x["without"]) for x in now["categories"] if x["id"] == str(cat)] == [(2, 1)]
        await _ok(c.put(f"/eta/codes/products/{env['product']}", json={"code": ""}, headers=h))
        assert await _used(env) == {"product": (None, None, "EA"), "other": (None, None, "EA")}

        now = await _ok(c.put(f"/eta/codes/categories/{cat}", json={"code": GPC}, headers=h))
        assert now["products"] | {"category": 2, "without": 0} == now["products"]
        [row] = [x for x in now["categories"] if x["id"] == str(cat)]
        assert (row["code"], row["products"], row["without"]) == (GPC, 2, 0)

        # Asked for, not approved yet: the category's is still the one used.
        now = await _ok(c.put(f"/eta/codes/products/{env['product']}", json={"code": EGS}, headers=h))
        assert (now["products"]["waiting"], now["products"]["own"]) == (1, 0)
        assert (await _used(env))["product"] == ("GS1", GPC, "EA")
        now = await _ok(c.put(f"/eta/codes/products/{env['product']}", json={"code": EGS, "approved": True}, headers=h))
        assert (now["products"]["waiting"], now["products"]["own"]) == (0, 1)
        assert await _used(env) == {"product": ("EGS", EGS, "EA"), "other": ("GS1", GPC, "EA")}

        await _ok(c.put(f"/eta/codes/products/{env['product']}", json={"code": ""}, headers=h))
        now = await _ok(c.put(f"/eta/codes/categories/{cat}", json={"code": None}, headers=h))
        assert now["products"]["without"] == 2


@needs_db
async def test_factory_barcodes_become_codes_only_when_asked_and_never_over_a_code_already_there():
    env = await _env()
    h = env["h"]["manager"]
    await _exec(env, "UPDATE products SET barcode = :b WHERE id = :p", b=GTIN, p=env["product"])
    await _exec(env, "UPDATE products SET barcode = '1234567890' WHERE id = :p", p=env["other"])
    async with _client() as c:
        now = await _codes(c, env)
        assert (now["products"]["barcodes"], now["products"]["own"]) == (1, 0), "offered, not taken"
        now = await _ok(c.post("/eta/codes/barcodes", headers=h))
        assert (now["products"]["barcodes"], now["products"]["own"], now["products"]["without"]) == (0, 1, 1)
        assert (await _used(env))["product"][:2] == ("GS1", GTIN)
        await _ok(c.put(f"/eta/codes/products/{env['product']}", json={"code": EGS}, headers=h))
        await _ok(c.post("/eta/codes/barcodes", headers=h))
        [row] = await _rows(env, "SELECT code FROM eta_item_codes WHERE product_id = :p", p=env["product"])
        assert row.code == EGS


@needs_db
async def test_the_products_are_listed_by_what_they_lack():
    env = await _env()
    h = env["h"]["manager"]
    async with _client() as c:
        await _ok(c.put(f"/eta/codes/products/{env['product']}", json={"code": GTIN}, headers=h))
        out = await _ok(c.get("/eta/codes/products?show=without", headers=h))
        assert [(p["id"], p["code"], p["uses"]) for p in out["items"]] == [(str(env["other"]), None, None)]
        out = await _ok(c.get("/eta/codes/products?show=own", headers=h))
        assert [(p["id"], p["code"], p["uses"]) for p in out["items"]] == [(str(env["product"]), GTIN, GTIN)]
        assert (await _ok(c.get("/eta/codes/products?show=all&q=آخر", headers=h)))["total"] == 1
        await _exec(env, "UPDATE products SET is_active = false WHERE id = :o", o=env["other"])
        assert (await _ok(c.get("/eta/codes/products?show=without", headers=h)))["total"] == 0
        assert (await c.get("/eta/codes/products?show=nonsense", headers=h)).status_code == 422


@needs_db
async def test_units_in_use_are_matched_and_one_can_be_changed():
    env = await _env()
    h = env["h"]["manager"]
    await _exec(env, "UPDATE products SET unit = ' علبة ' WHERE id = :p", p=env["product"])
    async with _client() as c:
        now = await _codes(c, env)
        assert {u["unit"]: (u["code"], u["products"]) for u in now["units"]} == {"علبة": (None, 1), "عدد": ("EA", 1)}
        r = await c.put("/eta/units?lang=en", json={"unit": "علبة", "code": "XX"}, headers=h)
        assert r.status_code == 422 and "list" in r.json()["detail"]
        now = await _ok(c.put("/eta/units", json={"unit": "علبة", "code": "BOX"}, headers=h))
        assert {u["unit"]: u["code"] for u in now["units"]} == {"علبة": "BOX", "عدد": "EA"}
        assert (await _used(env))["product"][2] == "BOX"
        now = await _ok(c.put("/eta/units", json={"unit": "عدد", "code": "PK"}, headers=h))
        assert {u["unit"]: u["code"] for u in now["units"]}["عدد"] == "PK"


@needs_db
async def test_the_checklist_counts_the_codes():
    env = await _env()
    h, cat = env["h"]["manager"], await _category(env)
    await _exec(env, "UPDATE products SET subcategory_id = :s, unit = 'علبة' WHERE id = :o", s=env["sub"], o=env["other"])
    async with _client() as c:
        now = await _ok(c.get("/eta/setup", headers=h))
        assert (_steps(now)["codes"], now["codes"]) == (False, {"products": 2, "without": 2, "units": 1, "delivery": False})
        await _ok(c.put(f"/eta/codes/categories/{cat}", json={"code": GPC}, headers=h))
        now = await _ok(c.get("/eta/setup", headers=h))
        assert (_steps(now)["codes"], now["codes"]) == (False, {"products": 2, "without": 0, "units": 1, "delivery": False})
        await _ok(c.put("/eta/units", json={"unit": "علبة", "code": "BOX"}, headers=h))
        assert _steps(await _ok(c.get("/eta/setup", headers=h)))["codes"]


@needs_db
async def test_delivery_needs_a_code_once_a_sale_had_it():
    env = await _env()
    h = env["h"]["manager"]
    async with _client() as c:
        assert (await _codes(c, env))["delivery"] == {"code": None, "needed": False}
        await _exec(env, "INSERT INTO sales (id, tenant_id, invoice_number, warehouse_id, cashier_id, status, sale_mode, total, net_total,"
                         " discount_amount, paid_amount, is_credit, payment_method, delivery_fee)"
                         " VALUES (:i, :t, 'S-1', :b, :u, 'confirmed', 'retail', 1, 51, 0, 51, false, 'cash', 50)", i=uuid.uuid4(), b=env["b"], u=env["users"]["manager"])
        assert (await _ok(c.get("/eta/setup", headers=h)))["codes"]["delivery"] is True
        for code in (EGS, "EG-987654321-DEL"):
            now = await _ok(c.put("/eta/codes/delivery", json={"code": code}, headers=h))
            assert now["delivery"] == {"code": code, "needed": True}
        assert (await _ok(c.get("/eta/setup", headers=h)))["codes"]["delivery"] is False
        assert (await _ok(c.put("/eta/codes/delivery", json={"code": ""}, headers=h)))["delivery"]["code"] is None


async def _sheet(c, h) -> list[list]:
    r = await c.get("/eta/codes/import/template", headers=h)
    assert r.status_code == 200, r.text
    return [list(row) for row in openpyxl.load_workbook(io.BytesIO(r.content)).worksheets[0].iter_rows(values_only=True)]


def _file(rows: list[list]) -> dict:
    wb = openpyxl.Workbook()
    for row in rows:
        wb.active.append(row)
    wb.save(buf := io.BytesIO())
    return {"file": ("codes.xlsx", buf.getvalue(), "application/octet-stream")}


@needs_db
async def test_the_codes_go_out_to_excel_and_come_back():
    env = await _env()
    h = env["h"]["manager"]
    async with _client() as c:
        head, *rows = await _sheet(c, h)
        assert len(rows) == 2 and "الكود" in head[2]
        for row in rows:
            row[2], row[3] = (GTIN, None) if row[0] == "صنف آخر" else (EGS, "نعم")
        out = await _ok(c.post("/eta/codes/import/run", files=_file([head, *rows]), headers=h))
        assert out["committed"] and out["counts"]["updated"] == 2, out
        assert await _used(env) == {"product": ("EGS", EGS, "EA"), "other": ("GS1", GTIN, "EA")}
        # The same file again changes nothing, and an emptied cell doesn't clear a code.
        head, *rows = await _sheet(c, h)
        rows[0][2] = None
        out = await _ok(c.post("/eta/codes/import/run", files=_file([head, *rows]), headers=h))
        assert out["counts"] | {"updated": 0, "skipped": 2} == out["counts"]
        # A bad code or an unknown product is named, and nothing is written.
        rows[0][2], rows[1][5] = "123", str(uuid.uuid4())
        out = await _ok(c.post("/eta/codes/import/run", files=_file([head, *rows]), headers=h))
        assert out["committed"] is False and out["counts"]["errors"] == 2


@needs_db
@pytest.mark.parametrize("path", ["products/{product}", "categories/{category}"])
async def test_a_code_that_isnt_one_is_refused_in_the_screens_language(path):
    env = await _env()
    path = "/eta/codes/" + path.format(product=env["product"], category=await _category(env))
    async with _client() as c:
        r = await c.put(path + "?lang=en", json={"code": "LAP1"}, headers=env["h"]["manager"])
        assert r.status_code == 422 and "EG-" in r.json()["detail"]
        ar = await c.put(path, json={"code": "LAP1"}, headers=env["h"]["manager"])
        assert ar.status_code == 422 and ar.json()["detail"] != r.json()["detail"]


@needs_db
async def test_another_workspace_its_products_and_permissions(monkeypatch):
    one, two = await _env(), await _env()
    h = two["h"]["manager"]
    calls = [("GET", "/eta/codes", None), ("GET", "/eta/codes/products", None), ("POST", "/eta/codes/barcodes", None),
             ("PUT", "/eta/units", {"unit": "عدد", "code": "EA"}), ("GET", "/eta/codes/import/template", None)]
    async with _client() as c:
        await _ok(c.put(f"/eta/codes/products/{one['product']}", json={"code": GTIN}, headers=one["h"]["manager"]))
        assert (await c.put(f"/eta/codes/products/{one['product']}", json={"code": GTIN}, headers=h)).status_code == 404
        assert (await c.put(f"/eta/codes/categories/{await _category(one)}", json={"code": GPC}, headers=h)).status_code == 404
        assert (await _codes(c, two))["products"]["own"] == 0
        assert GTIN not in json.dumps(await _sheet(c, h), default=str)
        for method, path, body in calls:
            assert (await c.request(method, path, json=body, headers=two["h"]["cashier"])).status_code == 403, path
        monkeypatch.setattr(settings, "ETA_WORKSPACES", "")
        for method, path, body in calls:
            assert (await c.request(method, path, json=body, headers=h)).status_code == 404, path
