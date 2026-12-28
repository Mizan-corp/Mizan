"""Repairs: reading a ticket's prices, and the stages they go with.

The last price given counts. Its state is the customer's answer to that exact amount; until there is
one it is "asked" (service.py writes both).
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs.models import RepairPrice
from app.framework import stages as S
from app.framework import variants
from app.framework.hooks import workspace_activity
from app.platform.settings.countries import money

ASKED = "asked"


def state(price: RepairPrice) -> str:
    return price.decision or ASKED


def out(price: RepairPrice | None) -> dict | None:
    if price is None:
        return None
    return {"id": price.id, "amount": money.exact(price.amount), "currency": price.currency, "note": price.note,
            "state": state(price), "set_by": price.user_name, "set_at": price.created_at.isoformat(),
            "answered_via": price.decided_via, "answered_by": price.decided_by_name,
            "answered_at": price.decided_at.isoformat() if price.decided_at else None}


async def of_ticket(db: AsyncSession, tenant_id: uuid.UUID, ticket_id: uuid.UUID) -> list[RepairPrice]:
    """Every price given for a ticket, the last first."""
    return list((await db.execute(select(RepairPrice).where(
        RepairPrice.tenant_id == tenant_id, RepairPrice.ticket_id == ticket_id)
        .order_by(RepairPrice.number.desc()))).scalars())


async def current(db: AsyncSession, tenant_id: uuid.UUID, ticket_ids: list[uuid.UUID]) -> dict[uuid.UUID, RepairPrice]:
    """The price that counts of each ticket that has one."""
    if not ticket_ids:
        return {}
    rows = (await db.execute(select(RepairPrice).where(
        RepairPrice.tenant_id == tenant_id, RepairPrice.ticket_id.in_(ticket_ids))
        .order_by(RepairPrice.ticket_id, RepairPrice.number.desc()).distinct(RepairPrice.ticket_id))).scalars()
    return {p.ticket_id: p for p in rows}


async def stage_ids(db: AsyncSession) -> dict[str, str]:
    """{"asked" | "approved" | "declined": the stage it moves a ticket to}, for an activity whose stages
    speak of the price (electronics); empty for one whose stages don't."""
    found = variants.setting("repairs", "price_stages", await workspace_activity(db), {}) or {}
    return {k: v for k, v in found.items() if k in (ASKED, "approved", "declined") and isinstance(v, str)}


async def stage_after(db: AsyncSession, stages: list[dict], stage: str, now: str) -> str | None:
    """The stage a ticket at `stage` moves to when its price becomes `now`, if any. Once the work is
    past those stages the ticket stays where the device is, and the price says it waits."""
    named = await stage_ids(db)
    ids = [s["id"] for s in stages]
    places = [ids.index(v) for v in named.values() if v in ids]
    target = named.get(now)
    if target is None or stage not in ids or not places or ids.index(stage) > max(places):
        return None
    return target if S.can_follow(stages, stage, target) else None
