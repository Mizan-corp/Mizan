"""Money taken before there is a bill: a deposit on a repair, a visit paid at the door.

It is in the drawer at once and owed to the customer until a sale uses it: never income, never on his
balance (which would pay his oldest debt), and on the shift's report on lines of its own
(sales/services/held.py, held_payments, held_uses).
"""
import asyncio
import uuid
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.activities.general.modules.sales.schemas import SaleItemCreate
from app.activities.general.modules.sales.services import checks, held
from app.activities.general.modules.sales.services.record import Source
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.clock import current_month, today
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from app.platform.tenancy.models import Tenant
from tests.test_accounting_ledger import _balances, _lines
from tests.test_record_sale import _another_user
from tests.test_sale_lock_order import _cross
from tests.test_ready_finance import _client, _one, _sale, _sql, _ws, pytestmark  # noqa: F401

D = Decimal
TICKET, OTHER, EMPTY = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def _key(name) -> uuid.UUID:
    """The screen's id for one press of a button."""
    return name if isinstance(name, uuid.UUID) else uuid.uuid5(TICKET, name)


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _do(env, what, *args, user=None, commit=True, **kw):
    """Call one of the functions as a module would: in its own transaction, as that user."""
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        actor = await checks.load_actor(s, user or env["cashier_id"])
        out = await what(s, *args, user=actor, **kw)
        if commit:
            await s.commit()
        return out


async def _take(env, amount, press="p1", record=TICKET, **kw):
    kw = {"method": "cash", "branch": env["warehouse_id"], "label": "عربون صيانة MNT-1", **kw}
    return await _do(env, held.take_payment, Source("repairs", record), D(str(amount)), request=_key(f"{press}{record}"), **kw)


async def _back(env, amount=None, press="b1", record=TICKET, **kw):
    kw = {"branch": env["warehouse_id"], "reason": "العميل رجع في كلامه", "work_started": False, **kw}
    return await _do(env, held.give_back, Source("repairs", record), None if amount is None else D(str(amount)), request=_key(f"{press}{record}"), **kw)


async def _held(env, record=TICKET) -> held.Held:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        return (await held.held_for(s, "repairs", [record]))[record]


async def _shift(env, shift_id=None, who="admin") -> dict:
    async with _client() as c:
        r = await c.get(f"/shifts/{shift_id or env['shift_id']}/summary", headers=env["h"][who])
    assert r.status_code == 200, r.text
    return r.json()


async def _open_shift(env, user_id, cash="0") -> uuid.UUID:
    return await _one(env, "INSERT INTO shifts (id, tenant_id, cashier_id, warehouse_id, status, initial_amount, started_at) "
                           "VALUES (gen_random_uuid(), :t, :u, :w, 'open', :c, now()) RETURNING id",
                      t=env["tenant_id"], u=user_id, w=env["warehouse_id"], c=D(cash))


async def _close(env, shift_id=None) -> None:
    await _sql(env, "UPDATE shifts SET status = 'closed', closed_at = now() WHERE id = :s", s=shift_id or env["shift_id"])


async def _reports(env) -> tuple[dict, dict]:
    day = {"from_date": today().isoformat(), "to_date": today().isoformat()}
    async with _client() as c:
        out = []
        for path in ("/reports/profit", "/reports/cash-flow"):
            r = await c.get(path, params=day, headers=env["h"]["admin"])
            assert r.status_code == 200, f"{path}: {r.text}"
            out.append(r.json())
    return tuple(out)


async def _refused(call, status, *words):
    with pytest.raises(HTTPException) as e:
        await call
    assert e.value.status_code == status, e.value.detail
    for w in words:
        assert w in e.value.detail


# ── Taking it ──────────────────────────────────────────────

async def test_a_deposit_is_in_the_drawer_and_owed_to_the_customer_not_income():
    env = await _ws(accounting=True)
    paid = await _take(env, 300, name="منى علي", phone="01012345678")

    assert (await _held(env)).total == D("300")
    drawer = (await _sql(env, "SELECT type::text AS type, amount, note, held_payment_id, customer_payment_id, ref_id FROM drawer_transactions"))
    assert [(r.type, r.amount, r.held_payment_id, r.customer_payment_id, r.ref_id) for r in drawer] == [("deposit", D("300"), paid.id, None, None)]
    assert "عربون صيانة MNT-1" in drawer[0].note

    shift = await _shift(env)
    assert D(shift["expected_balance"]) == D("1300")
    assert D(shift["deposits_total"]) == 0 and D(shift["sales_total"]) == 0
    assert D(shift["held_taken_total"]) == D("300") and D(shift["held_back_total"]) == 0

    money, owed = await _lines("held_payment", paid.id)
    assert money[1:] == (D("300"), D("0"), None) and owed == ("customer_deposits", D("0"), D("300"), None)
    profit, _ = await _reports(env)
    assert D(str(profit["net_profit"])) == 0


async def test_a_wallet_deposit_goes_in_the_wallet_and_on_the_shift():
    env = await _ws(accounting=True)
    await _take(env, 100, method="wallet", wallet_id=env["wallet_id"])
    assert await _one(env, "SELECT balance FROM payment_wallets WHERE id = :w", w=env["wallet_id"]) == D("100")
    shift = await _shift(env)
    assert D(shift["expected_balance"]) == D("1000"), "a wallet's money isn't in the drawer"
    assert D(shift["wallet_total"]) == 0, "it isn't a sale's money either"
    assert [(r["method"], r["wallet_name"], D(str(r["taken"])), D(str(r["back"]))) for r in shift["held_breakdown"]] == [("wallet", "فودافون كاش", D("100"), D("0"))]


async def test_it_never_pays_his_old_debt():
    env = await _ws()
    await _sql(env, "UPDATE products SET retail_price = 100 WHERE tenant_id = :t", t=env["tenant_id"])
    await _sale(env, customer_id=env["customer_id"], is_credit=True,
                items=[SaleItemCreate(product_id=env["product_id"], qty=D("1"), unit_price=D("100"))])
    before = await _one(env, "SELECT balance FROM customers WHERE id = :c", c=env["customer_id"])
    await _take(env, 80, customer=env["customer_id"])
    assert await _one(env, "SELECT balance FROM customers WHERE id = :c", c=env["customer_id"]) == before
    assert await _one(env, "SELECT paid_amount FROM sales") == 0
    assert await _one(env, "SELECT COUNT(*) FROM customer_payments") == 0


async def test_it_needs_the_takers_own_open_shift_in_that_branch():
    env = await _ws()
    await _refused(_take(env, 50, user=env["users"]["boss"]), 400, "وردي")
    await _refused(_take(env, 50, branch=env["warehouse2_id"]), 400, "وردي")
    await _close(env)
    await _refused(_take(env, 50), 400, "وردي")
    await _refused(_take(env, 50, method="wallet", wallet_id=env["wallet_id"]), 400, "وردي")
    assert (await _held(env)).total == 0


async def test_with_the_till_off_it_asks_for_the_module_not_for_a_shift():
    env = await _ws()
    await _take(env, 100)
    await _close(env)
    async with AsyncSessionLocal() as s:
        shop = await s.get(Tenant, env["tenant_id"])
        shop.active_modules = [m for m in shop.active_modules if m not in ("pos", "sales")]
        await s.commit()
    for act in (_take(env, 50, press="p2"), _back(env)):
        await _refused(act, 409, "درج الكاشير محتاجها")


async def test_amounts_and_methods_it_refuses():
    env = await _ws()
    for amount in ("0", "-5", "0.004"):
        await _refused(_take(env, amount), 400)
    await _refused(_take(env, 50, method="credit"), 400)
    await _refused(_take(env, 50, method="wallet"), 400, "محفظة")
    await _refused(_take(env, 50, method="wallet", wallet_id=uuid.uuid4()), 404)
    await _refused(_take(env, 50, customer=uuid.uuid4()), 404)


async def test_the_same_payment_twice_is_one_and_other_figures_are_refused():
    env = await _ws()
    first = await _take(env, 300)
    assert (await _take(env, 300)).id == first.id
    await _refused(_take(env, 200), 409)
    await _refused(_take(env, 300, method="wallet", wallet_id=env["wallet_id"]), 409)
    assert (await _held(env)).total == D("300")
    got = await asyncio.gather(*(_take(env, 40, press="p2") for _ in range(4)))
    assert len({g.id for g in got}) == 1 and (await _held(env)).total == D("340")


async def test_several_payments_and_many_records_in_one_read():
    env = await _ws()
    await _take(env, 300, press="p1")
    await _take(env, 100, press="p2", method="wallet", wallet_id=env["wallet_id"])
    await _take(env, 70, record=OTHER)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        got = await held.held_for(s, "repairs", [TICKET, OTHER, EMPTY])
        other = await held.held_for(s, "clinic", [TICKET])
    assert {k: v.total for k, v in got.items()} == {TICKET: D("400"), OTHER: D("70"), EMPTY: D("0")}
    assert [(p.amount, p.left, p.method, p.wallet_name) for p in got[TICKET].payments] == [
        (D("300"), D("300"), "cash", None), (D("100"), D("100"), "wallet", "فودافون كاش")]
    assert got[TICKET].payments[0].taken_by_name and got[TICKET].payments[0].taken_at
    assert other[TICKET].total == 0, "another module's record of the same name"


async def test_nothing_is_left_when_the_caller_fails_after():
    env = await _ws(accounting=True)
    await _take(env, 300, commit=False)
    assert (await _held(env)).total == 0
    for table in ("drawer_transactions", "held_payments", "acc_entries"):
        assert await _one(env, f"SELECT COUNT(*) FROM {table} WHERE tenant_id = :t", t=env["tenant_id"]) == 0


async def test_two_shops_never_see_each_others():
    a = await _ws()
    await _take(a, 300)
    b = await _ws()
    assert (await _held(b)).total == 0
    await _take(b, 20)
    assert (await _held(b)).total == D("20") and (await _held(a)).total == D("300")


# ── Giving it back ─────────────────────────────────────────

async def test_part_goes_back_the_way_it_came_the_newest_first():
    env = await _ws(accounting=True)
    await _take(env, 300)
    await _take(env, 100, press="p2", method="wallet", wallet_id=env["wallet_id"])
    await _back(env, 150)

    h = await _held(env)
    assert h.total == D("250") and [(p.method, p.left) for p in h.payments] == [("cash", D("250")), ("wallet", D("0"))]
    assert await _one(env, "SELECT balance FROM payment_wallets WHERE id = :w", w=env["wallet_id"]) == 0
    shift = await _shift(env)
    assert D(shift["expected_balance"]) == D("1250")
    assert D(shift["withdrawals_total"]) == 0 and D(shift["held_back_total"]) == D("150")
    row = (await _sql(env, "SELECT amount, note FROM drawer_transactions WHERE type::text = 'withdrawal'"))[0]
    assert row.amount == D("50") and "العميل رجع في كلامه" in row.note
    assert -(await _balances())["customer_deposits"] == D("250")

    await _refused(_back(env, 251, press="b2"), 409, "250")
    await _back(env, press="b3")
    assert (await _held(env)).total == 0
    await _refused(_back(env, press="b4"), 409)
    assert (await _balances()).get("customer_deposits", D("0")) == 0


async def test_giving_back_twice_is_once_even_at_the_same_moment():
    env = await _ws()
    await _take(env, 300)
    await asyncio.gather(*(_back(env, 100) for _ in range(4)))
    assert (await _held(env)).total == D("200")
    await _refused(_back(env, 50), 409)
    # Two different ones that together are more than what is held: only one goes.
    got = await asyncio.gather(_back(env, 150, press="x"), _back(env, 150, press="y"), return_exceptions=True)
    assert sum(isinstance(g, HTTPException) for g in got) == 1
    assert (await _held(env)).total == D("50")
    assert D((await _shift(env))["expected_balance"]) == D("1050")


async def test_who_may_give_it_back_without_a_manager():
    env = await _ws()
    desk = await _another_user(env, "repairs:manage")
    first = await _open_shift(env, desk)
    await _take(env, 300, user=desk)
    await _refused(_back(env, 10, user=desk, work_started=True), 403)
    await _back(env, 10, user=desk)
    # Another at the same desk, from a shift of his own.
    other = await _another_user(env, "repairs:manage")
    await _open_shift(env, other, "100")
    await _refused(_back(env, 10, press="b2", user=other), 403)

    # Taken in a shift that has closed since: it needs the permission returns need.
    await _close(env, first)
    await _open_shift(env, desk, "100")
    await _refused(_back(env, 10, press="b2", user=desk), 403)
    # Whoever holds it, once he has a shift to pay it from.
    boss = await _another_user(env, "sales", "sales:return")
    await _refused(_back(env, 10, press="b2", user=boss), 400, "وردي")
    his = await _open_shift(env, boss, "500")
    await _back(env, 10, press="b2", user=boss, work_started=True)
    assert D((await _shift(env, his))["expected_balance"]) == D("490")
    assert (await _held(env)).total == D("280")


async def test_wallet_money_goes_back_without_a_shift_but_cash_never():
    env = await _ws()
    await _take(env, 300, method="wallet", wallet_id=env["wallet_id"])
    await _back(env, 100, user=env["users"]["admin"])
    assert (await _held(env)).total == D("200")
    await _take(env, 60, press="p2")
    await _refused(_back(env, 60, press="b2", user=env["users"]["admin"]), 400, "وردي")


async def test_a_reason_is_needed():
    env = await _ws()
    await _take(env, 300)
    await _refused(_back(env, 10, reason="  "), 400, "السبب")


# ── Correcting a payment ───────────────────────────────────

async def _correct(env, payment_id, press="c1", record=TICKET, **kw):
    kw = {"amount": D("200"), "method": "cash", "reason": "كتبت 300 بدل 200", **kw}
    return await _do(env, held.correct_payment, Source("repairs", record), payment_id, request=_key(press), **kw)


async def test_a_wrong_amount_is_corrected_and_the_first_line_stays():
    env = await _ws(accounting=True)
    wrong = await _take(env, 300, name="منى علي")
    right = await _correct(env, wrong.id)
    assert (await _correct(env, wrong.id)).id == right.id, "twice is once"

    assert (await _held(env)).total == D("200") and right.name == "منى علي" and right.replaces_id == wrong.id
    shift = await _shift(env)
    assert D(shift["expected_balance"]) == D("1200") and D(shift["held_taken_total"]) == D("200") and D(shift["held_back_total"]) == 0
    first = (await _sql(env, "SELECT amount, cancelled_at, cancel_reason FROM held_payments WHERE id = :p", p=wrong.id))[0]
    assert first.amount == D("300") and first.cancelled_at and first.cancel_reason == "كتبت 300 بدل 200"
    assert -(await _balances())["customer_deposits"] == D("200")
    assert [(D(r["amount"]), r["reason"]) for r in shift["held_lines"] if r["kind"] == "corrected"] == [(D("300"), "كتبت 300 بدل 200")]


async def test_cash_that_was_a_wallet_payment_is_corrected():
    env = await _ws()
    wrong = await _take(env, 300)
    await _correct(env, wrong.id, amount=D("300"), method="wallet", wallet_id=env["wallet_id"], reason="كانت محفظة")
    assert D((await _shift(env))["expected_balance"]) == D("1000")
    assert await _one(env, "SELECT balance FROM payment_wallets WHERE id = :w", w=env["wallet_id"]) == D("300")


async def test_only_whoever_took_it_corrects_it_in_the_same_shift_and_untouched():
    env = await _ws()
    p = await _take(env, 300)
    await _open_shift(env, env["users"]["boss"])
    await _refused(_correct(env, p.id, user=env["users"]["boss"]), 403)
    await _refused(_correct(env, p.id, reason=""), 400, "السبب")
    await _back(env, 10)
    await _refused(_correct(env, p.id), 409)
    q = await _take(env, 50, press="p2")
    await _close(env)
    await _open_shift(env, env["cashier_id"])
    await _refused(_correct(env, q.id, amount=D("40")), 409, "وردي")


async def test_its_drawer_row_is_not_cancelled_by_hand():
    env = await _ws()
    await _take(env, 300)
    row = await _one(env, "SELECT id FROM drawer_transactions")
    async with _client() as c:
        r = await c.delete(f"/shifts/transactions/{row}", headers=env["h"]["admin"])
    assert r.status_code == 400, r.text
    assert (await _held(env)).total == D("300")


# ── Left on his account ────────────────────────────────────

# ── Two at once, in the same wallets ─────────────────────────────────────────

async def _second_wallet(env) -> uuid.UUID:
    return await _one(env, "INSERT INTO payment_wallets (id, tenant_id, name, type, balance, is_active) VALUES (gen_random_uuid(), :t, 'انستاباي', 'mobile', 0, true) RETURNING id",
                      t=env["tenant_id"])


async def test_two_records_paid_into_the_same_wallets_go_back_at_once(monkeypatch):
    env = await _ws(accounting=True)
    one, two = env["wallet_id"], await _second_wallet(env)
    for record, order in (("a", (one, two)), ("b", (two, one))):
        for i, wallet in enumerate(order):
            await _take(env, 100, press=f"p{i}", record=_key(record), method="wallet", wallet_id=wallet)
    await _cross(monkeypatch, held, "record_wallet_tx", _back(env, record=_key("a")), _back(env, record=_key("b")))
    assert [await _one(env, "SELECT balance FROM payment_wallets WHERE id = :w", w=w) for w in (one, two)] == [0, 0]


async def test_two_payments_corrected_into_each_others_wallet_at_once(monkeypatch):
    env = await _ws(accounting=True)
    one, two = env["wallet_id"], await _second_wallet(env)
    a = await _take(env, 100, record=_key("a"), method="wallet", wallet_id=one)
    b = await _take(env, 100, record=_key("b"), method="wallet", wallet_id=two)

    def right(record, payment, wallet):
        return _do(env, held.correct_payment, Source("repairs", _key(record)), payment.id, reason="محفظة غلط", request=_key(f"c{record}"), amount=D("100"), method="wallet", wallet_id=wallet)
    await _cross(monkeypatch, held, "record_wallet_tx", right("a", a, two), right("b", b, one))
    assert [await _one(env, "SELECT balance FROM payment_wallets WHERE id = :w", w=w) for w in (one, two)] == [100, 100]


async def test_one_is_taken_while_another_goes_back_from_the_same_wallet(monkeypatch):
    env = await _ws(accounting=True)
    await _take(env, 100, record=_key("a"), method="wallet", wallet_id=env["wallet_id"])
    await _cross(monkeypatch, held, "record_wallet_tx", _take(env, 50, record=_key("b"), method="wallet", wallet_id=env["wallet_id"]), _back(env, record=_key("a")), before=True)
    assert await _one(env, "SELECT balance FROM payment_wallets WHERE id = :w", w=env["wallet_id"]) == D("50")


async def test_what_is_over_can_stay_on_his_account_and_pays_his_oldest_debt():
    env = await _ws(accounting=True)
    await _sql(env, "UPDATE products SET retail_price = 100 WHERE tenant_id = :t", t=env["tenant_id"])
    await _sale(env, customer_id=env["customer_id"], is_credit=True,
                items=[SaleItemCreate(product_id=env["product_id"], qty=D("1"), unit_price=D("100"))])
    await _take(env, 250, customer=env["customer_id"])
    flow_before = (await _reports(env))[1]
    await _do(env, held.put_on_account, Source("repairs", TICKET), D("130"), request=_key("a1"))
    await _do(env, held.put_on_account, Source("repairs", TICKET), D("130"), request=_key("a1"))

    assert (await _held(env)).total == D("120")
    assert await _one(env, "SELECT balance FROM customers WHERE id = :c", c=env["customer_id"]) == D("-30")
    assert await _one(env, "SELECT paid_amount FROM sales") == D("100")
    b = await _balances()
    assert b["receivables"] == D("-30") and -b["customer_deposits"] == D("120")
    assert (await _reports(env))[1]["total_in"] == flow_before["total_in"], "the money came in once"
    assert D((await _shift(env))["expected_balance"]) == D("1250")

    paid = await _one(env, "SELECT id FROM customer_payments")
    async with _client() as c:
        r = await c.post(f"/customers/payments/{paid}/reverse", json={"reason": "خطأ"}, headers=env["h"]["accountant"])
    assert r.status_code == 409 and "مدفوعة قبل الفاتورة" in r.json()["detail"], r.text


async def test_his_account_needs_a_customer_record():
    env = await _ws()
    await _take(env, 250, name="منى")
    await _refused(_do(env, held.put_on_account, Source("repairs", TICKET), None, request=_key("a1")), 400, "عميل")
    await _do(env, held.put_on_account, Source("repairs", TICKET), None, request=_key("a1"), customer=env["customer_id"])
    assert await _one(env, "SELECT balance FROM customers WHERE id = :c", c=env["customer_id"]) == D("-250")


# ── The reports agree ──────────────────────────────────────

async def _a_day(env):
    await _take(env, 300)
    await _take(env, 100, press="p2", method="wallet", wallet_id=env["wallet_id"])
    await _back(env, 120)
    wrong = await _take(env, 90, press="p3")
    await _correct(env, wrong.id, amount=D("60"))


async def test_profit_and_cash_say_the_same_with_accounting_on_and_off():
    got = []
    for accounting in (True, False):
        env = await _ws(accounting=accounting)
        await _a_day(env)
        profit, flow = await _reports(env)
        got.append((D(str(profit["net_profit"])), D(str(flow["total_in"])) - D(str(flow["total_out"])),
                    {ln["key"]: (D(str(ln["in"])), D(str(ln["out"]))) for ln in flow["lines"]}))
    assert got[0] == got[1]
    assert got[0][0] == 0 and got[0][1] == D("340")
    assert got[0][2] == {"held_payment": (D("460"), D("0")), "held_back": (D("0"), D("120"))}


async def test_opening_the_books_later_counts_money_held():
    from app.activities.general.modules.accounting.services import opening

    env = await _ws()
    await _take(env, 300)
    await _back(env, 50)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        plan = await opening.plan(s, env["tenant_id"], today())
    mine = [i for i in plan["lines"] if i["section"] == "customer_deposits"]
    assert len(mine) == 1 and D(str(mine[0]["credit"])) == D("250")


async def test_the_books_are_checked_against_what_is_held():
    from app.activities.general.modules.accounting.services import reports

    env = await _ws(accounting=True)
    await _a_day(env)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        check = next(i for i in (await reports.reconciliation(s, env["tenant_id"]))["items"] if i["key"] == "customer_deposits")
    assert check["ok"] and D(str(check["ledger"])) == D("340") == D(str(check["operational"]))


async def test_what_is_held_is_listed_until_it_is_used_or_returned():
    env = await _ws()
    await _take(env, 300, name="منى علي", phone="01012345678")
    await _take(env, 70, record=OTHER)
    await _back(env, record=OTHER)
    async with _client() as c:
        r = await c.get("/sales/held", headers=env["h"]["admin"])
        assert r.status_code == 200, r.text
        body = r.json()
        assert (await c.get("/sales/held", headers=env["h"]["doctor"])).status_code == 403
    assert D(body["total"]) == D("300") and body["count"] == 1
    row = body["items"][0]
    assert (row["module"], row["record"], row["name"], D(row["held"])) == ("repairs", str(TICKET), "منى علي", D("300"))


async def test_a_closed_month_takes_no_money():
    env = await _ws()
    await _take(env, 300)
    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')",
               t=env["tenant_id"], m=current_month())
    await _refused(_take(env, 300, press="p2"), 400, "مغلق")
    await _refused(_back(env), 400, "مغلق")


async def test_every_row_is_its_shops_own():
    env = await _ws()
    await _take(env, 300)
    async with AsyncSessionLocal() as s:
        for table in ("held_payments", "held_uses"):
            assert (await s.execute(text("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname = :n"), {"n": table})).scalar_one()


# ── Whoever takes money has a shift of his own ─────────────

async def test_reception_opens_and_closes_only_its_own_shift():
    from tests.test_reporting import _auth

    env = await _ws()
    desk = await _another_user(env, "shifts:own", "repairs:manage")
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=desk, w=env["warehouse_id"])
    h, wh = _auth(desk, env["tenant_id"]), str(env["warehouse_id"])
    async with _client() as c:
        r = await c.post("/shifts/open", json={"warehouse_id": wh, "initial_amount": "50"}, headers=h)
        assert r.status_code == 200, r.text
        mine = r.json()["id"]
        await _take(env, 300, user=desk)
        assert [s["id"] for s in (await c.get("/shifts", headers=h)).json()] == [mine], "nobody else's"
        assert D((await c.get(f"/shifts/{mine}/summary", headers=h)).json()["expected_balance"]) == D("350")
        theirs = env["shift_id"]
        assert (await c.get(f"/shifts/{theirs}/summary", headers=h)).status_code == 403
        assert (await c.post(f"/shifts/{theirs}/close", json={"closing_balance": "0"}, headers=h)).status_code == 403
        manager = {"closing_balance": "0", "manager_id": str(env["users"]["admin"]), "manager_password": "x"}
        assert (await c.post(f"/shifts/{theirs}/close-with-manager", json=manager, headers=h)).status_code == 403
        assert (await c.post(f"/shifts/{mine}/transactions", json={"type": "expense", "amount": "5"}, headers=h)).status_code == 403
        assert (await c.get("/reports/profit", headers=h)).status_code == 403
        assert (await c.post(f"/shifts/{mine}/close", json={"closing_balance": "350"}, headers=h)).status_code == 200


async def test_the_standard_reception_role_has_it_and_a_changed_one_is_told_about():
    from app.activities.general.modules.pos.migrate import OWN_SHIFT_NOTICE, tell_changed_roles
    from app.platform.permissions.roles import standard_permissions

    assert "shifts:own" in standard_permissions("receptionist") and "shifts" not in standard_permissions("receptionist")
    assert "shifts:own" not in standard_permissions("nurse")

    env = await _ws()
    await _another_user(env, "repairs:manage")
    async with AsyncSessionLocal() as s:
        for _ in range(2):
            await tell_changed_roles(s)
        await s.commit()
    told = await _sql(env, "SELECT DISTINCT body, body_en FROM notifications WHERE type = :t", t=OWN_SHIFT_NOTICE)
    assert len(told) == 1 and "زميل" in told[0].body and "Only open and close their own shift" in told[0].body_en
    grants = await _one(env, "SELECT r.grants FROM sys_roles r WHERE r.tenant_id = :t AND r.grants ? 'repairs:manage'", t=env["tenant_id"])
    assert grants == ["repairs:manage"], "his role stays as it was"
