"""Repairs: what the site's tracking page may ask of a ticket (framework/tracking.py)."""
from __future__ import annotations

import re
import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import branch as B
from app.activities.general.modules.repairs import parts
from app.activities.general.modules.repairs import prices as P
from app.activities.general.modules.repairs.models import RepairTicket
from app.activities.general.modules.repairs.service import RECORD, answer_from_site, closed, stages_of
from app.framework import stages as S
from app.framework.tracking import Tracker, digits
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

CODE = re.compile(r"^MNT-[0-9A-HJKMNP-TV-Z]{8}$")


async def find(db: AsyncSession, code: str, phone: str) -> uuid.UUID | None:
    if not CODE.fullmatch(code):
        return None
    row = (await db.execute(select(RepairTicket.id, RepairTicket.customer_phone).where(
        RepairTicket.tenant_id == bound_tenant_id(), RepairTicket.tracking_code == code))).first()
    if row is None or not secrets.compare_digest(digits(row.customer_phone).encode(), phone.encode()):
        return None
    return row.id


def public_view(stages: list[dict], stage: str, cancelled: bool, device_label: str, public_note,
                updated_at, tracking_code: str | None = None) -> dict:
    """The only shape a visitor ever receives: the device line, the step it reached on the stages as
    visitors see them and that stage's name, the public note, and the day it last moved. The code,
    which the visitor typed, tells two devices apart."""
    rail = S.rail(stages, stage)
    shown = S.for_customer(stages, stage)
    cancelled = cancelled or rail["cancelled"]
    position = next((i + 1 for i, st in enumerate(rail["steps"]) if st["current"]), None)
    return {
        "device_label": device_label, "tracking_code": tracking_code,
        "step_key": "cancelled" if cancelled else (shown["id"] if shown else stage),
        "step_name": shown["name"] if shown else None, "step_name_en": shown["name_en"] if shown else None,
        "step_position": None if cancelled else position, "step_total": len(rail["steps"]),
        "public_note": public_note or None, "price": None, "branch": None, "paid": None, "warranty": None,
        "updated_on": clock.local_date(updated_at).isoformat() if updated_at else None,
    }


async def visitor_view(db: AsyncSession, ticket_id: uuid.UUID) -> dict | None:
    # Only what a visitor may read is read: never the name, the phone or the internal note.
    t = (await db.execute(select(
        RepairTicket.tracking_code, RepairTicket.stage, RepairTicket.cancelled_at, RepairTicket.device_label,
        RepairTicket.public_note, RepairTicket.updated_at, RepairTicket.created_at, RepairTicket.warehouse_id, RepairTicket.warranty_until,
    ).where(RepairTicket.tenant_id == bound_tenant_id(), RepairTicket.id == ticket_id))).first()
    if t is None:
        return None
    stages = await stages_of(db)
    view = public_view(stages, t.stage, t.cancelled_at is not None, t.device_label, t.public_note,
                       t.updated_at or t.created_at, t.tracking_code)
    if view["step_key"] == "ready":  # before that it may be in a workshop, where nobody should come for it
        view["branch"] = (await B.to_collect(db)).get(t.warehouse_id)
    if t.warranty_until:
        view["warranty"] = {"until": t.warranty_until.isoformat(), "over": t.warranty_until < clock.today()}
    price = (await P.current(db, bound_tenant_id(), [ticket_id])).get(ticket_id)
    # A price nobody answered before the ticket closed asks nothing any more.
    if price is not None and not (P.state(price) == P.ASKED and closed(t, stages)):
        view["price"] = {"id": price.id, "amount": price.amount, "currency": price.currency, "purpose": price.purpose, "inspection": price.inspection_amount, "note": price.note,
                         "state": P.state(price), "on": clock.local_date(price.decided_at or price.created_at).isoformat()}
        # The line above the price speaks of the same thing it does, not of the repair refused before it.
        if price.purpose == P.INSPECTION and view["step_key"] != "ready":
            if P.state(price) == P.ASKED:
                view |= {"step_name": "بانتظار موافقتك على تكلفة الكشف", "step_name_en": "Waiting for your answer on the inspection cost"}
            elif P.agreed_after_refusal(price, t.stage, await P.stage_ids(db)):
                view |= {"step_name": "وافقت على تكلفة الكشف", "step_name_en": "You agreed to the inspection cost"}
    if (paid := (await parts.paid_so_far(db, [ticket_id])).get(ticket_id)) is not None:
        agreed = price is not None and P.state(price) == "approved" and not closed(t, stages)
        # `left` of the price they agreed to; less than nothing: owed to them.
        view["paid"] = {"amount": paid, "left": price.amount - paid if agreed else None, "currency": price and price.currency}
    return view


async def team_view(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    if not ids:
        return {}
    rows = (await db.execute(select(RepairTicket).where(
        RepairTicket.tenant_id == bound_tenant_id(), RepairTicket.id.in_(ids)))).scalars().all()
    # Each stage in this shop's words: an activity may call one the screen knows something else.
    names = S.stage_names(await stages_of(db), ()) if rows else {}
    return {t.id: {"ref": t.tracking_code, "status": t.stage or "received", "name": t.customer_name or "",
                   "phone": t.customer_phone or "", "device": t.device_label or "", "names": names} for t in rows}


TRACKERS = [Tracker(record=RECORD, permission="repairs:view", code=CODE, find=find, visitor_view=visitor_view, team_view=team_view,
                    answer_price=answer_from_site)]
