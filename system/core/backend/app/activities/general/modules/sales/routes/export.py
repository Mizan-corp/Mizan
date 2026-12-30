"""The sales page's Excel download."""
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.contacts.models.party import Customer
from app.activities.general.modules.sales.models.sale import Sale
from app.activities.general.modules.sales.routes.sales import sale_filters
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.sheets import PERIOD, WALK_IN, Cut, Search, download, sheet
from app.platform.auth.models.user import User
from app.platform.tenancy.clock import TZ_NAME
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/sales", tags=["sales"])

# A document's state in the words of the screen's list (`statusLabel`, the sales module's lib.ts).
_STATUS = """CASE WHEN s.status::text = 'cancelled' THEN 'ملغاة' WHEN s.status::text = 'quotation' THEN 'عرض سعر'
                    WHEN s.status::text = 'draft' THEN 'مسودة' WHEN s.status::text = 'returned' THEN 'مستند مرتجع'
                    WHEN COALESCE(s.returns_total, 0) > 0 AND s.returns_total >= COALESCE(s.net_total, 0) THEN 'مرتجعة بالكامل'
                    WHEN COALESCE(s.returns_total, 0) > 0 THEN 'مرتجعة جزئياً'
                    WHEN s.is_credit AND s.net_total - COALESCE(s.paid_amount, 0) > 0 THEN 'متبقي'
                    WHEN s.payment_method = 'cod' THEN 'مكتملة' ELSE 'مدفوع' END"""


@router.get("/export", response_class=StreamingResponse)
async def export_sales_page(from_date: date | None = None, to_date: date | None = None, warehouse_id: uuid.UUID | None = None,
                            kind: Literal["invoices", "quotations"] = "invoices",
                            source: Literal["till", "website", "phone"] | None = None, search: Search = None,
                            cut: Cut = False, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("reports"))):
    """The documents a tab of the screen lists, cancelled ones too, each with its status. What the
    reports count (sales and their returns) is the reports' own: GET /export/sales."""
    listed = await sale_filters(db, user, from_date=from_date, to_date=to_date, warehouse_id=warehouse_id, kind=kind,
                                source=source, search=search)
    ids = (await db.execute(select(Sale.id).outerjoin(Customer, Sale.customer_id == Customer.id).where(*listed))).scalars().all()
    params = {"tid": bound_tenant_id(), "ids": ids}
    data = await sheet(db, f"""
        SELECT s.invoice_number, (s.created_at AT TIME ZONE '{TZ_NAME}')::date AS date, COALESCE(c.name, o.customer_name, s.buyer_name, '{WALK_IN}') as customer,
               s.total, s.discount_amount, s.net_total, COALESCE(s.tax_amount, 0) AS tax_amount, s.delivery_fee,
               s.source, o.order_number, s.paid_amount, s.is_credit,
               s.payment_method, u.full_name as cashier, {_STATUS} AS status, w.name as warehouse, s.extra
        FROM sales s
        LEFT JOIN customers c ON c.id = s.customer_id
        LEFT JOIN users u ON u.id = s.cashier_id
        LEFT JOIN warehouses w ON w.id = s.warehouse_id
        LEFT JOIN storefront_orders o ON o.id = s.order_id
        WHERE s.tenant_id = :tid AND s.id = ANY(:ids)
        ORDER BY s.created_at DESC
    """, params, "المبيعات", PERIOD, cut, "sale")
    return download(data, "sales.xlsx")
