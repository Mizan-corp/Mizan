"""A closed month stays as it was closed. Goods of one of its sales come back as a return dated today; cancelling the
sale would take it out of the closed month, so it is refused and points to the return. With this month closed too,
nothing is returned or cancelled. The same with the books and without them."""
import uuid
from datetime import date, timedelta

import pytest

from app.platform.tenancy import clock
from tests import test_order_is_a_sale as site
from tests.test_ready_finance import _client, _sql, _ws, cleanup_db_connections, pytestmark  # noqa: F401


def _last_month() -> tuple[date, date]:
    last = clock.today().replace(day=1) - timedelta(days=1)
    return last.replace(day=1), last


async def _close(env, month: str) -> None:
    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')",
               t=env["tenant_id"], m=month)


async def _shop(accounting: bool) -> dict:
    env = await _ws(accounting=accounting)
    async with _client() as c:
        r = await c.post("/shifts/open", headers=env["h"]["admin"], json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": "0"})
    assert r.status_code in (200, 201), r.text
    return env


async def _sold(env, before: bool = False) -> str:
    """Two units for 200 into the wallet: now, or on the first day of the month before, where the books then begin (the reports
    of that month are read from them)."""
    at = clock.day_start(_last_month()[0]) + timedelta(hours=12)
    async with _client() as c:
        with pytest.MonkeyPatch.context() as m:
            if before:
                m.setattr(clock, "now", lambda: at)
            r = await c.post("/sales", headers=env["h"]["admin"], json={
                "warehouse_id": str(env["warehouse_id"]), "payment_method": "wallet", "wallet_id": str(env["wallet_id"]),
                "items": [{"product_id": str(env["product_id"]), "qty": 2, "unit_price": "100"}]})
    assert r.status_code == 200, r.text
    if before:
        for table in ("sales", "sale_payments", "wallet_transactions", "stock_movements"):  # the database's own clock
            await _sql(env, f"UPDATE {table} SET created_at = :at WHERE tenant_id = :t", at=at, t=env["tenant_id"])
    return r.json()["id"]


async def _call(env, method: str, path: str, **kw):
    async with _client() as c:
        return await c.request(method, path, headers=env["h"]["admin"], **kw)


async def _reports(env, day_from: date, day_to: date) -> dict:
    days = {"from_date": day_from.isoformat(), "to_date": day_to.isoformat()}
    out = {}
    for path, params in (("/reports/profit", days), ("/reports/cash-flow", days),
                         ("/reports/sales/monthly", {"year": day_from.year, "month": day_from.month})):
        r = await _call(env, "GET", path, params=params)
        assert r.status_code == 200, r.text
        out[path] = r.json()
    return out


async def _kept(env) -> tuple:
    """What a refused return or cancellation must leave as it was."""
    t = env["tenant_id"]
    return (await _sql(env, "SELECT id, status, returns_total FROM sales WHERE tenant_id = :t ORDER BY id", t=t),
            await _sql(env, "SELECT qty FROM stock_balances WHERE tenant_id = :t", t=t),
            await _sql(env, "SELECT balance FROM payment_wallets WHERE tenant_id = :t", t=t),
            await _sql(env, "SELECT count(*) FROM stock_movements WHERE tenant_id = :t", t=t))


@pytest.mark.parametrize("accounting", [True, False])
async def test_a_return_is_todays_and_the_closed_month_stays_as_it_was(accounting):
    env = await _shop(accounting)
    sale, last = await _sold(env, before=True), _last_month()
    await _close(env, last[0].strftime("%Y-%m"))
    closed = await _reports(env, *last)
    assert {closed[p]["source"] for p in ("/reports/profit", "/reports/cash-flow")} == {"ledger" if accounting else "operations"}

    r = await _call(env, "POST", f"/sales/{sale}/partial-return", json={"items": [{"product_id": str(env["product_id"]), "qty": 1}]})
    assert r.status_code == 200, r.text
    r = await _call(env, "POST", f"/sales/{sale}/return")
    assert r.status_code == 200, r.text

    assert await _reports(env, *last) == closed
    dates = await _sql(env, "SELECT created_at, net_total FROM sales WHERE tenant_id = :t AND return_of = :s", t=env["tenant_id"], s=uuid.UUID(sale))
    assert [(clock.local_date(r.created_at), r.net_total) for r in dates] == [(clock.today(), 100), (clock.today(), 100)]
    now = await _reports(env, clock.today(), clock.today())
    assert now["/reports/cash-flow"]["total_out"] == "200.00"
    if accounting:
        entries = await _sql(env, "SELECT date FROM acc_entries WHERE tenant_id = :t AND source_type = 'sale_return'", t=env["tenant_id"])
        assert [e.date for e in entries] == [clock.today()] * 2


@pytest.mark.parametrize("accounting", [True, False])
async def test_a_closed_months_sale_is_returned_not_cancelled(accounting):
    env = await _shop(accounting)
    sale, last = await _sold(env, before=True), _last_month()
    month = last[0].strftime("%Y-%m")
    await _close(env, month)
    closed, kept = await _reports(env, *last), await _kept(env)
    r = await _call(env, "PUT", f"/sales/{sale}/cancel")
    assert r.status_code == 400 and month in r.json()["detail"] and "مرتجع" in r.json()["detail"], r.text
    assert (await _reports(env, *last), await _kept(env)) == (closed, kept)
    assert (await _call(env, "PUT", f"/sales/{await _sold(env)}/cancel")).status_code == 200, "this month's is cancelled as before"


@pytest.mark.parametrize("accounting", [True, False])
async def test_nothing_is_returned_or_cancelled_while_this_month_is_closed(accounting):
    env = await _shop(accounting)
    sale = await _sold(env)
    await _close(env, clock.current_month())
    kept = await _kept(env)
    for method, path, body in (("POST", "return", None), ("PUT", "cancel", None),
                               ("POST", "partial-return", {"items": [{"product_id": str(env["product_id"]), "qty": 1}]})):
        r = await _call(env, method, f"/sales/{sale}/{path}", json=body)
        assert r.status_code == 400 and f"الشهر {clock.current_month()} مغلق" in r.json()["detail"], (path, r.text)
    assert await _kept(env) == kept


async def test_a_website_order_of_a_closed_month_does_not_go_back_a_step():
    env = await site._shop(accounting=False)
    oid, sale = await site._completed(env)
    last = _last_month()
    await site._sql(env, "UPDATE sales SET created_at = :at WHERE tenant_id = :t", at=clock.day_start(last[1]), t=env["tenant_id"])
    await _close(env, last[0].strftime("%Y-%m"))
    refused = await site._move(env, oid, "out_for_delivery", expect=400, internal_note="رجع")
    assert last[0].strftime("%Y-%m") in refused["detail"] and "مرتجع" in refused["detail"]
    assert [s.status for s in await site._sales(env)] == ["confirmed"]
    await site._call(env, "POST", f"/sales/{sale.id}/return")  # what it points to
