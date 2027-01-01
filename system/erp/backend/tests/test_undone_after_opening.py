"""Something from before the opening entry, undone after it. The entry carried what it had left (money, a debt, stock), so undoing it
has to leave the books too, though it has no entry of its own to reverse. The oracle is the opening's own preview: posted again now,
it would have nothing to add."""
import uuid

import pytest

from tests.test_money_before_bill import _back, _do, _key, _take, Source, TICKET, held
from tests.test_named_accounts import Payment, _bill, undo_sale
from tests.test_opening_advances import _books_on, _opened
from tests.test_own_money import _post
from tests.shortage_steps import call
from tests.test_ready_finance import D, _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_ready_sales_pos_c import _vat
from tests.test_returns_in_a_closed_month import _shop
from app.platform.tenancy import clock

WHY = {"reason": "اتسجلت غلط"}


async def _sold(env, **paid) -> str:
    return (await call(env, "POST", "/sales", json={"warehouse_id": str(env["warehouse_id"]), **paid,
                                                    "items": [{"product_id": str(env["product_id"]), "qty": 2, "unit_price": "100"}]}))["id"]


async def _paid(env, **into) -> str:
    customer = str(env["customer_id"])
    await call(env, "PUT", f"/customers/{customer}/balance", json={"balance": "300"})
    return (await call(env, "POST", f"/customers/{customer}/payments", json={"amount": "100", "warehouse_id": str(env["warehouse_id"]), **into}))["id"]


async def _spent(env, **source) -> str:
    async with _client() as c:
        e = (await c.post("/expenses", headers=env["h"]["admin"], json={"amount": "25", "description": "صيانة"})).json()
        r = await c.post(f"/expenses/{e['id']}/approve", headers=env["h"]["admin"], json={"approved": True, **source})
        assert r.status_code == 200, r.text
    return e["id"]


async def _drawer(env) -> str:
    return str((await _sql(env, "SELECT id FROM shifts WHERE tenant_id = :t AND status = 'open' ORDER BY started_at DESC", t=env["tenant_id"]))[0].id)


async def _row(env, kind: str) -> str:
    shift = await _drawer(env)
    await call(env, "POST", f"/shifts/{shift}/transactions", json={"type": kind, "amount": "40", "note": "شاي"})
    return str((await _sql(env, "SELECT id FROM drawer_transactions WHERE tenant_id = :t AND note = 'شاي'", t=env["tenant_id"]))[0].id)


def credit(env): return _sold(env, payment_method="credit", is_credit=True, customer_id=str(env["customer_id"]))  # noqa: E704
def cash(env): return _sold(env, payment_method="cash")  # noqa: E704
def wallet(env): return _sold(env, payment_method="wallet", wallet_id=str(env["wallet_id"]))  # noqa: E704


async def card(env):
    """Made offline, with no bank account to name: the one added since has none of its money."""
    sale = await _sold(env, payment_method="bank", saved_seconds_ago=0)
    await _sql(env, "INSERT INTO safes (id, tenant_id, name, balance, is_active, safe_type) VALUES (gen_random_uuid(), :t, 'البنك', 500, true, 'bank')", t=env["tenant_id"])
    return sale


async def _bank(env) -> dict:
    """A bank account with 500, named for the money it takes: its balance has it."""
    [row] = await _sql(env, "INSERT INTO safes (id, tenant_id, name, balance, is_active, safe_type) VALUES (gen_random_uuid(), :t, 'بنك مصر', 500, true, 'bank') RETURNING id",
                       t=env["tenant_id"])
    return {"safe_id": row.id}


async def named(env): return await _bill(env, Payment("card", **await _bank(env)), user=env["users"]["admin"])  # noqa: E704
async def before(env): return await _take(env, 100, method="card", **await _bank(env))  # noqa: E704


async def quoted(env) -> str:
    quote = await _post(env, "/sales/quotations", warehouse_id=str(env["warehouse_id"]), customer_id=str(env["customer_id"]),
                        items=[{"product_id": str(env["product_id"]), "qty": 2, "unit_price": "100"}])
    return (await _post(env, f"/sales/{quote['id']}/confirm-quotation", destination="safe", safe_id=str(env["safe_id"])))["id"]


async def split(env):
    await _vat({"tid": env["tenant_id"], **env}, True)
    return await _sold(env, customer_id=str(env["customer_id"]), payments=[{"method": "wallet", "amount": "50", "wallet_id": str(env["wallet_id"])},
                                                                           {"method": "credit", "amount": "150"}])


async def _forget(env, sale, *tables) -> str:
    """As a sale from before these were kept, and as a sample one."""
    for table in tables:
        await _sql(env, f"DELETE FROM {table} WHERE tenant_id = :t AND {'sale_id' if table == 'sale_payments' else 'ref_id'} = :s", t=env["tenant_id"], s=uuid.UUID(sale))
    if "drawer_transactions" in tables:
        await _sql(env, "UPDATE sales SET shift_id = NULL WHERE tenant_id = :t AND id = :s", t=env["tenant_id"], s=uuid.UUID(sale))
    return sale


async def part_cash(env):
    return await _sold(env, customer_id=str(env["customer_id"]), payments=[{"method": "cash", "amount": "50"}, {"method": "credit", "amount": "150"}])


def unsaid(make, *tables):
    async def made(env):
        return await _forget(env, await make(env), "sale_payments", *tables)
    return made


async def no_drawer(env): return await _forget(env, await cash(env), "drawer_transactions")  # noqa: E704


async def _cancel_sale(env, sale): await call(env, "PUT", f"/sales/{sale}/cancel")  # noqa: E704
async def _return(env, sale): await call(env, "POST", f"/sales/{sale}/return")  # noqa: E704
async def _reverse(env, payment): await call(env, "POST", f"/customers/payments/{payment}/reverse", json=WHY)  # noqa: E704
async def _cancel_expense(env, e): await call(env, "POST", f"/expenses/{e}/cancel", json=WHY)  # noqa: E704
async def _cancel_row(env, tx): await call(env, "DELETE", f"/shifts/transactions/{tx}", status=204)  # noqa: E704


async def _reverse_from_safe(env, payment):
    shift = (await _sql(env, "SELECT shift_id FROM customer_payments WHERE id = :p", p=uuid.UUID(payment)))[0].shift_id
    await call(env, "POST", f"/shifts/{shift}/close", json={"closing_balance": "100", "next_day_drawer": "100"})
    await call(env, "POST", f"/customers/payments/{payment}/reverse", json={**WHY, "safe_id": str(env["safe_id"])})


async def _correct(env, payment):
    await _do(env, held.correct_payment, Source("repairs", TICKET), payment.id, reason="غلط", request=_key("c"), amount=D("60"), method="cash")


async def _give_back(env, payment): await _back(env)  # noqa: E704
async def _undo_sale(env, _): await _do(env, undo_sale, Source("repairs", TICKET), user=env["users"]["admin"], reason="اتلغى", work_started=True)  # noqa: E704


CASES = {
    "invoice on credit cancelled": (credit, _cancel_sale), "invoice in cash cancelled": (cash, _cancel_sale), "invoice by wallet cancelled": (wallet, _cancel_sale),
    "invoice by card, no bank account named": (card, _cancel_sale), "invoice with VAT, part of it on credit": (split, _cancel_sale),
    "invoice part in cash and part on credit": (part_cash, _cancel_sale), "invoice returned": (credit, _return),
    "old invoice on credit, how it was paid not kept": (unsaid(credit), _cancel_sale), "old invoice in cash, the same": (unsaid(cash), _cancel_sale),
    "old invoice by wallet, the same": (unsaid(wallet), _cancel_sale), "old invoice in cash, and no drawer has it": (unsaid(cash, "drawer_transactions"), _cancel_sale),
    "invoice in cash no drawer has": (no_drawer, _cancel_sale),
    "customer's payment into a safe": (lambda e: _paid(e, safe_id=str(e["safe_id"])), _reverse),
    "customer's payment into a wallet": (lambda e: _paid(e, wallet_id=str(e["wallet_id"]), method="wallet"), _reverse),
    "customer's payment into an open drawer": (_paid, _reverse), "customer's payment, its drawer closed since": (_paid, _reverse_from_safe),
    "expense from a safe": (lambda e: _spent(e, safe_id=str(e["safe_id"])), _cancel_expense),
    "expense from a drawer": (lambda e: _row(e, "expense"), _cancel_row), "money put in a drawer": (lambda e: _row(e, "deposit"), _cancel_row),
    "money taken from a drawer": (lambda e: _row(e, "withdrawal"), _cancel_row),
    "money before the bill corrected": (lambda e: _take(e, 100), _correct), "money before the bill given back": (lambda e: _take(e, 100), _give_back),
    "invoice into a named safe cancelled": (quoted, _cancel_sale), "invoice by card into a named bank account returned": (named, _undo_sale),
    "money before the bill into a named bank account corrected": (before, _correct), "money before the bill given back from a named bank account": (before, _give_back),
}


async def _missing(env) -> list:
    """What the opening entry would add if it were posted now."""
    seen = await call(env, "GET", "/accounting/opening/preview", "accountant", params={"date": str(clock.today())})
    return [(x["section"], x["operational"], x["ledger"]) for x in seen["lines"] if x["section"] != "equity"]


async def _cancels(env) -> list:
    return await _sql(env, "SELECT id FROM acc_entries WHERE tenant_id = :t AND event = 'cancel'", t=env["tenant_id"])


async def _profit(env):
    return (await _sql(env, """SELECT COALESCE(SUM(l.credit - l.debit), 0) FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id
                                WHERE l.tenant_id = :t AND a.type NOT IN ('asset', 'liability', 'equity')""", t=env["tenant_id"]))[0][0]


@pytest.mark.parametrize("case", CASES)
async def test_undone_after_the_opening_entry_leaves_the_books_too(case):
    make, undo = CASES[case]
    env = await _shop(False)
    made = await make(env)
    await _books_on(env)
    await _opened(env)
    assert await _missing(env) == [], "the opening entry took everything in"
    await undo(env, made)
    assert await _missing(env) == []
    if undo not in (_return, _undo_sale):  # a return is of the day it was made; anything else was never in these books' profit
        assert await _profit(env) == 0


@pytest.mark.parametrize("make", [credit, cash, part_cash, unsaid(credit)], ids=["on credit", "in cash", "part of each", "old, on credit"])
async def test_one_partly_returned_before_is_not_cancelled_and_its_rest_returned_leaves_the_books_right(make):
    env = await _shop(False)
    sale = await make(env)
    await call(env, "POST", f"/sales/{sale}/partial-return", json={"items": [{"product_id": str(env["product_id"]), "qty": 1}]})
    await _books_on(env)
    await _opened(env)
    assert await _missing(env) == []
    await call(env, "PUT", f"/sales/{sale}/cancel", status=400)
    assert await _missing(env) == [] and await _cancels(env) == []
    await _return(env, sale)
    assert await _missing(env) == []


async def _late_sale(env) -> tuple:
    """Made without a connection before the opening entry, and it arrives now."""
    sale = await _sold(env, payment_method="cash")
    await _sql(env, "UPDATE sales SET created_at = created_at - interval '1 day' WHERE tenant_id = :t AND id = :s", t=env["tenant_id"], s=uuid.UUID(sale))
    return _cancel_sale, sale


async def _late_expense(env) -> tuple:
    """Written before the opening entry, and approved now."""
    expense = await _spent(env, safe_id=str(env["safe_id"]))
    await _sql(env, "UPDATE expenses SET created_at = created_at - interval '1 day' WHERE tenant_id = :t AND id = :e", t=env["tenant_id"], e=uuid.UUID(expense))
    return _cancel_expense, expense


@pytest.mark.parametrize("late", [_late_sale, _late_expense])
async def test_what_reached_the_shop_after_the_opening_entry_while_the_books_were_off_was_never_in_it(late):
    env = await _shop(False)
    await _books_on(env)
    await _opened(env)
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'accounting' WHERE id = :t", t=env["tenant_id"])
    undo, made = await late(env)
    await _books_on(env)
    await undo(env, made)
    assert await _cancels(env) == [] and await _missing(env) == [] and await _profit(env) == 0


@pytest.mark.parametrize("case", ["invoice in cash cancelled", "customer's payment into a safe", "expense from a drawer"])
async def test_undone_before_the_opening_entry_is_simply_not_in_it(case):
    make, undo = CASES[case]
    env = await _shop(False)
    made = await make(env)
    await _books_on(env)
    await undo(env, made)
    assert await _cancels(env) == []
    await _opened(env)
    assert await _missing(env) == []


@pytest.mark.parametrize("case", ["invoice by wallet cancelled", "customer's payment into an open drawer", "expense from a safe", "money put in a drawer",
                                  "money before the bill corrected", "money before the bill into a named bank account corrected"])
async def test_what_the_books_have_an_entry_for_is_reversed_as_before(case):
    make, undo = CASES[case]
    env = await _shop(False)
    await _books_on(env)
    await _opened(env)
    await undo(env, await make(env))
    assert await _cancels(env) == [] and await _profit(env) == 0
