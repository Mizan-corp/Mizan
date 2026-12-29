"""The stocktaking page: how much of a branch is counted, the counts before, and what still lacks a
price or a cost."""
import uuid

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import Product, StocktakeEntry
from app.activities.general.modules.inventory.models.stocktake import OPEN
from app.activities.general.modules.inventory.services import stock
from app.activities.general.modules.inventory.stocktake import service
from app.platform.tenancy.context import bound_tenant_id


async def overview(db: AsyncSession, warehouse_id: uuid.UUID) -> dict:
    """How much is counted by category (with the shelf, when a category has one of its own) and by shelf,
    and the count under way."""
    params = {"t": bound_tenant_id(), "w": warehouse_id, "service": stock.SERVICE}
    groups, shelves = [[dict(r) for r in (await db.execute(text(f"""
        SELECT {names}, COUNT(*) AS products, COUNT(w.product_id) AS counted, MAX(w.counted_at) AS last_counted_at
          FROM products p LEFT JOIN categories c ON c.id = p.category_id
          LEFT JOIN warehouse_product_status w ON w.product_id = p.id AND w.warehouse_id = :w AND w.status = 'tracked'
         WHERE p.tenant_id = :t AND p.is_active AND NOT p.never_count AND p.kind <> :service {more}"""), params)).mappings()]
        for names, more in (
            ("c.id AS category_id, c.name, c.name_en, CASE WHEN COUNT(DISTINCT p.shelf_number) = 1 THEN MIN(p.shelf_number) END AS shelf_number",
             "GROUP BY c.id, c.name, c.name_en ORDER BY c.name NULLS LAST"),
            ("p.shelf_number", "AND p.shelf_number <> '' GROUP BY p.shelf_number ORDER BY p.shelf_number"))]
    open_now = next((s for s in await past(db, warehouse_id, limit=1) if s["status"] == OPEN), None)
    if open_now:
        s = await service.find(db, open_now["id"])
        counted = select(StocktakeEntry.product_id).where(StocktakeEntry.stocktake_id == s.id, StocktakeEntry.late.is_(False))
        open_now["planned"] = await db.scalar(select(func.count()).select_from(Product).where(or_(service.in_scope(s), Product.id.in_(counted))))
    return {"groups": groups, "shelves": shelves, "open": open_now, "products": sum(g["products"] for g in groups),
            "counted": sum(g["counted"] for g in groups), "unfinished": len(await unfinished(db, warehouse_id))}


async def unfinished(db: AsyncSession, warehouse_id: uuid.UUID) -> list[dict]:
    """«كمّل دول»: products counted here, or in the count under way, that can't be sold for want of a
    price or whose value isn't known for want of a cost."""
    rows = (await db.execute(text("""
        SELECT p.id AS product_id, p.name, p.name_en, p.unit, b.qty, p.retail_price, COALESCE(NULLIF(p.avg_cost, 0), p.cost_price, 0) AS cost
          FROM products p
          LEFT JOIN warehouse_product_status w ON w.product_id = p.id AND w.warehouse_id = :w AND w.status = 'tracked'
          LEFT JOIN stock_balances b ON b.product_id = p.id AND b.warehouse_id = :w AND w.product_id IS NOT NULL
         WHERE p.tenant_id = :t AND p.is_active AND p.kind <> :service
           AND (p.retail_price <= 0 OR COALESCE(NULLIF(p.avg_cost, 0), p.cost_price, 0) <= 0)
           AND (w.product_id IS NOT NULL OR EXISTS (
                SELECT 1 FROM stocktake_entries e JOIN stocktakes s ON s.id = e.stocktake_id
                 WHERE s.tenant_id = :t AND s.warehouse_id = :w AND s.status = 'open' AND e.product_id = p.id))
         ORDER BY p.name, p.id"""), {"t": bound_tenant_id(), "w": warehouse_id, "service": stock.SERVICE})).mappings().all()
    return [dict(r) for r in rows]


_NAMED = """
        SELECT s.id, s.number, s.warehouse_id, s.scope, s.category_id, s.shelf, s.show_recorded, s.status, s.started_by, s.started_at,
               s.closed_by, s.closed_at, c.name AS category_name, c.name_en AS category_name_en, w.name AS warehouse_name,
               o.full_name AS closed_by_name,
               COALESCE((SELECT array_agg(u.full_name ORDER BY k.joined_at) FROM stocktake_people k JOIN users u ON u.id = k.user_id
                          WHERE k.stocktake_id = s.id), '{}') AS counted_by,
               CASE WHEN s.status = 'approved' THEN (SELECT COUNT(*) FROM stocktake_lines l WHERE l.stocktake_id = s.id AND l.on_hand IS NOT NULL)
                    ELSE (SELECT COUNT(DISTINCT e.product_id) FROM stocktake_entries e WHERE e.stocktake_id = s.id AND NOT e.late) END AS products,
               (SELECT COUNT(DISTINCT e.product_id) FROM stocktake_entries e LEFT JOIN stocktake_lines l
                    ON l.stocktake_id = e.stocktake_id AND l.product_id = e.product_id
                 WHERE e.stocktake_id = s.id AND e.late AND e.round = COALESCE(l.round, 0)
                   AND (SELECT COUNT(*) FROM stocktake_entries x WHERE x.stocktake_id = e.stocktake_id AND x.product_id = e.product_id AND x.late AND x.round = e.round)
                       > COALESCE((SELECT MAX(d.entries) FROM stocktake_late_decisions d WHERE d.stocktake_id = e.stocktake_id AND d.product_id = e.product_id), 0)) AS late,
               (SELECT SUM(ROUND(l.difference * l.unit_cost, 2)) FROM stocktake_lines l
                 WHERE l.stocktake_id = s.id AND l.on_hand IS NOT NULL AND NOT l.first) AS net
          FROM stocktakes s JOIN warehouses w ON w.id = s.warehouse_id LEFT JOIN categories c ON c.id = s.category_id
          LEFT JOIN users o ON o.id = s.closed_by WHERE s.tenant_id = :t"""


async def past(db: AsyncSession, warehouse_id: uuid.UUID, limit: int = 100) -> list[dict]:
    """The branch's counts, newest first, with who counted, how many products, and what the approved
    ones changed (None: nothing but first counts, which are no gain or loss)."""
    rows = await db.execute(text(f"{_NAMED} AND s.warehouse_id = :w ORDER BY s.number DESC LIMIT :n"),
                            {"t": bound_tenant_id(), "w": warehouse_id, "n": limit})
    return [dict(r) for r in rows.mappings()]


async def one(db: AsyncSession, stocktake_id: uuid.UUID) -> dict:
    return dict((await db.execute(text(f"{_NAMED} AND s.id = :s"), {"t": bound_tenant_id(), "s": stocktake_id})).mappings().one())
