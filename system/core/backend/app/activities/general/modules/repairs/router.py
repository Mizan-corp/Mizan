"""Repairs: API routes. Routes parse the request, check permissions and call service.py."""
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import bill, deposits, messages, prices, receipt, service
from app.activities.general.modules.repairs.parts import FEATURE, MoneyHeld, NotBilled
from app.activities.general.modules.repairs.schemas import (
    BillOut,
    BranchMoveIn,
    CancelIn,
    CustomerIn,
    DepositFixIn,
    DepositIn,
    DepositOut,
    EarlierOut,
    GiveBackIn,
    HistoryOut,
    InvoiceIn,
    OpenTicketsOut,
    PaidBeforeFixIn,
    PaidBeforeIn,
    PartFoundOut,
    PartIn,
    PartPriceIn,
    PriceAnswerIn,
    PriceIn,
    PrivateIn,
    PrivateOut,
    ReceiptSettings,
    ServicesOut,
    StageMoveIn,
    TicketBilledOut,
    TicketDetailOut,
    TicketIn,
    TicketListOut,
    TicketWriteOut,
    WarrantyIn,
)
from app.activities.general.modules.sales.services.record import AlreadyBilled
from app.db.base import get_db
from app.dependencies import get_print_user, require_perm
from app.framework.activation import get_active_modules, require_module
from app.framework.features import require_feature
from app.platform.auth.models.user import User
from app.platform.messaging import queue
from app.platform.messaging.consent import ConsentIn, ConsentOut
from app.platform.messaging.schemas import ReadyMessages
from app.platform.permissions.access import can
from app.platform.printing.routes import PRINT_ERRORS, PrintRoute
from app.platform.settings.countries import money

VIEW, MANAGE, PRICE, BILL = "repairs:view", "repairs:manage", "repairs:price", "repairs:bill"

tickets = APIRouter()


def _held(e: MoneyHeld) -> JSONResponse:
    return JSONResponse(status_code=e.status_code, content={"detail": e.detail, "detail_en": e.en, "code": "money_held"})


@tickets.get("", response_model=TicketListOut)
async def list_tickets(stage: Annotated[str | None, Query(max_length=32)] = None,
                       now: Literal["ready", "answer", "workshop"] | None = None,
                       search: Annotated[str | None, Query(max_length=128)] = None, unbilled: bool = False, returned: bool = False,
                       branch: uuid.UUID | None = None, page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=200)] = 50,
                       db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(VIEW, MANAGE))):
    """`unbilled`: only those handed over with no invoice, for a reason somebody gave; `returned`: only those that came back under
    their warranty."""
    return await service.list_tickets(db, user, stage=stage, now=now, search=search, unbilled=unbilled, returned=returned, branch=branch, page=page, page_size=page_size)


@tickets.post("", response_model=TicketWriteOut)
async def create_ticket(data: TicketIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(MANAGE))):
    return await service.create_ticket(db, data, user)


@tickets.get("/open", response_model=OpenTicketsOut)
async def open_tickets(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(VIEW, MANAGE))):
    """How many devices are ready, how many wait for their customer's answer, and how many are in the workshop."""
    return await service.open_tickets(db, user)


@tickets.get("/services", response_model=ServicesOut)
async def priced_services(db: AsyncSession = Depends(get_db), _: User = Depends(require_perm(PRICE))):
    """The shop's services with their prices, for the price window to fill one in."""
    return {"items": [{**s, "price": money.exact(s["price"])} for s in await prices.services(db)]}


@tickets.get("/earlier", response_model=list[EarlierOut])
async def earlier_repairs(phone: Annotated[str | None, Query(max_length=32)] = None, serial: Annotated[str | None, Query(max_length=128)] = None,
                          db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(VIEW, MANAGE))):
    """What was repaired before for this phone number, or with this serial, for the desk that takes a device in."""
    return await service.earlier_repairs(db, user, number=phone, serial=serial)


@tickets.get("/{ticket_id}", response_model=TicketDetailOut)
async def get_ticket(ticket_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_perm(VIEW, MANAGE))):
    detail = await service.ticket_detail(db, ticket_id, user)
    return {**detail, "message_waiting": bool(await queue.waiting(db, [messages.MESSAGES], user, ticket_id))}


@tickets.post("/{ticket_id}/private/{key}", response_model=PrivateOut)
async def open_private(ticket_id: uuid.UUID, key: Annotated[str, Path(max_length=48)], db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm(VIEW, MANAGE))):
    """One private value (the device's password). Not a GET: it is written down that they opened it."""
    return await service.open_private(db, ticket_id, key, user)


@tickets.put("/{ticket_id}/private/{key}", response_model=TicketWriteOut)
async def write_private(ticket_id: uuid.UUID, key: Annotated[str, Path(max_length=48)], data: PrivateIn, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_perm(MANAGE))):
    """Type or change one while the ticket is open."""
    return await service.write_private(db, ticket_id, key, data.value, user)


@tickets.post("/{ticket_id}/stage", response_model=TicketWriteOut)
async def move_ticket(ticket_id: uuid.UUID, data: StageMoveIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm(MANAGE))):
    try:
        return await service.move_ticket(db, ticket_id, data, user)
    except NotBilled as e:
        return JSONResponse(status_code=e.status_code, content={"detail": e.detail, "detail_en": e.en, "code": e.code})
    except MoneyHeld as e:
        return _held(e)


@tickets.post("/{ticket_id}/cancel", response_model=TicketWriteOut)
async def cancel_ticket(ticket_id: uuid.UUID, data: CancelIn | None = None, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_perm(MANAGE))):
    try:
        return await deposits.cancel(db, ticket_id, data, user)
    except MoneyHeld as e:
        return _held(e)


@tickets.post("/{ticket_id}/branch", response_model=TicketWriteOut)
async def move_branch(ticket_id: uuid.UUID, data: BranchMoveIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm(MANAGE))):
    return await service.move_branch(db, ticket_id, data, user)


@tickets.post("/{ticket_id}/customer", response_model=TicketWriteOut)
async def correct_customer(ticket_id: uuid.UUID, data: CustomerIn, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_perm(MANAGE))):
    return await service.correct_customer(db, ticket_id, data, user)


@tickets.post("/{ticket_id}/warranty", response_model=TicketWriteOut)
async def set_warranty(ticket_id: uuid.UUID, data: WarrantyIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm(MANAGE))):
    return await service.set_warranty(db, ticket_id, data, user)


@tickets.post("/{ticket_id}/price", response_model=TicketWriteOut)
async def set_price(ticket_id: uuid.UUID, data: PriceIn, db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_perm(PRICE))):
    return await service.set_price(db, ticket_id, data, user)


@tickets.post("/{ticket_id}/price-answer", response_model=TicketWriteOut)
async def answer_price(ticket_id: uuid.UUID, data: PriceAnswerIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm(MANAGE))):
    return await service.answer_price(db, ticket_id, data, user)


@tickets.get("/{ticket_id}/history", response_model=HistoryOut)
async def ticket_history(ticket_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_perm(VIEW, MANAGE))):
    """The ticket's moves between stages, newest first: who, when, and both notes; and between branches."""
    return await service.ticket_history(db, ticket_id, user)


@tickets.get("/{ticket_id}/messages", response_model=ReadyMessages)
async def ticket_messages(ticket_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_perm(VIEW, MANAGE))):
    """What the team can send the customer now, written in both languages. Nothing is sent from here:
    the screen opens WhatsApp with the text, and a person sends it."""
    ticket = await service.own_ticket(db, ticket_id, user)
    return (await queue.written(db, messages.MESSAGES, await messages.ready_of(db, [ticket])))[ticket.id]


@tickets.put("/{ticket_id}/consent", response_model=ConsentOut)
async def set_consent(ticket_id: uuid.UUID, data: ConsentIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm(MANAGE))):
    return await service.set_consent(db, ticket_id, data.agreed, user)


# Parts and invoice (bill.py). Putting something new on a ticket needs the feature; finishing what is on one doesn't.
bills = APIRouter()
_NEW = [Depends(require_feature(FEATURE))]


@bills.get("/{ticket_id}/bill", response_model=BillOut)
async def get_bill(ticket_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(VIEW, MANAGE))):
    return await bill.view(db, ticket_id, user)


@bills.get("/{ticket_id}/parts/search", response_model=list[PartFoundOut], dependencies=_NEW)
async def find_parts(ticket_id: uuid.UUID, search: Annotated[str, Query(min_length=2, max_length=64)], warehouse_id: uuid.UUID,
                     db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(MANAGE))):
    return await bill.find_parts(db, ticket_id, search, warehouse_id, user)


@bills.post("/{ticket_id}/parts", response_model=BillOut, dependencies=_NEW)
async def add_part(ticket_id: uuid.UUID, data: PartIn, db: AsyncSession = Depends(get_db),
                   user: User = Depends(require_perm(MANAGE))):
    return await bill.add_part(db, ticket_id, data, user)


@bills.post("/{ticket_id}/parts/{part_id}/price", response_model=BillOut)
async def lower_part_price(ticket_id: uuid.UUID, part_id: uuid.UUID, data: PartPriceIn, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_perm(MANAGE))):
    return await bill.lower_price(db, ticket_id, part_id, data.price, user)


@bills.post("/{ticket_id}/parts/{part_id}/remove", response_model=BillOut)
async def remove_part(ticket_id: uuid.UUID, part_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm(MANAGE))):
    return await bill.remove_part(db, ticket_id, part_id, user)


@bills.post("/{ticket_id}/invoice", response_model=TicketBilledOut)
async def make_invoice(ticket_id: uuid.UUID, data: InvoiceIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm(MANAGE)), _: User = Depends(require_perm(BILL))):
    try:
        return await bill.make_invoice(db, ticket_id, data, user)
    except AlreadyBilled as e:
        return JSONResponse(status_code=e.status_code, content={"detail": e.detail, "detail_en": e.en})


# Money before the invoice (deposits.py). Taking more needs the feature; what is held is put right and given back without it.
@bills.post("/{ticket_id}/deposits", response_model=DepositOut, dependencies=_NEW)
async def take_deposit(ticket_id: uuid.UUID, data: DepositIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm(MANAGE)), _: User = Depends(require_perm(BILL))):
    return await deposits.take(db, ticket_id, data, user)


@bills.post("/{ticket_id}/deposits/before", response_model=DepositOut, dependencies=_NEW)
async def write_paid_before(ticket_id: uuid.UUID, data: PaidBeforeIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_perm(MANAGE)), _: User = Depends(require_perm(BILL))):
    """Paid before the shop had Mizan. Who may write it: held.write_before (`finance`, or a manager)."""
    return await deposits.write_before(db, ticket_id, data, user)


@bills.post("/{ticket_id}/deposits/before/{payment_id}/correct", response_model=DepositOut)
async def correct_paid_before(ticket_id: uuid.UUID, payment_id: uuid.UUID, data: PaidBeforeFixIn, db: AsyncSession = Depends(get_db),
                              user: User = Depends(require_perm(MANAGE)), _: User = Depends(require_perm(BILL))):
    return await deposits.correct_before(db, ticket_id, payment_id, data, user)


@bills.post("/{ticket_id}/deposits/give-back", response_model=BillOut)
async def give_deposit_back(ticket_id: uuid.UUID, data: GiveBackIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_perm(MANAGE)), _: User = Depends(require_perm(BILL))):
    return await deposits.give_back(db, ticket_id, data, user)


@bills.post("/{ticket_id}/deposits/{payment_id}/correct", response_model=DepositOut)
async def correct_deposit(ticket_id: uuid.UUID, payment_id: uuid.UUID, data: DepositFixIn, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_perm(MANAGE)), _: User = Depends(require_perm(BILL))):
    return await deposits.correct(db, ticket_id, payment_id, data, user)


settings = APIRouter()


@settings.get("/receipt", response_model=ReceiptSettings)
async def get_receipt_settings(db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("settings"))):
    return await receipt.settings_of(db)


@settings.put("/receipt", response_model=ReceiptSettings)
async def save_receipt_settings(data: ReceiptSettings, db: AsyncSession = Depends(get_db),
                                _: User = Depends(require_perm("settings"))):
    saved = await receipt.save_settings(db, data)
    await db.commit()
    return saved


documents = APIRouter(route_class=PrintRoute)


async def _print_user(db: AsyncSession = Depends(get_db), user: User = Depends(get_print_user)) -> User:
    """A document opens in a browser tab with a print token (platform/printing/README.md), which
    require_module's sign-in doesn't read: the module and the permission are checked here."""
    if "repairs" not in await get_active_modules(db) or not can(user, VIEW, MANAGE):
        raise HTTPException(403, PRINT_ERRORS[403])
    return user


@documents.get("/{ticket_id}/receipt", response_class=HTMLResponse)
async def ticket_receipt(ticket_id: uuid.UUID, lang: Annotated[str | None, Query(pattern="^(ar|en)$")] = None,
                         db: AsyncSession = Depends(get_db), user: User = Depends(_print_user)):
    """The receipt the customer leaves with, in `lang` (the customer's when not given): the intake receipt, or the
    handover receipt once the device is handed over."""
    ticket = await service.own_ticket(db, ticket_id, user)
    return HTMLResponse(await receipt.receipt_html(db, ticket, lang), headers={"Cache-Control": "private, no-store"})


@documents.get("/{ticket_id}/invoice/print", response_class=HTMLResponse)
async def ticket_invoice(ticket_id: uuid.UUID, lang: Annotated[str | None, Query(pattern="^(ar|en)$")] = None,
                         db: AsyncSession = Depends(get_db), user: User = Depends(_print_user)):
    """The ticket's invoice, for whoever works on tickets: sales' own address asks for a sales permission, which who
    billed the repair may not have."""
    if "sales" not in await get_active_modules(db):  # its own page: an invoice made is read after the feature is off too
        raise HTTPException(403, PRINT_ERRORS[403])
    ticket = await service.own_ticket(db, ticket_id, user)
    return HTMLResponse(await bill.printed(db, ticket, lang), headers={"Cache-Control": "private, no-store"})


_ON = [Depends(require_module("repairs"))]
router = APIRouter(tags=["Repairs"])
router.include_router(tickets, prefix="/repairs/tickets", dependencies=_ON)
router.include_router(bills, prefix="/repairs/tickets", dependencies=_ON)
router.include_router(documents, prefix="/repairs/tickets")
router.include_router(settings, prefix="/repairs/settings", dependencies=_ON)
# The paths before the module: a tab opened before the release still calls them. They go with the
# compatibility view (README.md).
router.include_router(tickets, prefix="/site/maintenance", deprecated=True, include_in_schema=False, dependencies=_ON)
