"""A new product's quantity on hand: the same opening stock the stock screen records, with the product or not at all."""
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.auth.security import create_access_token
from app.platform.permissions.access import assign_roles
from app.platform.tenancy.clock import current_month
from main import app
from tests.test_empty_start import _new, _rows, made  # noqa: F401  (the fixture cleans up)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _exec(sql, **p):
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await db.execute(text(sql), p)
        await db.commit()


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _branch(c, h):
    wh = (await c.get("/stock/warehouses", headers=h)).json()
    return (wh if isinstance(wh, list) else wh["items"])[0]["id"]


async def _made_of(tid, name):
    """What the shop's books hold for a product: itself, its movements, balances and ledger lines."""
    p = await _rows(tid, f"SELECT stock_status, avg_cost, cost_price FROM products WHERE tenant_id = :t AND name = '{name}'")
    mv = await _rows(tid, f"""SELECT m.movement_type, m.qty, m.unit_cost, m.unit_price, m.warehouse_id, m.created_by FROM stock_movements m
                              JOIN products p ON p.id = m.product_id WHERE m.tenant_id = :t AND p.name = '{name}'""")
    bal = await _rows(tid, f"""SELECT b.warehouse_id, b.qty FROM stock_balances b JOIN products p ON p.id = b.product_id
                               WHERE b.tenant_id = :t AND p.name = '{name}'""")
    led = await _rows(tid, f"""SELECT a.code, l.debit, l.credit FROM acc_lines l JOIN acc_entries e ON e.id = l.entry_id
                               JOIN acc_accounts a ON a.id = l.account_id JOIN stock_movements m ON m.id = e.source_id
                               JOIN products p ON p.id = m.product_id
                               WHERE e.tenant_id = :t AND p.name = '{name}' ORDER BY a.code""")
    audit = await _rows(tid, f"""SELECT a.action_type FROM audit_log a JOIN stock_movements m ON m.id = a.entity_id
                                 JOIN products p ON p.id = m.product_id WHERE a.tenant_id = :t AND p.name = '{name}'""")
    return [[tuple(r) for r in rows] for rows in (p, mv, bal, led, audit)]


async def test_it_is_the_stock_screens_opening_stock(made):  # noqa: F811
    tid, h = await _new(made)
    async with _client() as c:
        wh = await _branch(c, h)
        await _exec("UPDATE tenants SET active_modules = active_modules || '[\"accounting\"]'::jsonb WHERE id = :t", t=tid)
        # Something for the books to open with: without it there is no opening entry, and stock isn't posted.
        await c.post("/products", headers=h, json={"name": "قديم", "retail_price": "9", "cost_price": "5", "opening_qty": "1", "opening_warehouse_id": wh})
        r = await c.post("/accounting/opening", headers=h, json={})
        assert r.status_code == 201, r.text  # from here on opening stock is posted to the ledger
        base = {"retail_price": "15", "cost_price": "10"}
        r = await c.post("/products", headers=h, json={"name": "معا", **base, "opening_qty": "12.5", "opening_warehouse_id": wh})
        assert r.status_code == 200 and r.json()["stock_status"] == "tracked", r.text
        pid = (await c.post("/products", headers=h, json={"name": "بعدها", **base})).json()["id"]
        r = await c.post("/stock/movements", headers=h, json={"product_id": pid, "warehouse_id": wh, "movement_type": "opening_stock",
                                                              "qty": "12.5", "unit_cost": "10"})
        assert r.status_code == 200, r.text
        together, after = await _made_of(tid, "معا"), await _made_of(tid, "بعدها")
        assert together == after
        product, movements, balances, ledger, audit = together
        assert len(movements) == len(balances) == len(audit) == 1 and len(ledger) == 2 and ledger[0][1] + ledger[1][1] == 125


async def test_empty_zero_and_a_quantity_without_a_cost(made):  # noqa: F811
    tid, h = await _new(made)
    async with _client() as c:
        wh = await _branch(c, h)
        for name, body, status in (("فاضي", {}, "untracked"), ("فاضي ومتتبع", {"stock_status": "tracked"}, "tracked"),
                                   ("صفر", {"opening_qty": "0"}, "tracked"), ("صفر والمفتاح مقفول", {"opening_qty": "0", "stock_status": "untracked"}, "tracked")):
            r = await c.post("/products", headers=h, json={"name": name, "retail_price": "15", **body})
            assert r.status_code == 200 and r.json()["stock_status"] == status, r.text
            assert (await _made_of(tid, name))[1:3] == [[], []]
        r = await c.post("/products", headers=h, json={"name": "من غير تكلفة", "retail_price": "15", "opening_qty": "3", "opening_warehouse_id": wh})
        assert r.status_code == 200, r.text

        # What the form says of it: a sale counts as all profit until the cost is written, and only those before it.
        await c.post("/shifts/open", headers=h, json={"warehouse_id": wh, "initial_amount": "0"})

        async def sold_at_cost():
            s = await c.post("/sales", headers=h, json={"warehouse_id": wh, "sale_mode": "retail", "payment_method": "cash",
                                                        "items": [{"product_id": r.json()["id"], "qty": "1", "unit_price": "15"}]})
            assert s.status_code == 200, s.text
            return float((await _rows(tid, f"SELECT unit_cost FROM sale_items WHERE tenant_id = :t AND sale_id = '{s.json()['id']}'"))[0][0])

        assert await sold_at_cost() == 0
        assert (await c.put(f"/products/{r.json()['id']}", headers=h, json={"cost_price": "10"})).status_code == 200
        assert await sold_at_cost() == 10


async def test_no_product_is_left_behind_when_its_stock_is_refused(made):  # noqa: F811
    tid, h = await _new(made)
    _, other = await _new(made)
    async with _client() as c:
        wh, theirs = await _branch(c, h), await _branch(c, other)

        async def add(headers=h, **body):
            r = await c.post("/products", headers=headers, json={"name": "مرفوض", "retail_price": "15", "opening_qty": "3", "opening_warehouse_id": wh, **body})
            return r.status_code, r.text

        assert (await add(opening_warehouse_id=None))[0] == 400
        assert (await add(opening_warehouse_id=theirs))[0] == 404
        assert (await add(opening_qty="-1"))[0] == 422
        await c.post("/products", headers=h, json={"name": "أول", "retail_price": "15", "barcode": "622111"})
        code, said = await add(barcode="622111")
        assert code == 409 and "622111" in said
        await _exec("INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')", t=tid, m=current_month())
        code, said = await add()
        assert code == 400 and "مغلق" in said
        assert await _rows(tid, "SELECT 1 FROM products WHERE tenant_id = :t AND name = 'مرفوض'") == []
        # A closed month stops the stock, not the catalogue.
        assert (await c.post("/products", headers=h, json={"name": "كتالوج", "retail_price": "15"})).status_code == 200
        assert await _rows(tid, "SELECT 1 FROM stock_movements WHERE tenant_id = :t") == []


async def test_opening_stock_needs_its_permission(made):  # noqa: F811
    tid, h = await _new(made)
    clerk, role = uuid.uuid4(), uuid.uuid4()
    await _exec("INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants) "
                "VALUES (:r, :t, 'items', 'مدخل أصناف', 'Items', false, false, '[\"inventory\"]'::jsonb)", r=role, t=tid)
    await _exec("INSERT INTO users (id, tenant_id, username, full_name, role, is_active, password_hash) VALUES (:i, :t, :n, 'موظف', 'storekeeper', true, 'x')",
                i=clerk, t=tid, n=f"cl_{clerk.hex[:8]}")
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await assign_roles(db, await db.get(User, clerk), [role])
        await db.commit()
    ch = {"Authorization": "Bearer " + create_access_token({"sub": str(clerk), "role": "storekeeper", "username": "x", "tid": str(tid)})}
    async with _client() as c:
        wh = await _branch(c, h)
        await _exec("INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=clerk, w=wh)
        body = {"name": "بلا صلاحية", "retail_price": "15", "opening_warehouse_id": wh}
        r = await c.post("/products", headers=ch, json={**body, "opening_qty": "3"})
        assert r.status_code == 403 and "الرصيد الافتتاحي" in r.text, r.text
        assert await _rows(tid, "SELECT 1 FROM products WHERE tenant_id = :t") == []
        assert (await c.post("/products", headers=ch, json={**body, "opening_qty": "0"})).status_code == 200
