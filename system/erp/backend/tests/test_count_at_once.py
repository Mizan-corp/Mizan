"""A whole shop counted in one call (a stocktake's approval): the statements don't grow with the lines, and the
ledger gets one entry."""
import uuid

from sqlalchemy import event

from app.activities.general.modules.accounting.services import opening
from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.schemas.stock import CountIn
from app.activities.general.modules.inventory.services import counting
from app.db.base import AsyncSessionLocal, engine
from app.platform.auth.models.user import User
from app.platform.tenancy.clock import today
from app.platform.tenancy.context import bind_tenant
from tests.test_product_counting import D, _client, _count, _known, _shop, _sql, cleanup_db_connections, pytestmark  # noqa: F401


async def _products(env, n: int, cost="5") -> list[uuid.UUID]:
    ids = [uuid.uuid4() for _ in range(n)]
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        s.add_all([Product(id=i, tenant_id=env["tenant_id"], name=f"صنف {i.hex[:8]}", code=i.hex[:12], retail_price=D(9), cost_price=D(cost),
                           is_active=True) for i in ids])
        await s.commit()
    return ids


async def _count_all(env, quantities: dict) -> int:
    """Counts them through the service as the manager; returns how many statements it took."""
    ran = []

    def seen(conn, cursor, statement, *_):
        ran.append(statement)

    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        user = await s.get(User, env["users"]["manager"])
        user.effective_permissions = frozenset({counting.APPROVE})
        event.listen(engine.sync_engine, "before_cursor_execute", seen)
        try:
            said = await counting.count(s, CountIn(warehouse_id=env["a"], items=[{"product_id": p, "qty": q} for p, q in quantities.items()]), user)
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", seen)
        await s.commit()
    assert [i["product_id"] for i in said] == list(quantities) and {i["status"] for i in said} == {"saved"}
    return len(ran)


async def _open_books(env) -> None:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await opening.create(s, env["tenant_id"], today(), env["users"]["manager"])
        await s.commit()


async def _entries(env) -> list:
    return await _sql(env, "SELECT id, source_id, memo FROM acc_entries WHERE tenant_id = :t AND source_type = 'stock_movement'", t=env["tenant_id"])


async def test_more_lines_take_no_more_statements():
    env = await _shop(accounting=True)
    await _open_books(env)
    few, many = await _products(env, 5), await _products(env, 200)
    for quantity in (2, 1):  # the first count, then one that finds a shortage
        assert await _count_all(env, dict.fromkeys(many, quantity)) == await _count_all(env, dict.fromkeys(few, quantity))
    assert await _known(env, many[-1]) == D(1)
    assert len(await _entries(env)) == 4


async def test_one_count_is_one_balanced_entry():
    env = await _shop(accounting=True)
    await _open_books(env)
    new, more, less, same = await _products(env, 4)
    await _count_all(env, {more: 10, less: 10, same: 10})
    before = {e.id for e in await _entries(env)}
    await _count_all(env, {new: 4, more: 13, less: 8, same: 10})
    entry, = [e for e in await _entries(env) if e.id not in before]
    lines = await _sql(env, """
        SELECT s.role, SUM(l.debit) AS debit, SUM(l.credit) AS credit FROM acc_lines l
          JOIN acc_accounts s ON s.id = l.account_id WHERE l.tenant_id = :t AND l.entry_id = :e GROUP BY s.role""", t=env["tenant_id"], e=entry.id)
    assert {r.role: (r.debit, r.credit) for r in lines} == {
        "inventory": (D(4 * 5 + 3 * 5), D(2 * 5)), "opening_equity": (D(0), D(20)), "other_income": (D(0), D(15)), "inventory_loss": (D(10), D(0))}
    assert "عدد الأصناف: 3" in entry.memo
    # The three movements are found together, and the entry through the first of them.
    refs = await _sql(env, "SELECT DISTINCT ref_id FROM stock_movements WHERE tenant_id = :t AND ref_type = 'count' AND ref_id = "
                           "(SELECT ref_id FROM stock_movements WHERE id = :m)", t=env["tenant_id"], m=entry.source_id)
    moved = await _sql(env, "SELECT id FROM stock_movements WHERE tenant_id = :t AND ref_id = :r", t=env["tenant_id"], r=refs[0].ref_id)
    assert len(moved) == 3 and entry.source_id in {m.id for m in moved}


async def test_costs_found_in_a_count_move_the_average():
    env = await _shop()
    first, second = await _products(env, 2)
    async with _client() as c:
        await _count(env, c, {first: 10})
        await _count(env, c, {second: 10})
        r = await c.post("/inventory/stock/counts", headers=env["h"]["manager"], json={"warehouse_id": str(env["a"]), "items": [
            {"product_id": str(first), "qty": "20", "unit_cost": "7"}, {"product_id": str(second), "qty": "5", "unit_cost": "7"}]})
        assert r.status_code == 200, r.text
    costs = dict((await _sql(env, "SELECT id, avg_cost FROM products WHERE tenant_id = :t", t=env["tenant_id"])))
    assert costs[first] == D("6")      # ten at 5 and ten at 7
    assert costs[second] == D("0")     # a shortage leaves at what it cost and changes nothing


async def test_a_posted_count_still_stops_a_stock_reset():
    """Three shortages in one entry: the check looks for any of the branch's movements in the ledger."""
    env = await _shop(accounting=True)
    products = await _products(env, 3)
    for quantity in (2, 1):
        await _count_all(env, dict.fromkeys(products, quantity))
    async with _client() as c:
        r = await c.delete("/stock/movements", params={"warehouse_id": str(env["a"])}, headers=env["h"]["manager"])
    assert r.status_code == 409 and "مُرحّلة في الدفاتر" in r.json()["detail"], r.text


async def test_every_counted_line_reaches_the_variants_hook_with_its_batch(monkeypatch):
    """A pharmacy puts what is found in a batch and takes what is missing out of one."""
    from app.framework import hooks

    env, seen = await _shop(), []
    more, less, same = await _products(env, 3)
    await _count_all(env, {more: 5, less: 5, same: 5})

    async def emit(point, db, activity_id=None, **ctx):
        seen.append((point, ctx["movement"].product_id, ctx["movement"].qty, ctx["inbound"], ctx["lot"]))
        return []

    monkeypatch.setattr(hooks, "emit", emit)
    async with _client() as c:
        r = await c.post("/inventory/stock/counts", headers=env["h"]["manager"], json={"warehouse_id": str(env["a"]), "items": [
            {"product_id": str(more), "qty": "7", "batch_number": "L-1"}, {"product_id": str(less), "qty": "4"}, {"product_id": str(same), "qty": "5"}]})
    assert r.status_code == 200, r.text
    assert seen == [("inventory.after_movement", more, D(2), True, {"batch_number": "L-1"}), ("inventory.after_movement", less, D(1), False, None)]
