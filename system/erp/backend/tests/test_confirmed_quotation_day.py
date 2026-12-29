"""A quotation or a draft confirmed later is a sale of the day it was confirmed. The day it was written stays beside it.

It used to keep the day it was written (28 Dec 2026): the sales reports, the VAT by rate, the printed invoice and the
month's invoice count had it there, while the ledger, the drawer and the stock had it on the day it was taken."""
import uuid
from datetime import date, datetime, timedelta

import pytest

from app.activities.general.modules.accounting.services.vat import vat_report
from app.activities.general.modules.pos.service import compute_summary
from app.activities.general.modules.reporting.service import workspace_day_sales
from app.db.base import AsyncSessionLocal, engine
from app.db.migrate import _execute_script
from app.db.migrations import MIGRATIONS
from app.platform.billing.services.plan_gating import monthly_invoice_count
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.test_ready_finance import _client, _sql, _ws, cleanup_db_connections, pytestmark  # noqa: F401

AGO = timedelta(days=40)  # another month too
QUOTATION, DRAFT = "/sales/quotations", "/sales/draft"
VAT = {"vat_registered": "true", "prices_include_vat": "true", "tax_number": "100200300"}


async def _written(env, path: str) -> dict:
    """A quotation or a draft, written 40 days ago."""
    async with _client() as c:
        r = await c.post(path, headers=env["h"]["admin"], json={
            "warehouse_id": str(env["warehouse_id"]), "customer_id": str(env["customer_id"]), "is_credit": path == DRAFT,
            "items": [{"product_id": str(env["product_id"]), "qty": 1, "unit_price": "100"}]})
    assert r.status_code == 200, r.text
    await _sql(env, "UPDATE sales SET created_at = created_at - CAST(:a AS interval) WHERE id = :i AND tenant_id = :t",
               a=AGO, i=uuid.UUID(r.json()["id"]), t=env["tenant_id"])
    return r.json()


async def _confirm(env, doc: dict, path: str, **where):
    async with _client() as c:
        if path == DRAFT:
            return await c.put(f"/sales/{doc['id']}/confirm", headers=env["h"]["admin"])
        return await c.post(f"/sales/{doc['id']}/confirm-quotation", headers=env["h"]["admin"], json=where or {"destination": "credit"})


async def _shop() -> dict:
    env = await _ws(accounting=True)
    for key, value in VAT.items():
        await _sql(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (gen_random_uuid(), :t, :k, :v) "
                        "ON CONFLICT (tenant_id, key) DO UPDATE SET value = :v", t=env["tenant_id"], k=key, v=value)
    async with _client() as c:  # an open shift: a draft needs one
        r = await c.post("/shifts/open", headers=env["h"]["admin"], json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": "0"})
    assert r.status_code in (200, 201), r.text
    return env


async def _sold_on(env, day: date) -> tuple:
    """What a day says was sold: invoices and value in the reports, VAT by rate, VAT in the ledger, the month's invoices."""
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        report = await workspace_day_sales(s, env["tenant_id"], day)
        vat = await vat_report(s, env["tenant_id"], day, day)
        return (report["invoice_count"], sum(float(r["tax"]) for r in vat["by_code"]["sales"]), float(vat["output"]["sales"]),
                await monthly_invoice_count(s, env["tenant_id"], day))


@pytest.mark.parametrize("path", [QUOTATION, DRAFT])
async def test_it_is_a_sale_of_the_day_it_was_confirmed(path):
    env = await _shop()
    doc = await _written(env, path)
    before = datetime.now().astimezone()
    r = await _confirm(env, doc, path)
    assert r.status_code == 200, r.text
    sale = r.json()
    written, sold = (datetime.fromisoformat(sale[k]) for k in ("drafted_at", "created_at"))
    assert sold > before - timedelta(seconds=5) and timedelta(days=39) < sold - written < timedelta(days=41)
    # Every row made with it says the same moment.
    for table, ref in (("sale_payments", "sale_id"), ("stock_movements", "ref_id"), ("drawer_transactions", "ref_id")):
        rows = await _sql(env, f"SELECT created_at FROM {table} WHERE tenant_id = :t AND {ref} = :i", t=env["tenant_id"], i=uuid.UUID(sale["id"]))
        assert {x.created_at for x in rows} <= {sold}, table
    [entry] = await _sql(env, "SELECT date FROM acc_entries WHERE tenant_id = :t AND source_type = 'sale' AND source_id = :i",
                         t=env["tenant_id"], i=uuid.UUID(sale["id"]))
    assert entry.date == clock.today()
    assert await _sold_on(env, clock.today() - AGO) == (0, 0, 0, 0)
    assert await _sold_on(env, clock.today()) == (1, 12.28, 12.28, 1)


async def _shift(env) -> dict:
    """The confirming user's open shift, as its report counts it."""
    [shift] = await _sql(env, "SELECT id FROM shifts WHERE tenant_id = :t AND cashier_id = :u AND status = 'open'",
                         t=env["tenant_id"], u=env["users"]["admin"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        out = await compute_summary(s, shift.id)
    return {"id": shift.id, "drawer": float(out["expected_balance"]), "paid": {p["method"]: float(p["total"]) for p in out["payment_breakdown"]}}


async def test_it_is_in_the_shift_of_who_confirmed_it_unless_a_safe_took_the_money():
    env = await _shop()
    to = {"wallet": {"wallet_id": str(env["wallet_id"])}, "credit": {}, "safe": {"safe_id": str(env["safe_id"])}, "drawer": {}}
    seen = {}
    for destination, where in to.items():
        r = await _confirm(env, await _written(env, QUOTATION), QUOTATION, destination=destination, **where)
        assert r.status_code == 200, r.text
        [sale] = await _sql(env, "SELECT shift_id FROM sales WHERE id = :i AND tenant_id = :t", i=uuid.UUID(r.json()["id"]), t=env["tenant_id"])
        shift = await _shift(env)
        assert sale.shift_id == (None if destination == "safe" else shift["id"]), destination
        seen[destination] = (shift["drawer"], shift["paid"])
    assert seen == {"wallet": (0, {"wallet": 100}), "credit": (0, {"wallet": 100, "credit": 100}), "safe": (0, {"wallet": 100, "credit": 100}),
                    "drawer": (100, {"wallet": 100, "credit": 100, "cash": 100})}


async def test_without_an_open_shift_only_the_drawer_refuses_it():
    env = await _ws()  # nobody here opened one but the seeded cashier; the setting asks for one
    for destination, where, answer in (("credit", {}, 200), ("wallet", {"wallet_id": str(env["wallet_id"])}, 200),
                                       ("safe", {"safe_id": str(env["safe_id"])}, 200), ("drawer", {}, 400)):
        r = await _confirm(env, await _written(env, QUOTATION), QUOTATION, destination=destination, **where)
        assert r.status_code == answer, (destination, r.text)
    assert {x.shift_id for x in await _sql(env, "SELECT shift_id FROM sales WHERE tenant_id = :t AND drafted_at IS NOT NULL", t=env["tenant_id"])} == {None}


async def test_an_open_quotation_and_an_ordinary_sale_have_no_other_date():
    env = await _shop()
    q = await _written(env, QUOTATION)
    async with _client() as c:
        sale = (await c.post("/sales", headers=env["h"]["admin"], json={
            "warehouse_id": str(env["warehouse_id"]), "items": [{"product_id": str(env["product_id"]), "qty": 1, "unit_price": "100"}]})).json()
        assert (await c.get(f"/sales/{q['id']}", headers=env["h"]["admin"])).json()["drafted_at"] is None
    assert sale["drafted_at"] is None


@pytest.mark.parametrize("path", [QUOTATION, DRAFT])
@pytest.mark.parametrize("accounting", [True, False])
async def test_a_closed_month_refuses_it_as_it_refuses_any_sale(path, accounting):
    env = await _shop() if accounting else await _ws()
    doc = await _written(env, path)
    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')",
               t=env["tenant_id"], m=clock.current_month())
    async with _client() as c:
        a_sale = await c.post("/sales", headers=env["h"]["admin"], json={
            "warehouse_id": str(env["warehouse_id"]), "items": [{"product_id": str(env["product_id"]), "qty": 1, "unit_price": "100"}]})
    r = await _confirm(env, doc, path)
    assert (r.status_code, r.json()) == (a_sale.status_code, a_sale.json()) and r.status_code == 400
    kept = (await _sql(env, "SELECT status, invoice_number, drafted_at FROM sales WHERE id = :i AND tenant_id = :t", i=uuid.UUID(doc["id"]), t=env["tenant_id"]))[0]
    assert (kept.status, kept.invoice_number, kept.drafted_at) == (doc["status"], doc["invoice_number"], None)
    await _sql(env, "UPDATE accounting_periods SET status = 'open' WHERE tenant_id = :t", t=env["tenant_id"])
    if accounting:
        assert (await _confirm(env, doc, path)).status_code == 200


async def _move(env) -> int:
    """The migration's own block. How many of this workspace's it said it moved."""
    fix, said = dict(MIGRATIONS)["sales/20261229_02_drafted_at.sql"], []
    async with engine.begin() as conn:
        await _execute_script(conn, fix[fix.index("DO $$"):], said.append)
    [[slug]] = await _sql(env, "SELECT slug FROM tenants WHERE id = :t", t=env["tenant_id"])
    return next((int(line.split()[1]) for line in said if line.strip() == f"{slug}: {line.split()[1]} sales moved to the day they were confirmed"), 0)


async def _confirmed_before(env, written: str = "drafted_at") -> tuple[uuid.UUID, dict]:
    """A quotation confirmed today, kept as it used to be: dated the day it was written."""
    sale = (await _confirm(env, await _written(env, QUOTATION), QUOTATION)).json()
    i = uuid.UUID(sale["id"])
    await _sql(env, f"UPDATE sales SET created_at = {written}, drafted_at = NULL WHERE id = :i AND tenant_id = :t", i=i, t=env["tenant_id"])
    return i, sale


async def _dates(env, i) -> tuple:
    return tuple((await _sql(env, "SELECT created_at, drafted_at FROM sales WHERE id = :i AND tenant_id = :t", i=i, t=env["tenant_id"]))[0])


async def test_those_confirmed_before_move_to_the_day_they_were_confirmed():
    env = await _shop()
    untouched = await _written(env, QUOTATION)
    i, sale = await _confirmed_before(env)
    for moved in (1, 0):  # a second run changes nothing
        assert await _move(env) == moved
        assert await _dates(env, i) == tuple(datetime.fromisoformat(sale[k]) for k in ("created_at", "drafted_at"))
    # The entry, the stock and the money were of that moment already.
    [entry] = await _sql(env, "SELECT date FROM acc_entries WHERE source_id = :i AND tenant_id = :t", i=i, t=env["tenant_id"])
    [stock] = await _sql(env, "SELECT created_at FROM stock_movements WHERE ref_id = :i AND tenant_id = :t", i=i, t=env["tenant_id"])
    [paid] = await _sql(env, "SELECT created_at FROM sale_payments WHERE sale_id = :i AND tenant_id = :t", i=i, t=env["tenant_id"])
    sold = (await _dates(env, i))[0]
    assert entry.date == clock.local_date(sold) and stock.created_at == paid.created_at == sold
    [other] = await _sql(env, "SELECT status, drafted_at FROM sales WHERE id = :i AND tenant_id = :t", i=uuid.UUID(untouched["id"]), t=env["tenant_id"])
    assert (other.status, other.drafted_at) == ("quotation", None)


@pytest.mark.parametrize("closed", ["written", "confirmed"])
async def test_none_of_them_moves_into_or_out_of_a_closed_month(closed):
    env = await _shop()
    i, sale = await _confirmed_before(env)
    month = clock.local_date(datetime.fromisoformat(sale["drafted_at" if closed == "written" else "created_at"])).strftime("%Y-%m")
    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')", t=env["tenant_id"], m=month)
    assert await _move(env) == 0
    assert await _dates(env, i) == (datetime.fromisoformat(sale["drafted_at"]), None)


async def test_within_a_closed_month_it_moves_since_the_months_figures_stay():
    env = await _shop()
    i, sale = await _confirmed_before(env, "created_at - interval '1 microsecond'")
    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')", t=env["tenant_id"], m=clock.current_month())
    assert await _move(env) == 1
    assert (await _dates(env, i))[0] == datetime.fromisoformat(sale["created_at"])
