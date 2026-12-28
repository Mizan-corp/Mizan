"""The home screen's «جهّز محلك» list (platform/tenancy/first_steps.py)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.tenancy import first_steps
from app.platform.tenancy.models import Tenant

router = APIRouter(prefix="/platform/first-steps", tags=["platform"])


@router.get("")
async def get_first_steps(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("settings"))):
    """What a new shop has done and still has to do, for whoever manages its settings."""
    tenant = await db.get(Tenant, user.tenant_id) if user.tenant_id else None
    if tenant is None:
        raise HTTPException(404, "لا توجد مساحة عمل")
    return await first_steps.status(db, tenant)


@router.post("/hide", status_code=204)
async def hide_first_steps(db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("settings"))):
    """Take the list off the home screen, for everyone in the workspace."""
    await first_steps.hide(db)
    await db.commit()
