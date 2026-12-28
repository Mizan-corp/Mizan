"""The expenses page's Excel download."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.finance.routes.expenses import expense_filters
from app.activities.general.modules.finance.schemas.expense import ExpenseStatus
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.sheets import EXPORT_LIMIT, Search, download, sheet
from app.platform.auth.models.user import User

router = APIRouter(tags=["expenses"])


@router.get("/finance/expenses/export", response_class=StreamingResponse)
@router.get("/export/expenses", include_in_schema=False)
async def export_expenses(from_date: date | None = None, to_date: date | None = None, warehouse_id: uuid.UUID | None = None,
                          search: Search = None, status: ExpenseStatus | None = None,
                          db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("finance"))):
    where, params = await expense_filters(db, user, search=search, status=status, warehouse_id=warehouse_id,
                                          date_from=from_date, date_to=to_date)
    data = await sheet(db, f"""
        SELECT e.date, e.description, e.amount, v.name as vendor, e.status, e.payment_method, e.is_recurring
        FROM expenses e LEFT JOIN expense_vendors v ON v.id = e.vendor_id
        WHERE e.tenant_id = :tid AND {where}
        ORDER BY e.date DESC, e.created_at DESC LIMIT :lim
    """, {**params, "lim": EXPORT_LIMIT}, "المصروفات")
    return download(data, "expenses.xlsx")
