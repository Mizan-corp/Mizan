"""A manager sends the sales a stopped cashier's till kept (pos/stopped_till.py): recorded as the cashier's, in
his shift, with who sent them; and nobody records a sale in the name of someone who can sign in."""
import os
import uuid

import pytest

from tests.test_empty_start import _rows, made  # noqa: F401  (the fixture)
from tests.test_user_rights import shop  # noqa: F401  (the fixture)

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


async def test_a_shift_he_opened_without_a_connection_is_opened_as_his(shop):  # noqa: F811
    await shop.hire("cashier")
    await shop.ok("boss", "PUT", f"/users/{shop.ids['cashier']}/warehouses", {"warehouse_ids": [shop.wh]})
    await shop.ok("boss", "PUT", f"/users/{shop.ids['cashier']}/access", {"active": False})
    out = await shop.ok("boss", "POST", "/shifts/open", {"warehouse_id": shop.wh, "initial_amount": "150", "cashier_id": shop.ids["cashier"]})
    assert (out["cashier_id"], out["cashier_name"], float(out["initial_amount"])) == (shop.ids["cashier"], "cashier", 150)
    log = await _rows(shop.tid, "SELECT user_id::text, details::json->>'cashier' FROM audit_log WHERE tenant_id = :t AND action_type = 'open_for'")
    assert [tuple(r) for r in log] == [(shop.ids["boss"], "cashier")]
