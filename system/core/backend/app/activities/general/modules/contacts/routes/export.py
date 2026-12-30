"""The customers page's Excel download."""
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.contacts.exports import CUSTOMERS
from app.activities.general.modules.contacts.routes.parties import customer_filters
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.sheets import PARTY, Cut, Search, download, sheet
from app.platform.auth.models.user import User

router = APIRouter(tags=["parties"])


@router.get("/contacts/customers/export", response_class=StreamingResponse)
@router.get("/export/customers", include_in_schema=False)
async def export_customers(search: Search = None, include_inactive: bool = True, inactive_with_balance: bool = False,
                           cut: Cut = False, db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("customers"))):
    """The balance keeps its sign, for sums; the column after it says in the page's words where the account stands."""
    where, params = customer_filters(search, include_inactive, inactive_with_balance)
    data = await sheet(db, f"{CUSTOMERS} AND {where} ORDER BY c.name, c.id", params, "العملاء", PARTY, cut, "customer")
    return download(data, "customers.xlsx")
