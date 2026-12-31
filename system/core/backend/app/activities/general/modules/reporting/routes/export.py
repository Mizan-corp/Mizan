"""Excel exports of the reports: the sales they count, and the stock of every branch. Both follow the
user's branches (scope.py), costs only with `reports:finance`. A page's own download is its module's."""
import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.reporting.scope import FINANCE, TZ, TZ_NAME, branch_scope, day_range
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.sheets import PERIOD, WALK_IN, Cut, Said, download, sheet
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/export", tags=["export"])


def _dates(column: str, from_date: date | None, to_date: date | None, params: dict) -> str:
    """A date filter on a timestamp column: whole days in the workspace's time zone."""
    if not (from_date or to_date):
        return ""
    start, end = day_range(from_date or date(2000, 1, 1), to_date or datetime.now(TZ).date())
    params.update(fd=start, td=end)
    return f" AND {column} >= :fd AND {column} < :td"


@router.get("/sales")
async def export_sales(from_date: date | None = None, to_date: date | None = None, warehouse_id: uuid.UUID | None = None,
                       cut: Cut = False, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("reports"))):
    scope = await branch_scope(db, user, warehouse_id)
    params: dict = {"tid": bound_tenant_id()}
    where = ("(s.status = 'confirmed' OR (s.status = 'returned' AND s.return_of IS NOT NULL))"
             + scope.sql("s.warehouse_id", params) + _dates("s.created_at", from_date, to_date, params))
    data = await sheet(db, f"""
        SELECT s.invoice_number, (s.created_at AT TIME ZONE '{TZ_NAME}')::date AS date, COALESCE(c.name, o.customer_name, s.buyer_name, '{WALK_IN}') as customer,
               s.total, s.discount_amount, s.net_total, COALESCE(s.tax_amount, 0) AS tax_amount, s.delivery_fee,
               s.source, o.order_number, s.paid_amount, s.is_credit,
               s.payment_method, u.full_name as cashier, CAST(s.status AS text) AS status, w.name as warehouse, s.extra
        FROM sales s
        LEFT JOIN customers c ON c.id = s.customer_id
        LEFT JOIN users u ON u.id = s.cashier_id
        LEFT JOIN warehouses w ON w.id = s.warehouse_id
        LEFT JOIN storefront_orders o ON o.id = s.order_id
        WHERE s.tenant_id = :tid AND {where}
        ORDER BY s.created_at DESC
    """, params, "المبيعات", PERIOD, cut, "sale")
    return download(data, "sales.xlsx")


@router.get("/stock")
async def export_stock(warehouse_id: uuid.UUID | None = None, cut: Cut = False, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm("inventory"))):
    """Each product in each branch that has counted it, its quantity from the maintained balances
    (`stock_balances`, not a sum over every movement, REP-14). Where it isn't counted but some is recorded, it has
    a value and no quantity, so the values add up to the branch's. While goods are on the way to another branch, also
    how many of them the branch sent: they are in no branch's quantity."""
    scope = await branch_scope(db, user, warehouse_id)
    params: dict = {"tid": bound_tenant_id()}
    # Empty where no cost is known: a 0 would read as one.
    cost = (", ROUND(COALESCE(NULLIF(p.avg_cost, 0), NULLIF(p.cost_price, 0)), 4) AS cost_price, "
            "ROUND(COALESCE(b.qty, 0) * COALESCE(NULLIF(p.avg_cost, 0), NULLIF(p.cost_price, 0)), 4) AS stock_value") if can(user, FINANCE) else ""
    way = """, (SELECT COALESCE(SUM(l.sent - l.arrived - l.back - l.lost), 0) FROM stock_transfer_lines l JOIN stock_transfers t
                ON t.id = l.transfer_id WHERE l.tenant_id = :tid AND l.product_id = p.id AND t.from_warehouse_id = w.id) AS on_the_way"""
    moving = await db.scalar(text("SELECT 1 FROM stock_transfer_lines WHERE tenant_id = :tid AND sent > arrived + back + lost LIMIT 1"),
                             {"tid": params["tid"]})
    data = await sheet(db, f"""
        SELECT p.name, p.company, w.name AS warehouse, CASE WHEN st.product_id IS NOT NULL THEN COALESCE(b.qty, 0) END AS qty{way if moving else ""},
               p.unit, p.retail_price{cost}, p.extra
        FROM products p CROSS JOIN warehouses w
        LEFT JOIN warehouse_product_status st ON st.product_id = p.id AND st.warehouse_id = w.id AND st.status = 'tracked'
        LEFT JOIN stock_balances b ON b.product_id = p.id AND b.warehouse_id = w.id
        WHERE p.tenant_id = :tid AND w.tenant_id = :tid AND (st.product_id IS NOT NULL OR b.qty > 0){scope.sql('w.id', params)}
        ORDER BY p.name, w.name
    """, params, "المخزون", Said("اختار فرع واحد", "Choose one branch"), cut, "product")
    return download(data, "stock.xlsx")
