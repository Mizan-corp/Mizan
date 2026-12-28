"""Tenant-side platform endpoints: subscription requests, workspace info and removing the sample data.
Schema migrations are never run over HTTP: releases, local stacks and on-site installs run
app.db.migrate.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import current_tenant_id
from app.db.base import get_db
from app.dependencies import get_current_user, require_perm
from app.platform.tenancy.models import Tenant
from app.platform.auth.models.user import User

logger = logging.getLogger("mizan.platform")

router = APIRouter(prefix="/platform", tags=["platform"])


@router.get("/me/tenant")
async def my_tenant(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    tid = current_tenant_id.get()
    tenant = (await db.execute(select(Tenant).where(Tenant.id == tid))).scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=404, detail="لا توجد مساحة عمل")
    return {
        "id": str(tenant.id), "name": tenant.name, "sector": tenant.sector,
        "scale": tenant.scale, "palette": tenant.palette, "features": tenant.features,
        "plan": tenant.plan, "trial_ends_at": tenant.trial_ends_at.isoformat() if tenant.trial_ends_at else None,
    }


def _samples_out(plan) -> dict:
    return {"remove": plan.counts("remove"), "keep": plan.counts("keep"), "token": plan.token,
            "own_cash": str(sum((own for _, own in plan.cash.values()), 0)) if plan.cash else None,
            "blocked": plan.blocked, "blocked_en": plan.blocked_en}


def _workspace(user: User):
    tid = current_tenant_id.get() or user.tenant_id
    if not tid:
        raise HTTPException(status_code=400, detail="لا توجد مساحة عمل مرتبطة")
    return tid


@router.get("/samples")
async def sample_data(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Whether this workspace still shows sample data, for the bar every screen carries."""
    from app.framework import samples
    from app.platform.permissions.access import can

    found = await samples.has_samples(db, _workspace(current_user))
    return {**found, "any": any(found.values()), "can_remove": can(current_user, "settings")}


@router.get("/samples/plan")
async def sample_removal_plan(db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("settings"))):
    """What removing the sample data would take out and what it would keep. Changes nothing."""
    from app.framework import samples

    return _samples_out(await samples.plan(db, _workspace(current_user)))


class SampleRemoval(BaseModel):
    token: str = Field(max_length=64)  # of the plan the owner was shown


@router.post("/wipe-demo")
async def wipe_demo(data: SampleRemoval, db: AsyncSession = Depends(get_db),
                    current_user: User = Depends(require_perm("settings"))):
    """Remove the sample data, all or nothing, keeping whatever the owner used (framework/samples.py).
    409 with the new plan when something changed since the one the owner was shown. Running it again
    finds nothing left to remove."""
    from app.framework import samples
    from app.platform.audit.service import log as audit_log

    tid = _workspace(current_user)
    await samples.lock(db, tid)
    plan = await samples.plan(db, tid)
    if plan.empty:
        return {"removed": {}, "kept": {}}
    if plan.blocked:
        raise HTTPException(status_code=409, detail=plan.blocked)
    if plan.token != data.token:
        raise HTTPException(status_code=409, detail={"message": "اتغيرت البيانات بعد ما فتحت النافذة. راجع الأرقام الجديدة وأكّد تاني.",
                                                     "plan": _samples_out(plan)})
    await samples.remove(db, tid, plan, current_user)
    out = {"removed": plan.counts("remove"), "kept": plan.counts("keep")}
    await audit_log(db, "workspace", "samples_removed", current_user.id, current_user.full_name, tid, out, "مسح البيانات التجريبية")
    await db.commit()
    return out
