"""Who can sign in to the admin panel: the platform staff, in their own table (ADR-022).

Giving access, a new password for a teammate and turning a teammate's two-step sign-in off take the acting
admin's own proof (confirm_acting_admin): a code while their two-step is on, their password while it is off."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.common import iso, record
from admin_api.routers.session import Confirmation, confirm_acting_admin
from app.db.base import get_db
from app.platform.auth import admin_two_step
from app.platform.auth.admin_session import require_admin
from app.platform.auth.models.staff import PlatformStaff
from app.platform.auth.services import platform_staff
from app.platform.auth.sessions import sessions_end_now
from app.platform.tenancy.models import PlatformAuditLog

router = APIRouter(prefix="/admoon/team", tags=["admin: team"])


async def _teammate(db: AsyncSession, staff_id: uuid.UUID) -> PlatformStaff:
    staff = await db.get(PlatformStaff, staff_id)
    if staff is None or not staff.is_active:
        raise HTTPException(status_code=404, detail="No one on the team has that account")
    return staff


@router.get("")
async def list_team(db: AsyncSession = Depends(get_db), me: PlatformStaff = Depends(require_admin)):
    staff = (await db.scalars(select(PlatformStaff).where(PlatformStaff.is_active).order_by(PlatformStaff.created_at))).all()
    ids = [s.id for s in staff]
    on = set((await db.scalars(text("SELECT user_id FROM admin_two_step WHERE enabled_at IS NOT NULL"))).all())
    last = dict((await db.execute(
        select(PlatformAuditLog.platform_user_id, func.max(PlatformAuditLog.created_at))
        .where(PlatformAuditLog.platform_user_id.in_(ids)).group_by(PlatformAuditLog.platform_user_id))).all())
    return {"me": str(me.id), "items": [
        {"id": str(s.id), "username": s.username, "full_name": s.full_name, "two_step": s.id in on,
         "created_at": iso(s.created_at), "last_action_at": iso(last.get(s.id))} for s in staff]}


class NewTeammate(Confirmation):
    username: str = Field(max_length=64)
    full_name: str = Field(min_length=2, max_length=128)


@router.post("", status_code=201)
async def add_teammate(body: NewTeammate, request: Request, db: AsyncSession = Depends(get_db),
                       me: PlatformStaff = Depends(require_admin)):
    """An account for this panel, tied to no workspace. Its temporary password is shown once, to you."""
    if not platform_staff.USERNAME.fullmatch(body.username.strip().lower()):
        raise HTTPException(status_code=422, detail="A username has 3 to 64 letters, digits, dots, dashes or underscores")
    confirmed = await confirm_acting_admin(db, me, body)
    staff, password = await platform_staff.add(db, body.username, body.full_name)
    await db.commit()
    await record(db, me, "platform_access_granted", request=request, user=staff.username, confirmed_with=confirmed)
    return {"id": str(staff.id), "username": staff.username, "password": password}


@router.post("/{staff_id}/password/reset")
async def reset_password(staff_id: uuid.UUID, body: Confirmation, request: Request, db: AsyncSession = Depends(get_db),
                         me: PlatformStaff = Depends(require_admin)):
    """A teammate lost their password: a temporary one, shown once, to you. Their sessions end; their
    two-step sign-in stays as it is."""
    if staff_id == me.id:
        raise HTTPException(status_code=409, detail="Change your own on your account page")
    staff = await _teammate(db, staff_id)
    confirmed = await confirm_acting_admin(db, me, body)
    password = platform_staff.temporary_password(staff)
    await db.commit()
    await record(db, me, "platform_password_reset", request=request, user=staff.username, confirmed_with=confirmed)
    return {"username": staff.username, "password": password}


@router.delete("/{staff_id}")
async def remove(staff_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db),
                 me: PlatformStaff = Depends(require_admin)):
    """They can't sign in from now on, and their sessions end. The account stays, off, so the audit log
    keeps their name; their two-step sign-in is forgotten."""
    if staff_id == me.id:
        raise HTTPException(status_code=409, detail="You can't remove your own access")
    staff = await _teammate(db, staff_id)
    staff.is_active, staff.tokens_valid_after = False, sessions_end_now()
    await admin_two_step.reset(db, staff.id)
    await db.commit()
    await record(db, me, "platform_access_revoked", request=request, user=staff.username)
    return {"ok": True}


@router.post("/{staff_id}/two-step/reset")
async def reset_two_step(staff_id: uuid.UUID, body: Confirmation, request: Request, db: AsyncSession = Depends(get_db),
                         me: PlatformStaff = Depends(require_admin)):
    """Turn a teammate's two-step sign-in off: they lost their phone and their recovery codes. Never your
    own, which takes your password and a code on the Account page."""
    if staff_id == me.id:
        raise HTTPException(status_code=409, detail="Turn your own off on the Account page")
    staff = await _teammate(db, staff_id)
    confirmed = await confirm_acting_admin(db, me, body)
    if not await admin_two_step.reset(db, staff.id):
        raise HTTPException(status_code=404, detail="Their two-step sign-in is already off")
    await db.commit()
    await record(db, me, "platform_two_step_reset", request=request, user=staff.username, confirmed_with=confirmed)
    return {"ok": True}
