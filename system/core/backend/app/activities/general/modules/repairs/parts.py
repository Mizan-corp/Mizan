"""Repairs: the parts on a ticket, and whether it has its invoice. Read by the ticket's own rules (service.py) and
by the parts and invoice themselves (bill.py)."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.services import ahead
from app.activities.general.modules.repairs.models import RepairPart, RepairTicket
from app.activities.general.modules.sales.services import record as sales
from app.activities.general.modules.sales.services.discounts import cents
from app.framework.activation import get_active_modules

RECORD = "repair_ticket"
STILL_ON = "فيه قطع على التذكرة لسه من غير فاتورة. اعمل الفاتورة، أو شيل القطع اللي ما اتركبتش عشان ترجع المخزون."
NOT_BILLED = "العميل وافق على السعر ولسه مفيش فاتورة للإصلاح ده. من غيرها فلوسه مش هتبان في الدرج ولا في المبيعات."
NOT_BILLED_EN = "The customer agreed to the price and this repair has no invoice yet. Without one, its money shows neither in the drawer nor in the sales."
BILLED = "التذكرة دي ليها فاتورة ({number}). لو فيها غلط اعملها مرتجع من المبيعات الأول."


async def on_ticket(db: AsyncSession, ticket: RepairTicket) -> list[RepairPart]:
    """The parts on it now, in the order they were put on."""
    return list((await db.execute(select(RepairPart).where(
        RepairPart.tenant_id == ticket.tenant_id, RepairPart.ticket_id == ticket.id, RepairPart.removed_at.is_(None))
        .order_by(RepairPart.created_at, RepairPart.id))).scalars())


async def taken(db: AsyncSession, parts: list[RepairPart]) -> set[uuid.UUID]:
    """Of these parts' goods (their movements), those an invoice took. One returned since brought its goods back."""
    ids = [p.movement_id for p in parts if p.movement_id]
    return await ahead.on_an_invoice(db, ids) if ids else set()


def total_of(parts: list[RepairPart]) -> Decimal:
    return sum((cents(p.qty * p.price) for p in parts), Decimal("0"))


def source(ticket: RepairTicket) -> sales.Source:
    return sales.Source("repairs", ticket.id)


async def invoice_of(db: AsyncSession, ticket: RepairTicket):
    """The ticket's live invoice: none yet, or none once it was returned in full."""
    return await sales.sale_of(db, source(ticket))


async def refuse_billed(db: AsyncSession, ticket: RepairTicket) -> None:
    if (sale := await invoice_of(db, ticket)) is not None:
        raise HTTPException(status_code=409, detail=BILLED.format(number=sale.invoice_number))


class NotBilled(HTTPException):
    """The device would be handed over with nothing recorded of what was agreed for it. Asked, never refused: the caller
    says why (`unbilled_reason`) and it goes, as a shop may have taken the money another way."""

    def __init__(self):
        super().__init__(status_code=409, detail=NOT_BILLED)


def gone_unbilled(ticket: RepairTicket, reason: str | None = None, user=None) -> None:
    """Keep on the ticket why it went without its invoice, which the owner's list reads; or, billed since or no longer
    handed over, that it isn't so any more."""
    ticket.unbilled_reason = reason
    ticket.unbilled_by_name = user.full_name if reason else None
    ticket.unbilled_at = datetime.now(UTC) if reason else None


async def check_billed(db: AsyncSession, ticket: RepairTicket, price, reason: str | None) -> bool:
    """Before a ticket is done: whether it goes without the invoice of the price its customer agreed to. Never so in a
    shop that has no sales to make one in."""
    if price is None or price.decision != "approved" or await invoice_of(db, ticket) is not None:
        return False
    if not {"inventory", "sales"} <= set(await get_active_modules(db)):
        return False
    if not reason:
        raise NotBilled
    return True


async def check_closing(db: AsyncSession, ticket: RepairTicket, kind: str) -> None:
    """A ticket doesn't close over parts nobody paid for, nor is it cancelled over its invoice."""
    if kind == "cancelled":
        await refuse_billed(db, ticket)
    parts = await on_ticket(db, ticket)
    if {p.movement_id for p in parts if p.movement_id} - await taken(db, parts):
        raise HTTPException(status_code=409, detail=STILL_ON)
