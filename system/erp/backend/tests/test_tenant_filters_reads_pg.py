"""Reads stay in their workspace without row-level security (the follow-up to test_tenant_filters_pg.py).

Lists, reports and look-ups written in raw SQL had no WHERE on the workspace: on a table without RLS
they showed, summed or picked other workspaces' rows. Two workspaces here hold the same names, codes,
phones, month and dates with different amounts, so a read that leaves its workspace cannot return the
same answer. Each read runs as the app runs it (the workspace bound, mizan_app) with RLS on and with
RLS off on every table it may touch (in a transaction that is rolled back), and must answer the same;
and the two workspaces' answers must differ, so a read that sees nothing cannot pass.

test_tenant_filters_source.py finds a new unfiltered read in the source; this runs the ones there were.
"""
import io
import os
import uuid
from importlib import import_module
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from inspect import signature
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import text

import main  # noqa: F401  (loads every model)
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from app.platform.tenancy.models import Tenant

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")

MODULES = ["sales", "pos", "shifts", "inventory", "finance", "contacts", "purchases", "hr", "reporting", "accounting",
           "pharmacy", "batches", "archive"]
GRANTS = frozenset({"reports", "reports:finance", "finance", "payroll", "inventory", "sales", "pos", "customers",
                    "purchases", "accounting:view", "supervise", "archive", "admin", "settings", "users"})
_seeded: list[SimpleNamespace] = []

# Every table the reads below touch.
TABLES = """archived_documents audit_log batches_lot_movements batches_lots categories collection_items customer_adjustments
customer_payments customers doc_counters drawer_transactions expense_vendors expenses ext_records financial_categories
hr_advances hr_attendance hr_audit_log hr_employees hr_payroll_entries hr_payroll_periods hr_settings hr_shifts
module_retention payment_wallets pharmacy_batches pharmacy_controlled_logs pharmacy_controlled_returns pharmacy_drugs pharmacy_prescriptions product_collections products
purchase_order_items purchase_orders safe_transactions safes sale_items sale_payments sales shifts stock_balances
stock_movements store_settings subcategories supplier_transactions suppliers users warehouses""".split()


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _workspace(n: int) -> SimpleNamespace:
    """A workspace whose rows differ from the other one's by their amounts (`n`) and their ids."""
    tid = uuid.uuid4()
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=tid, name=f"reads {n} {tid.hex[:6]}", slug=f"reads-{n}-{tid.hex[:6]}", status="active",
                     sector="pharmacy", active_modules=MODULES))
        await s.commit()
    w = SimpleNamespace(tid=tid, n=n, **{k: uuid.uuid4() for k in (
        "wh", "user", "cat", "sub", "product", "customer", "supplier", "vendor", "fcat", "safe", "wallet", "shift", "sale",
        "credit", "ret", "emp", "period", "po", "coll", "lot", "move")})
    now = datetime.now(UTC)
    ids = {k: v for k, v in vars(w).items() if isinstance(v, uuid.UUID)}
    p = {**ids, "a": 100 * n, "b": 7 * n, "uname": f"reads_{tid.hex[:8]}", "now": now, "today": clock.today(),
         "month": clock.today().strftime("%Y-%m"), "old": now - timedelta(days=40),
         "soon": clock.today() + timedelta(days=30)}
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, tid)
        for sql in (
            "INSERT INTO warehouses (id, code, name, is_active) VALUES (:wh, 'WH-1', 'الفرع', true)",
            "INSERT INTO users (id, tenant_id, username, full_name, role, password_hash, is_active, is_manager, all_branches)"
            " VALUES (:user, :tid, :uname, 'المدير', 'manager', 'x', true, true, true)",
            "INSERT INTO categories (id, name) VALUES (:cat, 'أدوية')",
            "INSERT INTO subcategories (id, category_id, name) VALUES (:sub, :cat, 'عام')",
            "INSERT INTO products (id, name, code, unit, retail_price, wholesale_price, cost_price, avg_cost, is_active,"
            " stock_status, reorder_level, reorder_point, subcategory_id, extra) VALUES (:product, 'صنف', 'P-1', 'علبة', :a, :a, :b, :b,"
            " true, 'tracked', 1000, 1000, :sub, '{\"scientific_name\": \"Paracetamol\", \"requires_prescription\": true}')",
            "INSERT INTO stock_movements (id, product_id, warehouse_id, movement_type, qty, unit_cost, unit_price)"
            " VALUES (:move, :product, :wh, 'opening_stock', :b, :b, :a)",
            "INSERT INTO stock_balances (product_id, warehouse_id, qty) VALUES (:product, :wh, :b)"
            " ON CONFLICT (product_id, warehouse_id) DO UPDATE SET qty = excluded.qty",
            "INSERT INTO warehouse_product_status (product_id, warehouse_id, status) VALUES (:product, :wh, 'tracked')"
            " ON CONFLICT (warehouse_id, product_id) DO NOTHING",
            "INSERT INTO batches_lots (id, product_id, warehouse_id, batch_number, expiry_date, qty, unit_cost, status)"
            " VALUES (:lot, :product, :wh, 'B-1', :soon, :b, :b, 'active')",
            "INSERT INTO product_collections (id, name, retail_price) VALUES (:coll, 'طقم', :a)",
            "INSERT INTO collection_items (id, collection_id, product_id, qty) VALUES (gen_random_uuid(), :coll, :product, :b)",
            "INSERT INTO customers (id, name, phone, balance, credit_limit, is_cash, is_active)"
            " VALUES (:customer, 'عميل', '01000000001', :a, :a, false, true)",
            "INSERT INTO suppliers (id, name, phone, balance, is_active) VALUES (:supplier, 'مورد', '01000000002', :a, true)",
            "INSERT INTO supplier_transactions (id, supplier_id, amount, type) VALUES (gen_random_uuid(), :supplier, :a, 'debit')",
            "INSERT INTO supplier_transactions (id, supplier_id, amount, type) VALUES (gen_random_uuid(), :supplier, :b, 'credit')",
            "INSERT INTO purchase_orders (id, po_number, supplier_id, warehouse_id, created_by, status)"
            " VALUES (:po, 'PO-1', :supplier, :wh, :user, 'received')",
            "INSERT INTO purchase_order_items (id, po_id, product_id, qty_ordered, qty_received, unit_cost)"
            " VALUES (gen_random_uuid(), :po, :product, 1, 1, :a)",
            "INSERT INTO safes (id, name, balance, is_active, safe_type) VALUES (:safe, 'الخزنة', :a, true, 'permanent')",
            "INSERT INTO payment_wallets (id, name, type, balance, is_active) VALUES (:wallet, 'محفظة', 'vodafone', :a, true)",
            "INSERT INTO financial_categories (id, name, type) VALUES (:fcat, 'رواتب', 'expense')",
            "INSERT INTO expense_vendors (id, name) VALUES (:vendor, 'جهة')",
            "INSERT INTO expenses (id, amount, description, date, status, vendor_id, category_id, warehouse_id, created_by)"
            " VALUES (gen_random_uuid(), :a, 'إيجار', :today, 'approved', :vendor, :fcat, :wh, :user)",
            "INSERT INTO shifts (id, cashier_id, warehouse_id, status, initial_amount, started_at)"
            " VALUES (:shift, :user, :wh, 'open', :a, :now)",
            "INSERT INTO shifts (id, cashier_id, warehouse_id, status, initial_amount, started_at, closed_at, difference)"
            " VALUES (gen_random_uuid(), :user, :wh, 'closed', 0, now(), now(), -CAST(:b AS numeric))",
            "INSERT INTO stock_movements (id, product_id, warehouse_id, movement_type, qty, unit_cost, unit_price)"
            " VALUES (gen_random_uuid(), :product, :wh, 'damage', 1, :a, 0)",
            "INSERT INTO drawer_transactions (id, shift_id, type, amount, note, category_id, created_by)"
            " VALUES (gen_random_uuid(), :shift, 'expense', :b, 'شاي', :fcat, :user)",
            "INSERT INTO sales (id, invoice_number, warehouse_id, cashier_id, customer_id, sale_mode, status, total, net_total,"
            " discount_amount, paid_amount, is_credit, payment_method, shift_id, created_at) VALUES"
            " (:sale, 'INV-1', :wh, :user, :customer, 'retail', 'confirmed', :a, :a, 0, :a, false, 'cash', :shift, :now),"
            " (:credit, 'INV-2', :wh, :user, :customer, 'retail', 'confirmed', :a, :a, 0, 0, true, 'credit', NULL, :old)",
            "INSERT INTO sale_items (id, sale_id, product_id, qty, unit_price, unit_cost, discount) VALUES"
            " (gen_random_uuid(), :sale, :product, 1, :a, :b, 0), (gen_random_uuid(), :credit, :product, 1, :a, :b, 0)",
            "INSERT INTO sale_payments (id, sale_id, method, amount) VALUES (gen_random_uuid(), :sale, 'cash', :a),"
            " (gen_random_uuid(), :credit, 'credit', :a)",
            "INSERT INTO customer_payments (id, customer_id, amount, method) VALUES (gen_random_uuid(), :customer, :b, 'cash')",
            "INSERT INTO customer_adjustments (id, customer_id, kind, amount, balance_before, balance_after)"
            " VALUES (gen_random_uuid(), :customer, 'opening', :a, 0, :a)",
            "INSERT INTO hr_employees (id, name, emp_code, monthly_salary, is_active, user_id)"
            " VALUES (:emp, 'موظف', 'E-1', :a, true, :user)",
            "INSERT INTO hr_payroll_periods (id, month, status) VALUES (:period, :month, 'draft')",
            "INSERT INTO hr_payroll_entries (id, period_id, employee_id, base_salary, net_salary)"
            " VALUES (gen_random_uuid(), :period, :emp, :a, :a)",
            "INSERT INTO hr_advances (id, employee_id, amount, date, record_type) VALUES (gen_random_uuid(), :emp, :b, :today, 'advance')",
            "INSERT INTO hr_attendance (id, employee_id, work_date, status) VALUES (gen_random_uuid(), :emp, :today, 'present')",
            "INSERT INTO hr_settings (key, value) VALUES ('late_grace_minutes', CAST(CAST(:b AS int) AS text))"
            " ON CONFLICT (tenant_id, key) DO UPDATE SET value = excluded.value",
            "INSERT INTO hr_shifts (id, name, start_time, end_time) VALUES (replace(CAST(CAST(:emp AS uuid) AS text), '-', ''), 'صباحي', '09:00', '17:00')",
            "INSERT INTO hr_audit_log (id, action_type, entity_type, entity_id, reason)"
            " VALUES (gen_random_uuid(), 'edit', 'employee', CAST(CAST(:emp AS uuid) AS text), CAST(CAST(:a AS int) AS text))",
            "INSERT INTO store_settings (key, value) VALUES ('store_name', CAST(CAST(:a AS int) AS text)),"
            " ('currency', CAST(CAST(:a AS int) AS text)), ('tax_number', CAST(CAST(:a AS int) AS text))",
            "INSERT INTO archived_documents (id, doc_number, doc_type, amount, customer_name)"
            " VALUES (gen_random_uuid(), 'QX-' || lpad(CAST(CAST(:a AS int) AS text), 6, '0'), 'sale_invoice', :a, 'عميل')",
            "INSERT INTO pharmacy_prescriptions (id, tenant_id, rx_number, patient_name, doctor_name, copay_percentage, total_amount,"
            " patient_paid, insurance_covered, status, dispensed_at) VALUES (gen_random_uuid(), :tid, 'RX-1', 'مريض', 'طبيب', 0, :a, 0, 0,"
            " 'dispensed', now())",
            "INSERT INTO pharmacy_controlled_logs (id, tenant_id, batch_number, patient_name, patient_national_id, prescriber_doctor,"
            " quantity, transaction_type, product_id, logged_at) VALUES (gen_random_uuid(), :tid, 'B-1', 'مريض', '1', 'طبيب', :b,"
            " 'dispense', :product, now())",
            "INSERT INTO module_retention (id, module_id, mode) VALUES (gen_random_uuid(), 'pharmacy', 'kept')",
        ):
            await s.execute(text(sql), {k: v for k, v in p.items() if f":{k}" in sql})
        await s.commit()
    current_tenant_id.set(None)
    w.month = p["month"]
    w.person = SimpleNamespace(id=w.user, tenant_id=tid, username=p["uname"], full_name="المدير", role="manager",
                               is_manager=True, all_branches=True, is_superadmin=False, effective_permissions=GRANTS)
    return w


async def _two() -> list[SimpleNamespace]:
    if not _seeded:
        _seeded.extend([await _workspace(1), await _workspace(2)])
    return _seeded


@asynccontextmanager
async def _bound(w, rls: bool):
    """The workspace bound as a request binds it; with `rls` False, RLS off on TABLES. Rolled back."""
    async with AsyncSessionLocal() as s:
        if not rls:
            for table in TABLES:
                await s.execute(text(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY'))
                await s.execute(text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))
        await bind_tenant(s, w.tid)
        with patch.object(s, "commit", new=AsyncMock(side_effect=s.flush)):
            try:
                yield s
            finally:
                current_tenant_id.set(None)
                await s.rollback()


def _plain(value):
    """A comparable form of an answer: rows as dicts."""
    from fastapi.encoders import jsonable_encoder

    if hasattr(value, "_mapping"):
        value = dict(value._mapping)
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    return jsonable_encoder(value)


# ── the reads ───────────────────────────────────────────────────────────────────────────────────

READS = {}


def read(fn):
    READS[fn.__name__.removeprefix("r_")] = fn
    return fn


@read
async def r_expense_list(s, w):
    from app.activities.general.modules.finance.routes import expenses

    return await expenses.list_expenses(page=1, page_size=50, db=s, current_user=w.person)


@read
async def r_expense_vendors(s, w):
    from app.activities.general.modules.finance.routes import expenses

    return await expenses.list_vendors(db=s, _=w.person)


@read
async def r_expense_summary(s, w):
    from app.activities.general.modules.finance.routes import expenses

    return await expenses.expense_summary(db=s, current_user=w.person)


@read
async def r_drawer_movements_by_category(s, w):
    from app.activities.general.modules.finance.routes import finance

    return await finance.financial_ledger(clock.today(), clock.today(), db=s, current_user=w.person)


@read
async def r_wallets_summary(s, w):
    from app.activities.general.modules.finance.routes import wallets

    return await wallets.wallets_summary(db=s, current_user=w.person)


@read
async def r_daily_ledger(s, w):
    from app.activities.general.modules.finance.services.ledger import get_ledger

    return await get_ledger(s, clock.today(), clock.today())


async def _scope(s, w):
    from app.activities.general.modules.reporting.scope import branch_scope

    return await branch_scope(s, w.person)


def _report(name, *args):
    async def run(s, w):
        from app.activities.general.modules.reporting import service

        return await getattr(service, name)(s, *[a() if callable(a) else a for a in args], await _scope(s, w))
    READS[f"report_{name}"] = run


def _since():
    return clock.today() - timedelta(days=60)


_report("daily_sales", clock.today)
_report("sales_trend", 60)
_report("top_products", _since, clock.today)
_report("sales_by_cashier", _since, clock.today)
_report("daily_items", clock.today)
_report("periodic_ledger", "monthly")
_report("_cash_flow_from_operations", _since, clock.today)
_report("aging_report", clock.today)


@read
async def r_report_profit_from_operations(s, w):
    from app.activities.general.modules.reporting import service
    from app.activities.general.modules.reporting.scope import day_range

    scope, days = await _scope(s, w), (_since(), clock.today())
    return await service._profit_from_operations(s, *days, scope, await service.stock_results(s, *day_range(*days), scope),
                                                 await service.late_costs(s, *day_range(*days), scope))


@read
async def r_report_behind_the_profit(s, w):
    from app.activities.general.modules.reporting import service

    scope, days = await _scope(s, w), (_since(), clock.today())
    return [await service.shifts_behind(s, *days, scope, 1, 50),
            *[await service.stock_movements_behind(s, line, *days, scope, 1, 50) for line in ("loss", "transfer_loss", "surplus")]]


@read
async def r_report_stock_print(s, w):
    from app.activities.general.modules.reporting.service import inventory_print_report

    return {**await inventory_print_report(s, w.wh, True), "generated_at": None}


@read
async def r_report_company_overview(s, w):
    from app.activities.general.modules.reporting.routes.admin_overview import company_overview

    return await company_overview(_since(), clock.today(), db=s, user=w.person)


def _export(name, module):
    async def run(s, w):
        """The sheet's cells."""
        from openpyxl import load_workbook

        export = getattr(import_module(f"app.activities.general.modules.{module}.routes.export"), name)
        answer = await export(db=s, **{who: w.person for who in ("user", "_") if who in signature(export).parameters})
        data = b"".join([part async for part in answer.body_iterator])
        return [[str(c) for c in row] for row in load_workbook(io.BytesIO(data)).active.iter_rows(values_only=True)]
    READS[name] = run


for _name, _module in (("products", "inventory"), ("sales", "reporting"), ("stock", "reporting"), ("sales_page", "sales"),
                       ("customers", "contacts"), ("suppliers", "purchases"), ("expenses", "finance"), ("purchases", "purchases")):
    _export(f"export_{_name}", _module)


@read
async def r_payroll_list(s, w):
    from app.activities.general.modules.hr.routes import hr

    return [await hr.list_payroll(month=m, db=s, _=w.person) for m in (None, w.month)]


@read
async def r_payroll_inputs(s, w):
    """What a month's calculation reads: settings, shifts, employees, attendance and advances."""
    from app.activities.general.modules.hr.services import payroll

    return [await payroll.load_hr_settings(s), await payroll.load_shifts_map(s), await payroll.load_month_employees(s, w.month, "full"),
            await payroll.load_attendance_by_employee(s, w.month), await payroll.load_hr_records_by_employee(s, w.month)]


@read
async def r_payslips(s, w):
    from app.activities.general.modules.hr.services import payslips

    return [await payslips._stored_entries(s, w.month)]


@read
async def r_hr_lists(s, w):
    from app.activities.general.modules.hr.routes import hr

    page = {"page": 1, "page_size": 50, "db": s}
    return [await hr.list_employees(**page, current_user=w.person), await hr.list_attendance(**page, user=w.person),
            await hr.list_advances(**page, _=w.person), await hr.list_shifts(db=s, _=w.person),
            await hr.get_audit_log(**page, _=w.person)]


@read
async def r_customers(s, w):
    from app.activities.general.modules.contacts.routes import parties

    return [await parties.list_customers(limit=200, offset=0, db=s, user=w.person),
            await parties.customers_summary(db=s, _=w.person)]


@read
async def r_suppliers(s, w):
    from app.activities.general.modules.purchases.routes import suppliers

    return [await suppliers.list_suppliers(search=None, page=1, page_size=200, db=s, user=w.person),
            await suppliers.suppliers_summary(search=None, db=s, user=w.person)]


@read
async def r_purchases(s, w):
    from app.activities.general.modules.purchases import service
    from app.platform.permissions.branches import Branches

    return [await service.list_purchases(s, branches=Branches(None)), await service.get_purchase_suggestions(s)]


@read
async def r_stock(s, w):
    from app.activities.general.modules.inventory.routes import collections, stock
    from app.activities.general.modules.inventory.services.stock import low_stock_products

    return [await stock.list_movements(page=1, page_size=50, db=s, current_user=w.person),
            await collections.list_collections(page=1, page_size=200, db=s, current_user=w.person),
            await low_stock_products(s)]


@read
async def r_pharmacy_drugs(s, w):
    from app.activities.pharmacy.modules.pharmacy import router

    return [await router.list_drugs(db=s, _=w.person), await router.list_drugs(search="Para", db=s, _=w.person)]


@read
async def r_pharmacy_drug_alternatives(s, w):
    from app.activities.pharmacy.modules.pharmacy import router

    return await router.alternatives(w.product, db=s, _=w.person)


@read
async def r_pharmacy_batches(s, w):
    from app.activities.pharmacy.modules.batches import router as batches
    from app.activities.pharmacy.modules.batches.service import expiring
    from app.activities.pharmacy.modules.pharmacy import router
    from app.platform.permissions.branches import Branches

    return [await router.list_batches(db=s, user=w.person), await batches.list_lots(db=s, user=w.person), await expiring(s, 90, Branches(None))]


@read
async def r_pharmacy_registers(s, w):
    from app.activities.pharmacy.modules.pharmacy import router

    return [await router.list_prescriptions(limit=200, db=s, user=w.person),
            await router.controlled_register(limit=300, db=s, user=w.person)]


@read
async def r_pharmacy_new_drug_category(s, w):
    from app.activities.pharmacy.modules.pharmacy.router import _drug_subcategory

    return await _drug_subcategory(s)


@read
async def r_archive(s, w):
    from app.platform.archive.router import list_documents

    return await list_documents(limit=200, db=s, user=w.person)


@read
async def r_the_first_number_of_a_kind(s, w):
    """A counter starts after the workspace's own highest number, not another workspace's."""
    from app.platform.archive.numbering import _highest_given

    return await _highest_given(s, "QX")


@read
async def r_store_settings(s, w):
    from app.platform.printing.routes import get_settings
    from app.platform.settings.vat import vat_settings

    return [await get_settings(s), vars(await vat_settings(s))]


@read
async def r_managers(s, w):
    from app.platform.auth.routes.users import list_managers

    return await list_managers(db=s, _=w.person)


@read
async def r_removed_modules(s, w):
    from app.platform.marketplace.left import what_is_left

    # What the pharmacy left once it is off, with how many of each kind.
    await s.execute(text("UPDATE tenants SET active_modules = active_modules - 'pharmacy' - 'batches' WHERE id = :t"), {"t": w.tid})
    return await what_is_left(db=s, _=w.person)


@read
async def r_journal_parties(s, w):
    from app.activities.general.modules.accounting.router import search_parties

    return [await search_parties(kind, q="م", limit=20, db=s, _=w.person) for kind in ("customer", "supplier", "employee")]


@read
async def r_extension_api(s, w):
    """The community modules' API; the search's OR must not reach past the workspace either."""
    from app.platform.community import ext_api

    kw = {"limit": 50, "offset": 0, "inst": SimpleNamespace(need=lambda _: None), "db": s}
    return [await ext_api.customers(q=None, **kw), await ext_api.customers(q="0100", **kw), await ext_api.suppliers(**kw),
            await ext_api.products(q=None, **kw), await ext_api.products(q="صنف", **kw), await ext_api.stock(product_id=None, **kw),
            await ext_api.sales(since=None, **kw), await ext_api.employees(**kw), await ext_api.branches(**kw)]


@read
async def r_reference_choices(s, w):
    from app.platform.community.service import reference_options

    entity = {"fields": [{"key": "c", "type": "reference", "to": "customers"}]}
    return await reference_options(s, SimpleNamespace(), entity, "c", None)


@pytest.mark.parametrize("name", list(READS))
async def test_a_read_stays_in_its_workspace_with_and_without_rls(name):
    answers = {}
    for w in await _two():
        for rls in (True, False):
            async with _bound(w, rls) as s:
                answers[w.n, rls] = _plain(await READS[name](s, w))
    assert answers[1, True] != answers[2, True], "the read shows nothing of its workspace: it proves nothing"
    for n in (1, 2):
        assert answers[n, False] == answers[n, True], f"workspace {n}'s read left its workspace once RLS was off"


# ── reads that decide something ─────────────────────────────────────────────────────────────────


async def test_a_drawers_cash_goes_to_the_workspaces_only_safe():
    """Closing a shift deposits into the safe when the workspace has exactly one; another workspace's
    safe must not make it two (the cash would then go nowhere)."""
    from app.activities.general.modules.finance.services import safes
    from app.activities.general.modules.pos import rest
    from app.activities.general.modules.pos.models import Shift
    from app.platform.auth.models.user import User

    a, _ = await _two()
    for rls in (True, False):
        async with _bound(a, rls) as s:
            user = await s.get(User, a.user)
            with patch.object(safes, "deposit", new=AsyncMock()) as deposit:
                await rest.put(s, await s.get(Shift, a.shift), Decimal("5"), None, user, user)
        assert deposit.await_count == 1 and a.safe in (*deposit.await_args.args, *deposit.await_args.kwargs.values()), rls


async def test_an_activity_change_counts_only_the_workspaces_rows():
    from app.platform.tenancy.activity_change import preview

    a, _ = await _two()
    counts = []
    for rls in (True, False):
        async with _bound(a, rls) as s:
            out = await preview(s, await s.get(Tenant, a.tid), "retail")
            counts.append({m["id"]: m["rows"] for m in out["data"]})
    assert counts[0] and counts[0] == counts[1]


async def test_the_nightly_auto_close_works_with_no_workspace_bound():
    """The job runs unbound over every workspace: each shift's summary takes the shift's own workspace."""
    from app.activities.general.modules.pos.service import compute_summary

    a, _ = await _two()
    async with _bound(a, True) as s:
        bound = await compute_summary(s, a.shift)
    async with AsyncSessionLocal() as s:
        assert current_tenant_id.get() is None
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        assert _plain(await compute_summary(s, a.shift)) == _plain(bound)
        await s.rollback()
    assert bound["payment_breakdown"], "the shift has a cash sale"
