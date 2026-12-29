"""The customers page's Excel download."""
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.contacts.routes.parties import customer_filters
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.sheets import EXPORT_LIMIT, Search, download, sheet
from app.platform.auth.models.user import User

router = APIRouter(tags=["parties"])


@router.get("/contacts/customers/export", response_class=StreamingResponse)
@router.get("/export/customers", include_in_schema=False)
async def export_customers(search: Search = None, include_inactive: bool = True, inactive_with_balance: bool = False,
                           db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("customers"))):
    """The balance keeps its sign, for sums; the column after it says in the page's words where the account stands."""
    where, params = customer_filters(search, include_inactive, inactive_with_balance)
    data = await sheet(db, f"""
        SELECT c.name, c.phone, c.balance,
               CASE WHEN c.credit_limit > 0 AND c.balance > c.credit_limit THEN 'over_limit' WHEN c.balance > 0 THEN 'owes'
                    WHEN c.balance < 0 THEN 'in_credit' ELSE 'settled' END AS account_state,
               c.credit_limit, c.is_active, c.extra FROM customers c
        WHERE c.tenant_id = :tid AND {where} ORDER BY c.name, c.id LIMIT :lim
    """, {**params, "lim": EXPORT_LIMIT}, "العملاء", "customer", user)
    return download(data, "customers.xlsx")
