"""Repairs: business logic. Each function does one operation in one transaction."""
from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs.models import RepairTicket
from app.activities.general.modules.repairs.schemas import CancelIn, StageMoveIn, TicketIn
from app.framework import fields as F
from app.framework import stages as S
from app.framework import variants
from app.framework.hooks import workspace_activity
from app.platform.printing.routes import get_settings, store_of
from app.platform.settings import countries
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant

RECORD = "repair_ticket"
NOT_FOUND = "التذكرة غير موجودة"
NO_CANCEL = "مراحل الصيانة هنا مفيهاش مرحلة إلغاء"
NO_DEVICE = "اكتب الجهاز"

# The standard ladder, whose places `step` keeps for the release before v167.
LADDER = ("received", "diagnosis", "waiting_parts", "repairing", "ready", "delivered")
# The tracking code is the visitor's key to the ticket: MNT- and 8 Crockford base32 characters from
# a cryptographic RNG (no I, L, O or U; never in sequence, so tickets can't be enumerated).
_CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_code() -> str:
    return "MNT-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))


def _tenant(user) -> uuid.UUID:
    tid = current_tenant_id.get() or user.tenant_id
    if not tid:
        raise HTTPException(status_code=400, detail="لا توجد مساحة عمل مرتبطة")
    return tid


async def shop_of(db: AsyncSession) -> dict:
    """The shop as its papers and messages name it: Settings' details, or the workspace's own name."""
    store = store_of(await get_settings(db))
    if not str(store["name"] or "").strip():
        store["name"] = await db.scalar(select(Tenant.name).where(Tenant.id == current_tenant_id.get()))
    return {**store, "name": str(store["name"] or "").strip()}


async def stages_of(db: AsyncSession) -> list[dict]:
    """The repair tickets' stages as this workspace runs them (hidden ones too)."""
    return await S.stages_for(db, RECORD)


async def fields_of(db: AsyncSession) -> list[dict]:
    """The repair ticket's visible fields for this workspace."""
    return await F.fields_for(db, RECORD, await workspace_activity(db))


async def label_from(db: AsyncSession, fields: list[dict]) -> list[str]:
    """The fields the activity builds the device line from (the electronics variant: brand, then
    model), among the text fields this workspace shows."""
    keys = variants.setting("repairs", "device_label_from", await workspace_activity(db), []) or []
    shown = {f["key"] for f in fields if f["type"] == "text" and not f["sensitive"]}
    return [k for k in keys if isinstance(k, str) and k in shown]


def label_of(extra: dict, keys: list[str]) -> str:
    return " ".join(v.strip() for k in keys if isinstance(v := extra.get(k), str) and v.strip())[:255]


def step_of(stages: list[dict], stage_id: str) -> int:
    """The stage's place on the standard ladder or, for an activity's own stage, its public step's."""
    if stage_id in LADDER:
        return LADDER.index(stage_id)
    public = (S.by_id(stages, stage_id) or {}).get("public") or 1
    return max(0, min(int(public), len(LADDER)) - 1)


def out(t: RepairTicket, stages: list[dict], mask) -> dict:
    stage = t.stage or "received"
    return {
        "id": str(t.id), "tracking_code": t.tracking_code, "customer_name": t.customer_name,
        "customer_phone": t.customer_phone, "device_label": t.device_label, "fault": t.fault,
        "stage": stage, "step": t.step, "step_key": stage, "extra": mask(t.extra) or {},
        "moves": S.moves_from(stages, stage), "public_note": t.public_note, "internal_note": t.internal_note,
        "cancelled": t.cancelled_at is not None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


async def _written(db: AsyncSession, t: RepairTicket, stages: list[dict], user) -> dict:
    await db.commit()
    return {"ok": True, "item": out(t, stages, await F.masker(db, RECORD, user))}


async def _page(db: AsyncSession, stages: list[dict], fields: list[dict]) -> dict:
    return {"stages": [{**S.stage_out(s), "notify": s["notify"]} for s in stages], "fields": fields, "label_from": await label_from(db, fields)}


async def own_ticket(db: AsyncSession, ticket_id: uuid.UUID, user) -> RepairTicket:
    ticket = (await db.execute(select(RepairTicket).where(
        RepairTicket.id == ticket_id, RepairTicket.tenant_id == _tenant(user)))).scalar_one_or_none()
    if ticket is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return ticket


async def list_tickets(db: AsyncSession, user, *, stage: str | None, search: str | None, page: int, page_size: int) -> dict:
    stages, fields = await stages_of(db), await fields_of(db)
    stmt = select(RepairTicket).where(RepairTicket.tenant_id == _tenant(user))
    if stage and stage != "all":
        if S.by_id(stages, stage) is None:
            raise HTTPException(status_code=422, detail=S.UNKNOWN)
        stmt = stmt.where(RepairTicket.stage == stage)
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(
            RepairTicket.tracking_code.ilike(like), RepairTicket.customer_phone.ilike(like),
            RepairTicket.device_label.ilike(like),
            # The fields the activity marks searchable (a serial or IMEI), each with its index.
            *(RepairTicket.extra[f["key"]].astext.ilike(like) for f in fields if f["searchable"] and not f["sensitive"])))
    stmt = stmt.order_by(RepairTicket.updated_at.desc().nullslast(), RepairTicket.created_at.desc())
    rows = (await db.execute(stmt.offset((page - 1) * page_size).limit(page_size))).scalars().all()
    mask = await F.masker(db, RECORD, user)
    return {"items": [out(t, stages, mask) for t in rows], **await _page(db, stages, fields)}


async def ticket_detail(db: AsyncSession, ticket_id: uuid.UUID, user) -> dict:
    ticket = await own_ticket(db, ticket_id, user)
    stages, fields = await stages_of(db), await fields_of(db)
    return {"item": out(ticket, stages, await F.masker(db, RECORD, user)), **await _page(db, stages, fields)}


async def create_ticket(db: AsyncSession, data: TicketIn, user) -> dict:
    extra = await F.clean_extra(db, RECORD, data.extra, await workspace_activity(db))
    # The clerk types the device once: left blank, the line is the brand and model typed below it.
    label = data.device_label.strip() or label_of(extra or {}, await label_from(db, await fields_of(db)))
    if not label:
        raise HTTPException(status_code=422, detail=NO_DEVICE)
    stages = await stages_of(db)
    first = stages[0]["id"]
    ticket = RepairTicket(
        tenant_id=_tenant(user), tracking_code=new_code(), customer_name=data.customer_name.strip(),
        customer_phone=data.customer_phone.strip(), device_label=label, fault=data.fault,
        public_note=data.public_note, internal_note=data.internal_note, stage=first,
        step=step_of(stages, first), extra=extra)
    db.add(ticket)
    return await _written(db, ticket, stages, user)


async def move_ticket(db: AsyncSession, ticket_id: uuid.UUID, data: StageMoveIn, user) -> dict:
    """Move a ticket to another of the workspace's stages (S.check_move's rules), and/or set its two
    notes. A note this call changes is also the move's note in the history."""
    ticket = await own_ticket(db, ticket_id, user)
    if ticket.cancelled_at is not None:
        raise HTTPException(status_code=409, detail=S.FINAL)
    stages = await stages_of(db)
    notes = {}
    for field in ("public_note", "internal_note"):
        if field in data.model_fields_set:
            value = getattr(data, field)
            notes[field] = (value.strip() or None) if isinstance(value, str) else None
    changed = {k: v for k, v in notes.items() if v != getattr(ticket, k)}
    if data.stage != ticket.stage:
        to = await S.move(db, RECORD, ticket.id, ticket.stage, data.stage, user=user,
                          public_note=changed.get("public_note"), internal_note=changed.get("internal_note"),
                          stages=stages)
        ticket.stage = data.stage
        if to["kind"] == "cancelled":
            ticket.cancelled_at = datetime.now(UTC)
        else:
            ticket.step = step_of(stages, data.stage)
    for field, value in notes.items():
        setattr(ticket, field, value)
    return await _written(db, ticket, stages, user)


async def cancel_ticket(db: AsyncSession, ticket_id: uuid.UUID, data: CancelIn | None, user) -> dict:
    """Cancel a ticket; a second cancel changes nothing."""
    ticket = await own_ticket(db, ticket_id, user)
    stages = await stages_of(db)
    if ticket.cancelled_at is not None:
        return {"ok": True, "item": out(ticket, stages, await F.masker(db, RECORD, user))}
    target = next((s["id"] for s in stages if s["kind"] == "cancelled"), None)
    if target is None:
        raise HTTPException(status_code=409, detail=NO_CANCEL)
    await S.move(db, RECORD, ticket.id, ticket.stage, target, user=user,
                 internal_note=data.internal_note if data else None, stages=stages)
    ticket.stage = target
    ticket.cancelled_at = datetime.now(UTC)
    return await _written(db, ticket, stages, user)


async def ticket_history(db: AsyncSession, ticket_id: uuid.UUID, user) -> dict:
    ticket = await own_ticket(db, ticket_id, user)
    since = await S.history_start(db, RECORD)
    return {"items": await S.history(db, RECORD, ticket.id, stages=await stages_of(db)),
            "since": since.isoformat() if since else None,
            "older": bool(since and ticket.created_at and ticket.created_at < since),
            "time_zone": await countries.workspace_time_zone(db)}
