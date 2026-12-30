"""A payment settles invoices, so every screen says the same about what a customer owes.

Money taken from a customer without naming an invoice lowered his balance and no invoice: Customers
said he owed 150, Sales said 300, and a shop chasing its debts asked for money it already had.
Now it settles his oldest debts first, what is left stays as his credit, and undoing any of it
(contacts/settlements.py, customer_settlements) gives back exactly what it settled.
"""
import asyncio
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.activities.general.modules.sales.schemas import SaleItemCreate
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import current_tenant_id
from tests.test_ready_finance import _client, _one, _sale, _sql, _ws, pytestmark  # noqa: F401

D = Decimal


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _credit(env, price, qty="1", **kw):
    """A sale to the workspace's customer on credit, at that price."""
    await _sql(env, "UPDATE products SET retail_price = :p WHERE id = :id", p=D(price), id=env["product_id"])
    return await _sale(env, customer_id=env["customer_id"], is_credit=True,
                       items=[SaleItemCreate(product_id=env["product_id"], qty=D(qty), unit_price=D(price))], **kw)


async def _pay(env, amount, *, into_drawer=False, **kw):
    """Money taken on the Customers screen: into the safe, or into the cashier's open drawer."""
    body = {"amount": str(amount), **({"warehouse_id": str(env["warehouse_id"])} if into_drawer else {"safe_id": str(env["safe_id"])}), **kw}
    async with _client() as c:
        return await c.post(f"/customers/{env['customer_id']}/payments", json=body, headers=env["h"]["cashier"])


async def _reverse(env, payment_id):
    async with _client() as c:
        r = await c.post(f"/customers/payments/{payment_id}/reverse", json={"reason": "خطأ في التحصيل"},
                         headers=env["h"]["accountant"])
    assert r.status_code == 200, r.text


async def _due(env, *sales) -> list[Decimal]:
    """What each invoice's own page says is still owed on it."""
    out = []
    async with _client() as c:
        for s in sales:
            r = await c.get(f"/sales/{s.id}", headers=env["h"]["admin"])
            assert r.status_code == 200, r.text
            out.append(D(str(r.json()["remaining"])))
    return out


async def _owed_everywhere(env) -> dict[str, Decimal]:
    """What the customer owes, in every place that says it."""
    h = env["h"]["admin"]
    async with _client() as c:
        async def get(path):
            r = await c.get(path, headers=h)
            assert r.status_code == 200, f"{path}: {r.text}"
            return r.json()
        overview = await get("/admin/overview")
        return {
            "sales": D((await get("/sales/summary"))["outstanding"]),
            "customers": D(str((await get("/customers/summary"))["total_due"])),
            "statement": max(D(str((await get(f"/customers/{env['customer_id']}/account"))["balance_due"])), D("0")),
            "ages": D((await get("/reports/aging"))["customers"]["totals"]["total"]),
            "overview": sum((D(x["balance_due"]) for x in overview["customer_debts"]), D("0")),
        }


async def _agree(env, amount):
    got = await _owed_everywhere(env)
    assert got == dict.fromkeys(got, D(amount))
    assert await _one(env, "SELECT COALESCE(SUM(l.debit - l.credit), 0) FROM acc_lines l JOIN acc_accounts a "
                           "ON a.id = l.account_id WHERE a.role = 'receivables' AND l.party_id = :c",
                      c=env["customer_id"]) == await _balance(env)


async def _balance(env) -> Decimal:
    return await _one(env, "SELECT balance FROM customers WHERE id = :c", c=env["customer_id"])


async def _snapshot(env) -> tuple:
    """Everything that says what is owed, invoice by invoice, to compare before and after an undo."""
    sales = await _sql(env, "SELECT invoice_number, paid_amount, returns_total FROM sales WHERE status = 'confirmed' ORDER BY invoice_number")
    pairs = await _sql(env, "SELECT payment_id, sale_id, from_adjustment_id, to_adjustment_id, SUM(amount) AS amount FROM customer_settlements "
                            "GROUP BY 1, 2, 3, 4 HAVING SUM(amount) <> 0 ORDER BY 1, 2, 3, 4")
    return await _balance(env), [tuple(r) for r in sales], [tuple(r) for r in pairs]


async def _rows(env, what) -> list:
    async with AsyncSessionLocal() as s:
        return (await s.execute(text(f"SELECT {what} WHERE tenant_id = :t ORDER BY id"), {"t": env["tenant_id"]})).all()


async def _as_before_settlements(env) -> None:
    """The workspace as it was before v195: a chosen invoice was paid, money on account settled nothing, and
    cash given back still counted as paid."""
    await _sql(env, "DELETE FROM customer_settlements WHERE tenant_id = :t", t=env["tenant_id"])
    await _sql(env, """
        UPDATE sales s SET paid_amount =
            COALESCE((SELECT SUM(amount) FROM sale_payments WHERE sale_id = s.id AND method <> 'credit'), 0)
            + COALESCE((SELECT SUM(amount) FROM customer_payments p WHERE sale_id = s.id AND amount > 0
                        AND NOT EXISTS (SELECT 1 FROM customer_payments v WHERE v.reverses_id = p.id)), 0)
        WHERE tenant_id = :t AND is_credit AND status = 'confirmed'""", t=env["tenant_id"])


async def _migrate_twice(env) -> None:
    """Run v196, then again: no customer's balance moves, and the second run changes nothing at all."""
    from app.activities.general.modules.contacts.migrate import settle_what_was_paid

    async def migrate():
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as s:  # as app/db/migrate.py runs it
            await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await settle_what_was_paid(s)
            await s.commit()
        current_tenant_id.set(env["tenant_id"])

    touched = ("id, balance FROM customers", "id, paid_amount, last_paid_at FROM sales", "* FROM customer_settlements")
    before = await _rows(env, touched[0])
    await migrate()
    assert await _rows(env, touched[0]) == before
    once = [await _rows(env, w) for w in touched]
    await migrate()
    assert [await _rows(env, w) for w in touched] == once


# ── The rule ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("into_drawer", [False, True])
async def test_money_taken_without_an_invoice_settles_the_oldest_invoices_first(into_drawer):
    env = await _ws(accounting=True)
    await _sql(env, "UPDATE shifts SET cashier_id = :u WHERE id = :s", u=env["users"]["cashier"], s=env["shift_id"])
    env["cashier_id"] = env["users"]["cashier"]
    first, second = await _credit(env, "100"), await _credit(env, "200")
    await _agree(env, "300")
    r = await _pay(env, "150", into_drawer=into_drawer)
    assert r.status_code == 200, r.text
    assert await _due(env, first, second) == [D("0"), D("150")]
    await _agree(env, "150")
    # The receipt says what it settled, and so does the statement.
    settled = [{"invoice": first.invoice_number, "kind": "invoice", "amount": 100.0}, {"invoice": second.invoice_number, "kind": "invoice", "amount": 50.0}]
    assert (r.json()["settled"], r.json()["left"]) == (settled, 0.0)
    async with _client() as c:
        lines = (await c.get(f"/customers/{env['customer_id']}/ledger", headers=env["h"]["cashier"])).json()["items"]
    assert [x["remaining"] for x in lines] == [0.0, 150.0, None]
    assert (lines[2]["settled"], lines[2]["left"]) == (settled, 0.0)


async def test_money_collected_from_the_shift_screen_settles_them_too():
    from app.activities.general.modules.pos import service as pos

    env = await _ws(accounting=True)
    first, second = await _credit(env, "100"), await _credit(env, "200")
    async with AsyncSessionLocal() as s:
        dt = await pos.add_transaction(s, env["shift_id"], "deposit", D("120"), env["cashier_id"], "تحصيل",
                                              customer_id=env["customer_id"])
        tx = dt.id
    assert await _due(env, first, second) == [D("0"), D("180")]
    await _agree(env, "180")
    async with AsyncSessionLocal() as s:
        await pos.delete_drawer_transaction(s, tx, env["cashier_id"])
    assert await _due(env, first, second) == [D("100"), D("200")]
    await _agree(env, "300")


async def test_what_is_left_over_is_his_credit_and_his_next_credit_sale_uses_it():
    env = await _ws(accounting=True)
    old = await _credit(env, "100")
    r = await _pay(env, "250")
    assert r.json()["settled"] == [{"invoice": old.invoice_number, "kind": "invoice", "amount": 100.0}] and r.json()["left"] == 150.0
    assert await _balance(env) == D("-150")
    await _agree(env, "0")
    small = await _credit(env, "60")
    assert small.paid_amount == D("60")  # the sale's own answer says it, not only the next read
    assert await _due(env, small) == [D("0")]
    big = await _credit(env, "200")      # 90 of his credit is left for it
    assert await _due(env, small, big) == [D("0"), D("110")]
    await _agree(env, "110")


async def test_his_credit_makes_room_under_the_credit_limit():
    from app.core.exceptions import BusinessError

    env = await _ws(accounting=True)
    await _sql(env, "UPDATE customers SET credit_limit = 100 WHERE id = :c", c=env["customer_id"])
    await _pay(env, "50")
    await _credit(env, "150")            # 50 of his own money, 100 on the limit
    await _agree(env, "100")
    with pytest.raises(BusinessError):
        await _credit(env, "1")
    await _pay(env, "30")
    await _credit(env, "30")
    await _agree(env, "100")


async def test_the_cashier_may_choose_an_invoice():
    env = await _ws(accounting=True)
    first, second = await _credit(env, "100"), await _credit(env, "200")
    async with _client() as c:
        listed = (await c.get(f"/customers/{env['customer_id']}/open-invoices", headers=env["h"]["cashier"])).json()
    assert [(x["id"], x["invoice_number"], D(x["total"]), D(x["due"])) for x in listed] == [
        (str(first.id), first.invoice_number, D("100"), D("100")), (str(second.id), second.invoice_number, D("200"), D("200"))]
    assert (await _pay(env, "201", sale_id=str(second.id))).status_code == 409
    r = await _pay(env, "120", sale_id=str(second.id))
    assert r.json()["settled"] == [{"invoice": second.invoice_number, "kind": "invoice", "amount": 120.0}]
    assert await _due(env, first, second) == [D("100"), D("80")]
    await _agree(env, "180")
    await _pay(env, "130")               # and without one, the oldest again
    assert await _due(env, first, second) == [D("0"), D("50")]


async def test_what_he_owed_before_mizan_is_his_oldest_debt():
    env = await _ws(accounting=True)
    async with _client() as c:
        assert (await c.put(f"/customers/{env['customer_id']}/balance", json={"balance": "80"},
                            headers=env["h"]["accountant"])).status_code == 200
    invoice = await _credit(env, "100")
    r = await _pay(env, "50")
    assert r.json()["settled"] == [{"invoice": None, "kind": "opening", "amount": 50.0}]
    assert await _due(env, invoice) == [D("100")]
    r = await _pay(env, "50")
    assert r.json()["settled"] == [{"invoice": None, "kind": "opening", "amount": 30.0}, {"invoice": invoice.invoice_number, "kind": "invoice", "amount": 20.0}]
    assert await _due(env, invoice) == [D("80")]
    await _agree(env, "80")
    async with _client() as c:           # a write-off settles what he owes as money does
        assert (await c.put(f"/customers/{env['customer_id']}/balance", json={"balance": "10"},
                            headers=env["h"]["accountant"])).status_code == 200
    assert await _due(env, invoice) == [D("10")]
    await _agree(env, "10")
    async with _client() as c:           # and an amount added to his account later is a correction, by its own name
        assert (await c.put(f"/customers/{env['customer_id']}/balance", json={"balance": "25"},
                            headers=env["h"]["accountant"])).status_code == 200
    assert (await _pay(env, "25")).json()["settled"] == [
        {"invoice": invoice.invoice_number, "kind": "invoice", "amount": 10.0}, {"invoice": None, "kind": "adjustment", "amount": 15.0}]


# ── Undoing ──────────────────────────────────────────────────────────────────────────────────

async def test_voiding_a_payment_gives_back_exactly_what_it_settled():
    env = await _ws(accounting=True)
    first, second = await _credit(env, "100"), await _credit(env, "200")
    await _pay(env, "30")
    before = await _snapshot(env)
    paid = (await _pay(env, "150")).json()
    later = (await _pay(env, "20")).json()
    assert await _due(env, first, second) == [D("0"), D("100")]
    await _reverse(env, paid["id"])
    assert await _due(env, first, second) == [D("70"), D("180")]  # the later payment stays on what it settled
    await _agree(env, "250")
    await _reverse(env, later["id"])
    assert await _snapshot(env) == before


async def test_voiding_a_payment_whose_credit_was_used_reopens_the_sale_that_used_it():
    env = await _ws(accounting=True)
    paid = (await _pay(env, "100")).json()
    sale = await _credit(env, "80")
    assert await _due(env, sale) == [D("0")]
    await _reverse(env, paid["id"])
    assert await _due(env, sale) == [D("80")]
    await _agree(env, "80")


async def test_returning_an_invoice_moves_what_it_was_paid_to_the_next_one():
    from app.activities.general.modules.sales.services import sales as sales_service

    env = await _ws(accounting=True)
    first = await _credit(env, "25", "4")
    second = await _credit(env, "60")
    await _pay(env, "90")
    assert await _due(env, first, second) == [D("10"), D("60")]
    async with AsyncSessionLocal() as s:  # 50 of the first come back: 40 too much was paid on it
        await sales_service.partial_return_sale(s, first.id, {"items": [{"product_id": str(env["product_id"]), "qty": "2"}]},
                                                env["cashier_id"])
    assert await _due(env, first, second) == [D("0"), D("20")]
    await _agree(env, "20")
    async with AsyncSessionLocal() as s:
        await sales_service.return_sale(s, first.id, env["cashier_id"])
    assert await _due(env, first, second) == [D("0"), D("0")]
    assert await _balance(env) == D("-30")
    await _agree(env, "0")
    assert await _due(env, await _credit(env, "40")) == [D("10")]


async def test_cancelling_an_invoice_moves_what_it_was_paid_to_the_next_one():
    from app.activities.general.modules.sales.services import sales as sales_service

    env = await _ws(accounting=True)
    first, second = await _credit(env, "100"), await _credit(env, "60")
    r = await _pay(env, "100", sale_id=str(first.id))
    async with AsyncSessionLocal() as s:
        cancelled = await sales_service.cancel_sale(s, first.id, env["cashier_id"])
        assert cancelled.paid_amount == D("0")
    assert await _due(env, second) == [D("0")]
    assert await _balance(env) == D("-40")
    await _agree(env, "0")
    await _reverse(env, r.json()["id"])  # the money was moved, so voiding takes it from where it is now
    assert await _due(env, second) == [D("60")]
    await _agree(env, "60")


async def test_a_sale_paid_partly_in_cash_and_partly_returned_owes_what_the_customer_owes():
    """40 cash and 60 on account; half comes back: 20 cash and 30 off the account. Sales took the
    whole 40 as still paid and showed 10 owed where he owes 30."""
    from app.activities.general.modules.sales.services import sales as sales_service

    env = await _ws(accounting=True)
    sale = await _credit(env, "50", "2", paid_amount=D("40"))
    async with AsyncSessionLocal() as s:
        await sales_service.partial_return_sale(s, sale.id, {"items": [{"product_id": str(env["product_id"]), "qty": "1"}]},
                                                env["cashier_id"])
    assert await _due(env, sale) == [D("30")]
    await _agree(env, "30")


async def test_undoing_an_import_undoes_what_its_opening_balance_did():
    from app.activities.general.modules.contacts.importing import CustomerImporter
    from app.platform.auth.models.user import User

    env = await _ws(accounting=True)
    invoice = await _credit(env, "100")
    async with _client() as c:           # an opening balance in his favour, as a file may hold
        out = (await c.put(f"/customers/{env['customer_id']}/balance", json={"balance": "40"},
                           headers=env["h"]["accountant"])).json()
    assert await _due(env, invoice) == [D("40")]
    record = {"parties": [{"party": str(env["customer_id"]), "changes": {},
                           "balance": {"id": out["adjustment_id"], "amount": str(out["amount"])}}]}
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await CustomerImporter().undo(s, await s.get(User, env["users"]["admin"]), record)
        await s.commit()
    assert await _due(env, invoice) == [D("100")]
    assert await _balance(env) == D("100")


async def test_an_entry_written_by_hand_in_the_books_settles_too():
    env = await _ws(accounting=True)
    invoice = await _credit(env, "100")
    acc = {r.role: str(r.id) for r in await _sql(env, "SELECT id, role FROM acc_accounts WHERE role IN ('receivables', 'bad_debts', 'other_expenses')")}
    other = acc.get("bad_debts") or acc.get("other_expenses") or str(await _one(
        env, "SELECT id FROM acc_accounts WHERE type = 'expense' AND is_group = false AND role IS NULL LIMIT 1"))
    lines = [{"account_id": other, "debit": 30}, {"account_id": acc["receivables"], "credit": 30, "party_type": "customer",
                                                  "party_id": str(env["customer_id"])}]
    async with _client() as c:
        h = env["h"]["accountant"]
        draft = await c.post("/accounting/drafts", headers=h, json={
            "date": clock.today().isoformat(), "memo": "إعدام دين", "lines": lines})
        assert draft.status_code == 201, draft.text
        r = await c.post(f"/accounting/drafts/{draft.json()['id']}/post", headers=h)
        assert r.status_code == 200, r.text
    assert await _balance(env) == D("70")
    assert await _due(env, invoice) == [D("70")]


# ── Over time, and at random ─────────────────────────────────────────────────────────────────

async def test_the_debts_of_an_earlier_day_are_what_they_were_that_day():
    env = await _ws(accounting=True)
    await _credit(env, "100")
    await _sql(env, "UPDATE sales SET created_at = created_at - interval '10 days' WHERE tenant_id = :t", t=env["tenant_id"])
    await _pay(env, "70")
    async with _client() as c:
        async def owed(day):
            r = await c.get("/reports/aging", params={"as_of": day.date().isoformat()}, headers=env["h"]["admin"])
            return D(r.json()["customers"]["totals"]["total"])
        assert await owed(datetime.now(UTC) - timedelta(days=3)) == D("100")
        assert await owed(datetime.now(UTC) + timedelta(days=1)) == D("30")


@pytest.mark.parametrize("seed", [1, 2, 3])
async def test_every_place_agrees_after_anything_in_any_order(seed):
    """Sales, part payments, payments on account and on a chosen invoice, voids, returns and
    cancellations at random: the invoices always add up to the balance, none is paid twice, and
    credit never waits beside an unpaid invoice."""
    from app.activities.general.modules.sales.services import sales as sales_service

    rng = random.Random(seed)
    env = await _ws(accounting=True)
    sales, payments = [], []
    for step in range(22):
        act = rng.choice(["sale", "sale", "pay", "pay", "chosen", "void", "return", "cancel"])
        if act == "sale" or not sales:
            qty, price = rng.randint(1, 4), rng.randint(5, 60)
            sales.append(await _credit(env, price, qty, paid_amount=D(rng.choice([0, 0, price // 2]))))
        elif act == "pay":
            r = await _pay(env, rng.randint(1, 150), into_drawer=False)
            payments.append(r.json()["id"])
        elif act == "chosen":
            sale = rng.choice(sales)
            due = (await _due(env, sale))[0]
            r = await _pay(env, max(due, D("1")), sale_id=str(sale.id))
            if r.status_code == 200:
                payments.append(r.json()["id"])
        elif act == "void" and payments:
            await _reverse(env, payments.pop(rng.randrange(len(payments))))
        elif act in ("return", "cancel"):
            sale = rng.choice(sales)
            state = (await _sql(env, "SELECT status, returns_total, net_total FROM sales WHERE id = :s", s=sale.id))[0]
            if state.status != "confirmed" or state.returns_total >= state.net_total or (act == "cancel" and state.returns_total):
                continue
            async with AsyncSessionLocal() as s:
                if act == "cancel":
                    await sales_service.cancel_sale(s, sale.id, env["cashier_id"])
                else:
                    await sales_service.partial_return_sale(
                        s, sale.id, {"items": [{"product_id": str(env["product_id"]), "qty": "1"}]}, env["cashier_id"])
        rows = await _sql(env, """
            SELECT s.net_total - s.returns_total - s.paid_amount AS due,
                   (SELECT COALESCE(SUM(sp.amount), 0) FROM sale_payments sp WHERE sp.sale_id = s.id AND sp.method = 'credit')
                   - (SELECT COALESCE(SUM(sp.amount), 0) FROM sale_payments sp JOIN sales r ON r.id = sp.sale_id
                      WHERE r.return_of = s.id AND sp.method = 'credit')
                   - (SELECT COALESCE(SUM(x.amount), 0) FROM customer_settlements x WHERE x.sale_id = s.id) AS due_from_lines
            FROM sales s WHERE s.status = 'confirmed'""")
        assert all(r.due == r.due_from_lines and r.due >= 0 for r in rows), (step, act, rows)
        balance = await _balance(env)
        assert sum((r.due for r in rows), D("0")) == max(balance, D("0")), (step, act)
        used = await _sql(env, "SELECT p.amount, COALESCE(SUM(x.amount), 0) AS used FROM customer_payments p "
                               "LEFT JOIN customer_settlements x ON x.payment_id = p.id WHERE p.amount > 0 GROUP BY p.id")
        assert all(D("0") <= u.used <= u.amount for u in used), (step, act)
    await _agree(env, max(await _balance(env), D("0")))
    await _as_before_settlements(env)  # and the migration brings the same history to the same agreement
    await _migrate_twice(env)
    await _agree(env, max(await _balance(env), D("0")))


async def test_a_payment_a_return_and_a_sale_at_the_same_moment():
    """They take the customer, his invoices and the stock in one order, so none waits for the other
    for ever, and the invoices still add up to what he owes."""
    from app.activities.general.modules.sales.services import sales as sales_service

    env = await _ws(accounting=True)
    first, _ = await _credit(env, "25", "4"), await _credit(env, "25", "2")

    async def back():
        async with AsyncSessionLocal() as s:
            await sales_service.partial_return_sale(s, first.id, {"items": [{"product_id": str(env["product_id"]), "qty": "1"}]},
                                                    env["cashier_id"])
    for _ in range(3):
        done = await asyncio.gather(_pay(env, "20"), back(), _pay(env, "15"),
                                    _sale(env, customer_id=env["customer_id"], is_credit=True, items=[
                                        SaleItemCreate(product_id=env["product_id"], qty=D("1"), unit_price=D("25"))]),
                                    return_exceptions=True)
        assert not [x for x in done if isinstance(x, Exception)], done
    # 150 sold, 75 more, 75 back and 105 paid
    assert await _balance(env) == D("45")
    await _agree(env, "45")


# ── What was recorded before ─────────────────────────────────────────────────────────────────

async def test_the_migration_settles_what_was_paid_before_it():
    from app.activities.general.modules.contacts.migrate import settle_what_was_paid

    env = await _ws(accounting=True)
    first, second, third = await _credit(env, "100"), await _credit(env, "200"), await _credit(env, "50")
    await _pay(env, "20", sale_id=str(third.id))
    await _pay(env, "150")
    after = await _snapshot(env)
    # As master left them: the chosen invoice was paid, the money on account settled nothing.
    await _sql(env, "DELETE FROM customer_settlements WHERE tenant_id = :t", t=env["tenant_id"])
    await _sql(env, "UPDATE sales SET paid_amount = CASE WHEN id = :s THEN 20 ELSE 0 END "
                    "WHERE tenant_id = :t AND status = 'confirmed'", s=third.id, t=env["tenant_id"])
    assert await _due(env, first, second, third) == [D("100"), D("200"), D("30")]
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:  # as app/db/migrate.py runs it
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await settle_what_was_paid(s)
        await s.commit()
    current_tenant_id.set(env["tenant_id"])
    assert await _due(env, first, second, third) == [D("0"), D("150"), D("30")]
    assert await _snapshot(env) == after
    await _agree(env, "180")


async def test_the_migration_run_twice_changes_nothing_and_no_balance_moves():
    """Everything the migration touches, in one workspace: a chosen invoice, money on account, an opening
    balance, a voided payment, and a sale paid partly in cash and then partly returned."""
    from app.activities.general.modules.sales.services import sales as sales_service

    env = await _ws(accounting=True)
    async with _client() as c:
        other = (await c.post("/customers", json={"name": "عميل برصيد قديم"}, headers=env["h"]["admin"])).json()["id"]
        r = await c.put(f"/customers/{other}/balance", json={"balance": "70"}, headers=env["h"]["admin"])
        assert r.status_code == 200, r.text
        r = await c.post(f"/customers/{other}/payments", json={"amount": "90", "safe_id": str(env["safe_id"])}, headers=env["h"]["cashier"])
        assert r.status_code == 200, r.text
    part = await _credit(env, "50", "2", paid_amount=D("40"))
    async with AsyncSessionLocal() as s:
        await sales_service.partial_return_sale(s, part.id, {"items": [{"product_id": str(env["product_id"]), "qty": "1"}]},
                                                env["cashier_id"])
    first, second = await _credit(env, "100"), await _credit(env, "200")
    await _pay(env, "20", sale_id=str(second.id))
    await _reverse(env, (await _pay(env, "60")).json()["id"])
    await _pay(env, "110")
    right = await _due(env, part, first, second)
    await _as_before_settlements(env)
    assert await _due(env, part, first, second) == [D("10"), D("100"), D("180")]
    assert sorted(b.balance for b in await _rows(env, "id, balance FROM customers") if b.balance) == [D("-20"), D("200")]
    await _migrate_twice(env)
    assert await _due(env, part, first, second) == right
    await _agree(env, await _balance(env))


async def test_the_migration_stops_when_it_would_change_a_balance_but_not_for_a_sale_made_meanwhile(monkeypatch):
    """A release migrates while the shops sell: their changes are no reason to stop it, its own would be."""
    from app.activities.general.modules.contacts import migrate, settlements

    env = await _ws(accounting=True)
    await _credit(env, "100")
    await _pay(env, "30")
    set_balance = text("UPDATE customers SET balance = balance + 1 WHERE id = :c")

    async def run(settle):
        monkeypatch.setattr(settlements, "settle", settle)
        current_tenant_id.set(None)
        try:
            async with AsyncSessionLocal() as s:
                await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
                await migrate.settle_what_was_paid(s)
                await s.commit()
        finally:
            current_tenant_id.set(env["tenant_id"])

    async def sold_meanwhile(db, customer_id, **kw):
        if customer_id == env["customer_id"]:
            await _sql(env, set_balance.text, c=customer_id)

    async def writes_a_balance(db, customer_id, **kw):
        await db.execute(set_balance, {"c": customer_id})

    await run(sold_meanwhile)
    assert await _balance(env) == D("71")
    with pytest.raises(RuntimeError, match="v196"):
        await run(writes_a_balance)
    assert await _balance(env) == D("71")
