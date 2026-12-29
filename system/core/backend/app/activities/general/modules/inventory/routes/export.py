"""The products page's Excel download, and the stock page's."""
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.services.products import product_filters
from app.activities.general.modules.inventory.services.stock import branch_low_stock
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.sheets import COSTS, EXPORT_LIMIT, Search, download, sheet, to_excel, with_fields
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.platform.permissions.branches import readable
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(tags=["products"])

StockState = Literal["in_stock", "low_stock", "out_of_stock", "out_here", "uncounted"]


@router.get("/inventory/products/export", response_class=StreamingResponse)
@router.get("/export/products", include_in_schema=False)
async def export_products(search: Search = None, category_id: uuid.UUID | None = None, subcategory_id: uuid.UUID | None = None,
                          status: Literal["active", "inactive", "all"] = "all",
                          ids: Annotated[list[uuid.UUID] | None, Query(max_length=100)] = None,
                          db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("inventory"))):
    """The products the list shows with these filters; the cost price only with `reports:finance` (as
    the stock export)."""
    found = (await db.execute(select(Product.id).where(*product_filters(search, subcategory_id, category_id, status, ids)))).scalars().all()
    cost = ", NULLIF(p.cost_price, 0) AS cost_price" if can(user, COSTS) else ""
    data = await sheet(db, f"""
        SELECT p.name, p.code, p.barcode, p.company, p.unit, p.retail_price, p.wholesale_price{cost},
               c.name as category, s.name as subcategory,
               CASE WHEN p.kind = 'service' THEN 'service' WHEN p.never_count THEN 'never_count' ELSE p.stock_status END AS stock_status,
               p.is_active, p.extra
        FROM products p
        LEFT JOIN subcategories s ON s.id = p.subcategory_id
        LEFT JOIN categories c ON c.id = COALESCE(p.category_id, s.category_id)
        WHERE p.tenant_id = :tid AND p.id = ANY(:ids)
        ORDER BY NULLIF(p.code, '') NULLS LAST, p.name LIMIT :lim
    """, {"tid": bound_tenant_id(), "ids": found, "lim": EXPORT_LIMIT}, "المنتجات", "product", user)
    return download(data, "products.xlsx")


async def _branch_stock(db: AsyncSession, user: User, warehouse_id: uuid.UUID, search: str | None, state: str | None) -> bytes:
    """A branch's stock as its screen shows it, each product with its state there (the screen's
    `stockStatus`, inventory/lib.ts)."""
    ids = (await db.execute(select(Product.id).where(*product_filters((search or "").strip())))).scalars().all()
    low = {r.id: r for r in await branch_low_stock(db, warehouse_id)}
    cost = (", COALESCE(NULLIF(p.avg_cost, 0), NULLIF(p.cost_price, 0)) AS cost_price, "
            "b.qty * COALESCE(NULLIF(p.avg_cost, 0), NULLIF(p.cost_price, 0)) AS stock_value") if can(user, COSTS) else ""
    result = await db.execute(text(f"""
        SELECT p.id, p.kind, p.never_count, p.name, p.code, p.barcode, p.company, w.name AS warehouse, b.qty, NULL AS status, p.unit,
               p.retail_price{cost}, p.extra
        FROM products p JOIN warehouses w ON w.id = :w
        LEFT JOIN (SELECT b.product_id, b.qty FROM stock_balances b JOIN warehouse_product_status st
                     ON st.product_id = b.product_id AND st.warehouse_id = b.warehouse_id AND st.status = 'tracked'
                   WHERE b.tenant_id = :tid AND st.tenant_id = :tid AND b.warehouse_id = :w) b ON b.product_id = p.id
        WHERE p.tenant_id = :tid AND w.tenant_id = :tid AND p.id = ANY(:ids)
        ORDER BY NULLIF(p.code, '') NULLS LAST, p.name LIMIT :lim
    """), {"tid": bound_tenant_id(), "w": warehouse_id, "ids": ids, "lim": EXPORT_LIMIT})
    keys = [k for k in result.keys() if k not in ("id", "kind", "never_count")]
    rows = []
    for row in map(dict, result.mappings()):
        found = low.get(row["id"])
        if row["kind"] == "service":
            row["status"] = "service"
        elif row["qty"] is None:
            row["status"] = "never_count" if row["never_count"] else "uncounted"
        elif found is None:
            row["status"] = "in_stock"
        else:
            row["status"] = "out_here" if found.state == "out_here" else "out_of_stock" if found.qty <= 0 else "low_stock"
        if state is None or row["status"] == state:
            rows.append(row)
    rows, keys = await with_fields(db, "product", rows, keys, user)
    return await to_excel(rows, "المخزون", keys)


@router.get("/inventory/stock/export", response_class=StreamingResponse)
async def export_branch_stock(warehouse_id: uuid.UUID, search: Search = None, state: StockState | None = None,
                              db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("inventory"))):
    """The products a branch's stock screen lists, each with its state there; what the branch hasn't counted
    has no quantity."""
    await readable(db, user, warehouse_id)
    return download(await _branch_stock(db, user, warehouse_id, search, state), "stock.xlsx")
