"""Platform team: who can sign in to the admin panel, their staff addresses and second steps (E1-12).

Giving access, setting a teammate's staff address and resetting a teammate's second step each need the
acting admin's own confirmation (session.py): a stolen session alone can't add the thief's account,
point a teammate's codes at the thief's mailbox, or drop a teammate's app."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.common import iso, record, tenant_names
from admin_api.routers.session import Code, confirm_acting_admin, confirm_with_app
from app.db.base import get_db
from app.platform.auth import admin_email, admin_two_step
from app.platform.auth.admin_session import require_admin
from app.platform.auth.services.owners import bypass_rls
from app.platform.tenancy.models import PlatformAuditLog
from app.platform.auth.models.user import User

router = APIRouter(prefix="/admoon/team", tags=["admin: team"])

IS_STAFF = or_(User.is_superadmin.is_(True), User.role == "superadmin")


async def _people(db: AsyncSession, users: list[User]) -> list[dict]:
    names = await tenant_names(db, {u.tenant_id for u in users})
    rows = {r.user_id: r for r in (await db.execute(
        text("SELECT user_id, email, email_verified_at, enabled_at FROM admin_two_step WHERE user_id = ANY(:ids)"),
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
         "two_step": bool(u.id in rows and rows[u.id].enabled_at),
         "email": rows[u.id].email if u.id in rows else None,
         "email_verified": bool(u.id in rows and rows[u.id].email_verified_at)}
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


class Grant(BaseModel):
    user_id: uuid.UUID
    code: str | None = Field(default=None, max_length=24)


@router.post("")
async def grant_access(body: Grant, request: Request, db: AsyncSession = Depends(get_db),
                       me: User = Depends(require_admin)):
    """Make someone platform staff. Their first sign-in needs a staff address: set it next."""
    user = await db.get(User, body.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    confirmed = await confirm_acting_admin(db, me, body.code)
    await bypass_rls(db)  # an emailed code's check commits, which ends require_admin's bypass
    user.is_superadmin = True
    await db.commit()
    await record(db, me, "platform_access_granted", tenant_id=user.tenant_id, request=request, user=user.username,
                 confirmed_with=confirmed)
    return {"ok": True}


class Address(BaseModel):
    email: str = Field(max_length=254)
    code: str = Field(min_length=6, max_length=24)


@router.put("/{user_id}/address")
async def set_address(user_id: uuid.UUID, body: Address, request: Request, db: AsyncSession = Depends(get_db),
                      me: User = Depends(require_admin)):
    """A teammate's staff address, where their emailed codes go. It takes a current code from your own
    app, never your own address, and never their owner account's address (admin_email.py)."""
    if user_id == me.id:
        raise HTTPException(status_code=409, detail="You can't set your own address: ask a teammate, or the operator")
    user = await db.get(User, user_id)
    if not user or not (user.is_superadmin or user.role == "superadmin"):
        raise HTTPException(status_code=404, detail="No teammate with that id")
    email = admin_email.normalize(body.email)
    if not admin_email.ADDRESS_RE.fullmatch(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    if not await admin_two_step.enabled(db, me.id):
        raise HTTPException(status_code=403, detail="Set up your own authenticator app first: setting a teammate's "
                                                    "address takes a code from it.")
    if email == await admin_email.owner_mailbox(db, user):
        raise HTTPException(status_code=409, detail="That is their owner account's address, which the owner panel can "
                                                    "change. Use a different mailbox for the admin panel.")
    await confirm_with_app(db, me, body.code)
    await admin_email.set_address(db, user.id, email)
    await db.commit()
    await record(db, me, "platform_staff_address_set", tenant_id=user.tenant_id, request=request, user=user.username,
                 email=email)
    return {"ok": True, "email": email}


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
async def reset_two_step(user_id: uuid.UUID, body: Code, request: Request, db: AsyncSession = Depends(get_db),
                         me: User = Depends(require_admin)):
    """A teammate lost their phone and their recovery codes: they sign in with their password and an
    emailed code again, and set up a new app (E1-12). It takes a current code from your own app, and
    never your own second step (one admin alone, phone lost: docs/SECURITY_STANDARDS.md §1a)."""
    if user_id == me.id:
        raise HTTPException(status_code=409, detail="Ask a teammate to reset your second step")
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    await confirm_with_app(db, me, body.code)
    if not await admin_two_step.reset(db, user_id):
        raise HTTPException(status_code=404, detail="No second step to reset")
    await db.commit()
    await record(db, me, "platform_two_step_reset", tenant_id=user.tenant_id, request=request, user=user.username)
    return {"ok": True}
