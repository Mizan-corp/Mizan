"""Platform team: who can sign in to the admin panel, their staff addresses and second steps (E1-12).

Giving access, setting a teammate's staff address and resetting a teammate's second step each need the
acting admin's own confirmation (session.py): a stolen session alone can't add the thief's account,
point a teammate's codes at the thief's mailbox, or drop a teammate's app."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.common import iso, record, tenant_names
from admin_api.routers.session import Confirmation, confirm_acting_admin
from app.db.base import get_db
from app.platform.auth import admin_two_step
from app.platform.auth.admin_session import require_admin
from app.platform.auth.services.staff import IS_STAFF
from app.platform.tenancy.models import PlatformAuditLog
from app.platform.auth.models.user import User

router = APIRouter(prefix="/admoon/team", tags=["admin: team"])


async def _people(db: AsyncSession, users: list[User]) -> list[dict]:
    names = await tenant_names(db, {u.tenant_id for u in users})
    rows = {r.user_id: r for r in (await db.execute(
        text("SELECT user_id, enabled_at FROM admin_two_step WHERE user_id = ANY(:ids)"),
        {"ids": [u.id for u in users]})).all()} if users else {}
    last = dict((await db.execute(
        select(PlatformAuditLog.platform_user_id, func.max(PlatformAuditLog.created_at))
        .where(PlatformAuditLog.platform_user_id.in_([u.id for u in users]))
        .group_by(PlatformAuditLog.platform_user_id)
    )).all()) if users else {}
    return [
        {"id": str(u.id), "username": u.username, "full_name": u.full_name, "is_active": u.is_active,
         "workspace": names.get(u.tenant_id), "created_at": iso(u.created_at), "last_action_at": iso(last.get(u.id)),
         "is_staff": bool(u.is_superadmin or u.role == "superadmin"),
         "two_step": bool(u.id in rows and rows[u.id].enabled_at)}
        for u in users
    ]


@router.get("")
async def list_team(db: AsyncSession = Depends(get_db), me: User = Depends(require_admin)):
    staff = (await db.execute(select(User).where(IS_STAFF).order_by(User.created_at))).scalars().all()
    return {"items": await _people(db, list(staff)), "me": str(me.id)}


@router.get("/candidates")
async def find_people(
    q: str = Query(min_length=2),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    like = f"%{q.lower()}%"
    users = (await db.execute(
        select(User).where(or_(func.lower(User.username).like(like), func.lower(User.full_name).like(like)))
        .order_by(User.username).limit(10)
    )).scalars().all()
    return {"items": await _people(db, list(users))}


class Grant(Confirmation):
    user_id: uuid.UUID


@router.post("")
async def grant_access(body: Grant, request: Request, db: AsyncSession = Depends(get_db),
                       me: User = Depends(require_admin)):
    """Make someone platform staff: they sign in here with the username and password they have."""
    user = await db.get(User, body.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    confirmed = await confirm_acting_admin(db, me, body)
    user.is_superadmin = True
    await db.commit()
    await record(db, me, "platform_access_granted", tenant_id=user.tenant_id, request=request, user=user.username,
                 confirmed_with=confirmed)
    return {"ok": True}


@router.delete("/{user_id}")
async def revoke_access(user_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db),
                        me: User = Depends(require_admin)):
    if user_id == me.id:
        raise HTTPException(status_code=409, detail="You can't remove your own access")
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.is_superadmin = False
    if user.role == "superadmin":
        user.role = "admin"
    await db.commit()
    await record(db, me, "platform_access_revoked", tenant_id=user.tenant_id, request=request, user=user.username)
    return {"ok": True}


@router.post("/{user_id}/two-step/reset")
async def reset_two_step(user_id: uuid.UUID, body: Confirmation, request: Request, db: AsyncSession = Depends(get_db),
                         me: User = Depends(require_admin)):
    """Turn a teammate's two-step sign-in off: they lost their phone and their recovery codes. Never your
    own, which takes your password and a code on the Account page."""
    if user_id == me.id:
        raise HTTPException(status_code=409, detail="Turn your own off on the Account page")
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    confirmed = await confirm_acting_admin(db, me, body)
    if not await admin_two_step.reset(db, user_id):
        raise HTTPException(status_code=404, detail="Their two-step sign-in is already off")
    await db.commit()
    await record(db, me, "platform_two_step_reset", tenant_id=user.tenant_id, request=request, user=user.username,
                 confirmed_with=confirmed)
    return {"ok": True}
