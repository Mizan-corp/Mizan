"""Who gets each notification Mizan writes by itself.

They were the workspace's shared ones, so a cashier read the day's sales total every night, and the
trial, the storage, a repair customer's name and price, and the address an invoice went to. Each now goes to
the people who may open what it is about (one of their roles has the permission, or they own the
workspace), as website orders and the invoice limit already did. v186 gives the notifications written
before to the same people.
"""
import os
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import text

from app.activities.general.modules.inventory.services.stock import check_low_stock_and_notify
from app.db.base import AsyncSessionLocal
from app.db.migrations import MIGRATIONS
from app.platform.automation_worker.runner import run_job
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_repairs_customer import _book
from tests.test_route_security_sweep import _client, _user, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

STAFF = ("admin", "manager", "accountant", "storekeeper", "receptionist", "cashier")
REPORTS = {"admin", "manager", "accountant"}
STOCK = {"admin", "manager", "accountant", "storekeeper"}
RUNS = {"admin", "manager"}


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _shop() -> dict:
    tid = await _workspace()
    return {"tid": tid, **{role: await _user(tid, role) for role in STAFF}}


async def _sql(shop, sql: str, **params) -> list:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, shop["tid"])
        r = await s.execute(text(sql), params)
        rows = r.all() if r.returns_rows else []
        await s.commit()
    current_tenant_id.set(None)
    return rows


async def _bell(shop, who: str) -> list[dict]:
    async with _client() as c:
        r = await c.get("/notifications", headers=shop[who])
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def _who_reads(shop, type: str) -> set[str]:
    """The roles whose bell shows a notification of this type, once each."""
    seen = {who: [n["type"] for n in await _bell(shop, who)].count(type) for who in STAFF}
    assert set(seen.values()) <= {0, 1}, seen
    return {who for who, n in seen.items() if n}


async def _scan(shop, who="cashier") -> dict:
    """The system scan, run as each person's bell does when they open the ERP."""
    async with _client() as c:
        r = await c.post("/notifications/generate-system-alerts", headers=shop[who])
    assert r.status_code == 200, r.text
    return r.json()


async def _job(name: str) -> None:
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        out = await run_job(name, s)
    assert out["status"] == "success", out


async def _low_product(shop) -> uuid.UUID:
    pid = uuid.uuid4()
    await _sql(shop, "INSERT INTO products (id, tenant_id, name, unit, code, retail_price, wholesale_price, cost_price, stock_status, is_active, reorder_point)"
                     " VALUES (:p, :t, 'شاي', 'قطعة', :c, 10, 8, 5, 'tracked', true, 5)", p=pid, t=shop["tid"], c=f"L-{pid.hex[:8]}")
    return pid


async def test_the_nightly_digest_goes_to_those_who_may_see_reports():
    shop = await _shop()
    await _job("generate_daily_metrics_digest")
    assert await _who_reads(shop, "system") == REPORTS
    [digest] = await _bell(shop, "accountant")
    assert digest["title_en"] == "Daily performance digest"


async def test_low_stock_goes_to_those_who_keep_the_stock():
    scanned, sold = await _shop(), await _shop()
    await _low_product(scanned)
    assert (await _scan(scanned, "manager"))["generated_count"] == 1
    assert await _who_reads(scanned, "low_stock") == STOCK

    pid = await _low_product(sold)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, sold["tid"])
        await check_low_stock_and_notify(s, sold["tid"], [pid], uuid.uuid4())
    assert await _who_reads(sold, "low_stock") == STOCK


async def test_waiting_online_orders_go_to_those_who_open_their_screen():
    for modules, permission in ((None, "site.orders"), (["core", "sales", "storefront"], "sales")):
        shop = await _shop()
        if modules:  # the old shop screen, without the website
            await _sql(shop, "UPDATE tenants SET active_modules = CAST(:m AS jsonb) WHERE id = :t",
                       t=shop["tid"], m=str(modules).replace("'", '"'))
        await _sql(shop, "INSERT INTO storefront_orders (id, tenant_id, order_number, customer_name, customer_phone, status, subtotal,"
                         " delivery_fee, discount_amount, total_amount, payment_method, payment_status, delivery_type)"
                         " VALUES (gen_random_uuid(), :t, :n, 'منى', '01000000000', 'pending', 10, 0, 0, 10, 'cod', 'unpaid', 'delivery')",
                   t=shop["tid"], n=f"W-{uuid.uuid4().hex[:8]}")
        await _scan(shop)
        holds = {r.role for r in await _sql(shop, "SELECT u.role FROM users u JOIN user_role_assignments a ON a.user_id = u.id"
                                                  " JOIN sys_roles r ON r.id = a.role_id WHERE u.tenant_id = :t AND r.grants ? :p",
                                            t=shop["tid"], p=permission)}
        assert holds and await _who_reads(shop, "storefront_order") == holds, permission
        assert ("cashier" in holds) == (permission == "sales")


@pytest.mark.parametrize("why, change", [
    ("trial ends soon", "plan = 'trial', status = 'trial', trial_ends_at = now() + interval '2 days'"),
    ("subscription ends soon", "plan = 'pro', paid_until = now() + interval '3 days'"),
])
async def test_a_plan_about_to_end_is_for_those_who_run_the_workspace(why, change):
    shop = await _shop()
    await _sql(shop, f"UPDATE tenants SET {change} WHERE id = :t", t=shop["tid"])
    assert (await _scan(shop, "admin"))["generated_count"] == 1
    assert await _who_reads(shop, "billing_alert") == RUNS, why


@pytest.mark.parametrize("why, change", [
    ("trial ended", "plan = 'trial', status = 'trial', trial_ends_at = now() - interval '1 hour'"),
    ("subscription ended", "plan = 'pro', paid_until = now() - interval '1 hour'"),
])
async def test_a_plan_that_ended_is_for_those_who_run_the_workspace(why, change):
    shop = await _shop()
    await _sql(shop, f"UPDATE tenants SET {change} WHERE id = :t", t=shop["tid"])
    await _job("enforce_subscription_expiry")
    rows = await _sql(shop, "SELECT u.role FROM notifications n LEFT JOIN users u ON u.id = n.user_id WHERE n.type = 'billing_alert'")
    assert sorted(r.role or "everyone" for r in rows) == sorted(RUNS), why


async def test_storage_running_out_is_for_those_who_run_the_workspace():
    from app.framework import storage

    shop = await _shop()
    async with AsyncSessionLocal() as s:
        with patch.object(storage, "usage", new=AsyncMock(return_value={"state": "full", "percent": 101})):
            await storage.measure_all(s)
    assert await _who_reads(shop, "storage_alert") == RUNS


async def test_a_customers_answer_to_a_repair_price_is_for_those_who_see_the_tickets():
    from app.activities.general.modules.repairs.service import answer_from_site

    shop = await _shop()
    async with _client() as c:
        ticket = await _book(c, shop["admin"])
        r = await c.post(f"/repairs/tickets/{ticket['id']}/price", json={"amount": "1850"}, headers=shop["admin"])
        assert r.status_code == 200, r.text
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, shop["tid"])
        _, taken = await answer_from_site(s, uuid.UUID(r.json()["item"]["price"]["id"]), "approved")
        await s.commit()
    assert taken and await _who_reads(shop, "repair_price") == {"admin", "manager", "receptionist"}


async def test_the_owner_gets_them_whatever_role_they_work_as():
    from app.platform.notifications.write import people

    shop = await _shop()
    account = uuid.uuid4()
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await s.execute(text("INSERT INTO owner_accounts (id, login, full_name, password_hash) VALUES (:a, :e, 'Owner', 'x')"),
                        {"a": account, "e": f"o-{account.hex[:10]}"})
        await s.execute(text("UPDATE users SET owner_account_id = :a WHERE tenant_id = :t AND role = 'cashier'"),
                        {"a": account, "t": shop["tid"]})
        await s.execute(text("UPDATE users SET is_active = false WHERE tenant_id = :t AND role = 'manager'"), {"t": shop["tid"]})
        await s.commit()
        roles = {r.id: r.role for r in (await s.execute(text("SELECT id, role FROM users WHERE tenant_id = :t"), {"t": shop["tid"]})).all()}
        # An owner on the till, nobody who left, and each person once.
        assert sorted(roles[u] for u in await people(s, shop["tid"], "settings", "reports")) == ["accountant", "admin", "cashier"]


async def test_the_scan_answers_with_the_persons_own_counts():
    """The bell says "1 new alert" from them: not to a cashier whose list is empty."""
    shop = await _shop()
    await _low_product(shop)
    counts = {who: await _scan(shop, who) for who in ("cashier", "storekeeper")}
    assert [(c["generated_count"], c["unread_count"]) for c in counts.values()] == [(0, 0), (0, 1)]
    assert "1" not in counts["cashier"]["message"]


async def test_v186_gives_the_shared_ones_written_before_to_the_same_people():
    shop = await _shop()
    old = {
        "system": ("تقرير الأداء والعمليات اليومي", None, REPORTS), "low_stock": ("أصناف", "/inventory", STOCK),
        "billing_alert": ("تجربة", "/pricing", RUNS), "storage_alert": ("مساحة", "/settings", RUNS),
        "repair_price": ("سعر", "/repairs/tickets/1", {"admin", "manager", "receptionist"}),
        "invoice_sent": ("فاتورة", "/sales", {"admin", "manager", "cashier"}),
    }
    for type_, (title, link, _) in old.items():
        await _sql(shop, "INSERT INTO notifications (id, tenant_id, type, severity, title, title_en, body, link, data_json, is_read, created_at)"
                         " VALUES (gen_random_uuid(), :t, :y, 'info', :h, 'Old', 'نص', :l, '{\"n\": 1}', false, now() - interval '3 days')",
                   t=shop["tid"], y=type_, h=title, l=link)
    # Sent by hand to everyone, and a change of activity: still everyone's.
    async with _client() as c:
        for title in ("اجتماع", "تغيّر نشاط المنشأة"):
            assert (await c.post("/notifications/create", headers=shop["admin"], json={"title": title, "body": "نص"})).status_code == 200
        digest = next(n["id"] for n in await _bell(shop, "manager") if n["title"] == old["system"][0])
        await c.post(f"/notifications/{digest}/read", headers=shop["manager"])
        await c.delete(f"/notifications/{digest}", headers=shop["accountant"])  # removed from their own list

    sql = dict(MIGRATIONS)["v186_notices_to_their_people"]
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await s.execute(text(sql.replace(":", r"\:")))
        await s.execute(text(sql.replace(":", r"\:")))  # a second run changes nothing
        await s.commit()

    bells = {who: {n["title"]: n for n in await _bell(shop, who)} for who in STAFF}
    for type_, (title, _, people) in old.items():
        kept = people - {"accountant"} if type_ == "system" else people
        assert {who for who, bell in bells.items() if title in bell} == kept, type_
    assert all({"اجتماع", "تغيّر نشاط المنشأة"} <= set(bell) for bell in bells.values())
    read, unread = bells["manager"][old["system"][0]], bells["admin"][old["system"][0]]
    assert (read["is_read"], unread["is_read"]) == (True, False) and read["read_at"]
    assert (unread["title_en"], unread["data"]) == ("Old", {"n": 1}) and unread["created_at"] < bells["admin"]["اجتماع"]["created_at"]
    assert [r.n for r in await _sql(shop, "SELECT count(*) AS n FROM notifications WHERE user_id IS NULL")] == [2]
