"""Stock below zero when the books open: a branch sold more than it had recorded. A balance is the sum of its movements, so the next count
is worked out from that number, and the opening entry has to begin from it too: left out, the count put goods in the books that aren't
on the shelf, and nothing took them out again."""
from decimal import Decimal as D

import pytest

from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.services.stock import apply_movement, forget, mark_known
from app.db.base import AsyncSessionLocal
from app.framework.loader import registry
from app.platform.tenancy.context import bind_tenant
from tests.shortage_steps import call
from tests.test_accounting_ledger import _balances
from tests.test_opening_advances import _books_on, _opened
from tests.test_ready_finance import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _shop


async def _in_the_books(env) -> tuple[D, bool]:
    """(what the inventory account holds, whether it is what the stock is worth)"""
    [check] = [i for i in (await call(env, "GET", "/accounting/reconciliation", "accountant"))["items"] if i["key"] == "inventory"]
    return (await _balances()).get("inventory", D(0)), check["ok"]


@pytest.mark.parametrize("elsewhere", [0, 10])
async def test_a_piece_sold_below_zero_before_the_books_opened_is_counted_after(elsewhere):
    env = await _shop(False)
    async with AsyncSessionLocal() as s:  # 50 in the first branch, at 60 each
        await bind_tenant(s, env["tenant_id"])
        await registry.save_settings(s, "inventory", {"prevent_negative_stock": False})
        await mark_known(s, env["product_id"], [env["warehouse_id"], env["warehouse2_id"]])
        if elsewhere:
            await apply_movement(s, product_id=env["product_id"], warehouse_id=env["warehouse2_id"], movement_type=MovementType.opening_stock,
                                 qty=D(elsewhere), unit_cost=D(60), created_by=env["cashier_id"])
        await s.commit()
    await call(env, "POST", "/sales", json={"warehouse_id": str(env["warehouse_id"]), "payment_method": "wallet", "wallet_id": str(env["wallet_id"]),
                                            "items": [{"product_id": str(env["product_id"]), "qty": 51, "unit_price": "100"}]})
    await _books_on(env)
    opening = await _opened(env)
    assert opening["skipped_no_cost"] == []
    assert await _in_the_books(env) == (60 * (elsewhere - 1), True)

    await call(env, "POST", "/inventory/stock/counts", json={"warehouse_id": str(env["warehouse_id"]), "items": [{"product_id": str(env["product_id"]), "qty": "0"}]})
    assert await _in_the_books(env) == (60 * elsewhere, True), "what is on the shelves, and nothing else"


async def test_the_same_when_the_product_stopped_being_counted_meanwhile():
    """No branch claims a number for it any more, but the record stays, and its next first count starts from there."""
    env = await _shop(False)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await registry.save_settings(s, "inventory", {"prevent_negative_stock": False})
        await mark_known(s, env["product_id"], [env["warehouse_id"]])
        await s.commit()
    await call(env, "POST", "/sales", json={"warehouse_id": str(env["warehouse_id"]), "payment_method": "wallet", "wallet_id": str(env["wallet_id"]),
                                            "items": [{"product_id": str(env["product_id"]), "qty": 51, "unit_price": "100"}]})
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await forget(s, env["product_id"])
        await s.commit()
    await _books_on(env)
    await _opened(env)
    assert await _in_the_books(env) == (-60, True)
    await call(env, "POST", "/inventory/stock/counts", json={"warehouse_id": str(env["warehouse_id"]), "items": [{"product_id": str(env["product_id"]), "qty": "4"}]})
    assert await _in_the_books(env) == (240, True), "the four on the shelf"
