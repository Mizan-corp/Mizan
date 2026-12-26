"""Website maintenance: the Website tab's merchant surface for repair tickets.

The records are website-side (G11): the merchant books devices that arrive by phone or
in person, with the fields the workspace's activity adds to a repair ticket (a serial or
IMEI, the accessories received, ...; app/framework/fields.py), moves them through the
workspace's repair ticket stages (app/framework/stages.py: the site's standard six-step
ladder, or the activity's own set, renamed or hidden in Settings › Stages), setting the
customer-visible and internal notes with each move, and cancels wrong records - editing the
booking itself and deleting stay out of v1 (docs/studio-maintenance-tracking-design.md, D3).
The visitor side is only the code+phone lookup (slice 3). Every route is guarded by
site.orders and filtered by the caller's workspace, exactly like the orders surface.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework import fields as F
from app.framework import stages as S
from app.platform.auth.models.user import User
from app.platform.settings import countries
from app.platform.tenancy.context import current_tenant_id

from .models import MAINTENANCE_STEPS, SiteMaintenanceRequest
from .orders import _moves, _stage_out

maintenance_router = APIRouter(prefix="/site/maintenance", tags=["Site maintenance"])

RECORD = "repair_ticket"
NO_CANCEL = "مراحل الصيانة هنا مفيهاش مرحلة إلغاء"
NO_DEVICE = "اكتب الجهاز"

# D2: the tracking code is the capability - MNT- + 8 Crockford-base32 characters from
# a cryptographic RNG (no I/L/O/U, never sequential, so tickets are not enumerable).
_CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _new_code() -> str:
    return "MNT-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))


class MaintenanceIn(BaseModel):
    customer_name: str = Field(min_length=1, max_length=128)
    customer_phone: str = Field(min_length=3, max_length=32)
    # Left blank, it is built from the fields the activity names (`site.device_label_from`).
    device_label: str = Field(default="", max_length=255)
    fault: str = Field(default="", max_length=2000)
    public_note: str | None = Field(default=None, max_length=2000)
    internal_note: str | None = Field(default=None, max_length=2000)
    # The values of the repair ticket's fields (the activity's and the workspace's own).
    extra: dict | None = None


class MaintenanceStageIn(BaseModel):
    """The stage call also carries the two notes (mockup: change-step dialog).

    A note left out of the payload stays as it is. A note sent as null or as blank text
    clears it. public_note is what the visitor sees on the tracking page; internal_note
    never leaves the back office. A note this call changes is also the move's note in the
    stage history, and moving back a stage needs one. The same stage only saves the notes."""

    stage: str = Field(pattern=r"^[a-z][a-z0-9_]{1,31}$")
    public_note: str | None = Field(default=None, max_length=2000)
    internal_note: str | None = Field(default=None, max_length=2000)


class MaintenanceCancelIn(BaseModel):
    """Why it was cancelled, for the team (the stage history); optional."""

    internal_note: str | None = Field(default=None, max_length=2000)


def _tenant_id(user: User) -> uuid.UUID:
    tid = current_tenant_id.get() or user.tenant_id
    if not tid:
        raise HTTPException(status_code=400, detail="لا توجد مساحة عمل مرتبطة")
    return tid


async def _stages(db: AsyncSession) -> list[dict]:
    """The repair tickets' stages as this workspace runs them (hidden ones too)."""
    return await S.stages_for(db, RECORD)


async def _fields(db: AsyncSession) -> list[dict]:
    """The repair ticket's visible fields for this workspace."""
    from app.framework.hooks import workspace_activity

    return await F.fields_for(db, RECORD, await workspace_activity(db))


async def _label_from(db: AsyncSession, fields: list[dict]) -> list[str]:
    """The fields the activity builds the device line from (the electronics site variant: brand,
    then model), among the text fields this workspace shows."""
    from app.framework import variants
    from app.framework.hooks import workspace_activity

    keys = variants.setting("site", "device_label_from", await workspace_activity(db), []) or []
    shown = {f["key"] for f in fields if f["type"] == "text" and not f["sensitive"]}
    return [k for k in keys if isinstance(k, str) and k in shown]


def _label_of(extra: dict, keys: list[str]) -> str:
    return " ".join(v.strip() for k in keys if isinstance(v := extra.get(k), str) and v.strip())[:255]


async def _mask(db: AsyncSession, user: User):
    return await F.masker(db, RECORD, user)


def _step_of(stages: list[dict], stage_id: str) -> int:
    """What `step` keeps for one release: the stage's place on the standard ladder, or, for an
    activity's own stage, the place of its public step."""
    if stage_id in MAINTENANCE_STEPS:
        return MAINTENANCE_STEPS.index(stage_id)
    public = (S.by_id(stages, stage_id) or {}).get("public") or 1
    return max(0, min(int(public), len(MAINTENANCE_STEPS)) - 1)


def _row(r: SiteMaintenanceRequest, stages: list[dict] | None = None, mask=None) -> dict:
    stage = getattr(r, "stage", None) or "received"
    return {
        "id": str(r.id),
        "tracking_code": r.tracking_code,
        "customer_name": r.customer_name,
        "customer_phone": r.customer_phone,
        "device_label": r.device_label,
        "fault": r.fault,
        "stage": stage,
        "step": r.step,
        "step_key": stage,
        "extra": (mask(r.extra) if mask else r.extra) or {},
        "moves": _moves(stages, stage) if stages is not None else [],
        "public_note": r.public_note,
        "internal_note": r.internal_note,
        "cancelled": r.cancelled_at is not None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


@maintenance_router.get("")
async def list_maintenance(
    stage: str | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.orders")),
):
    tid = _tenant_id(user)
    stages = await _stages(db)
    fields = await _fields(db)
    stmt = select(SiteMaintenanceRequest).where(SiteMaintenanceRequest.tenant_id == tid)
    if stage and stage != "all":
        if S.by_id(stages, stage) is None:
            raise HTTPException(status_code=422, detail=S.UNKNOWN)
        stmt = stmt.where(SiteMaintenanceRequest.stage == stage)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(
            SiteMaintenanceRequest.tracking_code.ilike(like),
            SiteMaintenanceRequest.customer_phone.ilike(like),
            SiteMaintenanceRequest.device_label.ilike(like),
            # The fields the activity marks searchable (a serial or IMEI), each with its index.
            *(SiteMaintenanceRequest.extra[f["key"]].astext.ilike(like)
              for f in fields if f["searchable"] and not f["sensitive"]),
        ))
    stmt = stmt.order_by(SiteMaintenanceRequest.updated_at.desc().nullslast(),
                         SiteMaintenanceRequest.created_at.desc())
    rows = (await db.execute(stmt.offset((page - 1) * page_size).limit(page_size))).scalars().all()
    mask = await _mask(db, user)
    return {"items": [_row(r, stages, mask) for r in rows], "stages": [_stage_out(s) for s in stages],
            "fields": fields, "label_from": await _label_from(db, fields)}


@maintenance_router.post("")
async def create_maintenance(
    payload: MaintenanceIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.orders")),
):
    from app.framework.hooks import workspace_activity

    tid = _tenant_id(user)
    extra = await F.clean_extra(db, RECORD, payload.extra, await workspace_activity(db))
    # The clerk types the device once: left blank, the line is the brand and model typed below it.
    label = payload.device_label.strip() or _label_of(extra or {}, await _label_from(db, await _fields(db)))
    if not label:
        raise HTTPException(status_code=422, detail=NO_DEVICE)
    stages = await _stages(db)
    first = stages[0]["id"]
    request = SiteMaintenanceRequest(
        tenant_id=tid,
        tracking_code=_new_code(),
        customer_name=payload.customer_name.strip(),
        customer_phone=payload.customer_phone.strip(),
        device_label=label,
        fault=payload.fault,
        public_note=payload.public_note,
        internal_note=payload.internal_note,
        stage=first,
        step=_step_of(stages, first),
        extra=extra,
    )
    db.add(request)
    await db.commit()
    return {"ok": True, "item": _row(request, stages, await _mask(db, user))}


@maintenance_router.post("/{request_id}/stage")
async def move_maintenance(
    request_id: uuid.UUID,
    payload: MaintenanceStageIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.orders")),
):
    """Move a request to another of the workspace's stages (S.check_move's rules), and/or set
    its two notes."""
    request = await _own_request(db, request_id, user)
    if request.cancelled_at is not None:
        raise HTTPException(status_code=409, detail=S.FINAL)
    stages = await _stages(db)
    notes = {}
    for field in ("public_note", "internal_note"):
        if field in payload.model_fields_set:
            value = getattr(payload, field)
            notes[field] = (value.strip() or None) if isinstance(value, str) else None
    changed = {k: v for k, v in notes.items() if v != getattr(request, k)}
    if payload.stage != request.stage:
        to = await S.move(db, RECORD, request.id, request.stage, payload.stage, user=user,
                          public_note=changed.get("public_note"), internal_note=changed.get("internal_note"),
                          stages=stages)
        request.stage = payload.stage
        if to["kind"] == "cancelled":
            request.cancelled_at = datetime.now(timezone.utc)
        else:
            request.step = _step_of(stages, payload.stage)
    for field, value in notes.items():
        setattr(request, field, value)
    await db.commit()
    return {"ok": True, "item": _row(request, stages, await _mask(db, user))}


@maintenance_router.post("/{request_id}/cancel")
async def cancel_maintenance(
    request_id: uuid.UUID,
    payload: MaintenanceCancelIn | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.orders")),
):
    request = await _own_request(db, request_id, user)
    stages = await _stages(db)
    if request.cancelled_at is None:
        target = next((s["id"] for s in stages if s["kind"] == "cancelled"), None)
        if target is None:
            raise HTTPException(status_code=409, detail=NO_CANCEL)
        await S.move(db, RECORD, request.id, request.stage, target, user=user,
                     internal_note=payload.internal_note if payload else None, stages=stages)
        request.stage = target
        request.cancelled_at = datetime.now(timezone.utc)
        await db.commit()
    return {"ok": True, "item": _row(request, stages, await _mask(db, user))}


@maintenance_router.get("/{request_id}/history")
async def maintenance_history(
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.orders")),
):
    """The request's moves between stages, newest first: who, when, and both notes. `since`: when this
    database began recording moves (v167); `older`: the ticket is older, so its moves before aren't listed;
    `time_zone`: the workspace's, which the screen reads `since` in (as for orders)."""
    request = await _own_request(db, request_id, user)
    since = await S.history_start(db, RECORD)
    return {"items": await S.history(db, RECORD, request.id, stages=await _stages(db)),
            "since": since.isoformat() if since else None,
            "older": bool(since and request.created_at and request.created_at < since),
            "time_zone": await countries.workspace_time_zone(db)}


async def _own_request(db: AsyncSession, request_id: uuid.UUID, user: User) -> SiteMaintenanceRequest:
    stmt = select(SiteMaintenanceRequest).where(
        SiteMaintenanceRequest.id == request_id,
        SiteMaintenanceRequest.tenant_id == _tenant_id(user),
    )
    request = (await db.execute(stmt)).scalar_one_or_none()
    if not request:
        raise HTTPException(status_code=404, detail="الطلب غير موجود")
    return request
