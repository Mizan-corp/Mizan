"""The admin layout studio API (step 7). Superadmin only: it changes what every workspace of
an activity sees. Reads shape the data for the studio UI; writes save a draft, publish it, or
reset back to the activity's file layout."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import activities, families
from app.db.base import get_db
from app.dependencies import require_admin_panel
from app.framework.screens import catalogue
from app.platform.auth.models.user import User
from app.platform.permissions.roles import ROLE_LABELS

from . import service

router = APIRouter()


class DraftIn(BaseModel):
    layout: dict


@router.get("/layout-studio/activities")
async def list_activities(_: User = Depends(require_admin_panel)):
    fams = families()
    return [{"id": a["id"], "label": a.get("label"), "family": fams.get(a.get("family"), {}).get("label", a.get("family")),
             "roles": list((a.get("roles") or {}).keys())}
            for a in activities().values()]


@router.get("/layout-studio/roles")
async def list_roles(_: User = Depends(require_admin_panel)):
    return [{"code": code, "label": label} for code, label in ROLE_LABELS.items()]


@router.get("/layout-studio/activities/{activity_id}/layout")
async def get_layout(activity_id: str, role: str, db: AsyncSession = Depends(get_db),
                     _: User = Depends(require_admin_panel)):
    out = await service.state(db, activity_id, role)
    screens, widgets = catalogue()
    out["library"] = {
        "screens": [{"id": s["id"], "label": s.get("label"), "icon": s.get("icon"), "module": s["module"]}
                    for s in screens.values()],
        "widgets": [{"id": w["id"], "label": w.get("label"), "icon": w.get("icon"), "module": w["module"], "size": w.get("size")}
                    for w in widgets.values()],
    }
    return out


@router.put("/layout-studio/activities/{activity_id}/draft")
async def put_draft(activity_id: str, role: str, data: DraftIn, db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_admin_panel)):
    return await service.save_draft(db, activity_id, role, data.layout, user.id)


@router.post("/layout-studio/activities/{activity_id}/publish")
async def publish(activity_id: str, role: str, db: AsyncSession = Depends(get_db),
                  user: User = Depends(require_admin_panel)):
    return await service.publish(db, activity_id, role, user.id)


@router.post("/layout-studio/activities/{activity_id}/reset")
async def reset(activity_id: str, role: str, db: AsyncSession = Depends(get_db),
                user: User = Depends(require_admin_panel)):
    return await service.reset(db, activity_id, role, user.id)
