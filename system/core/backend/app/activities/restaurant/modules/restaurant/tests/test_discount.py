"""A discount on an order's bill (docs: README.md): the till's rules, kept on the order, and one number on the screen, the paper and the invoice."""
import pytest

from app.activities.restaurant.modules.restaurant.tests.test_bill import _pay, _sales, _sql, till  # noqa: F401
from app.activities.restaurant.modules.restaurant.tests.test_orders import _id, _open, _send, open_shop, pytestmark  # noqa: F401
from tests.test_route_security_sweep import _client, _user


async def _give(c, s, order: str, kind: str | None = None, value: str | None = None, *, h=None, status=200) -> dict:
    body = {"discount": {"kind": kind, "value": value} if kind else None}
    r = await c.put(f"/restaurant/orders/{order}/discount", json=body, headers=h or s["h"])
    assert r.status_code == status, r.text
    return r.json()


async def _staff(s, role: str, most: int, *more: str) -> dict:
    """Someone in this branch whose role may take `most` percent off."""
    who = await _user(s["id"], role, ["restaurant:serve", "sales:discount", *more])
    await _sql(s, "INSERT INTO user_warehouses (user_id, warehouse_id) SELECT id, :b FROM users WHERE tenant_id = :t ON CONFLICT DO NOTHING", b=s["here"], t=s["id"])
    await _sql(s, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (gen_random_uuid(), :t, 'discount_limits', :v) "
                  "ON CONFLICT (tenant_id, key) DO UPDATE SET value = (store_settings.value::jsonb || EXCLUDED.value::jsonb)::text", t=s["id"], v=f'{{"{role}": "{most}"}}')
    return who


async def test_one_gives_it_another_takes_the_money_and_all_say_the_same(till):  # noqa: F811
    s = till
    giver, waiter = await _staff(s, "floor_boss", 10), await _staff(s, "server", 0)
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": s["tea"], "qty": "2"})
        assert (await c.get("/sales/discount-limit", headers=giver)).json() == {"percent": "10"}  # who gives one at a table may have no till
        await _give(c, s, order["id"], "percent", "10.5", h=giver, status=400)
        await _give(c, s, order["id"], "percent", "1", h=waiter, status=400)
        now = await _give(c, s, order["id"], "percent", "10", h=giver)
        off = now["discount"]
        assert (float(now["before"]), float(now["total"]), float(off["off"]), off["by"], off["over"], now["bill_old"]) == (200, 180, 20, "floor_boss", False, None)
        await _give(c, s, order["id"], h=waiter, status=400)

        token = (await c.post("/auth/print-token", json={}, headers=s["h"])).json()["token"]
        paper = (await c.get(f"/restaurant/orders/{order['id']}/bill", params={"token": token})).text
        assert all(x in paper for x in ("المجموع", "200.00", "خصم 10%", "−20.00", "180.00"))

        await _pay(c, s, order["id"], "200.00", status=409)
        assert float((await _pay(c, s, order["id"], "180.00"))["total"]) == 180
        await _give(c, s, order["id"], "percent", "5", h=giver, status=409)
    ((net, off),) = await _sql(s, "SELECT net_total, discount_amount FROM sales WHERE tenant_id = :t", t=s["id"])
    assert (float(net), float(off)) == (180, 20)
    kept = await _sql(s, "SELECT action_type, user_name FROM audit_log WHERE tenant_id = :t AND entity_type = 'restaurant_order' AND action_type LIKE 'discount%'", t=s["id"])
    assert [tuple(x) for x in kept] == [("discount", "floor_boss")]


async def test_a_percentage_follows_the_bill_and_an_amount_never_goes_over_quietly(till):  # noqa: F811
    s = till
    giver = await _staff(s, "floor_boss", 10)
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": s["tea"], "qty": "2"})
        tea, path = order["lines"][1]["id"], f"/restaurant/orders/{order['id']}"
        await _give(c, s, order["id"], "percent", "10", h=giver)
        more = await _send(c, s, {"product_id": s["tea"]})
        assert (more["id"], float(more["total"])) == (order["id"], 198)
        await _give(c, s, order["id"], "amount", "22", h=giver)
        r = await c.post(f"{path}/lines/{tea}/cancel", json={"id": _id(), "reason": "زيادة"}, headers=s["h"])
        assert r.status_code == 200, r.text
        (now,) = await _open(c, s)
        assert (float(now["discount"]["off"]), float(now["discount"]["most"]), now["discount"]["over"], float(now["total"])) == (22, 18, True, 158)
        assert "18.00" in (await _pay(c, s, order["id"], "158.00", status=409))["detail"]
        assert await _sales(s) == 0
        await _give(c, s, order["id"], "amount", "18", h=giver)
        await _pay(c, s, order["id"], "162.00")


async def test_a_bill_in_their_hand_is_old_once_the_discount_changes(till):  # noqa: F811
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]})
        token = (await c.post("/auth/print-token", json={}, headers=s["h"])).json()["token"]

        async def paper():
            assert (await c.get(f"/restaurant/orders/{order['id']}/bill", params={"token": token})).status_code == 200
            return (await _open(c, s))[0]["bill_old"]

        assert await paper() is None
        assert (await _give(c, s, order["id"], "amount", "10"))["bill_old"] == "without"
        assert (await _give(c, s, order["id"]))["bill_old"] is None
        await _give(c, s, order["id"], "amount", "10")
        assert await paper() is None
        assert (await _give(c, s, order["id"], "percent", "10"))["bill_old"] == "other"
        assert (await _give(c, s, order["id"], "amount", "10"))["bill_old"] is None
        gone = await _give(c, s, order["id"])
        assert (gone["bill_old"], gone["discount"], float(gone["total"])) == ("other", None, 160)
        await _give(c, s, order["id"], "amount", "161", status=400)


@pytest.mark.parametrize(("included", "total"), [("true", "72.00"), ("false", "82.08")])
async def test_a_takeaway_is_discounted_and_paid_as_it_is_ordered(till, included, total):  # noqa: F811
    s = till
    for key, value in (("vat_registered", "true"), ("prices_include_vat", included), ("tax_number", "123456789")):
        await _sql(s, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (gen_random_uuid(), :t, :k, :v)", t=s["id"], k=key, v=value)
    less = {"kind": "percent", "value": "10"}
    send = {"id": _id(), "branch_id": s["here"], "lines": [{"id": _id(), "product_id": s["tea"], "qty": "4"}]}
    async with _client() as c:
        due = (await c.post("/restaurant/orders/price", json={**send, "discount": less}, headers=s["h"])).json()
        assert (float(due["before"]), float(due["off"]), float(due["total"])) == (80, 8, float(total))
        nobody = await _staff(s, "server", 0)
        assert (await c.post("/restaurant/orders/price", json={**send, "discount": less}, headers=nobody)).status_code == 400
        paid = await _pay(c, s, send["id"], total, send=send, discount=less)
        assert (float(paid["total"]), float(paid["order"]["discount"]["off"])) == (float(total), 8)
