"""A table's bill paid by several people (docs: README.md): shares held for the order, then one sale with one invoice."""
import asyncio

import pytest

from app.activities.restaurant.modules.restaurant.tests.test_bill import _pay, _sales, _sql, till  # noqa: F401
from app.activities.restaurant.modules.restaurant.tests.test_orders import _id, _open, _send, open_shop, pytestmark  # noqa: F401
from tests.test_route_security_sweep import _client, _user


async def _share(c, s, order: str, total: str, paid: str, amount: str, *, lines=(), request=None, h=None, status=200, payments=None) -> dict:
    r = await c.post(f"/restaurant/orders/{order}/shares", headers=h or s["h"], json={
        "request_id": request or _id(), "total": total, "paid": paid, "amount": amount, "lines": [{"id": i, "qty": q} for i, q in lines],
        "payments": payments or [{"method": "cash", "amount": amount}]})
    assert r.status_code == status, r.text
    return r.json()


async def _back(c, s, order: str, share: str, *, h=None, status=200, request=None) -> dict:
    r = await c.post(f"/restaurant/orders/{order}/shares/{share}/back", headers=h or s["h"], json={"request_id": request or _id(), "reason": "غلط في المبلغ"})
    assert r.status_code == status, r.text
    return r.json()


async def _over(c, s, order: str, amount: str, share=None, *, status=200, request=None) -> dict:
    r = await c.post(f"/restaurant/orders/{order}/over", headers=s["h"], json={"request_id": request or _id(), "amount": amount, "share_id": share})
    assert r.status_code == status, r.text
    return r.json()


async def _cancel(c, s, order: str, line: str) -> dict:
    r = await c.post(f"/restaurant/orders/{order}/lines/{line}/cancel", json={"id": _id(), "reason": "زيادة"}, headers=s["h"])
    assert r.status_code == 200, r.text
    return r.json()


async def _shift(c, s) -> dict:
    ((shift,),) = await _sql(s, "SELECT id FROM shifts WHERE closed_at IS NULL")
    return (await c.get(f"/shifts/{shift}/summary", headers=s["h"])).json()


def _said(order: dict) -> tuple[float, float, list]:
    return float(order["total"]), float(order["already_paid"]), [(x["number"], float(x["left"])) for x in order["shares"]]


async def test_three_people_pay_one_bill(till):  # noqa: F811
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"], "qty": "2"}, {"product_id": s["tea"], "qty": "2"})
        (kofta, tea), o, press = [x["id"] for x in order["lines"]], order["id"], _id()
        assert _said(await _share(c, s, o, "360.00", "0", "100", request=press)) == (360, 100, [(1, 100)])
        assert _said(await _share(c, s, o, "360.00", "0", "100", request=press)) == (360, 100, [(1, 100)])  # the same press again
        await _share(c, s, o, "360.00", "0", "120", request=press, status=409)
        now = await _share(c, s, o, "360.00", "100", "60", lines=[(tea, "1"), (kofta, "0.25")])
        assert _said(now) == (360, 160, [(1, 100), (2, 60)])
        assert [float(x["covered"]) for x in now["lines"]] == [0.25, 1]
        await _share(c, s, o, "360.00", "160", "40", lines=[(tea, "2")], status=409)
        await _share(c, s, o, "360.00", "160", "200", status=409)  # that is the last one's
        await _share(c, s, o, "360.00", "160", "10.50", status=422)
        await _share(c, s, o, "360.00", "160", "50", payments=[{"method": "credit", "amount": "50"}], status=422)
        assert float((await _share(c, s, o, "360.00", "100", "50", status=409))["paid"]) == 160

        token = (await c.post("/auth/print-token", json={}, headers=s["h"])).json()["token"]
        paper = (await c.get(f"/restaurant/orders/{o}/bill", params={"token": token})).text
        assert all(x in paper for x in ("360.00", "اتدفع", "−160.00", "الباقي", "200.00"))
        his = (await c.get(f"/restaurant/orders/{o}/shares/{now['shares'][1]['id']}/receipt", params={"token": token})).text
        assert all(x in his for x in ("إيصال دفع", "60.00", "360.00", "باقي على الترابيزة", "0.25 × كفتة"))
        assert [(float(x["total"]), x["to_them"]) for x in (await _shift(c, s))["still_owed"]] == [(200, False)]

        assert float((await _pay(c, s, o, "360.00", status=409))["paid"]) == 160  # a screen that hasn't heard of the shares
        paid = await _pay(c, s, o, "360.00", paid="160", payments=[{"method": "cash", "amount": "200"}])
        assert (float(paid["total"]), paid["order"]["paid"]) == (360, True)
        assert sorted((p["method"], float(p["amount"])) for p in paid["payments"]) == [("cash", 200), ("held", 160)]
        await _back(c, s, o, press, status=409)
        assert float((await _shift(c, s))["expected_balance"]) == 460
        at, other = f"shares/{now['shares'][1]['id']}/receipt", await _send(c, s, {"product_id": s["tea"]}, table=None)
        assert (await c.get(f"/restaurant/orders/{o}/{at}")).status_code == 401
        assert (await c.get(f"/restaurant/orders/{other['id']}/{at}", params={"token": token})).status_code == 404
    assert await _sales(s) == 1


async def test_two_cashiers_never_take_the_same_money(till):  # noqa: F811
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]})
        url, body = f"/restaurant/orders/{order['id']}/shares", {"total": "160.00", "paid": "0", "amount": "90", "payments": [{"method": "cash", "amount": "90"}]}
        both = await asyncio.gather(*(c.post(url, json={**body, "request_id": _id()}, headers=s["h"]) for _ in range(2)))
        assert sorted(r.status_code for r in both) == [200, 409]
        assert _said((await _open(c, s))[0]) == (160, 90, [(1, 90)])


async def test_more_was_paid_than_the_bill_is_now(till):  # noqa: F811
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": s["tea"], "qty": "4"})
        o = order["id"]
        first = (await _share(c, s, o, "240.00", "0", "70"))["shares"][0]["id"]
        small = (await _share(c, s, o, "240.00", "70", "20"))["shares"][1]["id"]
        assert _said(await _cancel(c, s, o, order["lines"][0]["id"])) == (80, 90, [(1, 70), (2, 20)])
        assert [(float(x["total"]), x["to_them"]) for x in (await _shift(c, s))["still_owed"]] == [(10, True)]
        await _pay(c, s, o, "80.00", paid="90", payments=[], status=409)
        await _over(c, s, o, "10", status=409)  # he has to say whose it is
        await _over(c, s, o, "9", first, status=409)
        press = _id()
        for _ in range(2):
            assert _said(await _over(c, s, o, "10", first, request=press)) == (80, 80, [(1, 60), (2, 20)])
        assert small and (await _shift(c, s))["still_owed"] == []
        paid = await _pay(c, s, o, "80.00", paid="80", payments=[])
        assert [(p["method"], float(p["amount"])) for p in paid["payments"]] == [("held", 80)]
        assert float((await _shift(c, s))["expected_balance"]) == 180
    assert await _sales(s) == 1


async def test_nobody_alone_paid_what_goes_back(till):  # noqa: F811
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": s["tea"]})
        o = order["id"]
        await _share(c, s, o, "180.00", "0", "60")
        last = (await _share(c, s, o, "180.00", "60", "50"))["shares"][1]["id"]
        await _cancel(c, s, o, order["lines"][0]["id"])
        await _over(c, s, o, "90", last, status=409)
        assert _said(await _over(c, s, o, "90")) == (20, 20, [(1, 20), (2, 0)])  # the newest first
        await _pay(c, s, o, "20.00", paid="20", payments=[])


async def test_a_table_that_cancelled_everything_waits_for_its_money(till):  # noqa: F811
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]})
        o, share = order["id"], None
        share = (await _share(c, s, o, "160.00", "0", "100"))["shares"][0]["id"]
        await _cancel(c, s, o, order["lines"][0]["id"])
        assert _said((await _open(c, s))[0]) == (0, 100, [(1, 100)])
        gone = await _over(c, s, o, "100", share)
        assert gone["state"] == "cancelled" and await _open(c, s) == []
        assert float((await _shift(c, s))["expected_balance"]) == 100


async def test_a_share_given_back_is_owed_again(till):  # noqa: F811
    s = till
    waiter = await _user(s["id"], "server", ["restaurant:serve"])
    await _sql(s, "INSERT INTO user_warehouses (user_id, warehouse_id) SELECT id, :b FROM users WHERE tenant_id = :t ON CONFLICT DO NOTHING", b=s["here"], t=s["id"])
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": s["tea"]})
        o, tea = order["id"], order["lines"][1]["id"]
        first = (await _share(c, s, o, "180.00", "0", "20", lines=[(tea, "1")]))["shares"][0]["id"]
        await _share(c, s, o, "180.00", "20", "50")
        await _share(c, s, o, "180.00", "70", "10", h=waiter, status=403)
        await _back(c, s, o, first, h=waiter, status=403)
        for _ in range(2):
            now = await _back(c, s, o, first)
            assert _said(now) == (180, 50, [(2, 50)]) and float(now["lines"][1]["covered"]) == 0
        await _share(c, s, o, "180.00", "50", "20", request=first, status=409)
        assert _said(await _share(c, s, o, "180.00", "50", "20", lines=[(tea, "1")])) == (180, 70, [(1, 20), (2, 50)])
        assert float((await _shift(c, s))["expected_balance"]) == 170


@pytest.mark.parametrize("included", ["true", "false"])
async def test_each_dish_carries_its_part_of_the_bill(till, included):  # noqa: F811
    s = till
    for key, value in (("vat_registered", "true"), ("prices_include_vat", included), ("tax_number", "123456789")):
        await _sql(s, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (gen_random_uuid(), :t, :k, :v)", t=s["id"], k=key, v=value)
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": s["tea"], "qty": "3"}, {"product_id": s["koshary"], "options": [s["small"]]})
        r = await c.put(f"/restaurant/orders/{order['id']}/discount", json={"discount": {"kind": "percent", "value": "7"}}, headers=s["h"])
        now = await _cancel(c, s, r.json()["id"], order["lines"][2]["id"])
        assert sum(round(float(x["due"]) * 100) for x in now["lines"]) == round(float(now["total"]) * 100)
        assert float(now["lines"][2]["due"]) == 0 < float(now["lines"][1]["due"]) < float(now["lines"][0]["due"])
        paid = float((await _share(c, s, order["id"], now["total"], "0", "100"))["already_paid"])
        left = f"{float(now['total']) - paid:.2f}"  # the last one takes the piastres
        assert float((await _pay(c, s, order["id"], now["total"], paid="100", payments=[{"method": "cash", "amount": left}]))["total"]) == float(now["total"])


async def test_a_dish_returned_after_a_split_is_paid_out_whole(till):  # noqa: F811
    """The table is over: all of the dish's price leaves from one place, and nothing stays held for it."""
    s = till
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": s["tea"], "qty": "2"})
        await _share(c, s, order["id"], "200.00", "0", "120")
        sale = (await _pay(c, s, order["id"], "200.00", paid="120", payments=[{"method": "cash", "amount": "80"}]))["sale_id"]
        kofta = next(x for x in (await c.get(f"/sales/{sale}", headers=s["h"])).json()["items"] if float(x["unit_price"]) == 160)
        dish = {"items": [{"line_id": kofta["id"], "qty": "1"}]}
        asked = await c.post(f"/sales/{sale}/partial-return", json=dish, headers=s["h"])
        assert (asked.status_code, asked.json()["code"], float(asked.json()["about"]["amount"])) == (400, "choose_place", 160), asked.text
        assert float((await _shift(c, s))["expected_balance"]) == 300  # nothing moved until a place is picked
        r = await c.post(f"/sales/{sale}/partial-return", json={**dish, "out_of": {"method": "cash"}}, headers=s["h"])
        assert r.status_code == 200, r.text
        assert float((await _shift(c, s))["expected_balance"]) == 140
    assert (await _sql(s, "SELECT COUNT(*) FROM held_uses WHERE amount < 0"))[0][0] == 0


async def test_a_share_by_bank_names_its_account_and_goes_back_out_of_it(till):  # noqa: F811
    s = till
    async with _client() as c:
        ours, other = [(await c.post("/safes", json={"name": name, "safe_type": "bank"}, headers=s["h"])).json()["id"] for name in ("بنك مصر", "CIB")]
        async def holds() -> list[float]:
            return [float((await _sql(s, "SELECT balance FROM safes WHERE id = :i", i=i))[0][0]) for i in (ours, other)]
        o = (await _send(c, s, {"product_id": s["kofta"]}))["id"]
        await _share(c, s, o, "160.00", "0", "50", payments=[{"method": "cash", "amount": "50", "safe_id": ours}], status=422)
        share = (await _share(c, s, o, "160.00", "0", "50", payments=[{"method": "bank", "amount": "50", "safe_id": ours}]))["shares"][0]["id"]
        assert await holds() == [50, 0]
        await _back(c, s, o, share)
        assert await holds() == [0, 0]
