"""The owner's own layout studio (Layout Studio lives in the owner panel's workspace settings,
not the ERP): draft, publish and reset of the workspace's per-role home, menu and dashboard.
Storage is the workspace's own rows (framework/layouts), so runtime keeps reading kind "role"
exactly as before and drafts (kind "role_draft") change nothing until published."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.framework.hooks import workspace_activity
from app.framework.screens import catalogue
from app.platform.auth.models.owner import OwnerAccount
from app.platform.auth.services.owners import get_current_owner, owned_workspace
from app.platform.layout_studio import service
from app.platform.permissions.models import SysRole
from app.platform.permissions.roles import ROLE_LABELS
from app.platform.tenancy.context import bind_tenant

router = APIRouter(prefix="/account/workspaces", tags=["layout studio"])


async def _role_target(db: AsyncSession, tenant_id: uuid.UUID, role_code: str) -> str:
    """The role row the runtime resolves layouts with: the workspace's own when customized,
    else the shared system row."""
    if role_code not in ROLE_LABELS:
        raise HTTPException(404, f"دور غير معروف: {role_code}")
    rows = (await db.execute(select(SysRole).where(SysRole.code == role_code))).scalars().all()
    own = [r for r in rows if r.tenant_id == tenant_id]
    system = [r for r in rows if r.tenant_id is None]
    role = (own or system or [None])[0]
    if role is None:
        raise HTTPException(404, f"لا يوجد دور بهذا الرمز في مساحة العمل: {role_code}")
    return str(role.id)


async def _open(db: AsyncSession, owner: OwnerAccount, tenant_id: uuid.UUID) -> tuple[str, str | None]:
    """Authorize the workspace and bind its tenant context; returns (workspace name, activity)."""
    t = await owned_workspace(db, owner, tenant_id)
    await bind_tenant(db, t.id)
    return t.name, await workspace_activity(db)


def _library() -> dict:
    screens, widgets = catalogue()
    return {
        "screens": [{"id": s["id"], "label": s.get("label"), "icon": s.get("icon"), "module": s["module"]}
                    for s in screens.values()],
        "widgets": [{"id": w["id"], "label": w.get("label"), "icon": w.get("icon"), "module": w["module"],
                     "size": w.get("size")} for w in widgets.values()],
    }


@router.get("/{tenant_id}/layout/roles")
async def layout_roles(tenant_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                       owner: OwnerAccount = Depends(get_current_owner)):
    await owned_workspace(db, owner, tenant_id)
    return [{"code": code, "label": label} for code, label in ROLE_LABELS.items()]


@router.get("/{tenant_id}/layout")
async def get_layout(tenant_id: uuid.UUID, role: str, db: AsyncSession = Depends(get_db),
                     owner: OwnerAccount = Depends(get_current_owner)):
    name, activity = await _open(db, owner, tenant_id)
    if not activity:
        raise HTTPException(409, "مساحة العمل بلا نشاط بعد")
    target = await _role_target(db, tenant_id, role)
    out = await service.workspace_state(db, activity, role, target)
    out["library"] = _library()
    out["workspace"] = {"name": name, "activity": activity}
    await db.commit()
    return out


class DraftIn(BaseModel):
    layout: dict


@router.put("/{tenant_id}/layout/draft")
async def put_draft(tenant_id: uuid.UUID, role: str, data: DraftIn, db: AsyncSession = Depends(get_db),
                    owner: OwnerAccount = Depends(get_current_owner)):
    _, activity = await _open(db, owner, tenant_id)
    if not activity:
        raise HTTPException(409, "مساحة العمل بلا نشاط بعد")
    target = await _role_target(db, tenant_id, role)
    out = await service.workspace_save_draft(db, activity, role, target, data.layout, owner.id)
    out["library"] = _library()
    await db.commit()
    return out


@router.post("/{tenant_id}/layout/publish")
async def post_publish(tenant_id: uuid.UUID, role: str, db: AsyncSession = Depends(get_db),
                       owner: OwnerAccount = Depends(get_current_owner)):
    _, activity = await _open(db, owner, tenant_id)
    target = await _role_target(db, tenant_id, role)
    out = await service.workspace_publish(db, activity, role, target, owner.id)
    out["library"] = _library()
    await db.commit()
    return out


@router.post("/{tenant_id}/layout/reset")
async def post_reset(tenant_id: uuid.UUID, role: str, db: AsyncSession = Depends(get_db),
                     owner: OwnerAccount = Depends(get_current_owner)):
    _, activity = await _open(db, owner, tenant_id)
    target = await _role_target(db, tenant_id, role)
    out = await service.workspace_reset(db, activity, role, target, owner.id)
    out["library"] = _library()
    await db.commit()
    return out
