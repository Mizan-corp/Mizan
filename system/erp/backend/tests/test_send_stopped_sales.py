"""A manager sends the sales a stopped cashier's till kept (pos/stopped_till.py): recorded as the cashier's, in
his shift, with who sent them; and nobody records a sale in the name of someone who can sign in."""
import os
import uuid
from datetime import UTC, datetime

import pytest

from app.platform.auth.security import create_access_token
from tests.test_empty_start import _rows, made  # noqa: F401  (the fixture)
from tests.test_user_rights import PASSWORD, shop  # noqa: F401  (the fixture)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture
async def till(shop):  # noqa: F811
    """A cashier with an open shift and a sale his till hasn't sent."""
    s = shop
    await s.hire("cashier")
    await s.ok("boss", "PUT", f"/users/{s.ids['cashier']}/warehouses", {"warehouse_ids": [s.wh]})
    s.product = await s.ok("boss", "POST", "/products", {"name": "خلاط", "retail_price": "100", "wholesale_price": "90", "cost_price": "60",
                                                         "opening_qty": "10", "opening_warehouse_id": s.wh})
    s.shift = await s.ok("cashier", "POST", "/shifts/open", {"warehouse_id": s.wh, "initial_amount": "200"})
    return s


def _kept(s, **kw):
    return {"warehouse_id": s.wh, "shift_id": s.shift["id"], "local_id": str(uuid.uuid4()), "payment_method": "cash",
            "items": [{"product_id": s.product["id"], "qty": "1", "unit_price": "100"}], "sold_by": s.ids["cashier"], **kw}


async def _stop(s, active=False):
    await s.ok("boss", "PUT", f"/users/{s.ids['cashier']}/access", {"active": active})


async def _sales(s):
    return await _rows(s.tid, "SELECT id::text, cashier_id::text, created_by::text, sent_by::text, shift_id::text, net_total FROM sales WHERE tenant_id = :t")


async def test_sent_by_a_manager_and_still_the_cashiers(till):
    await _stop(till)
    kept = _kept(till)
    sale = await till.ok("boss", "POST", "/sales", kept)
    again = await till.ok("boss", "POST", "/sales", kept)  # the answer was lost, and it goes out again
    assert again["id"] == sale["id"]
    cashier, boss = till.ids["cashier"], till.ids["boss"]
    assert [tuple(r) for r in await _sales(till)] == [(sale["id"], cashier, cashier, boss, till.shift["id"], 100)]

    # His name in the list, both on the invoice, and both in the log.
    row = next(r for r in await till.ok("boss", "GET", "/sales") if r["id"] == sale["id"])
    assert row["created_by_name"] == "cashier"
    detail = await till.ok("boss", "GET", f"/sales/{sale['id']}")
    who = (await _rows(till.tid, f"SELECT full_name FROM users WHERE tenant_id = :t AND id = '{boss}'"))[0][0]
    assert (detail["sold_by_name"], detail["sent_by_name"]) == ("cashier", who)
    log = await _rows(till.tid, "SELECT user_id::text, details::json->>'sold_by' FROM audit_log WHERE tenant_id = :t AND entity_type = 'sale' "
                                "AND action_type = 'create'")
    assert [tuple(r) for r in log] == [(boss, "cashier")]

    # The cash is in his drawer: what the manager who counts it is told to find.
    summary = await till.ok("boss", "GET", f"/shifts/{till.shift['id']}/summary")
    assert float(summary["expected_balance"]) == 300


async def test_one_he_sent_himself_is_not_recorded_again(till):
    kept = _kept(till)
    his = await till.ok("cashier", "POST", "/sales", {k: v for k, v in kept.items() if k != "sold_by"})
    await _stop(till)
    assert (await till.ok("boss", "POST", "/sales", kept))["id"] == his["id"]
    assert [r[3] for r in await _sales(till)] == [None]


async def test_only_for_a_stopped_cashier_and_only_by_who_approves(till):
    await till.hire("other")
    await till.hire("clerk", grants=["pos", "sales", "shifts"])
    for name in ("other", "clerk"):
        await till.ok("boss", "PUT", f"/users/{till.ids[name]}/warehouses", {"warehouse_ids": [till.wh]})
    opens = {"warehouse_id": till.wh, "initial_amount": "50", "cashier_id": till.ids["cashier"]}
    asked = f"/shifts/stopped-cashiers?ids={till.ids['cashier']}&ids={till.ids['other']}"

    for path, body in (("/sales", _kept(till)), ("/shifts/open", opens)):  # he is at work
        r = await till.ask("boss", "POST", path, body)
        assert r.status_code == 403, r.text
    assert await till.ok("boss", "GET", asked) == []

    await _stop(till)
    for who in ("other", "clerk"):
        for path, body in (("/sales", _kept(till)), ("/shifts/open", opens)):
            r = await till.ask(who, "POST", path, body)
            assert r.status_code == 403, (who, path, r.text)
        assert await till.ok(who, "GET", asked) == []
    assert await _sales(till) == []
    assert await till.ok("boss", "GET", asked) == [{"id": till.ids["cashier"], "full_name": "cashier"}]


async def test_another_shops_cashier_is_nobody_here(till, made):  # noqa: F811
    from tests.test_empty_start import _new

    await _stop(till)
    _tid, other = await _new(made, plan="enterprise", scale="medium")
    till.tokens["stranger"] = other
    wh = (await till.ok("stranger", "GET", "/stock/warehouses"))[0]["id"]
    assert await till.ok("stranger", "GET", f"/shifts/stopped-cashiers?ids={till.ids['cashier']}") == []
    r = await till.ask("stranger", "POST", "/shifts/open", {"warehouse_id": wh, "initial_amount": "0", "cashier_id": till.ids["cashier"]})
    assert r.status_code == 403


async def _opening(s, shift_id):
    """What the audit log says of an opening (what, by whom, whose), and who the shift says opened it in his name."""
    row = (await _rows(s.tid, "SELECT action_type, user_id::text, details::json->>'cashier' FROM audit_log WHERE tenant_id = :t "
                              f"AND entity_type = 'shift' AND entity_id = '{shift_id}'"))[0]
    return (*row, (await s.ok("boss", "GET", f"/shifts/{shift_id}/summary"))["opened_by_name"])


async def test_a_shift_he_opened_without_a_connection_is_opened_as_his(shop):  # noqa: F811
    await shop.hire("cashier")
    await shop.ok("boss", "PUT", f"/users/{shop.ids['cashier']}/warehouses", {"warehouse_ids": [shop.wh]})
    await shop.ok("boss", "PUT", f"/users/{shop.ids['cashier']}/access", {"active": False})
    out = await shop.ok("boss", "POST", "/shifts/open", {"warehouse_id": shop.wh, "initial_amount": "150", "cashier_id": shop.ids["cashier"],
                                                          "cashier_opened": True})
    assert (out["cashier_id"], out["cashier_name"], float(out["initial_amount"])) == (shop.ids["cashier"], "cashier", 150)
    assert await _opening(shop, out["id"]) == ("open_sent", shop.ids["boss"], "cashier", None)


async def _sold_offline_then_closed(s, counted="220", waiting=True):
    """The tester's case: he sold 20 with no connection, was stopped, and his shift was closed from another device."""
    await s.ok("boss", "POST", "/hr/employees", {"name": "كاشير", "monthly_salary": "3000", "user_id": s.ids["cashier"]})
    cable = await s.ok("boss", "POST", "/products", {"name": "كابل", "retail_price": "20", "wholesale_price": "18", "cost_price": "10",
                                                     "opening_qty": "10", "opening_warehouse_id": s.wh})
    kept = _kept(s, created_at=datetime.now(UTC).isoformat(), items=[{"product_id": cable["id"], "qty": "1", "unit_price": "20"}])
    await _stop(s)
    closed = await s.ok("boss", "POST", f"/shifts/{s.shift['id']}/close-with-manager",
                        {"closing_balance": counted, "manager_id": s.ids["boss"], "manager_password": PASSWORD, "sales_waiting": waiting})
    return kept, closed


async def _pay(s):
    return [(r[0], float(r[1])) for r in await _rows(s.tid, "SELECT record_type, amount FROM hr_advances WHERE tenant_id = :t ORDER BY created_at")]


async def _shift_now(s):
    out = await s.ok("boss", "GET", f"/shifts/{s.shift['id']}/summary")
    return {k: float(out[k]) for k in ("expected_balance", "variance", "pay_to_settle")} | {"late": out["late_count"]}


async def test_closed_before_his_sale_arrived_it_is_no_bonus_and_his_next_shift_does_not_expect_it(till):
    kept, closed = await _sold_offline_then_closed(till)
    assert closed["variance"] == 20
    assert await _pay(till) == []  # it said «زيادة 20» was his bonus
    assert await _shift_now(till) == {"expected_balance": 200, "variance": 20, "pay_to_settle": 20, "late": 0}

    sale = await till.ok("boss", "POST", "/sales", kept)
    assert [(r[0], r[4]) for r in await _sales(till)] == [(sale["id"], till.shift["id"])]
    assert await _shift_now(till) == {"expected_balance": 220, "variance": 0, "pay_to_settle": 0, "late": 1}
    assert await _pay(till) == []

    await _stop(till, active=True)
    login = (await _rows(till.tid, f"SELECT username FROM users WHERE tenant_id = :t AND id = '{till.ids['cashier']}'"))[0][0]
    till.tokens["cashier"] = {"Authorization": "Bearer " + create_access_token(
        {"sub": till.ids["cashier"], "role": "cashier", "username": login, "tid": str(till.tid)})}
    new = await till.ok("cashier", "POST", "/shifts/open", {"warehouse_id": till.wh, "initial_amount": "0"})
    assert float((await till.ok("cashier", "GET", f"/shifts/{new['id']}/summary"))["expected_balance"]) == 0


async def test_a_shortage_goes_on_his_pay_at_once_and_a_late_sale_adds_to_it(till):
    """Sales on the way only raise what the drawer should hold: 20 missing is missing, and becomes 40."""
    kept, closed = await _sold_offline_then_closed(till, counted="180")
    assert (closed["variance"], await _pay(till)) == (-20, [("خصم", 20)])
    await till.ok("boss", "POST", "/sales", kept)
    assert await _shift_now(till) == {"expected_balance": 220, "variance": -40, "pay_to_settle": 0, "late": 1}
    assert await _pay(till) == [("خصم", 20), ("خصم", 20)]


async def test_a_surplus_that_a_late_sale_turns_into_a_shortage(till):
    kept, _ = await _sold_offline_then_closed(till, counted="205")
    assert (await _pay(till), (await _shift_now(till))["pay_to_settle"]) == ([], 5)
    await till.ok("boss", "POST", "/sales", kept)
    assert await _shift_now(till) == {"expected_balance": 220, "variance": -15, "pay_to_settle": 0, "late": 1}
    assert await _pay(till) == [("خصم", 15)]
    again = {**kept, "local_id": str(uuid.uuid4())}
    await till.ok("boss", "POST", "/sales", again)  # nothing over is left: all of the next one is short
    assert await _pay(till) == [("خصم", 15), ("خصم", 20)]


async def test_a_surplus_no_sale_explains_stays_on_the_shift_and_is_told_of(till):
    kept, _ = await _sold_offline_then_closed(till, counted="250")
    await till.ok("boss", "POST", "/sales", kept)
    assert await _shift_now(till) == {"expected_balance": 220, "variance": 30, "pay_to_settle": 30, "late": 1}
    assert await _pay(till) == []
    note = (await _rows(till.tid, "SELECT body FROM notifications WHERE tenant_id = :t AND type = 'shift_alert'"))[0][0]
    assert "والزيادة الباقية لم تُسجَّل على مرتب الكاشير: 30.00 ج.م" in note


async def test_with_nothing_waiting_the_difference_is_on_his_pay_as_before(till):
    await _sold_offline_then_closed(till, counted="195", waiting=False)
    assert await _pay(till) == [("خصم", 5)]
    assert await _shift_now(till) == {"expected_balance": 200, "variance": -5, "pay_to_settle": 0, "late": 0}


async def test_handing_his_drawer_over_leaves_a_surplus_off_his_pay_too(till):
    await till.hire("ali")
    await till.ok("boss", "PUT", f"/users/{till.ids['ali']}/warehouses", {"warehouse_ids": [till.wh]})
    await till.ok("boss", "POST", "/hr/employees", {"name": "كاشير", "monthly_salary": "3000", "user_id": till.ids["cashier"]})
    await _stop(till)
    await till.ok("boss", "POST", f"/shifts/{till.shift['id']}/transfer", {"to_user_id": till.ids["ali"], "amount": "220", "sales_waiting": True})
    assert await _pay(till) == []
    assert (await _shift_now(till))["pay_to_settle"] == 20
    row = (await _rows(till.tid, "SELECT details::json->>'difference', branch_id::text FROM audit_log WHERE tenant_id = :t AND action_type = 'transfer'"))[0]
    assert (float(row[0]), row[1]) == (20, till.wh)


async def test_a_stopped_cashiers_till_is_away_at_once_and_says_since_when(till):
    path = f"/shifts?cashier_id={till.ids['cashier']}&open_only=true"
    assert (await till.ok("boss", "GET", path))[0]["till_seen_at"] is None
    at = (await till.ok("cashier", "GET", f"/pos/offline?warehouse_id={till.wh}"))["at"]
    summary = f"/shifts/{till.shift['id']}/summary"
    assert (await till.ok("boss", "GET", summary))["till_away_since"] is None  # heard from just now, and he is at work
    await _stop(till)
    seen = [(await till.ok("boss", "GET", path))[0]["till_seen_at"], (await till.ok("boss", "GET", summary))["till_away_since"]]
    assert [datetime.fromisoformat(s) for s in seen] == [datetime.fromisoformat(at)] * 2


async def test_sold_after_his_shift_was_closed_elsewhere_goes_into_a_new_one_of_his(till):
    kept, _ = await _sold_offline_then_closed(till, counted="200")
    kept["created_at"] = datetime.now(UTC).isoformat()
    r = await till.ask("boss", "POST", "/sales", kept)
    assert r.status_code == 400 and "لا توجد وردية مفتوحة" in r.json()["detail"]
    new = await till.ok("boss", "POST", "/shifts/open", {"warehouse_id": till.wh, "initial_amount": "0", "cashier_id": till.ids["cashier"],
                                                         "opened_at": kept["created_at"]})
    who = (await _rows(till.tid, f"SELECT full_name FROM users WHERE tenant_id = :t AND id = '{till.ids['boss']}'"))[0][0]
    assert await _opening(till, new["id"]) == ("open_for", till.ids["boss"], "cashier", who)
    assert (await till.ok("boss", "GET", f"/shifts/{till.shift['id']}/summary"))["opened_by_name"] is None  # his own
    await till.ok("boss", "POST", "/sales", kept)
    assert [r[4] for r in await _sales(till)] == [new["id"]]
    assert float((await till.ok("boss", "GET", f"/shifts/{new['id']}/summary"))["expected_balance"]) == 20
