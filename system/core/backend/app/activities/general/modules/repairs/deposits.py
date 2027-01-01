"""Repairs: money taken for a ticket before it has an invoice: the inspection's, or part of a repair's.

Sales holds it (sales/services/held.py): it is in the taker's drawer, wallet or bank at once, nobody's income, and the
ticket's invoice takes it off by itself (bill.make_invoice). Here is only what a ticket adds:

- Never more than its price, once there is one the customer hasn't declined.
- A ticket doesn't end over it in silence: it isn't handed over with no invoice, and cancelling it says what becomes of the
  money (parts.check_closing).
- Whoever took it may give it back alone while nothing was done for it (`_started`); after that it takes the permission
  returns take.
- Off (`repairs.parts_invoice`), no more is taken. What is held is still billed or given back.
- What the customer paid before the shop had Mizan (held.write_before) is written down by who may, comes off the invoice the same
  way, and is given back from a place they name.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import bill, prices, service
from app.activities.general.modules.repairs import parts as P
from app.activities.general.modules.repairs.models import RepairTicket
from app.activities.general.modules.repairs.schemas import CancelIn, DepositFixIn, DepositIn, GiveBackIn, OutOf, PaidBeforeFixIn, PaidBeforeIn
from app.activities.general.modules.sales.services import held
from app.dependencies import verify_warehouse_access
from app.platform.permissions.access import can
from app.platform.settings.countries import money

CLOSED_TICKET = "التذكرة خلصت، فمش هينفع تستلم عليها فلوس"
TOO_MUCH = "السعر {price} والمدفوع كده هيبقى {paid}. قلّل المبلغ."
NOT_YOURS = "رد الفلوس محتاج حد بيستلم فلوس الصيانة"
CANCELLED = "التذكرة اتلغت"


async def take(db: AsyncSession, ticket_id: uuid.UUID, data: DepositIn, user) -> dict:
    """Take money for the ticket into the drawer (or the wallet or bank account named) of the branch the person works in now, wherever the
    device is. The same request again is the first answer, whatever became of the ticket since."""
    ticket = await service.own_ticket(db, ticket_id, user, lock=True)
    await verify_warehouse_access(db, user, data.warehouse_id)
    known, about = await _known(db, ticket), await _about(db, ticket)
    paid = await held.take_payment(db, P.source(ticket), data.amount, data.method, user, request=data.request_id, branch=data.warehouse_id,
                                   wallet_id=data.wallet_id, safe_id=data.safe_id, **about)
    return await _taken(db, ticket, paid, known)


async def write_before(db: AsyncSession, ticket_id: uuid.UUID, data: PaidBeforeIn, user) -> dict:
    """What was paid for a device that came in before the shop had Mizan (held.write_before): in no drawer or account."""
    ticket = await service.own_ticket(db, ticket_id, user, lock=True)
    await verify_warehouse_access(db, user, data.warehouse_id)
    known, about = await _known(db, ticket), await _about(db, ticket)
    paid = await held.write_before(db, P.source(ticket), data.amount, data.paid_on, user, request=data.request_id, branch=data.warehouse_id, **about)
    return await _taken(db, ticket, paid, known)


async def _about(db: AsyncSession, ticket: RepairTicket) -> dict:
    price = await _price(db, ticket)
    what = "مقدم كشف" if price is not None and price.purpose == prices.INSPECTION else "مقدم صيانة"
    return {"label": f"{what} {ticket.tracking_code}", "name": ticket.customer_name, "phone": ticket.customer_phone}


async def _taken(db: AsyncSession, ticket: RepairTicket, paid, known: set[uuid.UUID]) -> dict:
    if paid.id not in known and paid.cancelled_at is None:
        # Refused after it is written: nothing of it stays, as nothing was committed.
        await P.refuse_billed(db, ticket)
        if service.closed(ticket, await service.stages_of(db)):
            raise HTTPException(status_code=409, detail=CLOSED_TICKET)
    return await _done(db, ticket, paid, known)


async def correct(db: AsyncSession, ticket_id: uuid.UUID, payment_id: uuid.UUID, data: DepositFixIn, user) -> dict:
    """A wrong amount or way of paying, put right by whoever took it (held.correct_payment)."""
    ticket = await service.own_ticket(db, ticket_id, user, lock=True)
    known = await _known(db, ticket)
    paid = await held.correct_payment(db, P.source(ticket), payment_id, user, data.reason, request=data.request_id, amount=data.amount,
                                      method=data.method, wallet_id=data.wallet_id, safe_id=data.safe_id)
    return await _done(db, ticket, paid, known)


async def correct_before(db: AsyncSession, ticket_id: uuid.UUID, payment_id: uuid.UUID, data: PaidBeforeFixIn, user) -> dict:
    """What was written as paid before Mizan, put right, or taken off when it never was."""
    ticket = await service.own_ticket(db, ticket_id, user, lock=True)
    known = await _known(db, ticket)
    paid = await held.correct_payment(db, P.source(ticket), payment_id, user, data.reason, request=data.request_id, amount=data.amount,
                                      method=held.BEFORE, paid_on=data.paid_on)
    return await _done(db, ticket, paid, known)


async def give_back(db: AsyncSession, ticket_id: uuid.UUID, data: GiveBackIn, user) -> dict:
    """Give back all that is held for the ticket, or part of it, the way it came. At any stage: the customer of a cancelled
    ticket may come for it later."""
    ticket = await service.own_ticket(db, ticket_id, user, lock=True)
    await _back(db, ticket, data.request_id, data.warehouse_id, data.reason, user, amount=data.amount, before_from=data.before_from)
    return await _saved(db, ticket)


async def cancel(db: AsyncSession, ticket_id: uuid.UUID, data: CancelIn | None, user) -> dict:
    """Cancel the ticket and, when they chose so, give back what is held for it, both or neither."""
    ticket = await service.own_ticket(db, ticket_id, user, lock=True)
    if data and data.held == "back" and ticket.cancelled_at is None and (await P.held_of(db, ticket)).total:
        if not can(user, "repairs:bill"):  # cancelling asks for less than the money's own routes
            raise HTTPException(status_code=403, detail=NOT_YOURS)
        why = " — ".join(filter(None, (CANCELLED, (data.internal_note or "").strip())))
        await _back(db, ticket, data.request_id, data.warehouse_id, why, user, before_from=data.before_from)
    return await service.cancel_ticket(db, ticket_id, data, user)


async def _back(db: AsyncSession, ticket: RepairTicket, request: uuid.UUID, branch: uuid.UUID, why: str, user, *, amount=None,
                before_from: OutOf | None = None) -> None:
    await verify_warehouse_access(db, user, branch)
    await held.give_back(db, P.source(ticket), amount, user, why, request=request, branch=branch, work_started=await _started(db, ticket),
                         before_from=P.place(before_from))


async def _started(db: AsyncSession, ticket: RepairTicket) -> bool:
    """Something was done for the money: a part is on the ticket, it reached the repair, or it was billed. An inspection the
    customer agreed to pay for starts sooner, with the inspection."""
    inspected = await prices.agreed_inspection(db, ticket.tenant_id, ticket.id) is not None
    return (ticket.step >= service.LADDER.index("diagnosis" if inspected else "repairing") or bool(await P.on_ticket(db, ticket))
            or await P.invoice_of(db, ticket) is not None)


async def _price(db: AsyncSession, ticket: RepairTicket):
    return (await prices.current(db, ticket.tenant_id, [ticket.id])).get(ticket.id)


async def _known(db: AsyncSession, ticket: RepairTicket) -> set[uuid.UUID]:
    return {p.id for p in (await P.held_of(db, ticket)).payments}


async def _done(db: AsyncSession, ticket: RepairTicket, paid, known: set[uuid.UUID]) -> dict:
    """The answer to money taken; refused, with nothing kept, when this one brings what was paid past the price."""
    if paid.id not in known and paid.cancelled_at is None:
        price, now = await _price(db, ticket), (await P.held_of(db, ticket)).total
        if price is not None and price.decision != "declined" and now > price.amount:
            shown = [money.format(v, "ar", price.currency) for v in (price.amount, now)]
            raise HTTPException(status_code=409, detail=TOO_MUCH.format(price=shown[0], paid=shown[1]))
    return {"payment_id": paid.id, "bill": await _saved(db, ticket)}


async def _saved(db: AsyncSession, ticket: RepairTicket) -> dict:
    ticket.updated_at = datetime.now(UTC)
    await db.commit()
    return await bill.shown(db, ticket)
