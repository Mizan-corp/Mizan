"""What each action leaves in the audit trail: who, in which branch, and what it was before. Every action
goes through its real route on a shop of its own."""
import json
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.models.registry import load_all_models
from main import app
from tests.test_empty_start import _new, _rows, made  # noqa: F401  (the fixture)

load_all_models()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

PASSWORD = "Pass12345!"  # what _new gives the shop's first user


class Shop:
    def __init__(self, tid, headers, client):
        self.tid, self.h, self.c, self.seen = tid, headers, client, set()

    async def do(self, method, path, body=None, status=(200, 201, 204), headers=None):
        """The action's answer, and the rows it left: [(name, details, reason, branch)]."""
        r = await self.c.request(method, path, headers=self.h if headers is None else headers, json=body)
        assert r.status_code in ((status,) if isinstance(status, int) else status), (path, r.status_code, r.text[:300])
        rows = [x for x in await _rows(self.tid, "SELECT id, entity_type || '.' || action_type AS name, details, reason, branch_id::text, user_name "
                                                 "FROM audit_log WHERE tenant_id = :t ORDER BY created_at, id") if x.id not in self.seen]
        self.seen.update(x.id for x in rows)
        self.last = rows
        return (r.json() if r.content else None), [(x.name, json.loads(x.details) if x.details else {}, x.reason, x.branch_id) for x in rows]


@pytest.fixture
async def shop(made):  # noqa: F811
    tid, headers = await _new(made, plan="pro", scale="medium")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        s = Shop(tid, headers, c)
        s.wh = (await c.get("/stock/warehouses", headers=headers)).json()[0]["id"]
        await s.do("GET", "/users")  # whatever making the shop left isn't an action of the test
        yield s


async def _user(shop, role="cashier"):
    body = {"username": f"u{uuid.uuid4().hex[:8]}", "full_name": "سيد", "password": "Hidden98765!", "role": role}
    user, rows = await shop.do("POST", "/users", body)
    return user, body, rows


async def test_what_is_done_to_a_user(shop):
    user, body, rows = await _user(shop)
    assert rows == [("user.create", {"username": body["username"], "role": "cashier"}, "إضافة سيد", None)]
    assert shop.last[0].user_name == "صاحب المحل"
    path = f"/users/{user['id']}"
    assert (await shop.do("PUT", path, {"full_name": "سيد أحمد"}))[1][0][:2] == ("user.update", {"full_name": {"from": "سيد", "to": "سيد أحمد"}})
    assert (await shop.do("PUT", path, {"full_name": "سيد أحمد"}))[1] == []  # nothing changed

    held = (await shop.do("GET", f"/permissions/{user['id']}"))[0]["permissions"]
    ticks = {"permissions": [*held, "inventory"], "is_manager": False}
    assert (await shop.do("PUT", f"/permissions/{user['id']}", ticks))[1][0][:2] == ("user.permissions", {"added": ["inventory"]})
    ticks = {"permissions": held, "is_manager": True}
    assert (await shop.do("PUT", f"/permissions/{user['id']}", ticks))[1][0][:2] == (
        "user.permissions", {"removed": ["inventory"], "is_manager": {"from": False, "to": True}})
    assert (await shop.do("PUT", f"/permissions/{user['id']}", ticks))[1] == []

    second = (await shop.do("POST", "/stock/warehouses", {"name": "فرع تاني", "code": "WH9"}))[0]["id"]
    rows = (await shop.do("PUT", f"{path}/warehouses", {"warehouse_ids": [second]}))[1]
    assert rows[0][:2] == ("user.set_branches", {"warehouse_ids": {"from": ["الفرع الرئيسي"], "to": ["فرع تاني"]}})

    new = "Another4567!"
    assert (await shop.do("POST", f"{path}/reset-password", {"password": new, "new_password": new}))[1][0][0] == "user.reset_password"
    assert [r[0] for r in (await shop.do("DELETE", path))[1]] == ["user.stop"]
    every = str(await _rows(shop.tid, "SELECT details, reason, user_name FROM audit_log WHERE tenant_id = :t"))
    assert new not in every and body["password"] not in every


async def test_a_role_keeps_what_was_added_and_removed(shop):
    role, rows = await shop.do("POST", "/authz/access/roles", {"name": "أمين مخزن", "grants": ["inventory"]})
    assert rows[0][:2] == ("role.create", {"name": "أمين مخزن", "added": ["inventory"]})
    rows = (await shop.do("PUT", f"/authz/access/roles/{role['id']}", {"name": "أمين المخزن", "grants": ["purchases"]}))[1]
    assert rows[0][:2] == ("role.update", {"name": {"from": "أمين مخزن", "to": "أمين المخزن"}, "added": ["purchases"], "removed": ["inventory"]})
    user, *_ = await _user(shop)
    cashier = next(r["id"] for r in (await shop.do("GET", "/authz/access/roles"))[0] if r["code"] == "cashier")
    rows = (await shop.do("PUT", f"/authz/access/users/{user['id']}/roles", {"role_ids": [cashier, role["id"]], "active_role_id": None}))[1]
    assert rows[0][0] == "user.assign_roles" and set(rows[0][1]["roles"]["to"]) - set(rows[0][1]["roles"]["from"]) == {"أمين المخزن"}
    rows = (await shop.do("PUT", "/settings/values", {"values": {"sales.discount_limits@cashier": 5}}))[1]
    assert rows[0][:2] == ("settings.change", {"sales.discount_limits@cashier": {"from": 0, "to": 5}})


async def test_signing_in_right_and_wrong(shop):
    slug = (await _rows(shop.tid, "SELECT slug FROM tenants WHERE id = :t"))[0][0]
    user, body, _ = await _user(shop)
    login = {"username": body["username"], "password": body["password"], "tenant_slug": slug}
    rows = (await shop.do("POST", "/auth/login", login, headers={}))[1]
    assert [r[0] for r in rows] == ["user.sign_in"] and shop.last[0].user_name == "سيد"

    assert [r[:2] for r in (await shop.do("POST", "/auth/login", {**login, "password": "wrong-One-1"}, 401, {}))[1]] == [("user.sign_in_failed", {"times": 1})]
    for _ in range(2):  # more tries are counted on the same row, so guessing can't fill the log
        assert (await shop.do("POST", "/auth/login", {**login, "password": "wrong-One-1"}, 401, {}))[1] == []
    failed = await _rows(shop.tid, "SELECT entity_id::text, details::jsonb ->> 'times' FROM audit_log WHERE tenant_id = :t AND action_type = 'sign_in_failed'")
    assert [tuple(r) for r in failed] == [(user["id"], "3")]
    # A name nobody has: recorded without it, since people type their password there by mistake.
    typed = "my-Secret-Pass-9"
    assert [r[0] for r in (await shop.do("POST", "/auth/login", {**login, "username": typed}, 401, {}))[1]] == ["user.sign_in_failed"]
    every = str(await _rows(shop.tid, "SELECT * FROM audit_log WHERE tenant_id = :t"))
    assert typed not in every and "wrong-One-1" not in every and body["password"] not in every


async def test_a_shift_and_its_drawer(shop):
    shift, rows = await shop.do("POST", "/shifts/open", {"warehouse_id": shop.wh, "initial_amount": "100"})
    assert rows == [("shift.open", {"initial_amount": "100"}, None, shop.wh)]
    path = f"/shifts/{shift['id']}"
    tx, rows = await shop.do("POST", f"{path}/transactions", {"type": "expense", "amount": "10", "note": "شاي"})
    assert rows == [("shift.drawer_expense", {"tx_id": tx["id"], "amount": "10", "payment_method": "cash"}, "شاي", shop.wh)]
    assert (await shop.do("POST", f"{path}/transactions", {"type": "withdrawal", "amount": "5"}))[1][0][0] == "shift.drawer_withdrawal"
    rows = (await shop.do("POST", f"{path}/close", {"closing_balance": "80", "next_day_drawer": "50", "notes": "ناقص خمسة"}))[1]
    assert rows == [("shift.close", {"closing_balance": "80", "expected_balance": "85.00", "difference": "-5.00", "next_day_drawer": "50",
                                      "short_rest_unsaid": "30"}, "ناقص خمسة", shop.wh)]


async def test_safe_money_and_expenses(shop):
    safe = (await shop.do("GET", "/safes"))[0][0]
    path = f"/safes/{safe['id']}"
    rows = (await shop.do("POST", f"{path}/deposit", {"amount": "500", "notes": "رصيد", "warehouse_id": shop.wh}))[1]
    assert rows == [("safe.deposit", {"amount": "500", "doc_number": "DEP-000001", "safe": safe["name"], "balance": {"from": "0", "to": "500"}},
                     "رصيد", shop.wh)]
    rows = (await shop.do("POST", f"{path}/withdraw", {"amount": "100", "note": "سحب"}))[1]
    assert rows == [("safe.withdraw", {"amount": "100", "safe": safe["name"], "balance": {"from": "500", "to": "400"}}, "سحب", None)]
    assert (await shop.do("POST", f"{path}/withdraw", {"amount": "9000", "note": "كتير"}, 400))[1] == []  # refused: nothing happened

    expense, rows = await shop.do("POST", "/expenses", {"amount": "40", "description": "كهرباء", "warehouse_id": shop.wh})
    assert rows == [("expense.create", {"amount": "40.00", "description": "كهرباء"}, None, shop.wh)]
    path = f"/expenses/{expense['id']}"
    rows = (await shop.do("PUT", path, {"amount": "60"}))[1]
    assert rows[0][:2] == ("expense.update", {"amount": {"from": "40", "to": "60"}, "description": "كهرباء"})
    rows = (await shop.do("POST", f"{path}/approve", {"approved": True, "safe_id": safe["id"]}))[1]
    assert rows[0][:2] == ("expense.approve", {"amount": "60.00", "description": "كهرباء", "safe": safe["name"]})
    assert (await shop.do("POST", f"{path}/cancel", {"reason": "اتكرر"}))[1][0][::2] == ("expense.cancel", "اتكرر")
    draft = (await shop.do("POST", "/expenses", {"amount": "7", "description": "شاي"}))[0]
    assert (await shop.do("DELETE", f"/expenses/{draft['id']}"))[1][0][:2] == ("expense.delete", {"amount": "7.00", "description": "شاي"})


async def test_prices_stock_and_a_sale_at_another_price(shop):
    product, rows = await shop.do("POST", "/products", {"name": "كراسة", "retail_price": "15", "cost_price": "10"})
    assert rows[0][:2] == ("product.create", {"product": "كراسة", "retail_price": "15", "cost_price": "10"})
    path = f"/products/{product['id']}"
    rows = (await shop.do("PUT", path, {"name": "كراسة", "retail_price": "12.00", "cost_price": "7"}))[1]
    assert rows[0][:2] == ("product.update", {"product": "كراسة", "retail_price": {"from": "15", "to": "12"}, "cost_price": {"from": "10", "to": "7"}})
    assert (await shop.do("PUT", path, {"name": "كراسة", "retail_price": "12"}))[1] == []
    category = (await shop.do("POST", "/categories", {"name": "ورق"}))[0]
    assert (await shop.do("PUT", path, {"category_id": category["id"]}))[1][0][1]["category_id"] == {"from": None, "to": "ورق"}

    move = {"product_id": product["id"], "warehouse_id": shop.wh}
    await shop.do("POST", "/stock/movements", {**move, "movement_type": "opening_stock", "qty": "50", "unit_cost": "7"})
    rows = (await shop.do("POST", "/stock/movements", {**move, "movement_type": "adjustment_out", "qty": "3"}))[1]
    assert rows[0][0] == "stock.adjustment" and rows[0][3] == shop.wh
    assert (rows[0][1]["product"], rows[0][1]["balance"]) == ("كراسة", {"from": "50", "to": "47"})

    count = {"warehouse_id": shop.wh, "items": [{"product_id": product["id"], "qty": "45"}]}
    rows = (await shop.do("POST", "/inventory/stock/counts", count))[1]
    assert rows[0][0] == "stock.count" and rows[0][3] == shop.wh
    assert (rows[0][1]["product"], rows[0][1]["recorded"].split(".")[0], rows[0][1]["counted"]) == ("كراسة", "47", "45")

    await shop.do("POST", "/shifts/open", {"warehouse_id": shop.wh, "initial_amount": "0"})
    line = {"product_id": product["id"], "qty": "2", "unit_price": "12"}
    rows = (await shop.do("POST", "/sales", {"warehouse_id": shop.wh, "items": [line]}))[1]
    assert rows == [("sale.create", {"invoice_number": "INV-000001", "total": 24.0, "net_total": 24.0}, "فاتورة INV-000001", shop.wh)]
    rows = (await shop.do("POST", "/sales", {"warehouse_id": shop.wh, "discount_amount": "4", "items": [{**line, "discount": "1"}]}))[1]
    assert rows[0][1]["discount"] == "5"
    cheaper = {"warehouse_id": shop.wh, "items": [{**line, "unit_price": "9"}]}
    assert (await shop.do("POST", "/sales", cheaper, 400))[1] == []  # the setting is off
    rows = (await shop.do("POST", "/modules/pos/settings", {"settings": {"allow_price_override": True}}))[1]
    assert rows[0][:2] == ("settings.change", {"pos.allow_price_override": {"from": False, "to": True}})
    assert (await shop.do("POST", "/sales", cheaper))[1][0][1]["other_prices"] == [{"product": "كراسة", "from": "12", "to": "9"}]


async def test_receiving_goods_keeps_the_costs_it_moved(shop):
    product = (await shop.do("POST", "/products", {"name": "قلم", "retail_price": "30", "cost_price": "10"}))[0]
    await shop.do("POST", "/stock/movements", {"product_id": product["id"], "warehouse_id": shop.wh, "movement_type": "opening_stock",
                                               "qty": "10", "unit_cost": "10"})
    supplier, rows = await shop.do("POST", "/suppliers", {"name": "المورد", "phone": "01012345678"})
    assert rows[0][:2] == ("supplier.create", {"name": "المورد"})
    order, rows = await shop.do("POST", "/purchases", {"warehouse_id": shop.wh, "supplier_id": supplier["id"],
                                                       "items": [{"product_id": product["id"], "qty": 10, "unit_cost": 20}]})
    assert rows[0][3] == shop.wh and rows[0][1]["total"].startswith("200")
    rows = (await shop.do("PUT", f"/purchases/{order['id']}", {"items": [{"product_id": product["id"], "qty": 30, "unit_cost": 20}]}))[1]
    assert rows[0][1]["total"] == {"from": "200", "to": "600"}
    rows = (await shop.do("POST", f"/purchases/{order['id']}/receive", {}))[1]
    assert rows[0][0] == "purchase.receive" and rows[0][3] == shop.wh
    assert rows[0][1]["costs"] == [{"product": "قلم", "avg_cost": {"from": "10", "to": "17.5"}, "cost_price": {"from": "10", "to": "20"}}]


async def test_a_customers_details_are_never_in_a_row(shop):
    customer, rows = await shop.do("POST", "/customers", {"name": "أم محمد", "phone": "01099988877", "credit_limit": "500"})
    assert rows[0][0] == "customer.create" and rows[0][1]["name"] == "أم محمد"
    path = f"/customers/{customer['id']}"
    rows = (await shop.do("PUT", path, {"credit_limit": "2000", "phone": "01055544433", "address": "شارع النيل"}))[1]
    assert rows[0][:2] == ("customer.update", {"customer": "أم محمد", "credit_limit": {"from": "500", "to": "2000"},
                                               "phone": {"hidden": True}, "address": {"hidden": True}})
    rows = (await shop.do("PUT", path, {"credit_limit": None}))[1]  # no limit isn't a limit of 0
    assert rows[0][1]["credit_limit"] == {"from": "2000", "to": None}
    assert [r[0] for r in (await shop.do("POST", f"{path}/deactivate"))[1]] == ["customer.stop"]
    assert [r[0] for r in (await shop.do("DELETE", path))[1]] == ["customer.delete"]
    every = str(await _rows(shop.tid, "SELECT details, reason FROM audit_log WHERE tenant_id = :t"))
    assert not [private for private in ("01099988877", "01055544433", "شارع النيل") if private in every]


async def test_settings_keep_both_values_but_never_a_secret(shop):
    rows = (await shop.do("PUT", "/settings", {"store_name": "محل النور"}))[1]
    assert rows[0][0] == "settings.change" and rows[0][1]["store_name"]["to"] == "محل النور"
    assert (await shop.do("PUT", "/settings", {"store_name": "محل النور"}))[1] == []
    from app.platform.audit.service import changed

    assert changed({"access_token": "old"}, {"access_token": "new", "app_secret": "s"}) == {"access_token": {"hidden": True}, "app_secret": {"hidden": True}}


async def test_an_action_and_its_row_are_saved_together_or_not_at_all(shop, monkeypatch):
    user, *_ = await _user(shop)
    from app.platform.auth.routes import users

    async def broken(*_, **__):
        raise RuntimeError("the row can't be written")

    monkeypatch.setattr(users, "audit_log", broken)
    with pytest.raises(RuntimeError):
        await shop.c.delete(f"/users/{user['id']}", headers=shop.h)
    assert (await _rows(shop.tid, f"SELECT is_active FROM users WHERE id = '{user['id']}' AND tenant_id = :t"))[0][0] is True
