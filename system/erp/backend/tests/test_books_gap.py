"""Days missing from the books (#794): work recorded while accounting was off, posted later by the same rules."""
import os
import re
import uuid
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.activities.general.modules.accounting import switching
from app.activities.general.modules.accounting.posting import later
from app.activities.general.modules.accounting.services import chart, gap, posting
from app.activities.general.modules.contacts.models.party import Supplier
from app.activities.general.modules.finance.services import safes
from app.activities.general.modules.finance.services.categories import Category
from app.activities.general.modules.hr.routes import hr
from app.activities.general.modules.hr.schemas import AdvanceCreate
from app.activities.general.modules.hr.services import payroll
from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.services.stock import apply_movement
from app.activities.general.modules.pos import service as pos
from app.activities.general.modules.pos.models import Shift
from app.activities.general.modules.purchases import owed
from app.activities.general.modules.purchases import service as purchases
from app.activities.general.modules.purchases.schemas.purchase import (
    PurchaseCreate, PurchaseItemCreate, PurchaseReceive, PurchaseReturnCreate, PurchaseReturnItemIn, ReceiveItemOverride,
)
from app.activities.general.modules.sales.services import held, record, sales
from app.activities.healthcare.modules.clinic import models as clinic
from app.activities.healthcare.modules.clinic import router as clinic_router
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.test_accounting_ledger import _sale as _basket
from tests.test_accounting_postings_2 import _payroll
from tests.test_own_money import _post, _shift
from tests.test_purchase_without_supplier import _received_before
from tests.test_ready_finance import _client, _sale, _sql, _ws, cleanup_db_connections  # noqa: F401
from tests.test_ready_sales_pos import _grant
from tests.test_shift_shortage import _hr_on

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def test_money_moved_by_hand_and_its_entry_have_one_id():
    env = await _ws(True)
    await _sale(env)
    safe, wallet = env["safe_id"], str(env["wallet_id"])
    await _post(env, f"/shifts/{await _shift(env)}/transactions", type="deposit", amount="300", payment_method="wallet", wallet_id=wallet)
    await _post(env, f"/safes/{safe}/deposit", amount="700")
    await _post(env, f"/safes/{safe}/withdraw", amount="200")
    await _post(env, "/safes/transfer", from_wallet_id=wallet, to_safe_id=str(safe), amount="100")
    async with _client() as c:
        assert (await c.post(f"/wallets/{wallet}/reset-balance", headers=env["h"]["admin"])).status_code == 204
    entries = await _sql(env, "SELECT event, source_id FROM acc_entries WHERE tenant_id = :t "
                              "AND source_type IN ('safe_movement', 'wallet_movement') ORDER BY event", t=env["tenant_id"])
    kept = await _sql(env, """
        SELECT 'deposit', id FROM safe_deposits WHERE tenant_id = :t
        UNION ALL SELECT 'reset', id FROM wallet_transactions WHERE tenant_id = :t AND tx_type = 'adjustment'
        UNION ALL SELECT 'transfer', id FROM wallet_transactions WHERE tenant_id = :t AND tx_type = 'safe_transfer'
        UNION ALL SELECT 'withdraw', id FROM safe_transactions WHERE tenant_id = :t AND tx_type = 'withdraw' ORDER BY 1""", t=env["tenant_id"])
    assert [e for e, _ in entries] == ["deposit", "reset", "transfer", "withdraw"]
    assert entries == kept


async def test_what_is_posted_for_a_day_is_dated_that_day():
    env = await _ws(True)
    day = clock.today() - timedelta(days=3)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        cash = await chart.money_account(s, env["tenant_id"], "safe", env["safe_id"])
        owner = (await chart.account_by_role(s, env["tenant_id"], "owner_current")).id
        with posting.dated(day):
            entry = await posting.post(s, env["tenant_id"], "manual", uuid.uuid4(), "manual", posting.today(),
                                       [posting.dr(cash, 10), posting.cr(owner, 10)])
            undone = await posting.reverse(s, entry)
        assert (entry.date, undone.date, posting.today()) == (day, day, clock.today())
        with pytest.raises(ValueError), posting.dated(day):
            raise ValueError
        assert posting.today() == clock.today()


async def _on(env: dict, on: bool) -> None:
    change = "array_append(array_remove(active_modules, 'accounting'), 'accounting')" if on else "array_remove(active_modules, 'accounting')"
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        kind = await s.scalar(text("SELECT data_type FROM information_schema.columns WHERE table_name = 'tenants' AND column_name = 'active_modules'"))
        if kind == "jsonb":
            change = "(active_modules - 'accounting')" + (""" || '["accounting"]'::jsonb""" if on else "")
        await s.execute(text(f"UPDATE tenants SET active_modules = {change} WHERE id = :t"), {"t": env["tenant_id"]})
        await s.commit()


async def _missing(env: dict) -> Counter:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        return Counter(m.kind for m in await gap.missing(s, env["tenant_id"]))


async def _work(env: dict) -> None:
    """One of each thing a shop records that the books take, and what undoes it."""
    safe, wallet, customer, who = str(env["safe_id"]), str(env["wallet_id"]), env["customer_id"], env["cashier_id"]
    plain, back, gone = [(await _sale(env)).id for _ in range(3)]
    await _sale(env, customer_id=customer, is_credit=True)
    async with AsyncSessionLocal() as s:
        await sales.return_sale(s, back, who)
    async with AsyncSessionLocal() as s:
        await sales.cancel_sale(s, gone, who)
    paid = await _post(env, f"/customers/{customer}/payments", amount="30", safe_id=safe)
    await _post(env, f"/customers/{customer}/payments", amount="20", safe_id=safe)
    await _post(env, f"/customers/payments/{paid['id']}/reverse", reason="wrong customer")
    async with _client() as c:
        assert (await c.put(f"/customers/{customer}/balance", json={"balance": "25"}, headers=env["h"]["admin"])).status_code == 200
    shift = await _shift(env)
    await _post(env, f"/shifts/{shift}/transactions", type="deposit", amount="300", payment_method="wallet", wallet_id=wallet)
    await _post(env, f"/shifts/{shift}/transactions", type="withdrawal", amount="40")
    await _post(env, f"/safes/{safe}/deposit", amount="700")
    await _post(env, f"/safes/{safe}/withdraw", amount="200")
    await _post(env, "/safes/transfer", from_wallet_id=wallet, to_safe_id=safe, amount="100")
    async with _client() as c:
        assert (await c.post(f"/wallets/{wallet}/reset-balance", headers=env["h"]["admin"])).status_code == 204
        assert (await c.post(f"/shifts/{shift}/close", json={"closing_balance": "950", "next_day_drawer": "0"}, headers=env["h"]["admin"])).status_code == 200
    for undo in (False, True):
        spent = await _post(env, "/expenses", amount="50", description="rent", date=str(clock.today() - timedelta(days=2)))
        await _post(env, f"/expenses/{spent['id']}/approve", approved=True, safe_id=safe)
        if undo:
            await _post(env, f"/expenses/{spent['id']}/cancel", reason="twice")
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        user = await s.get(User, env["users"]["admin"])
        s.expunge(user)
        if "supplier_id" not in env:
            supplier = Supplier(id=uuid.uuid4(), tenant_id=env["tenant_id"], name="مورد")
            s.add(supplier)
            env["supplier_id"] = supplier.id
        await s.commit()
    item = {"product_id": env["product_id"]}
    async with AsyncSessionLocal() as s:
        po = await purchases.create_purchase(s, PurchaseCreate(warehouse_id=env["warehouse_id"], supplier_id=env["supplier_id"],
                                                               items=[PurchaseItemCreate(**item, qty=D("10"), unit_cost=D("70"))]), user)
    async with AsyncSessionLocal() as s:
        await purchases.receive_purchase(s, uuid.UUID(po["id"]), PurchaseReceive(amount_paid=D("200"), safe_id=env["safe_id"]), user)
    async with AsyncSessionLocal() as s:
        await purchases.create_purchase_return(s, uuid.UUID(po["id"]), PurchaseReturnCreate(items=[PurchaseReturnItemIn(**item, qty=D("4"))]), user)
    async with AsyncSessionLocal() as s:
        await purchases.record_supplier_transaction(s, env["supplier_id"], D("150"), "credit", user, safe_id=env["safe_id"])
        await s.commit()
    async with AsyncSessionLocal() as s:
        await purchases.record_supplier_transaction(s, env["supplier_id"], D("90"), "debit", user)
        await s.commit()
    for kind in (MovementType.adjustment_in, MovementType.damage):
        async with AsyncSessionLocal() as s:
            await apply_movement(s, **item, warehouse_id=env["warehouse_id"], movement_type=kind, qty=D("1"), created_by=who)
            await s.commit()


EACH = Counter({"sale": 4, "sale_undone": 1, "sale_return": 1, "customer_payment": 2, "customer_payment_undone": 1, "customer_adjustment": 1,
                "drawer": 2, "safe_deposit": 1, "safe_withdrawal": 1, "wallet_transfer": 1, "wallet_reset": 1, "shift": 1, "expense": 2,
                "expense_undone": 1, "purchase": 1, "purchase_return": 1, "supplier_payment": 1, "supplier_charge": 1, "stock": 2})


async def _more(env: dict) -> None:
    """The kinds with a story of their own: a salary month and an advance, a clinic's invoice paid in two parts and one
    made as an ordinary sale on an account, papers
    confirmed later, an order received in two parts, a drawer's delivery, and a sale that reached its shift after it closed."""
    who, tid, month = env["cashier_id"], env["tenant_id"], clock.today().strftime("%Y-%m")
    await _hr_on(env)
    staff = await _payroll(env, month)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, tid)
        await s.execute(text("UPDATE users SET is_manager = true WHERE id = :id"), {"id": who})
        await _grant(s, who, tid, "cashier")
        patient = clinic.ClinicPatient(id=str(uuid.uuid4()), tenant_id=tid, patient_mrn="M-1", full_name="مريض", national_id="1", phone="1",
                                       gender="ذكر", date_of_birth="1990-01-01")
        s.add(patient)
        await s.flush()
        invoice = clinic.ClinicInvoice(id=str(uuid.uuid4()), tenant_id=tid, invoice_ref="CI-1", warehouse_id=env["warehouse_id"], patient_id=patient.id, patient_name="مريض",
                                       charges=[{"description": "كشف", "amount": 300}], total=300.0, insurance_amount=100.0,
                                       patient_amount=200.0, paid_amount=0.0, status="pending")
        s.add(invoice)
        await s.commit()
        user = await s.get(User, who)
        await s.refresh(user)
        s.expunge(user)
    for undo in (False, True):
        async with AsyncSessionLocal() as s:
            given = await hr.add_advance(AdvanceCreate(employee_id=staff["a"], amount=D("500"), safe_id=env["safe_id"]), db=s, current_user=user)
        if undo:
            async with AsyncSessionLocal() as s:
                await hr.cancel_advance(uuid.UUID(given["id"]), None, db=s, current_user=user)
    async with AsyncSessionLocal() as s:
        await payroll.approve_payroll_period(s, month, str(who))
    async with AsyncSessionLocal() as s:
        await payroll.pay_payroll_period(s, month, str(who), safe_id=env["safe_id"])
    for amount in (120.0, 80.0):
        async with AsyncSessionLocal() as s:
            await clinic_router.pay_invoice(invoice.id, clinic_router.InvoicePayRequest(amount=amount, payment_method="cash"),
                                            db=s, tenant_id=str(tid), current_user=user, _=user)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, tid)
        bill = uuid.uuid4()
        done = await record.record_sale(
            s, user=await s.get(User, who), branch=env["warehouse_id"], source=record.Source("clinic", bill), request=uuid.uuid4(), customer=env["customer_id"],
            lines=[record.Line(env["product_id"], D("1"), D("100"))], payments=[record.Payment("credit")], work_done=True)
        s.add(clinic.ClinicInvoice(id=str(bill), tenant_id=tid, invoice_ref="CI-2", warehouse_id=env["warehouse_id"], patient_id=patient.id, patient_name="مريض", charges=[], total=100.0,
                                   insurance_amount=100.0, patient_amount=0.0, paid_amount=0.0, status="pending", sale_id=done.sale.id))
        await s.commit()
    async with AsyncSessionLocal() as s:
        quote = await sales.create_quotation(s, _basket(env, qty="1", customer_id=env["customer_id"]), who)
        draft = await sales.create_draft_sale(s, _basket(env, qty="1"), who)
        quote, draft = quote.id, draft.id
    async with AsyncSessionLocal() as s:
        await sales.confirm_quotation(s, quote, who, destination="safe", safe_id=env["safe_id"])
    async with AsyncSessionLocal() as s:
        await sales.confirm_draft_sale(s, draft, who)
    for undo in (False, True):  # a module's own invoice, and one it takes back
        source = record.Source("repairs", uuid.uuid4())
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, tid)
            await record.record_sale(s, user=await s.get(User, who), branch=env["warehouse_id"], source=source, request=uuid.uuid4(),
                                     lines=[record.Line(env["product_id"], D("1"), D("100"))], payments=[record.Payment("cash")])
            await s.commit()
        if undo:
            async with AsyncSessionLocal() as s:
                await bind_tenant(s, tid)
                await record.undo_sale(s, source, user=await s.get(User, who), reason="not wanted", work_started=False)
                await s.commit()
    await _post(env, f"/safes/{env['safe_id']}/deposit", amount="90", income=True)
    item = {"product_id": env["product_id"]}
    async with AsyncSessionLocal() as s:
        po = await purchases.create_purchase(s, PurchaseCreate(warehouse_id=env["warehouse_id"], supplier_id=env["supplier_id"],
                                                               items=[PurchaseItemCreate(**item, qty=D("5"), unit_cost=D("60"))]), user)
    for part in ([ReceiveItemOverride(**item, qty_received=D("2"))], []):
        async with AsyncSessionLocal() as s:
            await purchases.receive_purchase(s, uuid.UUID(po["id"]), PurchaseReceive(items=part), user)
    # Goods whose price came later: some went back before it, and part of what is paid for them was paid first.
    late = (await _post(env, "/purchases", warehouse_id=str(env["warehouse_id"]), supplier_id=str(env["supplier_id"]), items=[{"product_id": str(env["product_id"]), "qty": "6"}]))["id"]
    await _post(env, f"/purchases/{late}/receive", amount_paid="20", safe_id=str(env["safe_id"]))
    await _post(env, f"/purchases/{late}/returns", items=[{"product_id": str(env["product_id"]), "qty": "2"}])
    async with _client() as c:
        [line] = (await c.get(f"/purchases/{late}", headers=env["h"]["admin"])).json()["waiting"]
    await _post(env, f"/purchases/{late}/prices", items=[{"item_id": line["id"], "unit_cost": "75"}])
    async with AsyncSessionLocal() as s:
        await pos.revenue_delivery(s, env["shift_id"], SimpleNamespace(
            manager_id=who, manager_password="Pass123!", amount=D("150"), safe_id=env["safe_id"], notes=None), user)
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '9 hours' WHERE id = :id", id=env["shift_id"])
    async with AsyncSessionLocal() as s:
        expected = (await pos.compute_summary(s, env["shift_id"]))["expected_balance"]
        await pos.close_shift(s, env["shift_id"], D(str(expected)) + D("130"), None, None, who)
    # Cash somebody took out of that drawer, by name, and where it went; and cash carried to another safe.
    second = uuid.UUID((await _post(env, "/safes", name="البنك", safe_type="permanent"))["id"])
    steps = [lambda s, u, shift: safes.hold(s, shift, D("60"), who, u), lambda s, u, _: safes.move(s, env["safe_id"], second, D("15"), "إيداع", u)]
    steps += [lambda s, u, shift, to=to, into=into: safes.settle_held(s, shift, who, D("20"), to, u, into)
              for to, into in (("safe", env["safe_id"]), ("drawer", None), ("shortage", None))]
    for step in steps:
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, tid)
            await step(s, await s.get(User, who), await s.get(Shift, env["shift_id"]))
            await s.commit()
    await _sale(env, created_at=datetime.now(UTC) - timedelta(hours=1))


async def _given_back(env: dict, monkeypatch) -> None:
    """Money taken before a bill: corrected, given back, left on his account and used by a sale. A customer's payment into a
    drawer: undone there, given back after it was counted, and never taken. A supplier put on goods received without one."""
    customer, safe, source = str(env["customer_id"]), str(env["safe_id"]), record.Source("repairs", uuid.uuid4())

    async def do(step, **kw):
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            out = await step(s, source=source, user=await s.get(User, env["cashier_id"]), request=uuid.uuid4(), **kw)
            await s.commit()
            return out

    here = {"branch": env["warehouse_id"]}
    await do(held.take_payment, amount=D("60"), method="wallet", wallet_id=env["wallet_id"], label="مقدم", **here)
    wrong = await do(held.take_payment, amount=D("100"), method="cash", label="مقدم", **here)
    await do(held.correct_payment, payment_id=wrong.id, reason="80 مش 100", amount=D("80"), method="cash")
    await do(held.give_back, amount=D("70"), reason="غيّر رأيه", work_started=False, **here)
    await do(held.put_on_account, amount=D("30"), customer=env["customer_id"])
    await do(record.record_sale, lines=[record.Line(env["product_id"], D("1"), D("100"))], payments=[record.Payment("cash")], **here)

    branch = str(env["warehouse_id"])
    shift = (await _post(env, "/shifts/open", warehouse_id=branch, initial_amount="1000"))["id"]
    undone, returned, never = [(await _post(env, f"/customers/{customer}/payments", amount=a, warehouse_id=branch))["id"] for a in ("10", "20", "30")]
    await _post(env, f"/customers/payments/{undone}/reverse", reason="wrong customer")
    async with _client() as c:
        r = await c.post(f"/shifts/{shift}/close", json={"closing_balance": "1020", "next_day_drawer": "0"}, headers=env["h"]["admin"])
    assert r.status_code == 200, r.text
    await _post(env, f"/customers/payments/{returned}/reverse", who="accountant", reason="given back", safe_id=safe)
    await _post(env, f"/customers/payments/{never}/reverse", who="accountant", reason="nobody took it", never_taken=True)

    order = await _received_before(env, monkeypatch)
    await _post(env, f"/purchases/{order}/supplier", supplier_id=str(env["supplier_id"]))


GIVEN_BACK = Counter({"held": 3, "held_undone": 1, "held_back": 1, "customer_payment": 4, "customer_payment_undone": 1, "customer_refund": 2,
                      "sale": 1, "shift": 1, "purchase": 1, "supplier_chosen": 1})
MORE = Counter({"payroll": 1, "payroll_paid": 1, "hr_advance": 2, "hr_advance_undone": 1, "clinic_payment": 2, "sale": 6, "sale_return": 1, "purchase": 4, "purchase_return": 1,
                "revenue_delivery": 1, "shift": 1, "shift_recount": 1, "stock": 1,
                "safe_deposit": 2, "safe_move": 2, "held_settled": 2})


async def _opened(ago: int = 5) -> dict:
    env = await _ws(True)
    await _post(env, "/accounting/opening", who="accountant", date=str(clock.today() - timedelta(days=ago)))
    return env


async def _books(env: dict) -> dict:
    """What every account, day by day, moved by: an account is known by its role, or by its name."""
    rows = await _sql(env, """
        SELECT e.date, COALESCE(a.role, a.name) AS account, SUM(l.debit), SUM(l.credit) FROM acc_lines l
        JOIN acc_entries e ON e.id = l.entry_id JOIN acc_accounts a ON a.id = l.account_id
        WHERE l.tenant_id = :t GROUP BY 1, 2 ORDER BY 1, 2""", t=env["tenant_id"])
    return {(d, a): (dr, cr) for d, a, dr, cr in rows}


async def _days(env: dict) -> dict:
    async with _client() as c:
        r = await c.get("/accounting/missing-days", headers=env["h"]["accountant"])
    assert r.status_code == 200, r.text
    return r.json()


async def _totals(env: dict, day) -> dict:
    async with _client() as c:
        r = await c.get("/accounting/missing-days/totals", params={"day": str(day)}, headers=env["h"]["accountant"])
    assert r.status_code == 200, r.text
    return next(iter(r.json()), {"token": None})  # none: it isn't on the list any more


async def _post_day(env: dict, day, token, who: str = "accountant"):
    async with _client() as c:
        return await c.post(f"/accounting/missing-days/{day}", json={"token": token}, headers=env["h"][who])


async def _say(env: dict, *days, back: bool = False) -> None:
    async with _client() as c:
        r = await c.put("/accounting/missing-days" + ("/back" if back else ""), json={"days": [str(d) for d in days]}, headers=env["h"]["accountant"])
    assert r.status_code == 204, r.text


async def _catch_up(env: dict) -> Counter:
    """As the page does it: every day's totals are shown first, then the days are posted, oldest first."""
    days = [d["day"] for d in (await _days(env))["days"]]
    totals = [await _totals(env, d) for d in days]
    assert [t["problem"] for t in totals] == [None] * len(days)
    for t in totals:
        r = await _post_day(env, t["day"], t["token"])
        assert (r.status_code, r.json().get("already")) == (200, False), r.text
    lines = [a for t in totals for a in t["accounts"]]
    return Counter({side: sum(D(str(a[side])) for a in lines) for side in ("debit", "credit")})


async def test_a_shop_that_catches_up_has_the_books_of_one_that_was_never_off(monkeypatch):
    kept, off = await _opened(), await _opened()
    for env in (kept, off):
        await _work(env)
    await _on(off, False)
    for env in (kept, off):
        await _work(env)
        await _given_back(env, monkeypatch)
        await _more(env)
    await _on(off, True)
    assert await _missing(kept) == Counter()
    assert await _missing(off) == EACH + GIVEN_BACK + MORE
    assert await _books(off) != await _books(kept)
    before = await _books(off)
    shown = await _catch_up(off)
    assert await _missing(off) == Counter()
    after = await _books(off)
    assert after == await _books(kept)
    moved = Counter()
    for sign, books in ((1, after), (-1, before)):
        for debit, credit in books.values():
            moved["debit"] += sign * debit
            moved["credit"] += sign * credit
    assert shown == moved


async def test_money_moved_by_hand_before_its_entry_had_its_id_is_not_missing():
    env = await _opened()
    await _work(env)
    for table in ("safe_deposits", "safe_transactions", "wallet_transactions"):
        await _sql(env, f"UPDATE {table} SET id = gen_random_uuid() WHERE tenant_id = :t", t=env["tenant_id"])
    assert await _missing(env) == Counter()


async def test_what_was_recorded_while_accounting_was_off_is_found_once_each():
    env = await _ws(True)
    await _work(env)
    assert await _missing(env) == Counter(), "nothing to catch up before there is an opening entry"
    await _post(env, "/accounting/opening", who="accountant", date=str(clock.today() - timedelta(days=5)))
    await _work(env)
    assert await _missing(env) == Counter(), "a shop that never turned it off lacks nothing"
    await _on(env, False)
    await _work(env)
    await _on(env, True)
    assert await _missing(env) == EACH
    await _work(env)
    assert await _missing(env) == EACH, "what came after it was turned on again is in the books"


async def test_salaries_reopened_while_it_was_off_are_taken_back():
    env, month = await _opened(), clock.today().strftime("%Y-%m")
    await _hr_on(env)
    staff = await _payroll(env, month)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        user = await s.get(User, env["cashier_id"])
        await hr.add_advance(AdvanceCreate(employee_id=staff["a"], amount=D("500"), safe_id=env["safe_id"]), db=s, current_user=user)
    async with AsyncSessionLocal() as s:
        await payroll.approve_payroll_period(s, month, str(env["cashier_id"]))
    await _on(env, False)
    async with AsyncSessionLocal() as s:
        await payroll.reopen_payroll_period(s, month, str(env["cashier_id"]))
    await _on(env, True)
    assert await _missing(env) == Counter({"payroll_undone": 1})


async def test_a_manual_entry_that_moves_a_customers_balance_is_not_missing():
    env = await _opened()
    accounts = dict(await _sql(env, "SELECT role, id FROM acc_accounts WHERE tenant_id = :t AND role IN ('receivables', 'other_income')", t=env["tenant_id"]))
    draft = await _post(env, "/accounting/drafts", who="accountant", date=str(clock.today()), memo="by hand", lines=[
        {"account_id": str(accounts["receivables"]), "debit": 60, "party_type": "customer", "party_id": str(env["customer_id"])},
        {"account_id": str(accounts["other_income"]), "credit": 60}])
    await _post(env, f"/accounting/drafts/{draft['id']}/post", who="accountant")
    assert (await _sql(env, "SELECT count(*) FROM customer_adjustments WHERE tenant_id = :t", t=env["tenant_id"]))[0][0] == 1
    assert await _missing(env) == Counter()


async def test_a_day_is_posted_once_and_only_as_it_was_shown():
    env = await _opened()
    await _on(env, False)
    await _work(env)
    await _on(env, True)
    first, today = str(clock.today() - timedelta(days=2)), str(clock.today())
    found = await _days(env)
    assert [(d["day"], d["waits_for"], d["said_by"]) for d in found["days"]] == [(first, None, None), (today, None, None)]
    assert found["days"][0]["records"] == {"expense": 2}
    books = await _books(env)
    totals = {d: await _totals(env, d) for d in (today, first)}
    assert await _books(env) == books  # nothing is saved by looking
    # Today undoes an expense of the first day: its totals are its own, and it is posted after it.
    assert sum(D(str(a["debit"])) for a in totals[first]["accounts"]) == D("100")
    r = await _post_day(env, today, totals[today]["token"])
    assert r.status_code == 400 and await _books(env) == books
    assert (await _post_day(env, first, "another")).status_code == 409
    assert (await _post_day(env, first, totals[first]["token"], who="cashier")).status_code == 403
    assert await _books(env) == books
    assert (await _post_day(env, first, totals[first]["token"])).json()["already"] is False
    await _sale(env)  # accounting is on: this one has its entry, and the day is still as it was shown
    assert (await _post_day(env, today, totals[today]["token"])).json()["already"] is False
    books = await _books(env)
    assert (await _post_day(env, today, totals[today]["token"])).json()["already"] is True
    assert await _books(env) == books and (await _days(env))["days"] == []


async def test_the_till_goes_on_selling_while_a_day_is_worked_out_and_posted(monkeypatch):
    """Every entry of the shop takes its number from one row. A day's entries take theirs together, at the end."""
    env = await _opened()
    await _on(env, False)
    for _ in range(3):
        await _sale(env)
    await _on(env, True)
    today, made, sold = str(clock.today()), later.post, []

    async def a_sale_meanwhile(*args):
        await made(*args)
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            sold.append(await s.scalar(text("SELECT last_value FROM doc_counters WHERE tenant_id = :t AND doc_type = 'JE' FOR UPDATE NOWAIT"),
                                       {"t": env["tenant_id"]}))

    monkeypatch.setattr(later, "post", a_sale_meanwhile)
    shown = await _totals(env, today)
    assert (await _post_day(env, today, shown["token"])).status_code == 200
    assert len(sold) == 6 and len(set(sold)) == 1
    numbers = [n for (n,) in await _sql(env, "SELECT number FROM acc_entries WHERE tenant_id = :t ORDER BY number", t=env["tenant_id"])]
    assert numbers == [f"JE-{i:06d}" for i in range(1, len(numbers) + 1)] and len(numbers) >= sold[0] + 3


async def test_a_record_that_changed_since_it_was_shown_is_shown_again_first():
    env = await _opened()
    await _on(env, False)
    gone = (await _sale(env)).id
    await _on(env, True)
    today = str(clock.today())
    shown = await _totals(env, today)
    async with AsyncSessionLocal() as s:
        await sales.cancel_sale(s, gone, env["cashier_id"])
    r = await _post_day(env, today, shown["token"])
    assert r.status_code == 409, r.text
    assert (await _days(env))["days"][0]["records"] == {"sale": 1, "sale_undone": 1}
    assert (await _post_day(env, today, (await _totals(env, today))["token"])).status_code == 200


async def test_a_day_that_touches_a_closed_month_waits_for_it():
    env = await _opened(ago=70)
    await _on(env, False)
    old = clock.today().replace(day=1) - timedelta(days=1)
    then = datetime(old.year, old.month, old.day, 12, tzinfo=UTC)
    gone = (await _sale(env)).id
    async with AsyncSessionLocal() as s:
        await sales.cancel_sale(s, gone, env["cashier_id"])
    await _sale(env)
    await _on(env, True)
    await _sql(env, "UPDATE sales SET created_at = :at WHERE id = :id", at=then, id=gone)
    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')",
               t=env["tenant_id"], m=f"{old:%Y-%m}")
    today, books = str(clock.today()), await _books(env)
    assert [(d["day"], d["waits_for"]) for d in (await _days(env))["days"]] == [(str(old), str(old)), (today, str(old))]
    for day in (str(old), today):
        assert (await _post_day(env, day, None)).status_code == 409
    await _say(env, old, today)  # not theirs to say while the month is closed
    assert [d["said_at"] for d in (await _days(env))["days"]] == [None, None]
    assert await _books(env) == books
    await _sql(env, "UPDATE accounting_periods SET status = 'open' WHERE tenant_id = :t", t=env["tenant_id"])
    await _catch_up(env)
    assert (await _days(env))["days"] == []


async def test_what_goes_on_from_a_receipt_waits_with_it_and_a_closed_month_closes_those_before_it(monkeypatch):
    env = await _opened()
    await _on(env, False)
    order = await _received_before(env, monkeypatch)
    supplier = await _post(env, "/suppliers", name="مورد")
    await _post(env, f"/purchases/{order}/supplier", supplier_id=supplier["id"])
    await _on(env, True)
    last = clock.today().replace(day=1) - timedelta(days=1)
    before, found = last.replace(day=1) - timedelta(days=1), gap.missing

    async def received_then(db, tenant_id):
        return [replace(m, day=before) if m.kind == "purchase" else m for m in await found(db, tenant_id)]

    monkeypatch.setattr(gap, "missing", received_then)
    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')",
               t=env["tenant_id"], m=f"{last:%Y-%m}")
    today = str(clock.today())
    assert [(d["day"], d["records"], d["waits_for"]) for d in (await _days(env))["days"]] == [
        (str(before), {"purchase": 1}, str(before)), (today, {"supplier_chosen": 1}, str(before))]
    assert (await _post_day(env, today, None)).status_code == 409


async def test_turning_it_off_offers_the_days_later_only_where_there_are_books():
    for env, offers in ((await _ws(True), False), (await _opened(), True)):
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            off, on = await switching.says(s, "", False), await switching.says(s, "", True)
        assert ("هنعرض عليك" in off[0], "you can post it" in off[1]) == (offers, offers)
        assert on is None, "the days themselves are shown then"


async def test_what_a_module_owes_goes_to_its_category_on_the_day_it_counts_on():
    today, books = clock.today(), []
    for off in (False, True):
        env = await _opened()
        await _on(env, not off)
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            who, user = await owed.save_person(s, "د. سامي"), await s.get(User, env["cashier_id"])
            await s.commit()
        for amount, on in (("120", today), ("-30", today), ("50", today - timedelta(days=1))):  # less owed, and a day gone by
            async with AsyncSessionLocal() as s:
                await bind_tenant(s, env["tenant_id"])
                await owed.owe(s, who, D(amount), user, module="clinic", record=uuid.uuid4(), on=on, branch=env["warehouse_id"], note="نصيبه",
                               category=Category("clinic.doctor_fees", "نصيب الدكاترة"))
                await s.commit()
        await _on(env, True)
        assert await _missing(env) == (Counter({"supplier_owed": 3}) if off else Counter())
        if off:
            await _catch_up(env)
        assert await _missing(env) == Counter()
        books.append(await _books(env))
    assert books[0] == books[1]


async def test_days_the_shop_entered_itself_are_left_out_until_it_says_otherwise():
    env = await _opened()
    await _on(env, False)
    day = clock.today() - timedelta(days=1)
    then = datetime(day.year, day.month, day.day, 12, tzinfo=UTC)
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '2 days' WHERE id = :id", id=env["shift_id"])
    gone = (await _sale(env, created_at=then)).id
    await _on(env, True)
    today = clock.today()

    async def listed() -> dict:
        return {(d["day"], "said" if d["said_at"] else "open"): d["records"] for d in (await _days(env))["days"]}

    # The goods nobody had counted go in on the day the sale arrived, as they do when accounting is on.
    assert await listed() == {(str(day), "open"): {"sale": 1}, (str(today), "open"): {"stock": 1}}
    await _say(env, day)
    assert await listed() == {(str(day), "said"): {"sale": 1}, (str(today), "open"): {"stock": 1}}
    assert (await _days(env))["days"][0]["said_by"] and (await _totals(env, day))["token"] is None
    async with AsyncSessionLocal() as s:  # what undoes it is theirs to enter too
        await sales.cancel_sale(s, gone, env["cashier_id"])
    assert await listed() == {(str(day), "said"): {"sale": 1}, (str(today), "open"): {"stock": 1}, (str(today), "said"): {"sale_undone": 1}}
    await _on(env, False)
    await _sale(env, created_at=then)  # reached the shop after they said so: nobody entered it
    await _on(env, True)
    now = await listed()
    assert now[str(day), "open"] == now[str(day), "said"] == {"sale": 1}
    await _say(env, day, back=True)
    assert {k[1] for k in await listed()} == {"open"}
    await _catch_up(env)
    assert await _missing(env) == Counter()


async def test_a_day_with_a_record_that_cannot_be_posted_says_which_and_leaves_the_books_alone():
    env = await _opened()
    await _on(env, False)
    await _sale(env)
    await _post(env, f"/safes/{env['safe_id']}/deposit", amount="700", income=True)
    await _on(env, True)
    await _sql(env, "UPDATE acc_accounts SET active = false WHERE tenant_id = :t AND role = 'other_income'", t=env["tenant_id"])
    books, today = await _books(env), str(clock.today())
    shown = await _totals(env, today)
    assert shown["problem"]["kind"] == "safe_deposit" and shown["problem"]["why"] and shown["token"] is None
    assert set(shown["problem"]["account"]) == {"name", "name_en"} and shown["problem"]["account"]["name"] in shown["problem"]["why"]
    assert (await _post_day(env, today, None)).status_code == 400
    assert await _books(env) == books


def test_only_the_accounting_pages_look_for_missing_days():
    """It reads every record since the opening entry: opening the home or posting a sale must never wait for that."""
    app = Path(gap.__file__).parents[5]
    own = {"services/gap.py", "services/catch_up.py", "posting/later.py", "router.py"}
    asks = {str(f.relative_to(app)) for f in app.rglob("*.py") if re.search(r"\b(catch_up|gap)\b.*\bimport\b|\bimport\b.*\b(catch_up|gap)\b", f.read_text())}
    module = "activities/general/modules/accounting/"
    assert asks <= {module + f for f in own}, asks
    routes = re.split(r"\n@router\.", (app / module / "router.py").read_text())
    assert {r.split('"')[1].split("/")[1] for r in routes if "catch_up." in r} == {"missing-days"}
