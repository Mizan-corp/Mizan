"""What a till made without a connection reaches the server, its answer is lost, and the shop closes for ten days: the till
sends it again. The keys that stop a repeat are gone by then (framework/idempotency.py keeps them 7 days), so what was
made remembers which one it is itself: one invoice, its money and its goods once, one shift."""
import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.db.base import AsyncSessionLocal
from app.framework.idempotency import purge_old
from tests.test_offline_sold_at import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_plan_end import _ends
from tests.test_ready_sales_pos import _body, _client, _env, _sql

DAYS = 10
AWAY = timedelta(days=DAYS)


async def _ten_days_pass(env) -> None:
    for table, times in (("sales", ("created_at", "received_at")), ("idempotency_keys", ("created_at",))):
        await _sql(env, f"UPDATE {table} SET " + ", ".join(f"{t} = {t} - interval '{DAYS} days'" for t in times) + " WHERE tenant_id = :t", t=env["tid"])
    async with AsyncSessionLocal() as s:
        await purge_old(s)
    assert await _sql(env, "SELECT 1 FROM idempotency_keys WHERE tenant_id = :t", t=env["tid"]) == []


async def _books(env) -> dict:
    """Every row a sale makes, and what it leaves in the drawer's, the wallet's, the customer's and the shelf's numbers."""
    rows = {table: (await _sql(env, f"SELECT count(*) FROM {table} WHERE tenant_id = :t", t=env["tid"]))[0][0]
            for table in ("sales", "sale_payments", "drawer_transactions", "wallet_transactions", "stock_movements")}
    for name, sql, one in (("wallet", "SELECT balance FROM payment_wallets WHERE id = :i", "wallet"), ("customer", "SELECT balance FROM customers WHERE id = :i", "customer"),
                           ("shelf", "SELECT sum(qty) FROM stock_balances WHERE product_id = :i", "product")):
        rows[name] = (await _sql(env, sql, i=env[one]))[0][0]
    return rows


async def _sent_once(c, env) -> tuple[dict, dict]:
    """A sale paid in three ways, recorded; the till never heard the answer."""
    paid = [{"method": "cash", "amount": "50"}, {"method": "wallet", "amount": "30", "wallet_id": str(env["wallet"])}, {"method": "credit", "amount": "20"}]
    body = _body(env, local_id=str(uuid.uuid4()), shift_id=str(env["shift"]), customer_id=str(env["customer"]), payments=paid,
                 created_at=datetime.now(UTC).isoformat(), saved_seconds_ago=30)
    first = await c.post("/sales", json=body, headers=env["h"]["cashier"])
    assert first.status_code == 200 and first.json()["already_recorded"] is False, first.text
    return {**body, "saved_seconds_ago": int(AWAY.total_seconds())}, first.json()


async def _again(c, env, body, first) -> None:
    r = await c.post("/sales", json=body, headers=env["h"]["cashier"])
    assert r.status_code == 200, r.text
    assert (r.json()["id"], r.json()["already_recorded"]) == (first["id"], True)


async def test_a_sale_sent_again_ten_days_later_is_the_first_one():
    env = await _env()
    async with _client() as c:
        body, first = await _sent_once(c, env)
        before = await _books(env)
        await _ten_days_pass(env)
        await _again(c, env, body, first)
        # And by a till whose cashier has since closed that shift.
        assert (await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1050"}, headers=env["h"]["cashier"])).status_code == 200
        closed = await _books(env)
        await _again(c, env, body, first)
        assert await _books(env) == closed
    assert {k: v for k, v in closed.items() if k != "drawer_transactions"} == {k: v for k, v in before.items() if k != "drawer_transactions"}


@pytest.mark.parametrize("since", ["the plan ended", "the cashier moved to another branch", "the till was turned off", "the month was closed"])
async def test_a_recorded_sale_is_never_refused_for_what_changed_since(since):
    """Refused, it stays on the till as a sale that was never recorded, and someone writes it again by hand."""
    env = await _env()
    async with _client() as c:
        body, first = await _sent_once(c, env)
        before = await _books(env)
        await _ten_days_pass(env)
        if since == "the plan ended":
            await _ends(env, AWAY - timedelta(days=1))
        elif since == "the cashier moved to another branch":
            await _sql(env, "DELETE FROM user_warehouses WHERE user_id = :u AND warehouse_id = :w", u=env["cashier"], w=env["wh"])
        elif since == "the till was turned off":
            await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'pos' WHERE id = :t", t=env["tid"])
        else:
            await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) SELECT gen_random_uuid(), :t, m, 'closed' "
                            "FROM (SELECT DISTINCT unnest(ARRAY[to_char(now(), 'YYYY-MM'), to_char(now() AT TIME ZONE 'Africa/Cairo', 'YYYY-MM')]) AS m) months "
                            "ON CONFLICT (tenant_id, month) DO UPDATE SET status = 'closed'", t=env["tid"])
        await _again(c, env, body, first)
        assert await _books(env) == before


def _other(body, **first_line) -> dict:
    return {**body, "items": [{**body["items"][0], **first_line}, *body["items"][1:]]}


async def test_the_same_id_with_other_lines_or_another_total_is_refused():
    """A till that is answered throws away what it sent: what wasn't recorded would be lost without a word."""
    env = await _env()
    await _sql(env, "UPDATE shifts SET cashier_id = :m WHERE id = :s", m=env["manager"], s=env["shift2"])  # he may give a discount
    async with _client() as c:
        h = env["h"]["manager"]
        body = _body(env, qty="2.5", local_id=str(uuid.uuid4()), shift_id=str(env["shift2"]), created_at=datetime.now(UTC).isoformat())
        body = {**body, "items": [{**body["items"][0], "discount": "5.00"}, {**body["items"][0], "qty": "1"}], "discount_amount": "3.00"}
        first = await c.post("/sales", json=body, headers=h)
        assert first.status_code == 200, first.text
        first, before = first.json(), await _books(env)
        for other in (_other(body, qty="2"), _other(body, unit_price="90"), _other(body, discount="0"), {**body, "discount_amount": "0"}, {**body, "items": body["items"][:1]},
                      {**body, "items": [*body["items"], body["items"][1]]}, {**body, "warehouse_id": str(env["wh2"]), "shift_id": None}):
            r = await c.post("/sales", json=other, headers=h)
            said = r.json()
            assert r.status_code == 409 and first["invoice_number"] in said["detail"] and first["invoice_number"] in said["detail_en"], r.text
            # The till says to the cashier what was recorded, so that he can put the rest on another invoice.
            assert (said["recorded"]["id"], [D(i["qty"]) for i in said["recorded"]["items"]]) == (first["id"], [D(i["qty"]) for i in first["items"]])
        # The same sale written another way is the same sale.
        for same in ({**body, "items": body["items"][::-1]}, {**_other(body, qty="2.500", unit_price="100.00", discount="5"), "discount_amount": "3"}):
            r = await c.post("/sales", json=same, headers=h)
            assert r.status_code == 200 and (r.json()["id"], r.json()["already_recorded"]) == (first["id"], True), r.text
        assert await _books(env) == before


async def test_paid_another_way_the_answer_says_how_the_first_was_paid():
    """It isn't refused, as the goods and the money are the same: the till tells its cashier."""
    env = await _env()
    wallet = {"payment_method": "wallet", "wallet_id": str(env["wallet"])}
    async with _client() as c:
        for first_way, then, said in ((wallet, {"payment_method": "cash", "wallet_id": None}, ("wallet", str(env["wallet"]), "محفظة")),
                                      ({"payment_method": "cash"}, wallet, ("cash", None, None))):
            body = _body(env, local_id=str(uuid.uuid4()), shift_id=str(env["shift"]), **first_way)
            first = await c.post("/sales", json=body, headers=env["h"]["cashier"])
            assert first.status_code == 200, first.text
            before = await _books(env)
            again = await c.post("/sales", json={**body, **then}, headers=env["h"]["cashier"])
            assert again.status_code == 200 and (again.json()["id"], again.json()["already_recorded"]) == (first.json()["id"], True), again.text
            assert [(p["method"], p["wallet_id"], p["name"], D(p["amount"])) for p in again.json()["payments"]] == [(*said, 100)]
            assert await _books(env) == before


async def test_the_rounding_of_cash_is_not_another_total():
    env = await _env()
    async with _client() as c:
        body = _body(env, local_id=str(uuid.uuid4()), shift_id=str(env["shift"]), paid_amount="99.50")  # of 100
        first = await c.post("/sales", json=body, headers=env["h"]["cashier"])
        assert first.status_code == 200 and D(first.json()["rounding_amount"]) != 0, first.text
        await _again(c, env, body, first.json())


async def test_an_id_brings_back_a_sale_only_to_its_own_till():
    env, other = await _env(), await _env()
    async with _client() as c:
        body, first = await _sent_once(c, env)
        before = await _books(env)
        # Another till of the shop: refused, and told nothing of the sale.
        r = await c.post("/sales", json=body, headers=env["h"]["cashier2"])
        assert r.status_code == 409 and "recorded" not in r.json(), r.text
        assert first["invoice_number"] not in r.text and first["id"] not in r.text
        # A manager sends a cashier's sale again only once he is stopped, and says whose it is.
        for h, more, code in (("manager", {}, 409), ("manager", {"sold_by": str(env["cashier"])}, 403), ("cashier2", {"sold_by": str(env["cashier"])}, 403)):
            r = await c.post("/sales", json={**body, **more}, headers=env["h"][h])
            assert r.status_code == code and "recorded" not in r.json(), (h, more, r.text)
        await _sql(env, "UPDATE users SET is_active = false WHERE id = :u", u=env["cashier"])
        r = await c.post("/sales", json={**body, "sold_by": str(env["cashier"])}, headers=env["h"]["manager"])
        assert r.status_code == 200 and (r.json()["id"], r.json()["already_recorded"]) == (first["id"], True), r.text
        assert await _books(env) == before
        # Another shop's device may make the same id: it is that shop's own sale, and nothing of this one is said.
        r = await c.post("/sales", json=_body(other, local_id=body["local_id"], shift_id=str(other["shift"])), headers=other["h"]["cashier"])
        assert r.status_code == 200 and r.json()["already_recorded"] is False and r.json()["id"] != first["id"], r.text
        assert r.json()["warehouse_id"] == str(other["wh"]) and (await _books(other))["sales"] == 1
    assert await _books(env) == before


async def test_the_answer_says_what_the_goods_cost_only_to_who_may_see_it():
    env = await _env()
    async with _client() as c:
        for who, shift, cost in (("cashier", "shift", None), ("manager", None, "60.00")):
            if who == "manager":
                await _sql(env, "UPDATE shifts SET cashier_id = :m WHERE id = :s", m=env["manager"], s=env["shift2"])
                shift = "shift2"
            body = _body(env, local_id=str(uuid.uuid4()), shift_id=str(env[shift]))
            answers = [await c.post("/sales", json=x, headers=env["h"][who]) for x in (body, body, _other(body, qty="2"))]
            assert [r.status_code for r in answers] == [200, 200, 409], [r.text for r in answers]
            said = [answers[0].json(), answers[1].json(), answers[2].json()["recorded"]]
            assert [x["items"][0]["unit_cost"] for x in said] == [cost] * 3, who


async def test_a_sale_cancelled_or_returned_meanwhile_is_not_made_again_and_the_answer_says_so():
    env = await _env()
    await _sql(env, "UPDATE shifts SET cashier_id = :m WHERE id = :s", m=env["manager"], s=env["shift2"])  # what goes back is paid out of a drawer of his
    async with _client() as c:
        h = env["h"]["manager"]
        for what, status, returned in (("cancel", "cancelled", 0), ("partial-return", "confirmed", 100), ("return", "confirmed", 200)):
            body = _body(env, qty=2, local_id=str(uuid.uuid4()), shift_id=str(env["shift"]))
            first = (await c.post("/sales", json=body, headers=env["h"]["cashier"])).json()
            done = (await c.put(f"/sales/{first['id']}/cancel", headers=h) if what == "cancel" else
                    await c.post(f"/sales/{first['id']}/{what}", json={"items": [{"product_id": str(env["product"]), "qty": "1"}]} if what == "partial-return" else {}, headers=h))
            assert done.status_code == 200, (what, done.text)
            before = await _books(env)
            again = await c.post("/sales", json=body, headers=env["h"]["cashier"])
            said = again.json()
            assert again.status_code == 200 and (said["id"], said["already_recorded"]) == (first["id"], True), (what, again.text)
            assert (said["status"], D(said["returns_total"] or 0)) == (status, returned), what
            assert await _books(env) == before, what


async def test_a_shift_sent_again_after_it_was_closed_opens_no_second_one():
    """Opened on the till, its answer lost. A manager closed it from the office, and the till sends it when it is back."""
    env = await _env()
    opened = {"local_id": str(uuid.uuid4()), "warehouse_id": str(env["wh2"]), "initial_amount": "500", "opened_at": (datetime.now(UTC) - timedelta(hours=2)).isoformat()}
    async with _client() as c:
        h = env["h"]["cashier"]
        first, copy = await asyncio.gather(*[c.post("/shifts/open", json=opened, headers=h) for _ in range(2)])  # at the same moment
        assert (first.status_code, copy.status_code) == (200, 200) and first.json()["id"] == copy.json()["id"], (first.text, copy.text)
        assert (await c.post(f"/shifts/{first.json()['id']}/close", json={"closing_balance": "500"}, headers=h)).status_code == 200
        await _ends(env, AWAY)  # nor is it refused for what changed since
        again = await c.post("/shifts/open", json=opened, headers=h)
        assert again.status_code == 200 and (again.json()["id"], again.json()["status"]) == (first.json()["id"], "closed"), again.text
        # It is his shift in that branch: the same id from anyone else, or for another branch, opens and shows nothing.
        for who, more in (("cashier2", {}), ("manager", {}), ("cashier", {"warehouse_id": str(env["wh"])})):
            r = await c.post("/shifts/open", json={**opened, **more}, headers=env["h"][who])
            assert r.status_code == 409 and first.json()["id"] not in r.text, (who, r.text)
        # The device's id is one shift's. Another shop's device may have the same.
        other = await _env()
        there = await c.post("/shifts/open", json={**opened, "warehouse_id": str(other["wh2"])}, headers=other["h"]["cashier"])
        assert there.status_code == 200 and there.json()["id"] != first.json()["id"], there.text
    shifts = await _sql(env, "SELECT id, status, initial_amount FROM shifts WHERE cashier_id = :u AND warehouse_id = :w", u=env["cashier"], w=env["wh2"])
    assert len(shifts) == 1, (again.status_code, again.text, shifts)
