"""Website maintenance: the Website tab's merchant surface for repair-tracking records.

The records are website-side (G11): the merchant books devices that arrive by phone or
in person, moves them along the repair ladder (setting the customer-visible and internal notes with each move) and
cancels wrong records - editing the booking itself and deleting stay out of v1 (docs/studio-maintenance-tracking-design.md, D3). The visitor
side is only the code+phone lookup (slice 3). Every route is guarded by site.manage and
filtered by the caller's workspace, exactly like the orders surface.
"""
from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.tenancy.context import current_tenant_id

from .models import MAINTENANCE_STEPS, SiteMaintenanceRequest

maintenance_router = APIRouter(prefix="/site/maintenance", tags=["Site maintenance"])

# D2: the tracking code is the capability - MNT- + 8 Crockford-base32 characters from
# a cryptographic RNG (no I/L/O/U, never sequential, so tickets are not enumerable).
_CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _new_code() -> str:
    return "MNT-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))


class MaintenanceIn(BaseModel):
    customer_name: str = Field(min_length=1, max_length=128)
    customer_phone: str = Field(min_length=3, max_length=32)
    device_label: str = Field(min_length=1, max_length=255)
    fault: str = Field(default="", max_length=2000)
    public_note: str | None = Field(default=None, max_length=2000)
    internal_note: str | None = Field(default=None, max_length=2000)


class MaintenanceStepIn(BaseModel):
    """The step call also carries the two notes (mockup: change-step dialog).

    A note left out of the payload stays as it is. A note sent as null or as blank text
    clears it. public_note is what the visitor sees on the tracking page; internal_note
    never leaves the back office."""

    step: int = Field(ge=0, le=len(MAINTENANCE_STEPS) - 1)
    public_note: str | None = Field(default=None, max_length=2000)
    internal_note: str | None = Field(default=None, max_length=2000)


def _tenant_id(user: User) -> uuid.UUID:
    tid = current_tenant_id.get() or user.tenant_id
    if not tid:
        raise HTTPException(status_code=400, detail="لا توجد مساحة عمل مرتبطة")
    return tid


def _row(r: SiteMaintenanceRequest) -> dict:
    return {
        "id": str(r.id),
        "tracking_code": r.tracking_code,
        "customer_name": r.customer_name,
        "customer_phone": r.customer_phone,
        "device_label": r.device_label,
        "fault": r.fault,
        "step": r.step,
        "step_key": MAINTENANCE_STEPS[r.step] if 0 <= r.step < len(MAINTENANCE_STEPS) else "received",
        "public_note": r.public_note,
        "internal_note": r.internal_note,
        "cancelled": r.cancelled_at is not None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


@maintenance_router.get("")
async def list_maintenance(
    step: str | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.manage")),
):
    tid = _tenant_id(user)
    stmt = select(SiteMaintenanceRequest).where(SiteMaintenanceRequest.tenant_id == tid)
    if step and step != "all":
        if step == "cancelled":
            stmt = stmt.where(SiteMaintenanceRequest.cancelled_at.is_not(None))
        elif step.isdigit() and 0 <= int(step) < len(MAINTENANCE_STEPS):
            stmt = stmt.where(SiteMaintenanceRequest.step == int(step),
                              SiteMaintenanceRequest.cancelled_at.is_(None))
        else:
            raise HTTPException(status_code=422, detail="خطوة غير معروفة")
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(
            SiteMaintenanceRequest.tracking_code.ilike(like),
            SiteMaintenanceRequest.customer_phone.ilike(like),
            SiteMaintenanceRequest.device_label.ilike(like),
        ))
    stmt = stmt.order_by(SiteMaintenanceRequest.updated_at.desc().nullslast(),
                         SiteMaintenanceRequest.created_at.desc())
    rows = (await db.execute(stmt.offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return {"items": [_row(r) for r in rows], "steps": list(MAINTENANCE_STEPS)}


@maintenance_router.post("")
async def create_maintenance(
    payload: MaintenanceIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.manage")),
):
    tid = _tenant_id(user)
    request = SiteMaintenanceRequest(
        tenant_id=tid,
        tracking_code=_new_code(),
        customer_name=payload.customer_name.strip(),
        customer_phone=payload.customer_phone.strip(),
        device_label=payload.device_label.strip(),
        fault=payload.fault,
        public_note=payload.public_note,
        internal_note=payload.internal_note,
        step=0,
    )
    db.add(request)
    await db.commit()
    return {"ok": True, "item": _row(request)}


@maintenance_router.post("/{request_id}/step")
async def update_maintenance_step(
    request_id: uuid.UUID,
    payload: MaintenanceStepIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.manage")),
):
    request = await _own_request(db, request_id, user)
    if request.cancelled_at is not None:
        raise HTTPException(status_code=400, detail="لا يمكن تغيير خطوة طلب ملغي")
    request.step = payload.step
    for field in ("public_note", "internal_note"):
        if field in payload.model_fields_set:
            value = getattr(payload, field)
            setattr(request, field, (value.strip() or None) if isinstance(value, str) else None)
    await db.commit()
    return {"ok": True, "item": _row(request)}


@maintenance_router.post("/{request_id}/cancel")
async def cancel_maintenance(
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.manage")),
):
    from datetime import datetime, timezone

    request = await _own_request(db, request_id, user)
    if request.cancelled_at is None:
        request.cancelled_at = datetime.now(timezone.utc)
        await db.commit()
    return {"ok": True, "item": _row(request)}


async def _own_request(db: AsyncSession, request_id: uuid.UUID, user: User) -> SiteMaintenanceRequest:
    stmt = select(SiteMaintenanceRequest).where(
        SiteMaintenanceRequest.id == request_id,
        SiteMaintenanceRequest.tenant_id == _tenant_id(user),
    )
    request = (await db.execute(stmt)).scalar_one_or_none()
    if not request:
        raise HTTPException(status_code=404, detail="الطلب غير موجود")
    return request
