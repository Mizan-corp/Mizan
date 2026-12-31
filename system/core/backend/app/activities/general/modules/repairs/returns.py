"""Repairs: a device that comes back after it was handed over. Its new ticket names the one before it, and keeps whether that
one's warranty covered it on the day it came back. Covered doesn't mean free: whoever bills decides (bill.py)."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import HTTPException
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import branch as B
from app.activities.general.modules.repairs import prices
from app.activities.general.modules.repairs import warranty as W
from app.activities.general.modules.repairs.models import RepairTicket
from app.framework import stages as S
from app.framework import variants
from app.framework.hooks import workspace_activity
from app.platform.settings import countries
from app.platform.settings.countries import phone
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

NOT_OVER = "الجهاز ده لسه ماتسلّمش من التذكرة اللي فاتت."
FEW = 5  # the earlier repairs shown while a device is taken in


def covered(before: RepairTicket, on: date) -> bool:
    return before.warranty_until is not None and on <= before.warranty_until


def link(ticket: RepairTicket, before: RepairTicket, stages: list[dict]) -> None:
    """`ticket` is `before`'s device again."""
    if before.cancelled_at is not None or (S.by_id(stages, before.stage) or {}).get("kind") != "done":
        raise HTTPException(status_code=409, detail=NOT_OVER)
    ticket.returned_from, ticket.returned_covered = before.id, covered(before, clock.today())


async def codes(db: AsyncSession, tickets: list[RepairTicket]) -> dict[uuid.UUID, str]:
    """The codes of the tickets these came back from."""
    ids = {t.returned_from for t in tickets if t.returned_from}
    if not ids:
        return {}
    return dict((await db.execute(select(RepairTicket.id, RepairTicket.tracking_code).where(
        RepairTicket.tenant_id == bound_tenant_id(), RepairTicket.id.in_(ids)))).tuples().all())


def out(ticket: RepairTicket, named: dict[uuid.UUID, str]) -> dict | None:
    code = named.get(ticket.returned_from) if ticket.returned_from else None
    return {"id": ticket.returned_from, "tracking_code": code, "covered": bool(ticket.returned_covered)} if code else None


async def any_covered(db: AsyncSession, seen) -> bool:
    """One came back under its warranty: the list may be asked for those."""
    return bool(await db.scalar(select(exists().where(RepairTicket.tenant_id == bound_tenant_id(), RepairTicket.returned_covered.is_(True),
                                                      B.among(RepairTicket.warehouse_id, seen)))))


async def since(db: AsyncSession, ticket: RepairTicket, seen) -> list[dict]:
    """The tickets this one's device came back on, the last first."""
    rows = (await db.scalars(select(RepairTicket).where(
        RepairTicket.tenant_id == bound_tenant_id(), RepairTicket.returned_from == ticket.id, B.among(RepairTicket.warehouse_id, seen),
    ).order_by(RepairTicket.created_at.desc()))).all()
    return [{"id": t.id, "tracking_code": t.tracking_code, "covered": bool(t.returned_covered), "on": clock.local_date(t.created_at)} for t in rows]


async def device_fields(db: AsyncSession, fields: list[dict]) -> list[str]:
    """The fields that are the device's own, the same on every visit: a serial, not its password or what came with it that day."""
    keys = variants.setting("repairs", "device_fields", await workspace_activity(db), []) or []
    return [f["key"] for f in fields if f["key"] in keys and not f["sensitive"]]


async def earlier(db: AsyncSession, stages: list[dict], fields: list[dict], seen, *, number: str | None, serial: str | None) -> list[dict[str, Any]]:
    """The devices handed over before to this customer's phone, or with this serial, the last first."""
    of = []
    if number and (whole := phone.callable_number(number, await countries.workspace_country(db))):
        of.append(RepairTicket.customer_phone == whole)
    if serial and (typed := serial.strip().lower()):
        of += [func.lower(RepairTicket.extra[f["key"]].astext) == typed for f in fields if f["searchable"] and not f["sensitive"]]
    if not of:
        return []
    done = [s["id"] for s in stages if s["kind"] == "done"]
    rows = (await db.scalars(select(RepairTicket).where(
        RepairTicket.tenant_id == bound_tenant_id(), RepairTicket.cancelled_at.is_(None), RepairTicket.stage.in_(done), or_(*of),
        B.among(RepairTicket.warehouse_id, seen)).order_by(RepairTicket.updated_at.desc()).limit(FEW))).all()
    given = await prices.current(db, bound_tenant_id(), [t.id for t in rows])
    return [{"id": t.id, "tracking_code": t.tracking_code, "device_label": t.device_label, "handed_over_on": await W.handed_over_on(db, t),
             "warranty": W.out(t, stages, given.get(t.id))} for t in rows]
