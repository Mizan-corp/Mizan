"""A sale that waited on a till, and that the stock no longer covers when it arrives (sales/services/short.py).

It was refused, and stayed on that device for ever: sending it again was refused again, and the only other way was to
delete it, with its money in the drawer. The goods are gone, so it is recorded, the stock says what is missing, and whoever
approves counts there is told."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.services.stock import apply_movement
from app.activities.general.modules.pos.offline import _sign
from app.activities.general.modules.pos.service import compute_summary
from app.activities.general.modules.sales.services import short
from app.activities.general.modules.sales.services.record import Line, Payment, Source, record_sale
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.tenancy.clock import today
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.midday import midday  # noqa: F401
from tests.test_ready_sales_pos import _body, _client, _env, _setting, _sql, cleanup_db_connections, pytestmark  # noqa: F401

NOW = "المخزون غير كافي"


async def _shop(stock="1", **more) -> dict:
    """Two tills in a branch that counted `stock` of a product (100, cost 60) this morning."""
    env = await _env(D(stock))
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '6 hours' WHERE tenant_id = :t", t=env["tid"])
    await _sql(env, "UPDATE warehouse_product_status SET known_since = now() - interval '7 hours', counted_at = now() - interval '7 hours' WHERE tenant_id = :t", t=env["tid"])
    return env


def _waited(env, qty=1, minutes=30, synced=60, **kw) -> dict:
    """What a till sends of a sale it kept `minutes` ago, its prices given by the server `synced` minutes ago."""
    now = datetime.now(UTC)
    current_tenant_id.set(env["tid"])
    at = (now - timedelta(minutes=synced)).isoformat(timespec="seconds")
    body = _body(env, qty=qty, local_id=str(uuid.uuid4()), created_at=(now - timedelta(minutes=minutes)).isoformat(), saved_seconds_ago=minutes * 60, **kw)
    body["items"][0]["offer"] = {"at": at, "retail": "100.00", "wholesale": "85.00", "sig": _sign(env["product"], D("100"), D("85"), at)}
    current_tenant_id.set(None)
    return body


async def _sell(env, who, body, expect=200) -> dict:
    async with _client() as c:
        r = await c.post("/sales", json=body, headers=env["h"][who])
    assert r.status_code == expect, r.text
    return r.json()


async def _balance(env) -> D:
    return (await _sql(env, "SELECT qty FROM stock_balances WHERE product_id = :p AND warehouse_id = :w", p=env["product"], w=env["wh"]))[0].qty


async def _notices(env) -> list:
    return await _sql(env, "SELECT user_id, body, body_en, link FROM notifications WHERE tenant_id = :t AND type = 'sold_short'", t=env["tid"])


async def _worth_a_look(env, **more) -> list[dict]:
    async with _client() as c:
        r = await c.get("/audit/activity", params={"kind": "look", "when": "today", **more}, headers=env["h"]["manager"])
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def _cash(env, shift) -> D:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tid"])
        return D(str((await compute_summary(s, env[shift]))["expected_balance"]))


async def test_the_last_piece_sold_on_two_tills_is_two_sales():
    env = await _shop("1")
    drawers = [await _cash(env, s) for s in ("shift", "shift2")]
    await _sell(env, "cashier2", _body(env, local_id=str(uuid.uuid4())))
    body = _waited(env)
    late = await _sell(env, "cashier", body)
    assert (await _sell(env, "cashier", body))["id"] == late["id"]  # its answer was lost: the same sale

    assert await _balance(env) == -1
    assert [await _cash(env, s) for s in ("shift", "shift2")] == [d + 100 for d in drawers]
    async with _client() as c:
        r = await c.get("/reports/profit", params={"from_date": today().isoformat(), "to_date": today().isoformat()}, headers=env["h"]["manager"])
    profit = r.json()
    assert [D(str(profit[k])) for k in ("net_revenue", "total_cogs", "gross_profit")] == [200, 120, 80], profit  # 40 on each: neither is free

    row, = [x for x in await _worth_a_look(env) if "من غير نت" in x["what"]]
    assert row["branch"] == "الفرع الأول" and row["open"]["to"] == f"/inventory/adjustments?count={env['product']}&branch={env['wh']}"
    assert row["who"] == "cashier" and row["change"]["now"]["text"] == "ناقص 1", row
    assert late["invoice_number"] in str(row["details"]) and "الكاشير" not in str(row["details"]), row
    told, = await _notices(env)
    assert told.user_id == env["manager"] and late["invoice_number"] in told.body and "الفرع الأول" in told.body and told.link == row["open"]["to"]


async def test_the_row_names_the_cashier_when_somebody_else_sent_the_sale():
    env = await _shop("0")
    sale = SimpleNamespace(id=uuid.uuid4(), tenant_id=env["tid"], warehouse_id=env["wh"], invoice_number="INV-9", sold_offline_at=None)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tid"])
        await short.record(s, sale, await s.get(User, env["manager"]), {env["product"]: D("2.500")}, env["cashier"], datetime.now(UTC))
        await s.commit()
    row, = [x for x in await _worth_a_look(env) if "من غير نت" in x["what"]]
    assert row["who"] == "manager" and ("الكاشير", "cashier") in [(d["name"], d["now"]["text"]) for d in row["details"]], row
    english, = [x for x in await _worth_a_look(env, lang="en") if "offline" in x["what"]]
    assert (row["change"]["now"]["text"], english["change"]["now"]["text"]) == ("ناقص 2.5", "2.5 short")


async def test_one_notice_for_a_sale_of_many_lines_and_the_next_count_puts_the_stock_right():
    env = await _shop("5")
    body = _waited(env, qty=4)
    body["items"].append({**body["items"][0], "qty": "3"})
    await _sell(env, "cashier", body)
    assert await _balance(env) == -2
    assert len(await _notices(env)) == 1
    async with _client() as c:
        r = await c.post("/inventory/stock/counts", headers=env["h"]["manager"], json={"warehouse_id": str(env["wh"]), "items": [{"product_id": str(env["product"]), "qty": "3"}]})
    assert r.status_code == 200, r.text
    assert await _balance(env) == 3
    # The books: what the count adds at cost is what the shelf holds and what was sold past it.
    move, = await _sql(env, "SELECT qty, unit_cost FROM stock_movements WHERE tenant_id = :t AND ref_type = 'count'", t=env["tid"])
    assert (move.qty, move.unit_cost) == (5, 60)


async def test_a_sale_short_of_two_products_leads_to_both():
    env = await _shop("1")
    async with _client() as c:
        r = await c.post("/products", headers=env["h"]["manager"], json={"name": "كابل", "unit": "قطعة", "retail_price": "100", "wholesale_price": "85", "cost_price": "60",
                                                                         "opening_qty": "1", "opening_warehouse_id": str(env["wh"])})
    assert r.status_code == 200, r.text
    other = uuid.UUID(r.json()["id"])
    await _sql(env, "UPDATE warehouse_product_status SET known_since = now() - interval '7 hours', counted_at = now() - interval '7 hours' WHERE tenant_id = :t", t=env["tid"])
    first, second = _waited(env, qty=3), _waited({**env, "product": other}, qty=2)
    await _sell(env, "cashier", {**first, "items": [*first["items"], *second["items"]]})
    assert len([x for x in await _worth_a_look(env) if "من غير نت" in x["what"]]) == 2
    told, = await _notices(env)
    assert told.link == f"/audit?kind=look&branch={env['wh']}" and "كابل" in told.body


async def test_goods_and_a_service_on_one_waited_sale_only_the_goods_leave():
    """One line takes stock and one has none to take. Its answer was lost, so the till sends it twice."""
    env = await _shop("1")
    async with _client() as c:
        r = await c.post("/products", headers=env["h"]["manager"], json={"name": "تركيب", "unit": "مرة", "kind": "service", "retail_price": "100", "wholesale_price": "85", "cost_price": "0"})
    assert r.status_code == 200, r.text
    fitting = uuid.UUID(r.json()["id"])
    drawer = await _cash(env, "shift")
    goods, work = _waited(env, qty=3), _waited({**env, "product": fitting}, qty=4)
    body = {**goods, "items": [*work["items"], *goods["items"]]}
    sale = await _sell(env, "cashier", body)
    assert (await _sell(env, "cashier", body))["id"] == sale["id"]

    assert (len(sale["items"]), D(str(sale["net_total"])), await _cash(env, "shift")) == (2, 700, drawer + 700)
    assert await _balance(env) == -2
    assert await _sql(env, "SELECT product_id, qty FROM stock_movements WHERE tenant_id = :t AND movement_type = 'sale'", t=env["tid"]) == [(env["product"], 3)]
    assert await _sql(env, "SELECT 1 FROM stock_balances WHERE tenant_id = :t AND product_id = :p AND qty <> 0", t=env["tid"], p=fitting) == []
    row, = [x for x in await _worth_a_look(env) if "من غير نت" in x["what"]]
    assert row["change"]["now"]["text"] == "ناقص 2", row
    told, = await _notices(env)
    assert "تركيب" not in told.body and told.link == f"/inventory/adjustments?count={env['product']}&branch={env['wh']}"


@pytest.mark.parametrize("known_by", ["its movement", "its cost"])
async def test_goods_that_left_before_a_waited_sale_dont_leave_again(known_by):
    """`Line.left` and `Line.cost` are a module's lines, beside one of the same product that takes stock: only that one leaves, and only it can be missing."""
    env = await _shop("2")
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tid"])
        gone, _ = await apply_movement(s, product_id=env["product"], warehouse_id=env["wh"], movement_type=MovementType.sale, qty=D("1"), created_by=env["cashier"])
        before = {"left": gone.id} if known_by == "its movement" else {"cost": D("60")}
        done = await record_sale(
            s, user=await s.get(User, env["cashier"]), branch=env["wh"], source=Source("repairs", uuid.uuid4()), request=uuid.uuid4(), payments=[Payment("cash")],
            kept_at=datetime.now(UTC) - timedelta(minutes=30), lines=[Line(env["product"], D("1"), D("100"), **before), Line(env["product"], D("3"), D("100"))])
        costs = [i.unit_cost for i in done.sale.items]
        await s.commit()
    current_tenant_id.set(None)
    assert (await _balance(env), costs) == (-2, [60, 60])
    row, = [x for x in await _worth_a_look(env) if "من غير نت" in x["what"]]
    assert row["change"]["now"]["text"] == "ناقص 2", row
    assert len(await _notices(env)) == 1


async def test_a_wait_that_isnt_proven_is_refused_as_ever():
    env = await _shop("0")
    old = _waited(env)
    no_offer = {**old, "items": [{k: v for k, v in old["items"][0].items() if k != "offer"}]}
    for why, body in (
        ("sold now", _body(env)),
        ("only an old time", {k: v for k, v in old.items() if k != "saved_seconds_ago"}),
        ("nothing the server signed", no_offer),
        ("the till had a connection a moment ago", _waited(env, synced=0)),
        ("kept for less than a minute", _waited(env, minutes=0)),
    ):
        said = await _sell(env, "cashier", {**body, "local_id": str(uuid.uuid4())}, 400)
        assert NOW in said["detail"], (why, said)
    assert (await _balance(env), await _notices(env)) == (0, [])


async def test_only_the_quantity_is_let_through():
    env = await _shop("0")
    cheap = _waited(env)
    cheap["items"][0]["unit_price"] = "1"
    assert NOW not in (await _sell(env, "cashier", cheap, 400))["detail"]
    await _sql(env, "UPDATE customers SET credit_limit = 10 WHERE tenant_id = :t", t=env["tid"])
    credit = _waited(env, customer_id=str(env["customer"]), is_credit=True, paid_amount="0")
    async with _client() as c:
        r = await c.post("/sales", json=credit, headers=env["h"]["cashier"])
    assert r.status_code in (400, 403, 409) and NOW not in r.json()["detail"], r.text
    assert await _balance(env) == 0


async def test_one_that_was_refused_before_is_taken_when_it_is_sent_again():
    """It sat on its device for three days, and its shift has closed since."""
    env = await _shop("0")
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '4 days' WHERE id = :s", s=env["shift"])
    await _sql(env, "UPDATE warehouse_product_status SET known_since = now() - interval '5 days', counted_at = now() - interval '5 days' WHERE tenant_id = :t", t=env["tid"])
    body = _waited(env, minutes=3 * 24 * 60, synced=3 * 24 * 60 + 30, shift_id=str(env["shift"]))
    async with _client() as c:
        r = await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "0", "next_day_drawer": "0"}, headers=env["h"]["cashier"])
    assert r.status_code == 200, r.text
    sale = await _sell(env, "cashier", body)
    assert (sale["shift_id"], await _balance(env)) == (str(env["shift"]), -1)


@pytest.mark.parametrize("allowed", [False, True])
async def test_a_shop_that_sells_below_zero_does_as_before(allowed):
    env = await _shop("0")
    await _setting(env, "inventory", prevent_negative_stock=not allowed)
    await _sell(env, "cashier", _body(env), 200 if allowed else 400)
    before = await _worth_a_look(env)
    await _sell(env, "cashier", _waited(env))
    new = 0 if allowed else 1
    assert (len(await _notices(env)), len(await _worth_a_look(env)) - len(before)) == (new, new)
    assert len(await _sql(env, "SELECT 1 FROM audit_log WHERE tenant_id = :t AND action_type = 'inventory_discrepancy'", t=env["tid"])) == (2 if allowed else 0)
