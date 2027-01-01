"""A product also sold by a smaller unit: a box holds 3 strips (inventory/services/small_unit.py).

Its stock is kept in strips, and an invoice's line stays as it was sold: a box at 72, or a strip at 25. Wherever a quantity
comes in it is boxes unless it says strips, and it is turned into strips there, once."""
import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.schemas.stock import CountIn
from app.activities.general.modules.inventory.schemas.transfer import ReceiveIn, SendIn
from app.activities.general.modules.inventory.services import ahead, counting, stock
from app.activities.general.modules.inventory.services.small_unit import InStock, Units, in_stock, prices
from app.activities.general.modules.inventory.transfers import service as transfers
from app.activities.general.modules.pos.offline import _sign
from app.activities.general.modules.sales.schemas import OLD_TILL
from app.activities.general.modules.sales.services.checks import load_actor
from app.activities.general.modules.sales.services.record import Line, Payment, Source, record_sale
from app.activities.general.modules.storefront.service import apply_order_stock_effect
from app.core.exceptions import BusinessError, ConflictError
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_ready_sales_pos import _client, _env, _sql, cleanup_db_connections, pytestmark  # noqa: F401

CONCOR = Units("كونكور", "علبة", "شريط", 3)


async def _shop(boxes="5", price: str | None = "25") -> dict:
    """The first branch has `boxes` of Concor, in strips; the other has 50. A box is 72, and a strip `price` or the box's shared out."""
    env = await _env(D(boxes) * 3)
    await _sql(env, "UPDATE products SET name = 'كونكور', unit = 'علبة', small_unit = 'شريط', per_unit = 3, retail_price = 72, wholesale_price = 65, "
                    "small_price = :s WHERE id = :p", s=None if price is None else D(price), p=env["product"])
    return env


def _line(env, qty, price, small=False, **more) -> dict:
    return {"product_id": str(env["product"]), "qty": str(qty), "unit_price": str(price), **({"small": True} if small else {}), **more}


async def _call(env, method: str, path: str, expect=200, who="cashier", **sent):
    async with _client() as c:
        r = await c.request(method, path, headers=env["h"][who], **sent)
    assert r.status_code == expect, (path, r.status_code, r.text)
    return r.json()


async def _sell(env, *lines, expect=200, **more) -> dict:
    return await _call(env, "POST", "/sales", expect, json={"warehouse_id": str(env["wh"]), "items": list(lines), **more})


async def _strips(env, where="wh") -> D:
    """What the branch has, and that it is the sum of what moved."""
    row, = await _sql(env, "SELECT b.qty, (SELECT SUM(CASE WHEN m.movement_type::text = ANY(:ins) THEN m.qty ELSE -m.qty END) FROM stock_movements m "
                           "WHERE m.tenant_id = b.tenant_id AND m.product_id = b.product_id AND m.warehouse_id = b.warehouse_id) AS moved "
                           "FROM stock_balances b WHERE b.product_id = :p AND b.warehouse_id = :w",
                      ins=list(stock.IN_TYPES), p=env["product"], w=env[where])
    assert row.qty == row.moved
    return row.qty


async def _in(env, work):
    """`work(session)` as the workspace, committed."""
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tid"])
        try:
            out = await work(s)
            await s.commit()
        finally:
            current_tenant_id.set(None)
    return out


# ── The one place a quantity becomes strips ─────────────────────────────────────────────────────
def test_boxes_become_strips_and_nothing_is_cut():
    assert (CONCOR.stock(2), CONCOR.stock(2).box, CONCOR.stock(2, small=True), CONCOR.stock(2, small=True).box) == (6, 3, 2, None)
    for qty, small in ((D("0.5"), False), (D("1.5"), True)):
        with pytest.raises(BusinessError, match="بالعلبة أو بالشريط، من غير كسور"):
            CONCOR.stock(qty, small)
    # Goods that are gone already are the nearest whole strip, and never none.
    assert (CONCOR.stock(D("0.5"), nearest=True), CONCOR.stock(D("0.1"), nearest=True), CONCOR.stock(0, nearest=True)) == (2, 1, 0)
    whole = Units("سكر", "كجم", None, None)
    assert whole.stock(D("1.255")) == D("1.255")
    with pytest.raises(BusinessError, match="مش بيتباع بوحدة أصغر"):
        whole.stock(1, small=True)


def test_a_strips_price_is_the_boxs_shared_out_or_its_own():
    def box(retail, wholesale, own=None, per=3):
        return SimpleNamespace(name="كونكور", retail_price=D(retail), wholesale_price=D(wholesale), small_price=own, per_unit=per)

    assert prices(box("72", "65")) == (72, 65)
    assert prices(box("72", "65"), small=True) == (24, D("21.67"))
    assert prices(box("100", "0"), small=True) == (D("33.33"), 0)
    assert prices(box("72", "65", own=D("25")), small=True) == (25, D("21.67"))


# ── Selling ─────────────────────────────────────────────────────────────────────────────────────
async def test_a_box_and_a_strip_are_two_lines_of_one_sale():
    env = await _shop()
    sale = await _sell(env, _line(env, 1, 72), _line(env, 1, 25, small=True))
    assert D(sale["net_total"]) == 97
    assert sorted((D(i["qty"]), D(i["unit_price"]), i["small"]) for i in sale["items"]) == [(1, 25, True), (1, 72, False)]
    assert await _strips(env) == 11


async def test_a_strip_is_sold_at_its_own_price_only():
    env = await _shop(price=None)
    assert "24.00" in (await _sell(env, _line(env, 1, 25, small=True), expect=400))["detail"]
    assert "72.00" in (await _sell(env, _line(env, 1, 24), expect=400))["detail"]  # an unmarked line is a box
    await _sell(env, _line(env, 1, 24, small=True))
    await _sell(env, _line(env, 2, "21.67", small=True), sale_mode="wholesale")
    assert await _strips(env) == 12


async def test_what_cannot_be_sold():
    env = await _shop("1")
    for line in (_line(env, "0.5", 72), _line(env, "1.5", 25, small=True)):
        assert "من غير كسور" in (await _sell(env, line, expect=400))["detail"]
    # A box and a strip are 4, though each alone is there.
    assert "المخزون غير كافي" in (await _sell(env, _line(env, 1, 72), _line(env, 1, 25, small=True), expect=400))["detail"]
    assert await _strips(env) == 3
    await _sql(env, "UPDATE products SET per_unit = NULL, small_unit = NULL, small_price = NULL WHERE id = :p", p=env["product"])
    assert "مش بيتباع بوحدة أصغر" in (await _sell(env, _line(env, 1, 25, small=True), expect=400))["detail"]


async def test_a_tills_own_id_for_a_strip_is_refused_in_words():
    """An older till sends a cart it finds on the device as it is. It is never a box sold at a strip's price, nor a strip at a box's."""
    env = await _shop()
    line = {"product_id": f"{env['product']}|strip", "qty": "1", "unit_price": "25"}
    sale = {"warehouse_id": str(env["wh"]), "items": [line]}
    done = await _sell(env, _line(env, 1, 25, small=True))
    for path, body in (("/sales", sale), ("/sales", {**sale, "local_id": str(uuid.uuid4()), "saved_seconds_ago": 300}), ("/sales/quotations", sale),
                       (f"/sales/{done['id']}/partial-return", {"items": [{"product_id": line["product_id"], "qty": "1"}]})):
        said = await _call(env, "POST", path, 422, who="manager", json=body)
        assert OLD_TILL in str(said["detail"]), (path, said)
    assert await _strips(env) == 14


async def test_a_quotation_keeps_its_strips_until_it_is_sold():
    env = await _shop()
    quote = await _call(env, "POST", "/sales/quotations", who="manager", json={
        "warehouse_id": str(env["wh"]), "items": [_line(env, 1, 72), _line(env, 2, 25, small=True)]})
    assert await _strips(env) == 15
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tid"])
        from app.activities.general.modules.sales.services.sales import confirm_quotation

        await confirm_quotation(s, uuid.UUID(quote["id"]), env["cashier"])
    current_tenant_id.set(None)
    assert await _strips(env) == 10


async def test_a_sale_kept_without_a_connection_by_the_strip():
    env = await _shop()
    now = datetime.now(UTC)
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '6 hours' WHERE tenant_id = :t", t=env["tid"])
    await _sql(env, "UPDATE warehouse_product_status SET known_since = now() - interval '7 hours' WHERE tenant_id = :t", t=env["tid"])
    await _sql(env, "UPDATE products SET small_price = 26 WHERE id = :p", p=env["product"])  # it was 25 when the till last synced
    at = (now - timedelta(minutes=60)).isoformat(timespec="seconds")

    def kept(sold, small=True, qty=1):
        current_tenant_id.set(env["tid"])
        sig = _sign(sold, D(25), D("21.67"), at)
        current_tenant_id.set(None)
        return {"local_id": str(uuid.uuid4()), "saved_seconds_ago": 1800, "created_at": (now - timedelta(minutes=30)).isoformat(),
                "items": [_line(env, qty, 25, small, offer={"at": at, "retail": "25", "wholesale": "21.67", "sig": sig})]}

    async def send(sale, expect=200):
        return await _sell(env, *sale.pop("items"), expect=expect, **sale)

    await send(kept(f"{env['product']}:small"))
    assert await _strips(env) == 14
    for wrong in (kept(env["product"]), kept(f"{env['product']}:small", small=False)):  # a box's price isn't a strip's, nor the other way round
        assert "سعر" in (await send(wrong, expect=400))["detail"]
    # What had been sold already is recorded, a part of a strip as a whole one.
    await send(kept(f"{env['product']}:small", qty="1.5"))
    assert await _strips(env) == 12


# ── Coming back ─────────────────────────────────────────────────────────────────────────────────
async def _return(env, sale, expect=200, **by_line):
    return await _call(env, "POST", f"/sales/{sale['id']}/partial-return", expect, who="manager", json={"items": [
        {"line_id": i["id"], "qty": str(by_line["strips" if i["small"] else "boxes"])} for i in sale["items"] if ("strips" if i["small"] else "boxes") in by_line]})


async def test_each_line_comes_back_in_its_own_unit():
    env = await _shop()
    await _sql(env, "UPDATE shifts SET cashier_id = :m WHERE id = :s", m=env["manager"], s=env["shift2"])  # the money goes back out of a drawer of his
    sale = await _sell(env, _line(env, 2, 72), _line(env, 2, 25, small=True))
    assert await _strips(env) == 7
    await _return(env, sale, boxes=1)
    assert await _strips(env) == 10
    await _return(env, sale, strips=1)
    assert await _strips(env) == 11
    assert "من غير كسور" in (await _return(env, sale, boxes="0.5", expect=400))["detail"]
    by_product = {"items": [{"product_id": str(env["product"]), "qty": "2"}]}  # one box is left, and the strip is asked for by its line
    await _call(env, "POST", f"/sales/{sale['id']}/partial-return", 400, who="manager", json=by_product)
    await _call(env, "POST", f"/sales/{sale['id']}/return", who="manager")
    assert await _strips(env) == 15
    back = await _sql(env, "SELECT small, SUM(qty) AS qty FROM sale_items WHERE tenant_id = :t AND return_of_item_id IS NOT NULL GROUP BY small", t=env["tid"])
    assert {r.small: r.qty for r in back} == {True: 2, False: 2}


async def _waited(env, qty, small=False) -> dict:
    """A sale made half an hour ago by a till without a connection: a part of a strip has left as a whole one."""
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '6 hours' WHERE tenant_id = :t", t=env["tid"])
    await _sql(env, "UPDATE warehouse_product_status SET known_since = now() - interval '7 hours' WHERE tenant_id = :t", t=env["tid"])
    at, price, wholesale = (datetime.now(UTC) - timedelta(minutes=60)).isoformat(timespec="seconds"), *(("25", "21.67") if small else ("72", "65"))
    current_tenant_id.set(env["tid"])
    sig = _sign(f"{env['product']}:small" if small else env["product"], D(price), D(wholesale), at)
    current_tenant_id.set(None)
    return await _sell(env, _line(env, qty, price, small, offer={"at": at, "retail": price, "wholesale": wholesale, "sig": sig}),
                       local_id=str(uuid.uuid4()), saved_seconds_ago=1800, created_at=(datetime.now(UTC) - timedelta(minutes=30)).isoformat())


@pytest.mark.parametrize("sold,small,left,first,rest", [
    ("1.1", False, 12, "1", "0.1"), ("1.5", False, 10, "1", "0.5"), ("2.9", False, 6, "2", "0.9"), ("1.2", True, 14, "1", "0.2"), ("0.1", False, 14, None, "0.1")])
async def test_what_left_as_part_of_a_box_comes_back_in_two_goes_as_it_left(sold, small, left, first, rest):
    env = await _shop()
    await _sql(env, "UPDATE shifts SET cashier_id = :m WHERE id = :s", m=env["manager"], s=env["shift2"])
    sale = await _waited(env, sold, small)
    assert await _strips(env) == left
    for part in filter(None, (first, rest)):
        await _return(env, sale, **{"strips" if small else "boxes": part})
    assert await _strips(env) == 15


async def test_a_cancelled_sale_puts_back_what_it_took():
    env = await _shop()
    sale = await _sell(env, _line(env, 1, 72), _line(env, 1, 25, small=True))
    await _call(env, "PUT", f"/sales/{sale['id']}/cancel", who="manager")
    assert await _strips(env) == 15


# ── Everywhere else a quantity comes in, it is boxes ────────────────────────────────────────────
async def test_a_count_is_in_boxes_and_a_stocktakes_result_in_strips():
    env = await _shop()

    async def count(s, qty, kept=False):
        data = CountIn(warehouse_id=env["wh"], items=[{"product_id": env["product"], "qty": qty}])
        return await counting.count(s, data, await load_actor(s, env["manager"]), kept=kept)

    said, = await _in(env, lambda s: count(s, 4))
    assert (said["counted"], said["difference"]) == (12, -3) and await _strips(env) == 12
    said, = await _in(env, lambda s: count(s, 14, kept=True))
    assert said["difference"] == 2 and await _strips(env) == 14
    with pytest.raises(BusinessError, match="من غير كسور"):
        await _in(env, lambda s: count(s, "2.5"))


async def _sent(s, env, me=None) -> tuple:
    """2 boxes on their way to the other branch: (the transfer, its version)."""
    t = await transfers.send(s, SendIn(from_warehouse_id=env["wh"], to_warehouse_id=env["wh2"], items=[{"product_id": env["product"], "qty": 2}]),
                             me or await s.get(User, env["manager"]))
    return t.id, t.version


async def test_a_transfer_is_boxes_on_paper_and_strips_on_the_way():
    env = await _shop()

    t, version = await _in(env, lambda s: _sent(s, env))
    assert await _strips(env) == 9
    line, = await _sql(env, "SELECT id, sent FROM stock_transfer_lines WHERE transfer_id = :t", t=t)
    assert line.sent == 6

    async def receive(s):
        await transfers.receive(s, t, ReceiveIn(version=version, lines=[{"line_id": line.id, "qty": 1}], more_coming=True), await s.get(User, env["manager"]))

    await _in(env, receive)
    assert await _strips(env, "wh2") == 53
    assert (await _sql(env, "SELECT sent - arrived AS on_the_way FROM stock_transfer_lines WHERE id = :i", i=line.id))[0].on_the_way == 3


async def test_a_transfer_is_received_by_what_a_box_holds_once_its_stock_is_held(monkeypatch):
    env = await _shop()
    me = await _in(env, lambda s: s.get(User, env["manager"]))
    t, version = await _in(env, lambda s: _sent(s, env, me))
    line, = await _sql(env, "SELECT id FROM stock_transfer_lines WHERE transfer_id = :t", t=t)
    real, changed = stock.lock_many, []

    async def lock_many(s, *args, **more):
        if not changed:  # a box starts holding 5 just before this one has the product
            changed.append(await _sql(env, "UPDATE products SET per_unit = 5 WHERE id = :p", p=env["product"]))
            await bind_tenant(s, env["tid"])
        return await real(s, *args, **more)

    monkeypatch.setattr(stock, "lock_many", lock_many)
    await _in(env, lambda s: transfers.receive(s, t, ReceiveIn(version=version, lines=[{"line_id": line.id, "qty": 1}], more_coming=True), me))
    assert changed and await _strips(env, "wh2") == 55


async def test_goods_that_left_before_their_invoice_are_on_it_once():
    env = await _shop()

    async def bill(s):
        ticket, user = uuid.uuid4(), await s.get(User, env["cashier"])
        part = await ahead.leave(s, record="repair_ticket", record_id=ticket, product_id=env["product"], warehouse_id=env["wh"], qty=D(2), user_id=user.id)
        other = await ahead.leave(s, record="repair_ticket", record_id=ticket, product_id=env["product"], warehouse_id=env["wh"], qty=D(1), user_id=user.id)
        await ahead.come_back(s, other, user.id)
        await record_sale(s, user=user, branch=env["wh"], source=Source("repairs", ticket), request=uuid.uuid4(),
                          lines=[Line(env["product"], D(2), D(72), left=part)], payments=[Payment("cash")])

    await _in(env, bill)
    assert await _strips(env) == 9


async def test_a_website_order_takes_boxes_and_gives_them_back():
    env = await _shop()
    item = SimpleNamespace(product_id=env["product"], quantity=2, unit_price=D(72), unit_cost=None)
    order = SimpleNamespace(id=uuid.uuid4(), order_number="WEB-1", status="new", items=[item], tenant_id=env["tid"])
    move = {"warehouse_id": env["wh"], "user_id": env["manager"], "stages": [
        {"id": "new", "kind": "new"}, {"id": "ok", "kind": "active"}, {"id": "no", "kind": "cancelled"}]}
    await _in(env, lambda s: apply_order_stock_effect(s, order, "ok", **move))
    assert await _strips(env) == 9
    order.status = "ok"
    await _in(env, lambda s: apply_order_stock_effect(s, order, "no", **move))
    assert await _strips(env) == 15


async def test_goods_received_and_a_hand_adjustment_are_boxes():
    env = await _shop()

    def by_hand(kind):
        return SimpleNamespace(product_id=env["product"], warehouse_id=env["wh"], movement_type=kind, qty=D(2), unit_cost=D(60), unit_price=None, note=None)

    await _in(env, lambda s: stock.record_movement(s, by_hand(MovementType.purchase), env["manager"]))
    assert await _strips(env) == 21
    await _in(env, lambda s: stock.record_movement(s, by_hand(MovementType.damage), env["manager"]))
    assert await _strips(env) == 15
    cost, = await _sql(env, "SELECT avg_cost FROM products WHERE id = :p", p=env["product"])
    assert cost.avg_cost == 60  # of a box, as it was


async def test_goods_with_no_price_yet_go_back_and_get_one_in_strips():
    """What waits for its price is boxes on its paper and strips on the shelf, like any other line."""
    env = await _shop()
    await _sql(env, "UPDATE tenants SET active_modules = active_modules || CAST('[\"purchases\"]' AS jsonb) WHERE id = :t", t=env["tid"])
    supplier = (await _call(env, "POST", "/suppliers", 201, "manager", json={"name": "شركة الأدوية"}))["id"]
    order = (await _call(env, "POST", "/purchases", 200, "manager", json={"warehouse_id": str(env["wh"]), "supplier_id": supplier, "items": [
        {"product_id": str(env["product"]), "qty": "5", "unit_cost": None}]}))["id"]
    await _call(env, "POST", f"/purchases/{order}/receive", 200, "manager", json={})
    assert await _strips(env) == 30
    await _call(env, "POST", f"/purchases/{order}/returns", 201, "manager", json={"items": [{"product_id": str(env["product"]), "qty": "2"}]})
    assert await _strips(env) == 24
    line, = (await _call(env, "GET", f"/purchases/{order}", 200, "manager"))["waiting"]
    assert D(line["qty"]) == 3
    priced = await _call(env, "POST", f"/purchases/{order}/prices", 200, "manager", json={"items": [{"item_id": line["id"], "unit_cost": "66"}]})
    assert (D(priced["total"]), priced["waiting"], await _strips(env)) == (198, 0, 24)


async def test_a_count_and_a_sale_of_the_same_branch_lose_nothing():
    """Whichever is first: the count tells what differs from the balance it holds, so the sale is before it or after it."""
    for _ in range(4):
        env = await _shop("20")
        count = _call(env, "POST", "/inventory/stock/counts", 200, "manager", json={"warehouse_id": str(env["wh"]), "items": [{"product_id": str(env["product"]), "qty": "10"}]})
        said, _sale = await asyncio.wait_for(asyncio.gather(count, _sell(env, _line(env, 1, 25, small=True))), 60)
        before = D(said["items"][0]["before"])
        assert before in (60, 59) and await _strips(env) == (30 if before == 59 else 29)


# ── A place that forgot stops there ─────────────────────────────────────────────────────────────
async def test_a_quantity_nobody_turned_into_strips_moves_nothing():
    env = await _shop()

    def move(qty):
        return lambda s: stock.apply_movement(s, product_id=env["product"], warehouse_id=env["wh"], movement_type=MovementType.damage, qty=qty, created_by=env["manager"])

    with pytest.raises(TypeError, match="never turned"):
        await _in(env, move(D(1)))
    with pytest.raises(TypeError, match="never turned"):
        await _in(env, lambda s: stock.apply_differences(s, env["wh"], [stock.Difference(env["product"], MovementType.adjustment_out, D(1), None, "جرد")],
                                                         created_by=env["manager"], ref_type="count", ref_id=uuid.uuid4()))

    async def changed_meanwhile(s):
        qty = await in_stock(s, env["product"], 1)
        await _sql(env, "UPDATE products SET per_unit = 5 WHERE id = :p", p=env["product"])
        await bind_tenant(s, env["tid"])
        await move(qty)(s)

    with pytest.raises(ConflictError, match="جرّب تاني"):
        await _in(env, changed_meanwhile)
    assert await _strips(env) == 15
    await _in(env, move(InStock(1)))
    assert await _strips(env) == 14


async def test_many_branches_sell_it_at_once():
    env = await _shop("20")
    await _sql(env, "UPDATE shifts SET warehouse_id = :w WHERE id = :s", w=env["wh2"], s=env["shift2"])
    await _sql(env, "UPDATE stock_balances SET qty = 60 WHERE product_id = :p AND tenant_id = :t", p=env["product"], t=env["tid"])
    who = [("cashier", "wh"), ("cashier2", "wh2")] * 4
    async with _client() as c:
        said = await asyncio.wait_for(asyncio.gather(*(c.post("/sales", headers=env["h"][u], json={
            "warehouse_id": str(env[w]), "items": [_line(env, 1, 72), _line(env, 1, 25, small=True)]}) for u, w in who)), 60)
    assert [r.status_code for r in said] == [200] * 8, [r.text for r in said if r.status_code != 200]
    left = await _sql(env, "SELECT qty FROM stock_balances WHERE product_id = :p ORDER BY qty", p=env["product"])
    assert [r.qty for r in left] == [44, 44]
