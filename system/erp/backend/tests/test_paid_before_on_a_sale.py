"""A module's sale uses what was paid before it (sales/services/record.py, held.py), and a return puts it back."""
import asyncio
import uuid
from decimal import Decimal

import pytest

from app.activities.general.modules.contacts.models.party import Customer
from app.activities.general.modules.sales.services import held
from app.activities.general.modules.sales.services.record import AlreadyBilled, Line, Payment, Source, record_sale, undo_sale
from app.platform.auth.models.user import User
from tests.test_accounting_ledger import _balances
from tests.test_money_before_bill import (  # noqa: F401
    OTHER,
    TICKET,
    _another_user,
    _back,
    _close,
    _correct,
    _do,
    _held,
    _key,
    _open_shift,
    _refused,
    _reports,
    _shift,
    _take,
    cleanup_db_connections,
)
from tests.test_ready_finance import _client, _one, _sql, _ws, pytestmark  # noqa: F401
from tests.test_record_sale import _in_shop
from tests.test_reporting import _token

D = Decimal
CASH = [Payment("cash")]


async def _bill(env, price="1000", press="s1", record=TICKET, user=None, commit=True, **kw):
    """The ticket's invoice: one item, which cost the shop 60."""
    kw = {"payments": CASH, "branch": env["warehouse_id"], "request": _key(f"{press}{record}"), **kw}

    async def work(s):
        return (await record_sale(s, user=await s.get(User, user or env["cashier_id"]), source=Source("repairs", record),
                                  lines=[Line(env["product_id"], D("1"), D(price))], **kw)).sale
    return await _in_shop(env, work, commit=commit)


async def _paid(env, sale_id) -> dict:
    return {r.method: r.amount for r in await _sql(env, "SELECT method, amount FROM sale_payments WHERE sale_id = :s", s=sale_id)}


async def _return(env, sale_id, qty=None) -> str:
    async with _client() as c:
        if qty is None:
            r = await c.post(f"/sales/{sale_id}/return", headers=env["h"]["admin"])
        else:
            r = await c.post(f"/sales/{sale_id}/partial-return", headers=env["h"]["admin"],
                             json={"items": [{"product_id": str(env["product_id"]), "qty": qty}]})
    assert r.status_code == 200, r.text
    return r.json()["sale_id"]


async def _admin_shift(env, cash="5000") -> uuid.UUID:
    return await _open_shift(env, env["users"]["admin"], cash)


# ── Using it ───────────────────────────────────────────────

async def test_the_sale_uses_what_was_paid_and_takes_the_rest():
    env = await _ws(accounting=True)
    await _take(env, 300)
    sale = await _bill(env)
    assert sale.net_total == D("1000") and sale.payment_method == "cash"
    assert await _paid(env, sale.id) == {"held": D("300"), "cash": D("700")}
    assert (await _held(env)).total == 0

    shift = await _shift(env)
    assert D(shift["expected_balance"]) == D("2000"), "300 then 700, never 1000 more"
    assert D(shift["sales_total"]) == D("700") and D(shift["wallet_total"]) == 0 and D(shift["held_taken_total"]) == D("300")
    assert {p["method"]: D(str(p["total"])) for p in shift["payment_breakdown"]} == {"held": D("300"), "cash": D("700")}
    b = await _balances()
    assert b.get("customer_deposits", D("0")) == 0 and -b["sales"] == D("1000")
    profit, flow = await _reports(env)
    assert D(str(profit["net_profit"])) == D("940") and D(str(flow["total_in"])) == D("1000")


async def test_the_invoice_on_the_screen_says_what_was_paid_before():
    env = await _ws()
    await _take(env, 300)
    sale = await _bill(env)
    async with _client() as c:
        listed = (await c.get("/sales/page", headers=env["h"]["admin"])).json()["items"]
        one = (await c.get(f"/sales/{sale.id}", headers=env["h"]["admin"])).json()
        rows = (await c.get(f"/shifts/{sale.shift_id}/transactions", headers=env["h"]["admin"])).json()
    assert [D(row["paid_before"]) for row in listed] == [D("300")] and D(str(one["paid_before"])) == D("300")
    assert {row["type"]: bool(row["held_payment_id"]) for row in rows} == {"deposit": True, "sale": False}


async def test_a_visit_paid_before_needs_no_open_shift():
    env = await _ws()
    await _take(env, 1000)
    await _close(env)
    await _refused(_bill(env, price="1100"), 400)
    sale = await _bill(env, payments=None)
    assert await _paid(env, sale.id) == {"held": D("1000")} and sale.shift_id is None and sale.payment_method == "held"


async def test_it_uses_only_what_the_bill_needs():
    env = await _ws()
    await _take(env, 300)
    await _take(env, 200, press="p2")
    sale = await _bill(env, price="350")
    assert await _paid(env, sale.id) == {"held": D("350")}
    h = await _held(env)
    assert h.total == D("150") and [p.left for p in h.payments] == [D("0"), D("150")], "the oldest first"
    await _back(env)
    assert (await _held(env)).total == 0
    assert D((await _shift(env))["expected_balance"]) == D("1350")


async def test_more_than_what_is_left_is_refused():
    env = await _ws()
    await _take(env, 300)
    await _refused(_bill(env, payments=[Payment("cash", D("1000"))]), 400, "الباقي على الفاتورة", "700")
    await _refused(_bill(env, payments=None), 400)
    with pytest.raises(ValueError):
        Payment("held", D("300"))
    assert (await _held(env)).total == D("300")


async def test_the_rest_on_his_account_is_only_the_rest():
    env = await _ws(accounting=True)
    await _take(env, 300, customer=env["customer_id"])
    sale = await _bill(env, payments=[Payment("credit")], customer=env["customer_id"])
    assert sale.is_credit and sale.paid_amount == D("300")
    assert await _one(env, "SELECT balance FROM customers WHERE id = :c", c=env["customer_id"]) == D("700")
    async with _client() as c:
        r = await c.post(f"/customers/{env['customer_id']}/payments", json={"amount": 700, "safe_id": str(env["safe_id"])}, headers=env["h"]["admin"])
        assert r.status_code == 200, r.text
    assert await _one(env, "SELECT paid_amount FROM sales WHERE id = :s", s=sale.id) == D("1000")
    assert (await _balances())["receivables"] == 0


async def test_money_held_for_another_record_of_the_same_customer():
    env = await _ws()
    plan, mine = OTHER, {"customer": env["customer_id"]}
    await _take(env, 500, record=plan, **mine)
    await _take(env, 100, **mine)
    also = {"held_also": [Source("repairs", plan)]}
    stranger = uuid.uuid4()

    async def newcomer(s):
        s.add(Customer(id=stranger, tenant_id=env["tenant_id"], name="غريب"))
    await _in_shop(env, newcomer)
    await _refused(_bill(env, price="400", customer=stranger, **also), 400, "عميل تاني")
    await _refused(_bill(env, price="400", **also), 400, "عميل تاني")

    sale = await _bill(env, price="400", payments=None, **mine, **also)
    assert await _paid(env, sale.id) == {"held": D("400")}
    assert ((await _held(env)).total, (await _held(env, plan)).total) == (0, D("200")), "its own first"
    await _admin_shift(env)
    await _return(env, sale.id)
    assert ((await _held(env)).total, (await _held(env, plan)).total) == (D("100"), D("500")), "each back where it was"


# ── Twice, at once, and failing after ──────────────────────

async def test_the_same_bill_twice_uses_it_once():
    env = await _ws()
    await _take(env, 300)
    got = await asyncio.gather(*(_bill(env) for _ in range(4)))
    assert len({s.id for s in got}) == 1
    assert await _one(env, "SELECT COUNT(*) FROM held_uses") == 1
    assert D((await _shift(env))["expected_balance"]) == D("2000")


async def test_another_device_is_told_the_bill_was_paid_before():
    env = await _ws()
    await _take(env, 300)
    sale = await _bill(env)
    with pytest.raises(AlreadyBilled) as refused:
        await _bill(env, request=uuid.uuid4())
    assert sale.invoice_number in refused.value.detail and "مدفوع قبل كده 300.00" in refused.value.detail and "Paid before 300.00" in refused.value.en
    assert {p.method: p.amount for p in refused.value.payments} == {"held": D("300"), "cash": D("700")}
    assert await _one(env, "SELECT COUNT(*) FROM held_uses") == 1


async def test_a_deposit_taken_while_the_bill_is_made_is_never_lost():
    env = await _ws()
    await asyncio.gather(_take(env, 100), _bill(env), _take(env, 50, press="p2"))
    left = (await _held(env)).total
    used = await _one(env, "SELECT COALESCE(SUM(amount), 0) FROM held_uses")
    assert left + used == D("150")
    assert D((await _shift(env))["expected_balance"]) == D("2000") + left


async def test_giving_back_while_the_bill_is_made_gives_it_once():
    env = await _ws()
    await _take(env, 300)
    got = await asyncio.gather(_back(env, 300), _bill(env), return_exceptions=True)
    assert not isinstance(got[1], Exception)
    assert (await _held(env)).total == 0
    assert D((await _shift(env))["expected_balance"]) == D("2000"), "the shop has the bill's 1000, whoever came first"


async def test_nothing_is_used_when_the_caller_fails_after():
    env = await _ws()
    await _take(env, 300)
    await _bill(env, commit=False)
    assert (await _held(env)).total == D("300") and await _one(env, "SELECT COUNT(*) FROM sales") == 0


async def test_used_money_is_neither_corrected_nor_given_back():
    env = await _ws()
    p = await _take(env, 300)
    await _bill(env)
    await _refused(_correct(env, p.id), 409)
    await _refused(_back(env, 10), 409)


# ── Returning it ───────────────────────────────────────────

async def test_a_return_holds_it_again():
    env = await _ws(accounting=True)
    await _take(env, 300)
    sale = await _bill(env)
    admin = await _admin_shift(env)
    ret = await _return(env, sale.id)
    assert await _paid(env, ret) == {"held": D("300"), "cash": D("700")}
    assert (await _held(env)).total == D("300")
    assert D((await _shift(env, admin))["expected_balance"]) == D("4300"), "only what was paid with the bill leaves the drawer"
    assert -(await _balances())["customer_deposits"] == D("300")

    # The corrected bill uses it again.
    again = await _bill(env, price="900", press="s2")
    assert await _paid(env, again.id) == {"held": D("300"), "cash": D("600")} and (await _held(env)).total == 0
    await _refused(_back(env, 10), 409)


async def test_a_part_return_holds_its_share():
    env = await _ws()
    await _take(env, 300)

    async def work(s):
        return (await record_sale(s, user=await s.get(User, env["cashier_id"]), source=Source("repairs", TICKET), request=uuid.uuid4(),
                                  branch=env["warehouse_id"], payments=CASH, lines=[Line(env["product_id"], D("2"), D("500"))])).sale
    sale = await _in_shop(env, work)
    admin = await _admin_shift(env)
    await _return(env, sale.id, qty=1)
    assert (await _held(env)).total == D("150") and D((await _shift(env, admin))["expected_balance"]) == D("4650")
    await _return(env, sale.id)
    assert (await _held(env)).total == D("300") and D((await _shift(env, admin))["expected_balance"]) == D("4300")


async def test_whoever_made_it_undoes_it_at_once():
    env = await _ws()
    desk = await _another_user(env, "repairs:manage")
    his = await _open_shift(env, desk)
    await _take(env, 300, user=desk)
    await _bill(env, user=desk)
    await _do(env, undo_sale, Source("repairs", TICKET), user=desk, reason="العميل غيّر رأيه", work_started=False)
    assert (await _held(env)).total == D("300") and D((await _shift(env, his))["expected_balance"]) == D("300")
    await _back(env, user=desk)
    assert D((await _shift(env, his))["expected_balance"]) == 0


# ── On paper, and a whole day ──────────────────────────────

async def test_the_papers_say_what_was_paid_before():
    env = await _ws()
    wrong = await _take(env, 500, name="منى علي")
    await _correct(env, wrong.id, amount=D("300"), reason="كتبت 500 بدل 300")
    await _take(env, 40, press="p2", method="wallet", wallet_id=env["wallet_id"], label="باقي العربون")
    sale = await _bill(env)
    await _admin_shift(env)
    await _return(env, sale.id)
    async with _client() as c:
        pages = {}
        for name, path in (("receipt", f"/print/receipt/{sale.id}"), ("english", f"/print/receipt/{sale.id}"),
                           ("a4", f"/print/sale/{sale.id}"), ("shift", f"/print/shift/{env['shift_id']}")):
            r = await c.get(path, params={"token": _token(env["users"]["admin"], env["tenant_id"], scope="print"), **({"lang": "en"} if name == "english" else {})})
            assert r.status_code == 200, f"{name}: {r.text[:300]}"
            pages[name] = r.text
    assert "مدفوع قبل كده" in pages["receipt"] and "Paid before" in pages["english"]
    assert "مدفوع قبل كده" in pages["a4"] and "مدفوع كاش" in pages["a4"]
    for words in ("اتاخد قبل الفاتورة", "عربون صيانة MNT-1", "منى علي", "كتبت 500 بدل 300", "باقي العربون", f"مدفوع قبل كده من {sale.invoice_number}"):
        assert words in pages["shift"], words


async def test_the_receipt_for_a_payment():
    env = await _ws()
    wrong = await _take(env, 500, name="منى علي", phone="01012345678")
    right = await _correct(env, wrong.id, amount=D("300"))
    await _back(env, 100)
    token = {"token": _token(env["users"]["admin"], env["tenant_id"], scope="print")}
    async with _client() as c:
        async def page(payment, lang="ar"):
            r = await c.get(f"/sales/held/{payment.id}/receipt", params={**token, "lang": lang})
            assert r.status_code == 200, r.text
            return r.text
        ar, en, old = await page(right), await page(right, "en"), await page(wrong)
        doctor = await c.get(f"/sales/held/{right.id}/receipt", params={"token": _token(env["users"]["doctor"], env["tenant_id"], scope="print")})
        assert doctor.status_code == 403
        assert (await c.get(f"/sales/held/{uuid.uuid4()}/receipt", params=token)).status_code == 404
    for words in ("إيصال استلام مبلغ", "عربون صيانة ", "MNT-1", "منى علي", "01012345678", "300", "مدفوع كاش", "مش فاتورة", "اترجع للعميل", "100"):
        assert words in ar, words
    assert "Payment receipt" in en and "not an invoice" in en and "Paid in cash" in en
    assert "ملغي" in old and "ملغي" not in ar
    assert not any(tax in ar for tax in ("ضريب", "tax_number", "فاتورة ضريبية"))


async def test_a_day_agrees_with_accounting_on_and_off():
    got = []
    for accounting in (True, False):
        env = await _ws(accounting=accounting)
        await _take(env, 300)
        await _take(env, 100, press="p2", method="wallet", wallet_id=env["wallet_id"])
        await _back(env, 50)
        await _take(env, 200, record=OTHER, customer=env["customer_id"])
        sale = await _bill(env, customer=env["customer_id"], payments=[Payment("cash", D("250")), Payment("credit")],
                           held_also=[Source("repairs", OTHER)])
        assert await _paid(env, sale.id) == {"held": D("550"), "cash": D("250"), "credit": D("200")}
        await _admin_shift(env)
        await _return(env, sale.id)
        await _back(env, press="b9")
        await _do(env, held.put_on_account, Source("repairs", OTHER), None, request=_key("acc"))
        profit, flow = await _reports(env)
        owed = await _one(env, "SELECT balance FROM customers WHERE id = :c", c=env["customer_id"])
        wallet = await _one(env, "SELECT balance FROM payment_wallets WHERE id = :w", w=env["wallet_id"])
        stock = await _one(env, "SELECT qty FROM stock_balances WHERE product_id = :p AND warehouse_id = :w", p=env["product_id"], w=env["warehouse_id"])
        drawer = D((await _shift(env))["expected_balance"])
        got.append((D(str(profit["net_profit"])), D(str(flow["net_cash_flow"])), owed, wallet, stock, drawer))
        if accounting:
            b = await _balances()
            assert b.get("customer_deposits", D("0")) == 0 and b["receivables"] == owed
    assert got[0] == got[1]
    profit, flow, owed, wallet, stock, drawer = got[0]
    # He paid 300, 100, 200 and 250; 50, then 350 and the bill's 250 went back; 200 stayed on his account.
    assert (profit, owed, wallet, stock) == (0, D("-200"), 0, D("50"))
    assert flow == D("200")
