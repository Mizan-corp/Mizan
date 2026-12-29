"""A customer's payment into a drawer is cancelled from his statement while its shift is open, with a reason, by who approves
at the counter. It was offered only for a safe's or a wallet's, and the refusal sent to another screen."""
import json
import uuid

import pytest

from app.platform.tenancy import clock
from tests.test_ready_finance import _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _call, _reports, _shop

BOTH = pytest.mark.parametrize("accounting", [True, False])
WHY = {"reason": "اتسجلت على العميل الغلط"}


async def _owing(accounting: bool = False) -> tuple[dict, str]:
    """A shop with an open shift, and a customer who owes 300."""
    env = await _shop(accounting)
    customer = str(env["customer_id"])
    assert (await _call(env, "PUT", f"/customers/{customer}/balance", json={"balance": "300"})).status_code == 200
    return env, customer


async def _shift(env) -> uuid.UUID:
    """The admin's, opened last."""
    return (await _sql(env, "SELECT id FROM shifts WHERE tenant_id = :t AND status = 'open' ORDER BY started_at DESC", t=env["tenant_id"]))[0].id


async def _paid(env, customer: str, **into) -> str:
    r = await _call(env, "POST", f"/customers/{customer}/payments", json={"amount": "100", "warehouse_id": str(env["warehouse_id"]), **into})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _line(env, customer: str, payment: str) -> dict:
    items = (await _call(env, "GET", f"/customers/{customer}/ledger")).json()["items"]
    return next(x for x in items if x["id"] == payment)


async def _state(env, customer: str) -> tuple:
    """What he owes, what the drawer should hold, and the shop's profit and cash of today."""
    shift = await _shift(env)
    balance = (await _sql(env, "SELECT balance FROM customers WHERE tenant_id = :t AND id = :c", t=env["tenant_id"], c=uuid.UUID(customer)))[0].balance
    summary = (await _call(env, "GET", f"/shifts/{shift}/summary")).json()
    reports = await _reports(env, clock.today(), clock.today())
    return balance, summary["expected_balance"], reports["/reports/profit"]["net_profit"], reports["/reports/cash-flow"]["net_cash_flow"]


@BOTH
async def test_a_drawer_payment_is_cancelled_while_its_shift_is_open(accounting):
    env, customer = await _owing(accounting)
    before = await _state(env, customer)
    payment = await _paid(env, customer)
    assert await _state(env, customer) != before
    line = await _line(env, customer, payment)
    assert (line["can_reverse"], line["in_drawer"]) == (True, True)

    assert (await _call(env, "POST", f"/customers/payments/{payment}/reverse", json={})).status_code == 422, "a reason is needed"
    r = await _call(env, "POST", f"/customers/payments/{payment}/reverse", json=WHY)
    assert r.status_code == 200, r.text
    assert (r.json()["amount"], r.json()["reverses_id"]) == (-100.0, payment)
    assert WHY["reason"] in r.json()["note"]
    assert await _state(env, customer) == before

    assert (await _line(env, customer, payment))["can_reverse"] is False
    assert (await _line(env, customer, r.json()["id"]))["type"] == "payment_reversal"
    said = await _sql(env, "SELECT details FROM audit_log WHERE tenant_id = :t AND action_type = 'cancel_drawer_tx'", t=env["tenant_id"])
    assert [json.loads(x.details)["reason"] for x in said] == [WHY["reason"]]
    assert (await _call(env, "POST", f"/customers/payments/{payment}/reverse", json=WHY)).status_code in (400, 409)
    assert await _state(env, customer) == before, "once"


async def test_one_taken_in_the_shift_by_wallet_leaves_the_wallet():
    env, customer = await _owing()
    wallet = "SELECT balance FROM payment_wallets WHERE tenant_id = :t AND id = :w"
    held = (await _sql(env, wallet, t=env["tenant_id"], w=env["wallet_id"]))[0].balance
    shift = await _shift(env)
    r = await _call(env, "POST", f"/shifts/{shift}/transactions", json={
        "type": "deposit", "amount": 100, "payment_method": "wallet", "wallet_id": str(env["wallet_id"]), "customer_id": customer})
    assert r.status_code == 200, r.text
    payment = str((await _sql(env, "SELECT id FROM customer_payments WHERE tenant_id = :t", t=env["tenant_id"]))[0].id)
    assert (await _sql(env, wallet, t=env["tenant_id"], w=env["wallet_id"]))[0].balance == held + 100
    assert (await _call(env, "POST", f"/customers/payments/{payment}/reverse", json=WHY)).status_code == 200
    assert (await _sql(env, wallet, t=env["tenant_id"], w=env["wallet_id"]))[0].balance == held


async def test_who_cancels_it():
    """A drawer's: who approves at the counter, as on the shift screen. A safe's: `finance`, as before."""
    env, customer = await _owing()
    drawer, safe = await _paid(env, customer), await _paid(env, customer, safe_id=str(env["safe_id"]))
    line = await _line(env, customer, safe)
    assert (line["can_reverse"], line["in_drawer"]) == (True, False)
    await _sql(env, "UPDATE user_role_assignments SET role_id = (SELECT id FROM sys_roles WHERE code = 'manager' AND tenant_id IS NULL) "
                    "WHERE tenant_id = :t AND user_id = :u", t=env["tenant_id"], u=env["users"]["boss"])
    async with _client() as c:
        async def by(who: str, payment: str) -> int:
            return (await c.post(f"/customers/payments/{payment}/reverse", headers=env["h"][who], json=WHY)).status_code
        async def offered(who: str) -> dict:
            items = (await c.get(f"/customers/{customer}/ledger", headers=env["h"][who])).json()["items"]
            return {x["in_drawer"]: x["can_reverse"] for x in items if x["type"] == "payment"}
        assert await offered("cashier") == {True: False, False: False}
        assert await offered("accountant") == {True: False, False: True}
        assert (await offered("boss"))[True] is True
        assert [await by("cashier", drawer), await by("cashier", safe)] == [403, 403]
        assert await by("accountant", drawer) == 403, "finance alone doesn't open a drawer"
        assert await by("boss", drawer) == 200
        assert await by("accountant", safe) == 200


async def test_the_shift_screen_still_cancels_it_without_one():
    env, customer = await _owing()
    before = await _state(env, customer)
    payment = await _paid(env, customer)
    tx = (await _sql(env, "SELECT id FROM drawer_transactions WHERE tenant_id = :t AND customer_payment_id = :p", t=env["tenant_id"], p=uuid.UUID(payment)))[0].id
    assert (await _call(env, "DELETE", f"/shifts/transactions/{tx}")).status_code == 204
    assert await _state(env, customer) == before
