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
from app.activities.general.modules.sales.services import held
from app.activities.general.modules.sales.services import record as sales
from app.activities.general.modules.sales.services.discounts import cents
from app.framework import features

RECORD = "repair_ticket"
MODULE = "repairs"  # what its sales and the money held for them are kept under
FEATURE = "repairs.parts_invoice"
STILL_ON = "فيه قطع على التذكرة لسه من غير فاتورة. اعمل الفاتورة، أو شيل القطع اللي ما اتركبتش عشان ترجع المخزون."
NOT_BILLED = "العميل وافق على السعر ولسه مفيش فاتورة للجهاز ده. من غيرها فلوسه مش هتبان في الدرج ولا في المبيعات."
NOT_BILLED_EN = "The customer agreed to the price and this device has no invoice yet. Without one, its money shows neither in the drawer nor in the sales."
NOT_PRICED = "الجهاز ده هيتسلّم من غير سعر متفق عليه ولا فاتورة. لو أخدت فلوس عليه، مش هتبان في الدرج ولا في المبيعات."
NOT_PRICED_EN = "This device would go with no agreed price and no invoice. If you took money for it, that shows neither in the drawer nor in the sales."
HELD_CANCEL = "فيه فلوس مدفوعة قبل الفاتورة على التذكرة دي. اختار الأول: ترجع للعميل دلوقتي، ولا لسه ما استلمهاش."
HELD_CANCEL_EN = "There is money paid before the invoice on this ticket. Choose first: it is given back now, or the customer hasn’t collected it yet."
HELD_DONE = "فيه فلوس مدفوعة قبل الفاتورة على التذكرة دي. اعمل الفاتورة عشان تتخصم منها، أو رجّعها للعميل الأول."
HELD_DONE_EN = "There is money paid before the invoice on this ticket. Make the invoice so it comes off it, or give it back first."
BILLED = "التذكرة دي ليها فاتورة ({number}). لو فيها غلط اعملها مرتجع من المبيعات الأول."


async def is_on(db: AsyncSession) -> bool:
    return (await features.of_workspace(db)).has(FEATURE)


def place(out_of) -> held.Place | None:
    """Where what was paid before Mizan is given back from, as the screen named it (schemas.OutOf)."""
    return out_of and held.Place(out_of.method, out_of.safe_id, out_of.wallet_id)


async def held_of(db: AsyncSession, ticket: RepairTicket) -> held.Held:
    """What was paid for the ticket before an invoice (deposits.py), and what is left of it."""
    return (await held.held_for(db, source(ticket).module, [ticket.id]))[ticket.id]


async def paid_so_far(db: AsyncSession, tickets: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """What the customer of each of these has paid, while there is no invoice to say it."""
    paid = {i: h.total for i, h in (await held.held_for(db, MODULE, tickets)).items() if h.total}
    billed = await sales.billed(db, MODULE, paid) if paid else set()
    return {i: total for i, total in paid.items() if i not in billed}


async def may_bill(db: AsyncSession, on: list[RepairPart], paid: Decimal) -> bool:
    """Off, the parts already on a ticket (`on`) and the money already taken for it (`paid`) can still be billed, so none is
    stuck there; not once the shop has no sales to bill in: then the parts only come off, and the money goes back."""
    now = await features.of_workspace(db)
    return now.has(FEATURE) or (bool(on or paid) and now.modules.issuperset(features.declared().feature(FEATURE).needs))


async def shown(db: AsyncSession, ticket: RepairTicket) -> bool:
    """The ticket has something to say of parts and invoice: the feature is on, or something was done while it was."""
    return (await is_on(db) or bool(ticket.unbilled_reason or await on_ticket(db, ticket) or (await held_of(db, ticket)).payments)
            or await invoice_of(db, ticket) is not None)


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
    return sales.Source(MODULE, ticket.id)


async def invoice_of(db: AsyncSession, ticket: RepairTicket):
    """The ticket's live invoice: none yet, or none once it was returned in full."""
    return await sales.sale_of(db, source(ticket))


async def refuse_billed(db: AsyncSession, ticket: RepairTicket) -> None:
    if (sale := await invoice_of(db, ticket)) is not None:
        raise HTTPException(status_code=409, detail=BILLED.format(number=sale.invoice_number))


class NotBilled(HTTPException):
    """The device would be handed over with nothing recorded of what was agreed for it, or with no price `agreed` at all. Asked,
    never refused: the caller says why (`unbilled_reason`) and it goes, as a shop may have taken the money another way."""

    def __init__(self, agreed: bool = True):
        super().__init__(status_code=409, detail=NOT_BILLED if agreed else NOT_PRICED)
        self.en, self.code = (NOT_BILLED_EN, "not_billed") if agreed else (NOT_PRICED_EN, "not_priced")


def gone_unbilled(ticket: RepairTicket, reason: str | None = None, user=None) -> None:
    """Keep on the ticket why it went without its invoice, which the owner's list reads; or, billed since or no longer
    handed over, that it isn't so any more."""
    ticket.unbilled_reason = reason
    ticket.unbilled_by_name = user.full_name if reason else None
    ticket.unbilled_at = datetime.now(UTC) if reason else None


async def check_billed(db: AsyncSession, ticket: RepairTicket, price, reason: str | None, repaired: bool) -> bool:
    """Before a ticket is done: whether it goes without the invoice of the price its customer agreed to or, `repaired`, with
    neither a price nor an invoice. Never so in a shop that makes no invoices here."""
    agreed = price is not None and price.decision == "approved"
    if not (agreed or repaired) or await invoice_of(db, ticket) is not None or not await is_on(db):
        return False
    if not reason:
        raise NotBilled(agreed)
    return True


class MoneyHeld(HTTPException):
    """The ticket would end with money held for it that nobody spoke of. Asked, as NotBilled is: the caller says what
    becomes of it, or bills it."""

    def __init__(self, kind: str):
        detail, self.en = (HELD_CANCEL, HELD_CANCEL_EN) if kind == "cancelled" else (HELD_DONE, HELD_DONE_EN)
        super().__init__(status_code=409, detail=detail)


async def check_closing(db: AsyncSession, ticket: RepairTicket, kind: str, *, held_known: bool = False) -> None:
    """A ticket doesn't close over parts nobody paid for, nor is it cancelled over its invoice. Money held for it is billed,
    given back or, on a ticket that is cancelled, known to be still here (`held_known`); what its invoice left of it stays."""
    if kind == "cancelled":
        await refuse_billed(db, ticket)
    parts = await on_ticket(db, ticket)
    if {p.movement_id for p in parts if p.movement_id} - await taken(db, parts):
        raise HTTPException(status_code=409, detail=STILL_ON)
    if not held_known and await invoice_of(db, ticket) is None and (await held_of(db, ticket)).total:
        raise MoneyHeld(kind)
