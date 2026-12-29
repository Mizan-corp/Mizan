"""The purchase order on A4 (purchases/printing.py): what was ordered, then what came of it, in Arabic and English."""
import os
import uuid

import pytest
from sqlalchemy import text

from app.activities.general.modules.inventory.models.product import Product
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import current_tenant_id
from tests.test_print_receipt import words
from tests.test_reporting import _auth, _client, _scenario, _sql, _token

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _order() -> dict:
    env = await _scenario()
    t, po, supplier = env["tenant_id"], uuid.uuid4(), uuid.uuid4()
    await _sql(env, "UPDATE products SET name = 'هارد', name_en = 'Disk', unit = 'عدد', barcode = '6221001234563' WHERE id = :id", id=env["product_id"])
    await _sql(env, "UPDATE users SET full_name = 'منى' WHERE id = :id", id=env["users"]["manager"])
    await _sql(env, "UPDATE warehouses SET name = 'فرع السويس' WHERE id = :id", id=env["warehouse2_id"])
    await _sql(env, "INSERT INTO suppliers (id, tenant_id, name, phone) VALUES (:id, :t, 'شركة الدلتا', '0100 555 0190')", id=supplier, t=t)
    await _sql(env, """INSERT INTO purchase_orders (id, tenant_id, po_number, supplier_id, warehouse_id, created_by, status, amount_paid, notes, tax_amount, created_at)
                       VALUES (:id, :t, 'PO-47', :s, :wh, :by, 'draft', 500, 'التسليم صباحًا', 0, '2026-12-28T10:00:00Z')""",
               id=po, t=t, s=supplier, wh=env["warehouse2_id"], by=env["users"]["manager"])
    await _sql(env, "INSERT INTO purchase_order_items (id, tenant_id, po_id, product_id, qty_ordered, qty_received, unit_cost, extra, tax_rate, tax_amount) "
                    "VALUES (:id, :t, :po, :p, 10, 0, 1720, '{}'::jsonb, 0, 0)", id=uuid.uuid4(), t=t, po=po, p=env["product_id"])
    return {**env, "po": po, "print": _token(env["users"]["manager"], t, scope="print")}


async def test_an_order_and_what_came_of_it_in_both_languages():
    env = await _order()
    async with _client() as c:
        async def read(lang: str = "ar") -> str:
            r = await c.get(f"/purchases/{env['po']}/document", params={"token": env["print"], "lang": lang})
            assert r.status_code == 200, r.text[:300]
            assert (await c.get(f"/print/purchase/{env['po']}", params={"token": env["print"], "lang": lang})).text == r.text, "its old address"
            return words(r.text)

        ar, en = await read(), await read("en")
        for said in ("أمر شراء PO-47 28 ديسمبر 2026 منى", "إلى المورد شركة الدلتا 0100 555 0190 التسليم في فرع السويس", "هارد 6221001234563 10 1,720.00 17,200.00",
                     "فقط سبعة عشر ألفًا ومائتا جنيه لا غير", "ملاحظات: التسليم صباحًا", "الإجمالي 17,200.00 ج.م", "المسؤول عن الشراء"):
            assert said in ar, said
        for said in ("Purchase order PO-47 28 December 2026", "To the supplier", "Deliver to", "Disk 6221001234563 10 1,720.00 17,200.00", "Total 17,200.00 EGP", "Ordered by"):
            assert said in en, said
        # Not received yet: nothing about money paid or goods that came, and it is an order, not an invoice.
        assert "ملاحظات للمورد" not in ar and "Notes for the supplier" not in en, "the shop wrote none"
        assert "مسودة" not in ar and "DRAFT" not in en, "nothing in the system says it was sent, so it can't say it wasn't"
        assert "المدفوع" not in ar and "استلم" not in ar and "فاتورة مشتريات" not in ar and "ضريبة" not in ar

        await _sql(env, "UPDATE purchase_orders SET status = 'partial', tax_amount = 1478.60 WHERE id = :id", id=env["po"])
        await _sql(env, "UPDATE purchase_order_items SET qty_received = 7, net_amount = 10561.40, tax_amount = 1478.60 WHERE tenant_id = :t AND po_id = :id", t=env["tenant_id"], id=env["po"])
        ar = await read()
        for said in ("اتستلم جزء منه", "استلمنا 7 من 10", "الإجمالي 17,200.00 ج.م قيمة اللي اتستلم 12,040.00 منها ضريبة القيمة المضافة 1,478.60 المدفوع 500.00"):
            assert said in ar, said
        await _sql(env, "UPDATE purchase_orders SET status = 'cancelled' WHERE id = :id", id=env["po"])
        await _sql(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:id, :t, 'mod_settings_purchases', :v)",
                   id=uuid.uuid4(), t=env["tenant_id"], v='{"supplier_note": "ابعت الفاتورة مع البضاعة"}')
        en = await read("en")
        assert "PO-47 CANCELLED" in en and "Notes for the supplier ابعت الفاتورة مع البضاعة" in en
        r = await c.get(f"/purchases/{env['po']}/document/pdf", params={"token": env["print"]})
        assert r.status_code == 200 and 'filename="PO-47.' in r.headers["content-disposition"]


async def test_an_order_needs_the_purchases_permission():
    env = await _order()
    async with _client() as c:
        for path in (f"/purchases/{env['po']}/document", f"/purchases/{env['po']}/document/pdf"):
            assert (await c.get(path, params={"token": _token(env["users"]["cashier"], env["tenant_id"], scope="print")})).status_code == 403
            assert (await c.get(path, params={"token": env["print"], "lang": "fr"})).status_code == 422


async def test_lines_stay_in_the_order_they_were_added():
    env = await _order()
    t, names = env["tenant_id"], ["كابل", "ماوس", "شاشة", "رامات"]
    ids = sorted((uuid.uuid4() for _ in names), key=str, reverse=True)
    current_tenant_id.set(t)
    async with AsyncSessionLocal() as s:
        s.add_all([Product(id=i, tenant_id=t, name=n, retail_price=20, wholesale_price=20, cost_price=10) for i, n in zip(ids, names, strict=True)])
        await s.commit()
    headers = {"Authorization": f"Bearer {_token(env['users']['manager'], t)}"}

    def lines(order) -> list[dict]:
        return [{"product_id": str(i), "qty": "1", "unit_cost": "10"} for i in order]

    async with _client() as c:
        async def said(po) -> tuple[list[str], list[str]]:
            """The names in the order the screen has them, and the paper."""
            r = await c.get(f"/purchases/{po}", headers=headers)
            assert r.status_code == 200, r.text[:300]
            page = words((await c.get(f"/purchases/{po}/document", params={"token": env["print"]})).text)
            return [i["product_name"] for i in r.json()["items"]], sorted(names, key=page.index)

        r = await c.post("/purchases", headers=headers, json={"warehouse_id": str(env["warehouse2_id"]), "items": lines(ids)})
        assert r.status_code in (200, 201), r.text[:300]
        po = r.json()["id"]
        assert await said(po) == (names, names)
        r = await c.put(f"/purchases/{po}", headers=headers, json={"items": lines(reversed(ids))})
        assert r.status_code == 200, r.text[:300]
        assert await said(po) == (names[::-1], names[::-1])
        # An order from before kept no order: by name, on both.
        await _sql(env, "UPDATE purchase_order_items SET line_no = NULL WHERE tenant_id = :t AND po_id = :id", t=t, id=uuid.UUID(po))
        screen, paper = await said(po)
        assert screen == paper and sorted(screen) == sorted(names)


async def test_the_suppliers_invoice_is_deleted_file_and_all_and_the_log_says_who():
    env = await _order()
    po, admin = env["po"], _auth(env["users"]["manager"], env["tenant_id"])
    kept = """SELECT (SELECT invoice_image_url FROM purchase_orders WHERE id = :po),
                     (SELECT count(*) FROM workspace_files WHERE kind = 'po_invoice' AND owner_id = CAST(:po AS text)),
                     (SELECT count(*) FROM audit_log WHERE entity_id = :po AND user_id = :by AND action_type = 'delete_invoice'),
                     (SELECT CONCAT(status, amount_paid) FROM purchase_orders WHERE id = :po)"""

    async def now() -> tuple:
        async with AsyncSessionLocal() as db:
            return tuple((await db.execute(text(kept), {"po": po, "by": env["users"]["manager"]})).one())

    async with _client() as c:
        sent = await c.post(f"/purchases/{po}/upload-invoice", headers=admin, files={"file": ("inv.pdf", b"%PDF-1.4 paper", "application/pdf")})
        assert sent.status_code == 200, sent.text
        url, files, logged, order = await now()
        assert (url, files, logged) == (sent.json()["invoice_image_url"], 1, 0)
        for _ in range(2):  # the second time there is nothing to delete, and nothing more to log
            assert (await c.delete(f"/purchases/{po}/invoice-image", headers=admin)).status_code == 204
            assert await now() == (None, 0, 1, order)
        assert (await c.delete(f"/purchases/{uuid.uuid4()}/invoice-image", headers=admin)).status_code == 404
