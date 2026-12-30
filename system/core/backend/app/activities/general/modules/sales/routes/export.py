"""The sales page's Excel download."""
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.contacts.models.party import Customer
from app.activities.general.modules.sales.exports import SALES
from app.activities.general.modules.sales.models.sale import Sale
from app.activities.general.modules.sales.routes.sales import sale_filters
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.sheets import PERIOD, Cut, Search, download, sheet
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/sales", tags=["sales"])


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
    data = await sheet(db, f"{SALES} AND s.id = ANY(:ids) ORDER BY s.created_at DESC", params, "المبيعات", PERIOD, cut, "sale")
    return download(data, "sales.xlsx")
