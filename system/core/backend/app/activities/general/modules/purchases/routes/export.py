"""The purchase orders page's Excel download, and the suppliers page's."""
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.purchases.routes.suppliers import supplier_filters
from app.activities.general.modules.purchases.service import TOTAL_SQL, list_filters
from app.db.base import get_db
from app.dependencies import require_perm, verify_warehouse_access
from app.framework.sheets import COSTS, EXPORT_LIMIT, Search, download, sheet
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.platform.tenancy.clock import TZ_NAME, day_bounds

router = APIRouter(tags=["purchases"])


@router.get("/purchases/export", response_class=StreamingResponse)
@router.get("/export/purchases", include_in_schema=False)
async def export_purchases(from_date: date | None = None, to_date: date | None = None, warehouse_id: uuid.UUID | None = None,
                           search: Search = None, status: Literal["draft", "partial", "received", "cancelled"] | None = None,
                           db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("purchases"))):
    where, params = list_filters(status, None, search)
    if warehouse_id:
        await verify_warehouse_access(db, user, warehouse_id)
        where += " AND po.warehouse_id = :wh"
        params["wh"] = warehouse_id
    elif not (user.is_manager or can(user, "supervise", COSTS)):
        where += " AND po.warehouse_id IN (SELECT warehouse_id FROM user_warehouses WHERE user_id = :me)"
        params["me"] = user.id
    start, end = day_bounds(from_date, to_date)
    if start is not None:
        where += " AND po.created_at >= :start"
        params["start"] = start
    if end is not None:
        where += " AND po.created_at < :end"
        params["end"] = end
    data = await sheet(db, f"""
        SELECT po.po_number, (po.created_at AT TIME ZONE '{TZ_NAME}')::date AS date, s.name as supplier,
               {TOTAL_SQL} as total_cost, CAST(po.status AS text) AS status, w.name as warehouse
        FROM purchase_orders po
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        LEFT JOIN warehouses w ON w.id = po.warehouse_id
        WHERE po.tenant_id = :tid AND {where}
        ORDER BY po.created_at DESC, po.id DESC LIMIT :lim
    """, {**params, "lim": EXPORT_LIMIT}, "المشتريات")
    return download(data, "purchases.xlsx")


@router.get("/purchases/suppliers/export", response_class=StreamingResponse)
@router.get("/export/suppliers", include_in_schema=False)
async def export_suppliers(search: Search = None, include_inactive: bool = True, inactive_with_balance: bool = False,
                           db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("purchases"))):
    where, params = supplier_filters(None, include_inactive, search, inactive_with_balance)
    data = await sheet(db, f"""
        SELECT name, phone, balance, is_active, extra FROM suppliers
        WHERE tenant_id = :tid AND {where} ORDER BY name LIMIT :lim
    """, {**params, "lim": EXPORT_LIMIT}, "الموردون", "supplier", user)
    return download(data, "suppliers.xlsx")
