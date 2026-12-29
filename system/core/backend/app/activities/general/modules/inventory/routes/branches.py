"""The branches and stores, as their settings page shows them. They are changed through /stock/warehouses."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.schemas.warehouse import BranchesOut
from app.activities.general.modules.inventory.services import warehouses
from app.db.base import get_db
from app.dependencies import require_perm

router = APIRouter(prefix="/inventory/branches", tags=["inventory"])


@router.get("", response_model=BranchesOut, dependencies=[Depends(require_perm("settings"))])
async def list_branches(db: AsyncSession = Depends(get_db)):
    """Every branch, who works in it, its own address and phone, and how many the plan has."""
    return await warehouses.branches(db)
