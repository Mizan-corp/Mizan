"""Repairs: the warranty on a repair, in days. Its length is written when the device is handed over, starting from the shop's usual one
(`warranty_days`, settings.json), and what counts from then on is the last day it covers: 30 days from 1 March end on 31 March, that
day included, where the shop is. A device handed back unrepaired has none."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import prices
from app.activities.general.modules.repairs.models import RepairPrice, RepairTicket
from app.framework import stages as S
from app.framework.loader import registry
from app.framework.settings import counted
from app.platform.printing.sheet import day
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

RECORD = "repair_ticket"
USUAL = "usual"  # nobody said: as long as the shop usually gives
NOTHING_REPAIRED = "الضمان بيتكتب على جهاز اتصلّح واتسلّم للعميل."
ON_PAPER = ("ضمان التصليح لحد", "Repair warranty until")


def said(data) -> int | str | None:
    """What a request that hands a device over says of its warranty (`warranty_days`)."""
    return data.warranty_days if "warranty_days" in data.model_fields_set else USUAL


async def usual(db: AsyncSession) -> int | None:
    """What the shop usually gives; None: it doesn't say, so nobody is asked at a handover."""
    return (await registry.get_settings(db, "repairs"))["values"].get("warranty_days") or None


def last_day(days: int, handed_over: date) -> date:
    return handed_over + timedelta(days=days)


def repaired(stages: list[dict], stage: str, price: RepairPrice | None) -> bool:
    """Handed over with its repair done: at the first stage that closes a ticket, and not after a refused price or for an
    inspection alone. A closed stage after the first says how else it ended («تم التسليم دون إصلاح»)."""
    if stage != next((s["id"] for s in stages if s["kind"] == "done"), None):
        return False
    return price is None or (price.purpose != prices.INSPECTION and prices.state(price) != "declined")


def out(ticket: RepairTicket, stages: list[dict], price: RepairPrice | None) -> dict | None:
    """The warranty as the team reads it; None while there is nothing to give one on. No `until`: none was given."""
    if ticket.cancelled_at is not None or not repaired(stages, ticket.stage, price):
        return None
    until = ticket.warranty_until
    return {"days": ticket.warranty_days if until else None, "until": until, "over": until is not None and until < clock.today()}


async def handed_over_on(db: AsyncSession, ticket: RepairTicket) -> date:
    """The day of the move that handed it over. From before moves were kept: the last day the ticket changed."""
    at = await db.scalar(select(S.StageEvent.created_at).where(
        S.StageEvent.tenant_id == bound_tenant_id(), S.StageEvent.record == RECORD, S.StageEvent.record_id == ticket.id,
        S.StageEvent.to_stage == ticket.stage).order_by(S.StageEvent.created_at.desc()).limit(1))
    return clock.local_date(at or ticket.updated_at or ticket.created_at)


def give(ticket: RepairTicket, days: int | None, handed_over: date) -> None:
    ticket.warranty_days, ticket.warranty_until = days, last_day(days, handed_over) if days else None


def length(days: int, lang: str) -> str:
    if lang == "en":
        return f"{days} day{'' if days == 1 else 's'} from the day it was handed over"
    return f"{counted(days, 'يوم واحد', 'يومين', 'أيام', 'يوم')} من يوم التسليم"


def on_paper(until: date | None, lang: str) -> str:
    """One line for a paper: the date itself, never only a number of days."""
    return f"{ON_PAPER[lang == 'en']} {day(until, lang)}" if until else ""
