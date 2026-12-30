"""Inventory: the sample products, categories and branches, for framework/samples.py, and the owner's own
stock of the ones he used, to the unit.

A product's movements are replayed with each branch's sample goods apart from the owner's (`own_stock`).
Goods leave the owner's first; sample goods moved to another branch are still sample goods, and a return
puts back what the sale took. A count is what is really on the shelf, so all of it is his from then on.
Where he sold more than was really there, the shortfall is written as an adjustment he can see, never as
a negative balance."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.services.stock import IN_TYPES, ON_THE_WAY, forget_unfounded, lock_many, lock_values, recompute_avg_cost, settle_own_stock
from app.framework.samples import Plan, Samples, Table
from app.platform.auth.services.branches import assign_only_branch

ZERO = Decimal("0")
NOTE = "بضاعة تجريبية اتباعت أو خرجت قبل تسجيل رصيد حقيقي (مسح البيانات التجريبية)"


def replay(movements, opening: dict, sample_sales: set, returns_of: dict, counted: dict | None = None) -> dict:
    """The owner's own stock of one product per branch, from its movements in order.

    `opening`: the sample quantity each branch started with. `sample_sales`: sample sales, whose goods
    never were. `returns_of`: return document -> the document its goods had left by. `counted`: when each
    branch last counted the product."""
    own: dict = defaultdict(lambda: ZERO)
    sample: dict = defaultdict(lambda: ZERO, {w: Decimal(q) for w, q in opening.items()})
    taken: dict = defaultdict(lambda: [ZERO, ZERO])  # document -> [owner's, sample] goods it took and still holds

    coming, real = dict(counted or {}), set()  # counts the movements haven't reached yet; branches past theirs

    def count_before(moment: datetime | None):
        for w in [w for w, at in coming.items() if moment is None or at < moment]:
            del coming[w]
            real.add(w)
            own[w], sample[w] = own[w] + sample[w], ZERO

    def leave(w, qty):
        mine = min(max(own[w], ZERO), qty)
        own[w] -= mine
        sample[w] -= qty - mine
        return mine, qty - mine

    for m in movements:
        count_before(m.created_at)
        kind, w, qty = str(m.kind), m.warehouse_id, Decimal(m.qty)
        doc = returns_of.get(m.ref_id, m.ref_id)
        if kind == "adjustment_out":
            # A count found less on the shelf than the screen said: what is left is what is really there.
            own[w], sample[w] = own[w] + sample[w] - qty, ZERO
        elif kind == "transfer_in" or kind == "return_in":
            if doc in sample_sales or m.sale_id in sample_sales:
                sample[w] += qty
                continue
            mine = min(taken[doc][0], qty)
            if not any(taken[doc]) or (kind == "return_in" and w in real):
                mine = qty  # no record of what it took, or back on a counted shelf: the goods are in the shop
            theirs = qty - mine
            taken[doc][0] -= min(taken[doc][0], mine)
            taken[doc][1] -= min(taken[doc][1], theirs)
            own[w] += mine
            sample[w] += theirs
        elif kind in IN_TYPES:
            own[w] += qty
        else:
            mine, theirs = leave(w, qty)
            if m.ref_id is not None:
                taken[doc][0] += mine
                taken[doc][1] += theirs
    count_before(None)
    # Below zero only where the shop lets stock go negative, past the sample goods too.
    return {w: own[w] + min(sample[w], ZERO) for w in set(own) | set(sample)}


async def own_stock(db: AsyncSession, tid: uuid.UUID, products: set[uuid.UUID],
                    sample_sales: set[uuid.UUID]) -> dict[tuple[uuid.UUID, uuid.UUID], Decimal]:
    if not products:
        return {}
    p = {"t": tid, "ids": list(products), "ins": list(IN_TYPES)}
    # Within one moment, goods leave a branch before they reach the other.
    moves = (await db.execute(text("""
        SELECT product_id, warehouse_id, movement_type::text AS kind, qty, ref_id, sale_id, created_at FROM stock_movements
        WHERE tenant_id = :t AND product_id = ANY(:ids)
        ORDER BY created_at, movement_type::text = ANY(:ins), id"""), p)).all()
    now = {(r.product_id, r.warehouse_id): Decimal(r.qty) for r in (await db.execute(text(
        "SELECT product_id, warehouse_id, qty FROM stock_balances WHERE tenant_id = :t AND product_id = ANY(:ids)"), p)).all()}
    counted = defaultdict(dict)
    for r in (await db.execute(text("SELECT product_id, warehouse_id, counted_at FROM warehouse_product_status "
                                    "WHERE tenant_id = :t AND product_id = ANY(:ids) AND counted_at IS NOT NULL"), p)).all():
        counted[r.product_id][r.warehouse_id] = r.counted_at
    # A website order's goods left under the order, before it was a sale.
    returns = dict((await db.execute(text(
        "SELECT r.id, COALESCE(s.order_id, s.id) FROM sales r JOIN sales s ON s.id = r.return_of WHERE r.tenant_id = :t"), p)).all())
    by_product, opening = defaultdict(list), dict(now)
    for m in moves:
        by_product[m.product_id].append(m)
        key = (m.product_id, m.warehouse_id)
        opening[key] = opening.get(key, ZERO) - (Decimal(m.qty) if m.kind in IN_TYPES else -Decimal(m.qty))
    out = {}
    for pid in products:
        mine = replay(by_product[pid], {w: q for (i, w), q in opening.items() if i == pid}, sample_sales, returns, counted[pid])
        out.update({(pid, w): q for w, q in mine.items()})
    return out


async def counted_products(db: AsyncSession, tid: uuid.UUID, ids: set) -> set:
    """A count that found what the screen said leaves no movement."""
    return set((await db.execute(text("SELECT product_id FROM warehouse_product_status WHERE tenant_id = :t "
                                      "AND product_id = ANY(:ids) AND counted_at IS NOT NULL"), {"t": tid, "ids": list(ids)})).scalars())


async def plan(db: AsyncSession, tid: uuid.UUID, p: Plan) -> dict:
    """{(product, branch): the owner's stock}, of the sample products that stay."""
    # The shop keeps a branch to sell from: the one it always had, and any whose shelves hold his goods.
    p.hold("warehouses", await db.scalar(text(
        "SELECT id FROM warehouses WHERE tenant_id = :t ORDER BY is_demo, (code <> 'WH1'), created_at, code LIMIT 1"), {"t": tid}))
    # Sample goods on the way between two branches would join a shelf as real ones.
    if number := await db.scalar(text(f"SELECT t.number FROM {ON_THE_WAY} w JOIN stock_transfers t ON t.id = w.transfer_id "
                                      "WHERE w.tenant_id = :tid AND t.tenant_id = :tid AND w.product_id = ANY(:ids) ORDER BY t.sent_at LIMIT 1"),
                                 {"tid": tid, "ids": list(p.keep["products"])}):
        p.blocked = f"فيه أصناف تجريبية في الطريق بين فروعك، في التحويل {number}. استلمها أو رجّعها الأول."
        p.blocked_en = f"Sample products are on the way between your branches, in transfer {number}. Receive them or take them back first."
    stock = await own_stock(db, tid, p.keep["products"], p.samples["sales"])
    for (_, branch), qty in stock.items():
        if qty:
            p.hold("warehouses", branch)
    return stock


async def remove(db: AsyncSession, tid: uuid.UUID, p: Plan, stock: dict, user) -> None:
    for branch in sorted({b for _, b in stock if b not in p.remove["warehouses"]}, key=str):
        await lock_many(db, branch, [i for i, b in stock if b == branch], values=False)
    await lock_values(db, p.keep["products"])
    await forget_unfounded(db, p.keep["products"])  # the samples were made as counted; he hadn't
    for (product, branch), qty in stock.items():
        if branch not in p.remove["warehouses"]:
            await settle_own_stock(db, product, branch, qty, note=NOTE, user_id=user.id)
    for product in p.keep["products"]:
        await recompute_avg_cost(db, product)
    await assign_only_branch(db)


_SLUGS = ("slug", "previous_slugs")  # from the name, or numbered when it is taken
SAMPLES = Samples(
    tables=(
        Table("products", column="product_id", flagged=True, system=("avg_cost", *_SLUGS), headline=True, changed=counted_products),
        Table("subcategories", column="subcategory_id", flagged=True, system=_SLUGS),
        Table("categories", column="category_id", flagged=True, system=_SLUGS),
        Table("warehouses", column="warehouse_id", flagged=True),
    ),
    flagged=("stock_balances",),
    passive=("stock_balances", "warehouse_product_status"),
    touches=("""FROM stock_balances x WHERE x.tenant_id = :t AND (
        x.product_id IN (SELECT id FROM products WHERE tenant_id = :t AND is_demo)
        OR x.warehouse_id IN (SELECT id FROM warehouses WHERE tenant_id = :t AND is_demo))""",),
    plan=plan, remove=remove,
)
