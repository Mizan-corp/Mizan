"""An activity's default layouts for each role: what every workspace of that activity sees (ADR-010).
Reads shape the data for a studio screen; writes save a draft, publish it, or go back to the activity's
file layout. A workspace's own layouts are the owner panel's (owner_api/routers/layout.py)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import activities, families
from app.db.base import get_db
from app.framework.screens import catalogue
from app.platform.auth.admin_session import require_admin
from app.platform.auth.models.staff import PlatformStaff
from app.platform.layout_studio import service
from app.platform.permissions.roles import ROLE_LABELS

router = APIRouter(prefix="/admoon/layouts", tags=["admin: layouts"])


class DraftIn(BaseModel):
    layout: dict


@router.get("/activities")
async def list_activities(_: PlatformStaff = Depends(require_admin)):
    fams = families()
    return [{"id": a["id"], "label": a.get("label"), "family": fams.get(a.get("family"), {}).get("label", a.get("family")),
             "roles": list((a.get("roles") or {}).keys())}
            for a in activities().values()]


@router.get("/roles")
async def list_roles(_: PlatformStaff = Depends(require_admin)):
    return [{"code": code, "label": label} for code, label in ROLE_LABELS.items()]


@router.get("/activities/{activity_id}/layout")
async def get_layout(activity_id: str, role: str, db: AsyncSession = Depends(get_db),
                     _: PlatformStaff = Depends(require_admin)):
    out = await service.state(db, activity_id, role)
    screens, widgets = catalogue()
    out["library"] = {
        "screens": [{"id": s["id"], "label": s.get("label"), "icon": s.get("icon"), "module": s["module"]}
                    for s in screens.values()],
        "widgets": [{"id": w["id"], "label": w.get("label"), "icon": w.get("icon"), "module": w["module"], "size": w.get("size")}
                    for w in widgets.values()],
    }
    return out


@router.put("/activities/{activity_id}/draft")
async def put_draft(activity_id: str, role: str, data: DraftIn, db: AsyncSession = Depends(get_db),
                    user: PlatformStaff = Depends(require_admin)):
    return await service.save_draft(db, activity_id, role, data.layout, user.id)


@router.post("/activities/{activity_id}/publish")
async def publish(activity_id: str, role: str, db: AsyncSession = Depends(get_db),
                  user: PlatformStaff = Depends(require_admin)):
    return await service.publish(db, activity_id, role, user.id)


@router.post("/activities/{activity_id}/reset")
async def reset(activity_id: str, role: str, db: AsyncSession = Depends(get_db),
                user: PlatformStaff = Depends(require_admin)):
    return await service.reset(db, activity_id, role, user.id)
