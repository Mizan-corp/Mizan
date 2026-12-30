"""A pharmacy sells a controlled medicine by the box and by the strip (inventory/services/small_unit.py): a box is one box, out of one batch
while one has it whole, and what comes back goes to the batch it left. The controlled register says strips where it counts them."""
from datetime import timedelta
from decimal import Decimal as D

from app.platform.tenancy import clock
from tests.test_order_is_a_sale import _sql
from tests.test_pharmacy_counts import _call, _shelf
from tests.test_prescription_every_road import CONTROLLED, PRESCRIPTION, _pharmacy, cleanup_db_connections, pytestmark  # noqa: F401


async def _shop(first: int, second: int) -> dict:
    """The batch that expires first has `first` strips and the other `second`; a box holds 3, at 114, and a strip is 38."""
    env = await _pharmacy(**CONTROLLED)
    p = {"p": env["product_id"], "t": env["tenant_id"], "w": env["warehouse_id"]}
    await _sql(env, "UPDATE products SET unit = 'علبة', small_unit = 'شريط', per_unit = 3 WHERE id = :p AND tenant_id = :t", p=p["p"], t=p["t"])
    await _sql(env, "UPDATE batches_lots SET qty = :q WHERE product_id = :p AND tenant_id = :t", q=first, p=p["p"], t=p["t"])
    await _sql(env, "INSERT INTO batches_lots (id, tenant_id, product_id, warehouse_id, batch_number, expiry_date, qty, status) "
                    "VALUES (gen_random_uuid(), :t, :p, :w, 'B-2', :e, :q, 'active')", q=second, e=clock.today() + timedelta(days=600), **p)
    await _sql(env, "UPDATE stock_balances SET qty = :q WHERE product_id = :p AND warehouse_id = :w", q=first + second, p=p["p"], w=p["w"])
    return env


async def _sell(env, *lines) -> dict:
    return await _call(env, "POST", "/sales", json={"warehouse_id": str(env["warehouse_id"]), "extra": PRESCRIPTION, "items": [
        {"product_id": str(env["product_id"]), "qty": str(qty), "unit_price": "38" if small else "114", "small": small} for qty, small in lines]})


async def _register(env) -> list:
    rows = await _sql(env, "SELECT batch_number, quantity, unit FROM pharmacy_controlled_logs WHERE tenant_id = :t ORDER BY logged_at, batch_number", t=env["tenant_id"])
    return [(r["batch_number"], r["quantity"], r["unit"]) for r in rows]


async def test_a_box_comes_out_of_the_first_batch_that_has_one():
    env = await _shop(2, 10)
    await _sell(env, (1, False))
    assert await _shelf(env, env["product_id"]) == {"B-1": 2, "B-2": 7}
    await _sell(env, (1, True))  # a strip does come out of what expires first
    assert await _shelf(env, env["product_id"]) == {"B-1": 1, "B-2": 7}
    assert await _register(env) == [("B-2", 1, None), ("B-1", 1, "شريط")]


async def test_a_box_of_what_two_batches_have_left_goes_back_to_both():
    env = await _shop(1, 5)
    sale = await _sell(env, (2, False))  # one whole box, and one put together
    assert await _shelf(env, env["product_id"]) == {}
    assert await _register(env) == [("B-1", 1, "شريط"), ("B-2", 5, "شريط")]
    back = {"items": [{"line_id": sale["items"][0]["id"], "qty": "1"}]}
    await _call(env, "POST", f"/sales/{sale['id']}/partial-return", json=back)
    assert await _shelf(env, env["product_id"]) == {"B-1": 1, "B-2": 2}
    await _call(env, "POST", f"/sales/{sale['id']}/partial-return", json=back)
    assert await _shelf(env, env["product_id"]) == {"B-1": 1, "B-2": 5}


async def test_strips_out_of_two_batches_and_a_sale_cancelled():
    env = await _shop(2, 10)
    sale = await _sell(env, (4, True), (1, False))
    assert await _shelf(env, env["product_id"]) == {"B-2": 5}
    kept, = [i["extra"] for i in sale["items"] if i["small"]]
    assert [(b["batch_number"], D(str(b["qty"])), b["small"]) for b in kept["batches"]] == [("B-1", 2, True), ("B-2", 2, True)]
    await _call(env, "PUT", f"/sales/{sale['id']}/cancel")
    assert await _shelf(env, env["product_id"]) == {"B-1": 2, "B-2": 10}
    balance, = await _sql(env, "SELECT qty FROM stock_balances WHERE product_id = :p AND warehouse_id = :w", p=env["product_id"], w=env["warehouse_id"])
    assert balance["qty"] == 12
