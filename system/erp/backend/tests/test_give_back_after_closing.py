"""A customer's payment is given back after the shift that took it was closed: today, out of a safe or an open drawer, by who
has `finance`. The closed shift was counted with the money in it, so its figures stay. The statement offered nothing at all."""
import json
import uuid
from datetime import timedelta
from decimal import Decimal as D


from app.platform.tenancy import clock
from tests.test_accounting_ledger import _balances
from tests.test_cancel_a_drawer_payment import BOTH, WHY, _line, _owing, _paid, _shift
from tests.test_ready_finance import _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _call, _reports

FIGURES = "SELECT expected_balance, closing_balance, difference, next_day_drawer, pay_to_settle, status::text FROM shifts WHERE id = :s"


async def _closed(accounting: bool = False, **into) -> tuple[dict, str, str, uuid.UUID]:
    """He owed 300 and paid 100 into a drawer that was then counted and closed: (shop, customer, payment, shift)."""
    env, customer = await _owing(accounting)
    shift = await _shift(env)
    payment = await _paid(env, customer, **into)
    assert (await _call(env, "POST", f"/shifts/{shift}/close", json={"closing_balance": "100"})).status_code == 200
    return env, customer, payment, shift


async def _open(env, amount: str) -> str:
    r = await _call(env, "POST", "/shifts/open", json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": amount})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


async def _owes(env, customer: str) -> D:
    return (await _sql(env, "SELECT balance FROM customers WHERE id = :c", c=uuid.UUID(customer)))[0].balance


async def _safe(env) -> D:
    return (await _sql(env, "SELECT balance FROM safes WHERE id = :s", s=env["safe_id"]))[0].balance


async def _today(env) -> tuple:
    r = await _reports(env, clock.today(), clock.today())
    return D(str(r["/reports/profit"]["net_profit"])), D(str(r["/reports/cash-flow"]["net_cash_flow"]))


async def _back(env, payment: str, who: str = "admin", **source):
    async with _client() as c:
        return await c.post(f"/customers/payments/{payment}/reverse", headers=env["h"][who], json={**WHY, **source})


@BOTH
async def test_out_of_a_safe(accounting):
    env, customer, payment, shift = await _closed(accounting)
    figures, held, (profit, cash) = await _sql(env, FIGURES, s=shift), await _safe(env), await _today(env)
    books = await _balances() if accounting else {}
    line = await _line(env, customer, payment)
    assert (line["can_reverse"], line["in_drawer"], line["shift_closed"]) == (True, True, True)

    r = await _back(env, payment, safe_id=str(env["safe_id"]))
    assert r.status_code == 200, r.text
    assert (r.json()["amount"], r.json()["reverses_id"], r.json()["safe_id"], r.json()["shift_id"]) == (-100.0, payment, str(env["safe_id"]), None)
    assert WHY["reason"] in r.json()["note"]
    assert (await _owes(env, customer), await _safe(env)) == (D(300), held - 100)
    assert await _sql(env, FIGURES, s=shift) == figures, "the closed shift was counted with the money in it"
    assert await _today(env) == (profit, cash - 100), "money given back is no expense"
    if accounting:
        now = await _balances()
        moved = {k: now.get(k, D(0)) - books.get(k, D(0)) for k in {*now, *books} if now.get(k, D(0)) != books.get(k, D(0))}
        assert sorted(moved.values()) == [D(-100), D(100)] and moved["receivables"] == 100

    assert (await _line(env, customer, payment))["can_reverse"] is False
    said = await _sql(env, "SELECT details FROM audit_log WHERE tenant_id = :t AND entity_type = 'customer_payment' AND action_type = 'reverse'", t=env["tenant_id"])
    assert [json.loads(x.details)["reason"] for x in said] == [WHY["reason"]]
    assert (await _back(env, payment, safe_id=str(env["safe_id"]))).status_code == 409
    assert await _safe(env) == held - 100, "once"


@BOTH
async def test_out_of_an_open_drawer(accounting):
    env, customer, payment, closed = await _closed(accounting)
    figures = await _sql(env, FIGURES, s=closed)
    drawer = await _open(env, "150")
    before = await _today(env)
    r = await _back(env, payment, shift_id=drawer)
    assert r.status_code == 200, r.text
    assert (r.json()["shift_id"], r.json()["safe_id"]) == (drawer, None)
    summary = (await _call(env, "GET", f"/shifts/{drawer}/summary")).json()
    assert D(str(summary["expected_balance"])) == 50
    assert await _owes(env, customer) == 300
    assert await _sql(env, FIGURES, s=closed) == figures
    assert await _today(env) == (before[0], before[1] - 100)

    # The drawer's row belongs to the statement: cancelled alone, his debt would stay up with the money back in the drawer.
    row = (await _sql(env, "SELECT id, type::text AS type, note FROM drawer_transactions WHERE shift_id = :s", s=uuid.UUID(drawer)))[0]
    assert row.type == "withdrawal" and WHY["reason"] in row.note
    r = await _call(env, "DELETE", f"/shifts/transactions/{row.id}")
    assert r.status_code == 400 and "دفعة جديدة" in r.json()["detail"]
    assert await _owes(env, customer) == 300


async def test_who_gives_it_back_and_from_where():
    env, customer, payment, closed = await _closed()
    safe, drawer = str(env["safe_id"]), await _open(env, "50")
    await _sql(env, "UPDATE user_role_assignments SET role_id = (SELECT id FROM sys_roles WHERE code = 'manager' AND tenant_id IS NULL) "
                    "WHERE tenant_id = :t AND user_id = :u", t=env["tenant_id"], u=env["users"]["boss"])
    async with _client() as c:
        async def offered(who: str) -> bool:
            items = (await c.get(f"/customers/{customer}/ledger", headers=env["h"][who])).json()["items"]
            return next(x["can_reverse"] for x in items if x["id"] == payment)
        assert {w: await offered(w) for w in ("cashier", "accountant", "admin")} == {"cashier": False, "accountant": True, "admin": True}
        ways = await c.get("/customers/payments/give-back-from", headers=env["h"]["accountant"])
        assert ways.status_code == 200, ways.text
        assert safe in [s["id"] for s in ways.json()["safes"]]
        assert {d["id"]: D(str(d["cash"])) for d in ways.json()["drawers"]}[drawer] == 50
        assert str(closed) not in [d["id"] for d in ways.json()["drawers"]]
        assert (await c.get("/customers/payments/give-back-from", headers=env["h"]["cashier"])).status_code == 403

    assert (await _back(env, payment, "cashier", safe_id=safe)).status_code == 403
    nothing = await _back(env, payment)
    assert nothing.status_code == 409 and "اختار" in nothing.json()["detail"], "it says what to choose"
    assert (await _back(env, payment, safe_id=safe, shift_id=drawer)).status_code == 400, "one place"
    short = await _back(env, payment, shift_id=drawer)
    assert short.status_code == 400 and "50.00" in short.json()["detail"]
    assert (await _back(env, payment, shift_id=str(closed))).status_code == 400, "a closed drawer gives nothing"
    assert (await _back(env, payment, shift_id=str(uuid.uuid4()))).status_code == 404
    assert await _owes(env, customer) == 200, "nothing moved"
    assert (await _back(env, payment, "accountant", safe_id=safe)).status_code == 200


async def test_a_safe_that_has_less_follows_the_shops_setting():
    env, customer, payment, _ = await _closed()
    await _sql(env, "UPDATE safes SET balance = 40 WHERE id = :s", s=env["safe_id"])
    r = await _back(env, payment, safe_id=str(env["safe_id"]))
    assert r.status_code == 400 and "رصيد الخزنة غير كافٍ" in r.json()["detail"]
    assert (await _owes(env, customer), await _safe(env)) == (D(200), D(40))
    await _sql(env, "INSERT INTO store_settings (key, value) VALUES ('mod_settings_finance', :v) "
                    "ON CONFLICT (tenant_id, key) DO UPDATE SET value = EXCLUDED.value", v=json.dumps({"strict_safe_balance": False}))
    assert (await _back(env, payment, safe_id=str(env["safe_id"]))).status_code == 200
    assert (await _owes(env, customer), await _safe(env)) == (D(300), D(-60))


async def test_while_the_shift_is_open_it_leaves_its_own_drawer():
    env, customer = await _owing()
    held, payment = await _safe(env), await _paid(env, customer)
    r = await _back(env, payment, safe_id=str(env["safe_id"]))
    assert r.status_code == 409 and "مفتوحة" in r.json()["detail"]
    into_safe = await _paid(env, customer, safe_id=str(env["safe_id"]))
    assert (await _back(env, into_safe, shift_id=str(await _shift(env)))).status_code == 400, "a safe's goes back out of it"
    assert await _safe(env) == held + 100


async def test_one_taken_by_wallet_goes_back_from_it():
    env, customer = await _owing()
    wallet = "SELECT balance FROM payment_wallets WHERE id = :w"
    held, shift = (await _sql(env, wallet, w=env["wallet_id"]))[0].balance, await _shift(env)
    assert (await _call(env, "POST", f"/shifts/{shift}/transactions", json={
        "type": "deposit", "amount": 100, "payment_method": "wallet", "wallet_id": str(env["wallet_id"]), "customer_id": customer})).status_code == 200
    payment = str((await _sql(env, "SELECT id FROM customer_payments WHERE tenant_id = :t", t=env["tenant_id"]))[0].id)
    assert (await _call(env, "POST", f"/shifts/{shift}/close", json={"closing_balance": "0"})).status_code == 200
    assert (await _back(env, payment)).status_code == 200
    assert (await _sql(env, wallet, w=env["wallet_id"]))[0].balance == held
    assert await _owes(env, customer) == 300


async def test_the_month_it_was_paid_in_stays_closed():
    env, customer, payment, shift = await _closed()
    last = clock.today().replace(day=1) - timedelta(days=1)
    at = clock.day_start(last) + timedelta(hours=12)
    await _sql(env, "UPDATE customer_payments SET created_at = :at WHERE tenant_id = :t AND id = :p", t=env["tenant_id"], at=at, p=uuid.UUID(payment))
    await _sql(env, "UPDATE drawer_transactions SET created_at = :at WHERE tenant_id = :t AND shift_id = :s", t=env["tenant_id"], at=at, s=shift)
    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')", t=env["tenant_id"], m=f"{last:%Y-%m}")
    then = await _reports(env, last.replace(day=1), last)
    assert (await _back(env, payment, safe_id=str(env["safe_id"]))).status_code == 200
    assert await _reports(env, last.replace(day=1), last) == then
    assert await _owes(env, customer) == 300
