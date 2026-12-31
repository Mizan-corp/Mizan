"""The cash flow report against the money itself: whatever moves a safe, a drawer or a wallet moves the report's net by
the same amount, from the ledger and from the documents alike, and what goes from one of them to another moves nothing."""
import ast
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import text

import app as backend
from app.activities.general.modules.finance.services import safes
from app.activities.general.modules.hr.routes import hr
from app.activities.general.modules.hr.schemas import AdvanceCreate
from app.activities.general.modules.hr.services import payroll
from app.activities.general.modules.pos import service as pos
from app.activities.general.modules.sales.schemas import SplitPaymentItem
from app.activities.general.modules.sales.services import held, record, sales
from app.activities.healthcare.modules.clinic import models as clinic
from app.activities.healthcare.modules.clinic import router as clinic_router
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.test_accounting_ledger import _sale as _basket
from tests.test_accounting_postings_2 import _payroll
from tests.test_own_money import _get, _post, _shift
from tests.test_ready_finance import _client, _one, _sale, _sql, _ws, cleanup_db_connections  # noqa: F401
from tests.test_ready_sales_pos import _grant

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _in_places(env: dict) -> D:
    """What the safes, the wallets and the drawers hold: an open drawer what it should hold, a closed one what was left in it."""
    held = await _one(env, "SELECT (SELECT SUM(balance) FROM safes) + (SELECT SUM(balance) FROM payment_wallets)")
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        for shift, status, left in (await s.execute(text("SELECT id, CAST(status AS text), next_day_drawer FROM shifts"))).all():
            held += D(str((await pos.compute_summary(s, shift))["expected_balance"])) if status == "open" else D(left or 0)
    return held


async def _report(env: dict, source: str) -> dict:
    since = clock.today() - timedelta(days=0 if source == "ledger" else 40)  # before the books began: from the documents
    flow = await _get(env, f"/reports/cash-flow?from_date={since}&to_date={clock.today()}")
    assert flow["source"] == source
    return flow


BEFORE = "money that was there already"  # what a drawer opens with, and a safe filled for the salaries


class Shop:
    """One of everything that takes money in or pays it out. `aside`: money paid by card, which no safe is named for."""

    def __init__(self, env: dict) -> None:
        self.env, self.who, self.aside, self.safe, self.wallet = env, env["cashier_id"], D(0), str(env["safe_id"]), str(env["wallet_id"])
        self.item = {"product_id": str(env["product_id"])}

    async def do(self, act, *args, **kw):
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, self.env["tenant_id"])
            out = await act(s, *args, **kw)
            await s.commit()
            return out

    async def user(self) -> User:
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, self.env["tenant_id"])
            user = await s.get(User, self.who)
            s.expunge(user)
            return user

    async def journal(self, *lines) -> None:
        """A journal entry by hand: (account, debit, credit, supplier)."""
        draft = await _post(self.env, "/accounting/drafts", date=str(clock.today()), lines=[
            {"account_id": str(a), "debit": d, "credit": c, **({"party_type": "supplier", "party_id": who} if who else {})}
            for a, d, c, who in lines])
        await _post(self.env, f"/accounting/drafts/{draft['id']}/post")

    async def order(self, cost: str = "20", **supplier) -> str:
        return (await _post(self.env, "/purchases", warehouse_id=str(self.env["warehouse_id"]), **supplier,
                            items=[{**self.item, "qty": "5", "unit_cost": cost}]))["id"]


async def _steps(shop: Shop):
    """Each step's name, before it is checked."""
    env, who, safe, wallet, do = shop.env, shop.who, shop.safe, shop.wallet, shop.do
    customer, h = str(env["customer_id"]), env["h"]["admin"]

    cash, gone = [(await _sale(env)).id for _ in range(2)]
    yield "two cash sales"
    await do(sales.return_sale, cash, who)
    yield "a return from the drawer"
    await do(sales.cancel_sale, gone, who)
    yield "a cash sale cancelled"
    both = [SplitPaymentItem(method="cash", amount=D("30")), SplitPaymentItem(method="wallet", amount=D("70"), wallet_id=env["wallet_id"])]
    back, gone = [(await _sale(env, payments=both)).id for _ in range(2)]
    yield "sales paid part cash, part to a wallet"
    await do(sales.return_sale, back, who)
    yield "their return, each part where it came from"
    await do(sales.cancel_sale, gone, who)
    yield "their cancelling"
    await _sale(env, customer_id=env["customer_id"], is_credit=True, paid_amount=D("15"))
    yield "a sale on credit with some of it paid"
    await _sale(env, payment_method="bank", saved_seconds_ago=0)
    shop.aside = D("100")
    yield "a sale made offline and paid by a transfer into no account"
    shop.aside = D(0)
    for destination, more in (("drawer", {}), ("wallet", {"wallet_id": env["wallet_id"]}), ("safe", {"safe_id": env["safe_id"]}),
                              ("safe", {"safe_id": env["safe_id"]})):
        quote = (await do(sales.create_quotation, _basket(env, qty="1"), who)).id
        await do(sales.confirm_quotation, quote, who, destination=destination, **more)
        yield f"a quotation paid into the {destination}"
    await do(sales.cancel_sale, quote, who)
    yield "one paid into the safe, cancelled"

    for undo in (False, True):
        source = record.Source("repairs", uuid.uuid4())
        await do(record.record_sale, user=await shop.user(), branch=env["warehouse_id"], source=source, request=uuid.uuid4(),
                 lines=[record.Line(env["product_id"], D(1), D(100))], payments=[record.Payment("cash")])
        yield "a module's invoice"
        if undo:
            await do(record.undo_sale, source, user=await shop.user(), reason="not wanted", work_started=False)
            yield "a module's invoice taken back"
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await s.execute(text("UPDATE users SET is_manager = true WHERE id = :id"), {"id": who})
        await _grant(s, who, env["tenant_id"], "cashier")
        patient = clinic.ClinicPatient(id=str(uuid.uuid4()), tenant_id=env["tenant_id"], patient_mrn="M-1", full_name="مريض", national_id="1",
                                       phone="1", gender="ذكر", date_of_birth="1990-01-01")
        s.add(patient)
        await s.flush()
        bill = clinic.ClinicInvoice(id=str(uuid.uuid4()), tenant_id=env["tenant_id"], invoice_ref="CI-1", patient_id=patient.id,
                                    patient_name="مريض", charges=[{"description": "كشف", "amount": 200}], total=200.0, insurance_amount=0.0,
                                    patient_amount=200.0, paid_amount=0.0, status="pending", warehouse_id=env["warehouse_id"])
        s.add(bill)
        await s.commit()
    user = await shop.user()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        bank = await s.scalar(text("INSERT INTO safes (tenant_id, name, safe_type, balance, is_active) VALUES (:t, 'بنك مصر', 'bank', 0, true) RETURNING id"), {"t": env["tenant_id"]})
        await s.commit()
    for amount, where in ((100.0, {}), (50.0, {"safe_id": safe}), (30.0, {"wallet_id": wallet}), (20.0, {"safe_id": bank})):
        async with AsyncSessionLocal() as s:
            await clinic_router.pay_invoice(bill.id, clinic_router.InvoicePayRequest(amount=amount, payment_method="cash", **where),
                                            db=s, tenant_id=str(env["tenant_id"]), current_user=user, _=user)
        yield f"a clinic's bill, in four parts: {where or 'the drawer'}"

    async def hold(act, *args, **kw):
        return await do(act, *args, user=await shop.user(), request=uuid.uuid4(), **kw)

    for way in ({"method": "cash"}, {"method": "wallet", "wallet_id": env["wallet_id"]}, {"method": "cash", "safe_id": env["safe_id"]}):
        ticket, at = record.Source("repairs", uuid.uuid4()), {"branch": env["warehouse_id"]}
        paid = await hold(held.take_payment, ticket, D(60), label="مقدم", **at, **way)
        yield "money taken before the bill"
        await hold(held.correct_payment, ticket, paid.id, reason="40, not 60", amount=D(40), **way)
        yield "a wrong one corrected"
        await hold(held.give_back, ticket, D(15), reason="too much", work_started=False, **at)
        yield "some of it given back"
        await hold(record.record_sale, source=ticket, lines=[record.Line(env["product_id"], D(1), D(100))],
                   payments=[record.Payment("cash", D(75), safe_id=way.get("safe_id"))], **at)
        yield "the rest used by its bill"

    mine = await _shift(env)
    yield BEFORE
    for where in ({"safe_id": safe}, {"wallet_id": wallet}):
        paid = await _post(env, f"/customers/{customer}/payments", amount="12", **where)
        yield "a customer pays into a safe or a wallet"
        await _post(env, f"/customers/payments/{paid['id']}/reverse", reason="wrong customer")
        yield "and it's taken back"
    never = await _post(env, f"/customers/{customer}/payments", amount="11", warehouse_id=str(env["warehouse2_id"]))
    yield "a customer pays into the drawer"
    for kind in ("deposit", "expense", "withdrawal"):
        for where in ({}, {"payment_method": "wallet", "wallet_id": wallet}):
            row = await _post(env, f"/shifts/{mine}/transactions", type=kind, amount="9" if kind != "deposit" else "40", **where)
            yield f"{kind} at the drawer"
            if kind != "withdrawal":
                async with _client() as c:
                    assert (await c.delete(f"/shifts/transactions/{row['id']}", headers=h)).status_code == 204
                yield f"{kind} at the drawer, cancelled"
    for body in ({}, {"payment_method": "wallet", "wallet_id": wallet}):
        row = await _post(env, f"/shifts/{mine}/transactions", type="deposit", amount="13", customer_id=customer, **body)
        yield "a customer's money entered at the drawer"
        async with _client() as c:
            assert (await c.delete(f"/shifts/transactions/{row['id']}", headers=h)).status_code == 204
        yield "and cancelled"

    await _post(env, f"/safes/{safe}/deposit", amount="700")
    await _post(env, f"/safes/{safe}/deposit", amount="90", income=True)
    yield "money put into a safe by hand"
    await _post(env, f"/safes/{safe}/withdraw", amount="200")
    yield "money taken out of a safe by hand"
    await _post(env, "/safes/transfer", from_wallet_id=wallet, to_safe_id=safe, amount="10")
    yield "a wallet emptied into a safe"
    async with _client() as c:
        assert (await c.post(f"/wallets/{wallet}/reset-balance", headers=h)).status_code == 204
    yield "a wallet brought to zero"
    await _post(env, f"/shifts/{mine}/transactions", type="deposit", amount="900", payment_method="wallet", wallet_id=wallet)
    yield "money put into a wallet"

    for where in ({"safe_id": safe}, {"wallet_id": wallet}):
        spent = await _post(env, "/expenses", amount="50", description="rent", date=str(clock.today()))
        await _post(env, f"/expenses/{spent['id']}/approve", approved=True, **where)
        yield "an expense"
        if "wallet_id" in where:
            await _post(env, f"/expenses/{spent['id']}/cancel", reason="twice")
            yield "an expense cancelled"
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'hr' || CAST(:hr AS jsonb) WHERE id = :t", hr='["hr"]', t=env["tenant_id"])
    staff = await _payroll(env, month := clock.today().strftime("%Y-%m"))
    yield BEFORE
    for undo in (False, True):
        async with AsyncSessionLocal() as s:
            given = await hr.add_advance(AdvanceCreate(employee_id=staff["a"], amount=D("500"), safe_id=env["safe_id"]), db=s, current_user=user)
        yield "an advance to an employee"
        if undo:
            async with AsyncSessionLocal() as s:
                await hr.cancel_advance(uuid.UUID(given["id"]), None, db=s, current_user=user)
            yield "an advance cancelled"
    await do(payroll.approve_payroll_period, month, str(who))
    await do(payroll.pay_payroll_period, month, str(who), safe_id=env["safe_id"])
    yield "salaries paid"

    supplier = (await _post(env, "/suppliers", name="مورد"))["id"]
    for on, where in (({"supplier_id": supplier}, {"amount_paid": "35", "safe_id": safe}), ({}, {"pay_all": True, "safe_id": safe}),
                      ({}, {"pay_all": True, "wallet_id": wallet})):
        bought = await shop.order(**on)
        await _post(env, f"/purchases/{bought}/receive", **where)
        yield "goods received" + (" from a supplier" if on else " and paid for, with no supplier")
        await _post(env, f"/purchases/{bought}/returns", items=[{**shop.item, "qty": "1"}], refund_amount="20", safe_id=safe)
        yield "some of them returned for cash"
    await _post(env, f"/purchases/{bought}/supplier", supplier_id=supplier)
    yield "a supplier put on it later"
    await _post(env, f"/suppliers/{supplier}/transactions", amount="25", type="credit", safe_id=safe)
    yield "a supplier paid"
    await _post(env, f"/suppliers/{supplier}/transactions", amount="60", type="debit")
    yield "a supplier's charge"

    book = {r[0]: r[1] for r in await _sql(env, "SELECT COALESCE(role, name), id FROM acc_accounts WHERE is_group = false")}
    box, purse = [await _one(env, "SELECT account_id FROM acc_money_accounts WHERE kind = :k AND ref_id = :r", k=k, r=r)
                  for k, r in (("safe", env["safe_id"]), ("wallet", env["wallet_id"]))]
    await shop.journal((box, "300", "0", None), (book["opening_equity"], "0", "300", None))
    yield "a journal entry that puts money in a safe"
    await shop.journal((book["payables"], "40", "0", supplier), (box, "0", "40", None))
    yield "a journal entry that pays a supplier"
    await shop.journal((book["payables"], "5", "0", supplier), (book["other_income"], "0", "5", None))
    yield "a journal entry that lowers what a supplier is owed, and moves no money"
    await shop.journal((box, "0", "70", None), (purse, "70", "0", None))
    yield "a journal entry from a safe to a wallet"

    await do(pos.revenue_delivery, env["shift_id"], SimpleNamespace(
        manager_id=who, manager_password="Pass123!", amount=D("150"), safe_id=env["safe_id"], notes=None), user)
    yield "a drawer's money delivered to the safe"
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '9 hours' WHERE id = :id", id=env["shift_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        should = D(str((await pos.compute_summary(s, env["shift_id"]))["expected_balance"]))
    in_the_shift = datetime.now(UTC)  # today, whatever the hour is
    await do(pos.close_shift, env["shift_id"], should + 130, None, None, who)
    yield "a drawer closed with too much"
    await _sale(env, created_at=in_the_shift)
    yield "a sale that reached it after that"
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        should = D(str((await pos.compute_summary(s, uuid.UUID(mine)))["expected_balance"]))
    async with _client() as c:
        r = await c.post(f"/shifts/{mine}/close", headers=h, json={"closing_balance": str(should - 7), "next_day_drawer": str(should - 37)})
    assert r.status_code == 200, r.text
    closed = SimpleNamespace(id=uuid.UUID(mine), tenant_id=env["tenant_id"], warehouse_id=env["warehouse2_id"])
    holder = (await do(safes.hold, closed, D("30"), env["users"]["accountant"], await shop.user()))["safe_id"]
    yield "a drawer closed short, and some of its cash with somebody by name"
    await _post(env, f"/safes/{holder}/move", to_safe_id=safe, amount="10")
    yield "some of it put in the safe"
    await do(safes.settle_held, closed, env["users"]["accountant"], D("12"), "shortage", await shop.user())
    yield "a shortage made of what somebody was said to have"
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env["users"]["accountant"], w=env["warehouse2_id"])
    await _post(env, f"/customers/payments/{never['id']}/reverse", "accountant", never_taken=True, reason="nobody took it")  # not whose shift it was
    yield "a payment in it that nobody took, corrected"


async def test_what_moves_the_money_moves_the_report_by_the_same():
    env = await _ws(True)
    shop, reports, wrong = Shop(env), ("ledger", "operations"), []
    await _sale(env)  # the books begin
    held, nets = await _in_places(env), {r: D((await _report(env, r))["net_cash_flow"]) for r in reports}
    async for step in _steps(shop):
        if step == BEFORE:
            held = await _in_places(env)
            continue
        now = await _in_places(env)
        moved, held = now - held, now
        for r in reports:
            net = D((await _report(env, r))["net_cash_flow"])
            if net - nets[r] != moved + shop.aside:
                wrong.append(f"{step}: {moved + shop.aside} moved, the {r} says {net - nets[r]}")
            nets[r] = net
    assert wrong == []

    for r in reports:
        lines = {x["key"]: x for x in (await _report(env, r))["lines"]}
        assert (lines["purchase_no_supplier"]["in"], lines["purchase_no_supplier"]["out"]) == ("0.00", "200.00"), r
    seen = {k for (k,) in await _sql(env, "SELECT ref_type FROM safe_transactions WHERE ref_type IS NOT NULL UNION SELECT tx_type FROM wallet_transactions")}
    assert _ways() - seen == set(), "a new way money moves: give it a step above"


def _ways() -> set[str]:
    """What the code calls the moves it makes on safes and wallets."""
    out = set()
    for file in Path(backend.__path__[0]).rglob("*.py"):
        for call in ast.walk(ast.parse(file.read_text())) if {"tests", "db"}.isdisjoint(file.parts) else ():
            name = getattr(call.func, "attr", getattr(call.func, "id", "")) if isinstance(call, ast.Call) else ""
            if name in ("money_in", "money_out", "pay_out", "take_in", "record_wallet_tx"):
                kind = call.args[3] if name == "record_wallet_tx" else next(k.value for k in call.keywords if k.arg == "ref_type")
                out |= {kind.value} if isinstance(kind, ast.Constant) else set()
    return out


async def test_a_branch_counts_its_own():
    """Goods paid for with no supplier, and what a count was short, are the branch's where they happened."""
    env = await _ws(False)
    shop = Shop(env)
    await _post(env, f"/purchases/{await shop.order()}/receive", pay_all=True, safe_id=shop.safe)
    mine = await _shift(env)
    async with _client() as c:
        assert (await c.post(f"/shifts/{mine}/close", headers=env["h"]["admin"], json={"closing_balance": "990"})).status_code == 200
    span = f"from_date={clock.today()}&to_date={clock.today()}"
    lines = [{x["key"]: x["net"] for x in (await _get(env, f"/reports/cash-flow?{span}&warehouse_id={env[w]}"))["lines"]}
             for w in ("warehouse_id", "warehouse2_id")]
    assert lines == [{"purchase_no_supplier": "-100.00"}, {"shift": "-10.00"}]
