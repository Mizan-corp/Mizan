"""Money taken before there is a bill, for the records of every module (services/held.py). Taking it, giving it back
and correcting it are the module's own routes: only it knows its record, and who may."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.schemas import HeldPage
from app.activities.general.modules.sales.services import held
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.permissions.branches import readable

router = APIRouter(prefix="/sales", tags=["sales"])


@router.get("/held", response_model=HeldPage)
async def held_money(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200), db: AsyncSession = Depends(get_db),
                     current_user: User = Depends(require_perm("sales"))):
    """The records with money still held for them, the oldest first, so that none is forgotten."""
    branches = await readable(db, current_user)
    return await held.waiting(db, page, page_size, branches.warehouses)
