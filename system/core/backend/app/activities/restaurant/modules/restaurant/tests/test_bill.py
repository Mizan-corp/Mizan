"""The bill of an order and its payment: the money, the invoice and the table in one step (docs: README.md)."""
import asyncio
import uuid

import pytest
from sqlalchemy import text

from app.activities.restaurant.modules.restaurant.tests.test_orders import _id, _kitchen, _open, _send, open_shop, pytestmark  # noqa: F401
from app.db.base import AsyncSessionLocal
from app.framework.activation import set_active_modules
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_route_security_sweep import _client, _user


async def _sql(shop, statement: str, **params) -> list:
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, shop["id"])
        result = await db.execute(text(statement), params)
        rows = list(result.all()) if result.returns_rows else []
        await db.commit()
        return rows


@pytest.fixture
async def till(open_shop):  # noqa: F811
    """The shop with its drawer open."""
    async with _client() as c:
        r = await c.post("/shifts/open", headers=open_shop["h"], json={"warehouse_id": open_shop["here"], "initial_amount": "100"})
        assert r.status_code in (200, 201), r.text
    return open_shop


async def _pay(c, shop, order: str, total: str, *, status=200, request=None, h=None, payments=None, **more) -> dict:
    body = {"request_id": request or _id(), "total": total, "payments": [{"method": "cash", "amount": total}] if payments is None else payments, **more}
    r = await c.post(f"/restaurant/orders/{order}/pay", json=body, headers=h or shop["h"])
    assert r.status_code == status, r.text
    return r.json()


async def _sales(shop) -> int:
    return (await _sql(shop, "SELECT count(*) FROM sales"))[0][0]


async def test_a_table_is_paid_and_free_in_one_step(till):
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["koshary"], "qty": "2", "options": [s["big"], s["sauce"], s["no_onion"]], "note": "شطة على جنب"},
                            {"product_id": s["koshary"], "options": [s["small"]]}, {"product_id": s["tea"], "qty": "3"})
        tea = order["lines"][2]["id"]
        await c.post(f"/restaurant/orders/{order['id']}/lines/{tea}/cancel", json={"id": _id(), "qty": "1", "reason": "زيادة"}, headers=s["h"])
        for t in (await _kitchen(c, s))["tickets"]:
            await c.put(f"/restaurant/tickets/{t['id']}/done", headers=s["h"])
        await c.put(f"/restaurant/orders/{order['id']}/bill", json={}, headers=s["h"])
        (now,) = await _open(c, s)
        assert (float(now["total"]), float(now["tax"]), now["state"]) == (245, 0, "bill")
        paid = await _pay(c, s, order["id"], "245.00")
        assert (paid["order"]["paid"], paid["order"]["handed_over"], paid["already_recorded"], float(paid["total"])) == (True, True, False, 245)
        assert [(p["method"], float(p["amount"])) for p in paid["payments"]] == [("cash", 245)]
        assert await _open(c, s) == []
        lines = await _sql(s, "SELECT i.qty, i.unit_price, i.note FROM sale_items i ORDER BY i.unit_price")
        assert [(float(q), float(p), n) for q, p, n in lines] == [(2, 20, None), (1, 45, "صغير"), (2, 80, "كبير، دقة زيادة، من غير بصل، شطة على جنب")]
        ((module, record, notes),) = await _sql(s, "SELECT from_module, from_record, notes FROM sales")
        assert (module, str(record), notes) == ("restaurant", order["id"], "ترابيزة 1، طلب 1")
        # The table takes a new party, on an order of its own.
        assert (await _send(c, s, {"product_id": s["tea"]}))["id"] != order["id"]


async def test_a_second_tap_and_another_device_pay_once(till):
    s = till
    async with _client() as c:
        order, press = await _send(c, s, {"product_id": s["kofta"]}), _id()
        both = await asyncio.gather(*(_pay(c, s, order["id"], "160.00", request=press) for _ in range(2)))
        assert sorted(x["already_recorded"] for x in both) == [False, True] and both[0]["sale_id"] == both[1]["sale_id"]
        # Late, and with other figures: what was recorded comes back.
        late = await _pay(c, s, order["id"], "999.00", request=press, payments=[{"method": "bank", "amount": "999.00"}])
        assert late["already_recorded"] and [(p["method"], float(p["amount"])) for p in late["payments"]] == [("cash", 160)]
        other = await _pay(c, s, order["id"], "160.00", status=409)
        assert both[0]["invoice_number"] in other["detail"] and both[0]["invoice_number"] in other["detail_en"] and other["total"] is None
    assert await _sales(s) == 1


async def test_an_old_total_is_refused(till):
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]})
        await _send(c, s, {"product_id": s["tea"]})
        refused = await _pay(c, s, order["id"], "160.00", status=409)
        assert float(refused["total"]) == 180 and "180.00" in refused["detail"]
        assert await _sales(s) == 0 and not (await _open(c, s))[0]["paid"]
        await _pay(c, s, order["id"], "180.00")


async def test_food_still_on_the_fire_keeps_a_paid_table(till):
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]})
        paid = (await _pay(c, s, order["id"], "160.00"))["order"]
        assert (paid["paid"], paid["handed_over"]) == (True, False)
        assert (await _send(c, s, {"product_id": s["tea"]}, status=409))["detail"].startswith("الطلب ده اتدفع")
        (ticket,) = (await _kitchen(c, s))["tickets"]
        await c.put(f"/restaurant/tickets/{ticket['id']}/done", headers=s["h"])
        assert (await _open(c, s))[0]["state"] == "ready"
        await c.post(f"/restaurant/orders/{order['id']}/handed-over", headers=s["h"])
        assert await _open(c, s) == []


async def test_a_table_whose_kitchen_works_on_paper_is_free_once_paid(till):
    s = till
    async with _client() as c:
        for station in ("kitchen", "bar"):
            await _sql(s, "UPDATE restaurant_stations SET how = 'paper' WHERE id = :id", id=uuid.UUID(s[station]))
        order = await _send(c, s, {"product_id": s["kofta"]})
        await _pay(c, s, order["id"], "160.00")
        assert await _open(c, s) == []
        # Someone at the counter is still waiting for theirs.
        away = await _send(c, s, {"product_id": s["tea"]}, table=None)
        await _pay(c, s, away["id"], "20.00")
        assert [(o["paid"], o["to_carry"]) for o in await _open(c, s)] == [(True, True)]


async def test_a_takeaway_is_paid_as_it_is_ordered(till):
    s = till
    async with _client() as c:
        new = {"id": _id(), "branch_id": s["here"], "call_out": "منى", "lines": [{"id": _id(), "product_id": s["tea"], "qty": "2"}]}
        due = (await c.post("/restaurant/orders/price", json=new, headers=s["h"])).json()
        assert float(due["total"]) == 40 and await _open(c, s) == []
        # Money that isn't there sends nothing.
        await _pay(c, s, new["id"], "40.00", status=400, payments=[{"method": "cash", "amount": "10.00"}], send=new)
        assert await _open(c, s) == [] and (await _kitchen(c, s))["tickets"] == []
        press = _id()
        paid = await _pay(c, s, new["id"], "40.00", request=press, send=new)
        assert (paid["order"]["paid"], paid["order"]["call_out"], paid["order"]["state"]) == (True, "منى", "making")
        assert [t["call_out"] for t in (await _kitchen(c, s))["tickets"]] == ["منى"]
        assert (await _pay(c, s, new["id"], "40.00", request=press, send=new))["already_recorded"]
        assert len((await _kitchen(c, s))["tickets"]) == 1 and await _sales(s) == 1
        # A dish that ran out stops the money too, and is named.
        await c.put(f"/restaurant/menu/dishes/{s['tea']}/sold-out", json={"branch_id": s["here"], "sold_out": True}, headers=s["h"])
        again = {**new, "id": _id(), "lines": [{"id": _id(), "product_id": s["tea"]}]}
        refused = await _pay(c, s, again["id"], "20.00", status=409, send=again)
        assert [x["why"] for x in refused["lines"]] == ["sold_out"]
        # A table's order is sent first: another party may have it open.
        await _pay(c, s, again["id"], "20.00", status=422, send={**again, "table_id": s["tables"][0]})
        await _pay(c, s, _id(), "20.00", status=422, send=again)
    assert await _sales(s) == 1


async def test_vat_on_top_is_in_what_they_pay(till):
    s = till
    for key, value in (("vat_registered", "true"), ("prices_include_vat", "false"), ("tax_number", "123456789")):
        await _sql(s, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, :k, :v)", i=uuid.uuid4(), t=s["id"], k=key, v=value)
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": s["tea"]})
        assert (float(order["total"]), float(order["tax"])) == (205.2, 25.2)
        await _pay(c, s, order["id"], "180.00", status=409)
        paid = await _pay(c, s, order["id"], "205.20")
        assert float(paid["total"]) == 205.2


async def test_a_weighed_dish_comes_to_the_same_on_the_order_and_the_invoice(till):
    s = till
    async with _client() as c:
        order = await _send(c, s, *({"product_id": s["koshary"], "qty": "0.333", "options": [s["small"]]} for _ in range(3)))
        assert float((await _pay(c, s, order["id"], order["total"]))["total"]) == float(order["total"])


async def test_who_takes_the_money(till):
    s = till
    waiter, stranger = await _user(s["id"], "waiter"), await _user(s["id"], "stranger", ["restaurant:serve", "pos"])
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]})
        await _pay(c, s, order["id"], "160.00", status=403, h=waiter)
        await _pay(c, s, order["id"], "160.00", status=404, h=stranger)
        await _pay(c, s, _id(), "160.00", status=404)
        # Nobody pays in cash into a drawer that isn't open.
        cashier = await _user(s["id"], "admin")
        assert (await _pay(c, s, order["id"], "160.00", status=400, h=cashier))["detail"]
    assert await _sales(s) == 0


async def test_the_paper_on_the_table_is_no_invoice(till):
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["koshary"], "options": [s["big"]], "note": "شطة <كتير>"}, {"product_id": s["tea"], "qty": "2"})
        token = (await c.post("/auth/print-token", json={}, headers=s["h"])).json()["token"]
        r = await c.get(f"/restaurant/orders/{order['id']}/bill", params={"token": token})
        assert r.status_code == 200, r.text
        assert all(x in r.text for x in ("الحساب", "قبل الدفع", "ترابيزة 1", "كشري", "كبير، شطة &lt;كتير&gt;", "115")) and "فاتورة" not in r.text
        english = (await c.get(f"/restaurant/orders/{order['id']}/bill", params={"token": token, "lang": "en"})).text
        assert "Not paid yet" in english and "Table 1" in english
        assert (await c.get(f"/restaurant/orders/{order['id']}/bill")).status_code == 401
        await _pay(c, s, order["id"], "115.00")
        assert (await c.get(f"/restaurant/orders/{order['id']}/bill", params={"token": token})).status_code == 409
        # The paper asks for the module itself: with the restaurant off there is none.
        current_tenant_id.set(s["id"])
        async with AsyncSessionLocal() as db:
            await set_active_modules(db, ["pos", "inventory"])
            await db.commit()
        assert (await c.get(f"/restaurant/orders/{order['id']}/bill", params={"token": token})).status_code == 403
    assert await _sales(s) == 1


async def test_a_bill_printed_and_then_made_smaller_is_on_record(till):
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": s["tea"], "qty": "2"})
        token = (await c.post("/auth/print-token", json={}, headers=s["h"])).json()["token"]
        for _ in range(2):
            assert (await c.get(f"/restaurant/orders/{order['id']}/bill", params={"token": token})).status_code == 200
        r = await c.post(f"/restaurant/orders/{order['id']}/lines/{order['lines'][0]['id']}/cancel", json={"id": _id(), "reason": "غلط"}, headers=s["h"])
        assert r.status_code == 200, r.text
    rows = await _sql(s, "SELECT action_type, reason, user_name, branch_id FROM audit_log WHERE entity_type = 'restaurant_order' ORDER BY created_at")
    assert [(a, note) for a, note, _, _ in rows] == [
        ("print_bill", "طبع حساب ترابيزة 1، طلب 1 بمبلغ 200.00، المرة رقم 1"), ("print_bill", "طبع حساب ترابيزة 1، طلب 1 بمبلغ 200.00، المرة رقم 2"),
        ("cancel_line", "إلغاء 1 كفتة من طلب 1 بعد ما الحساب اتطبع: غلط")]
    assert all(who and str(branch) == s["here"] for _, _, who, branch in rows)


async def test_closing_the_drawer_shows_who_still_owes(till):
    s = till
    async with _client() as c:
        async def owed():
            shift = (await _sql(s, "SELECT id FROM shifts WHERE closed_at IS NULL"))[0][0]
            r = await c.get(f"/shifts/{shift}/summary", headers=s["h"])
            assert r.status_code == 200, r.text
            return [(x["name"], x["name_en"], float(x["total"])) for x in r.json()["still_owed"]]

        assert await owed() == []
        await _send(c, s, {"product_id": s["kofta"]})
        left = await _send(c, s, {"product_id": s["tea"]}, table=None, call_out="منى")
        (ticket,) = (await _kitchen(c, s, "bar"))["tickets"]
        await c.put(f"/restaurant/tickets/{ticket['id']}/done", headers=s["h"])
        await c.post(f"/restaurant/orders/{left['id']}/handed-over", headers=s["h"])
        # Whoever has left comes first; a table that is still eating after them.
        assert await owed() == [("تيك أواي 2، منى", "Takeaway 2, منى", 20), ("ترابيزة 1، طلب 1", "Table 1, Order 1", 160)]
        await _pay(c, s, left["id"], "20.00")
        assert [name for name, *_ in await owed()] == ["ترابيزة 1، طلب 1"]
