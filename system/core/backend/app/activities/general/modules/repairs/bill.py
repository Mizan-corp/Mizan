"""Repairs: the parts put on a ticket, and its invoice. Nothing else of a ticket needs them: a shop without stock or
sales runs its tickets all the same.

- A part leaves the shelf when it goes on the ticket and comes back when it is taken off, so stocktaking doesn't look
  for it (inventory/services/ahead.py). All the parts of a ticket are of one branch, the one it is billed in.
- The invoice is the price the customer approved, never more: the parts at their prices, and the rest is labour. The
  tax is inside it. A part's price can be lowered, by whoever may give discounts, never raised.
- Off (`repairs.parts_invoice`), nothing new is put on a ticket. What is on one is finished all the same: billed, or
  taken off and back on the shelf.
- What was paid for the ticket before (deposits.py) comes off the invoice by itself; what it doesn't need is given back, put
  on the customer's account, or stays held.
- The sale is recorded like any other (sales/services/record.py), in the ticket's own transaction. From then on the
  parts and the price stay as they are; returning the whole invoice in Sales frees them for a corrected one.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.schemas.product import ProductCreate
from app.activities.general.modules.inventory.services import ahead
from app.activities.general.modules.inventory.services import products as catalogue
from app.activities.general.modules.repairs import parts as P
from app.activities.general.modules.repairs import prices, receipt, service, warranty
from app.activities.general.modules.repairs.messages import lang_of
from app.activities.general.modules.repairs.models import RepairPart, RepairTicket
from app.activities.general.modules.repairs.schemas import InvoiceIn, PartIn
from app.activities.general.modules.sales.services import checks, discounts, held, invoices, receipts
from app.activities.general.modules.sales.services import record as sales
from app.dependencies import verify_warehouse_access
from app.framework.features import FeatureOff
from app.framework.stages import CLOSED, by_id
from app.platform.audit.service import log as audit_log
from app.platform.permissions.access import can
from app.platform.permissions.branches import must_work_in
from app.platform.printing.routes import not_found
from app.platform.settings.branding import upsert_setting
from app.platform.settings.countries import money
from app.platform.settings.models import StoreSetting
from app.platform.tenancy.context import bound_tenant_id

ZERO = Decimal("0")
LABOUR_KEY = "repairs.labour_product"
INSPECTION_KEY = "repairs.inspection_product"
# What the work itself is sold as: the shop's own two services, by the setting that keeps each one's id.
WORK = {LABOUR_KEY: ("مصنعية صيانة", "Repair labour"), INSPECTION_KEY: ("كشف", "Inspection")}
SERVICE = "service"
CLOSED_TICKET = "التذكرة خلصت، فمش هينفع تغيّر قطعها"
CANCELLED = "التذكرة اتلغت، فمالهاش فاتورة"
NO_PART = "القطعة دي مش على التذكرة"
STOPPED = "الصنف ده موقوف"
UNPRICED = "«{name}» لسه من غير سعر. حط له سعر من المنتجات الأول."
OTHER_BRANCH = "قطع التذكرة دي طالعة من فرع تاني. كمّل من نفس الفرع."
NO_BRANCH = "اختار الفرع"
ABOVE_LIST = "سعر القطعة ينفع يقل عن سعرها في المنتجات، ما يزيدش"
NOT_APPROVED = "العميل لسه ما وافقش على السعر. سجّل موافقته الأول."
OVER_PRICE = "القطع بـ {parts} والعميل موافق على {price}. قلّل سعر قطعة، أو حدد سعر جديد ويوافق عليه."
NO_INSPECTION = "العميل ما وافقش على كشف في التذكرة دي"
REST = "باقي المدفوع قبل الفاتورة"
FREE_NOT_YOURS = "الصيانة المجانية بيقررها اللي بيحدد السعر"


async def _changeable(db: AsyncSession, ticket: RepairTicket) -> list[RepairPart]:
    """The parts of a ticket whose parts may still change: open and not billed, or billed and returned since."""
    await P.refuse_billed(db, ticket)
    on = await P.on_ticket(db, ticket)
    if ticket.cancelled_at is not None or (_closed(ticket, await service.stages_of(db)) and not await P.taken(db, on)):
        raise HTTPException(status_code=409, detail=CLOSED_TICKET)
    return on


def _closed(ticket: RepairTicket, stages: list[dict]) -> bool:
    return (by_id(stages, ticket.stage) or {}).get("kind") in CLOSED


async def _price(db: AsyncSession, ticket: RepairTicket):
    return (await prices.current(db, ticket.tenant_id, [ticket.id])).get(ticket.id)


async def view(db: AsyncSession, ticket_id: uuid.UUID, user) -> dict:
    """What the ticket's page shows of its parts and its invoice."""
    ticket = await service.own_ticket(db, ticket_id, user)
    if not await P.shown(db, ticket):
        raise FeatureOff(P.FEATURE)
    return await _view(db, ticket)


async def shown(db: AsyncSession, ticket: RepairTicket) -> dict:
    """The same, for whoever changed something of it and has the ticket (deposits.py)."""
    return await _view(db, ticket)


async def _view(db: AsyncSession, ticket: RepairTicket) -> dict:
    on, price, sale = await P.on_ticket(db, ticket), await _price(db, ticket), await P.invoice_of(db, ticket)
    paid, agreed = await P.held_of(db, ticket), await prices.agreed_inspection(db, ticket.tenant_id, ticket.id)
    due = price.amount - paid.total if price is not None and price.decision != "declined" and sale is None else None
    total, inspection = P.total_of(on), (price and price.inspection_amount) or ZERO
    left = price.amount - inspection - total if price is not None else None
    closed = _closed(ticket, await service.stages_of(db)) or ticket.cancelled_at is not None
    returned = sale is None and bool(await P.taken(db, on))
    bills, adds = await P.may_bill(db, on, paid.total), await P.is_on(db)
    return {
        "parts": [{"id": p.id, "product_id": p.product_id, "name": p.name, "name_en": p.name_en, "unit": p.unit, "qty": qty_text(p.qty),
                   "list_price": money.exact(p.list_price), "price": money.exact(p.price), "total": money.exact(discounts.cents(p.qty * p.price)),
                   "added_by": p.user_name, "added_at": p.created_at.isoformat()} for p in on],
        "parts_total": money.exact(total),
        "labour": money.exact(left) if left is not None and left >= 0 else None,
        "inspection": money.exact(inspection) if inspection else None,
        "over_by": money.exact(-left) if left is not None and left < 0 else None,
        "branch_id": on[0].warehouse_id if on else None,
        "adds": adds,
        "bills": bills,
        "can_change": sale is None and ticket.cancelled_at is None and (not closed or returned),
        "can_bill": bills and sale is None and ticket.cancelled_at is None and price is not None and prices.state(price) == "approved" and left >= 0,
        "invoice": None if sale is None else {
            "id": sale.id, "number": sale.invoice_number, "total": money.exact(sale.net_total), "paid": money.exact(sale.paid_amount or ZERO),
            "paid_before": money.exact((await held.paid_before(db, [sale.id])).get(sale.id, ZERO)),
            "returned": money.exact(sale.returns_total or ZERO), "over_credit_limit": sale.over_credit_limit and money.exact(sale.over_credit_limit),
            "at": sale.created_at.isoformat()},
        "held": {
            "total": money.exact(paid.total), "left": money.exact(max(due, ZERO)) if due is not None else None,
            "over": money.exact(-due) if due is not None and due < 0 else None,
            "payments": [{"id": p.id, "amount": money.exact(p.amount), "left": money.exact(p.left), "method": p.method,
                          "place": p.wallet_name or p.safe_name, "safe_id": p.safe_id, "at": p.taken_at.isoformat(), "by": p.taken_by_name, "by_id": p.taken_by,
                          "paid_on": p.paid_on} for p in paid.payments]},
        "takes_deposit": adds and sale is None and not closed and (due is None or due > 0),
        "agreed_inspection": {"id": agreed.id, "amount": money.exact(agreed.amount)} if agreed is not None and bills and sale is None else None}


def qty_text(qty: Decimal) -> str:
    return f"{qty.normalize():f}"


async def _find(db: AsyncSession, ticket: RepairTicket, part_id: uuid.UUID) -> RepairPart | None:
    return await db.scalar(select(RepairPart).where(
        RepairPart.tenant_id == ticket.tenant_id, RepairPart.ticket_id == ticket.id, RepairPart.id == part_id))


async def find_parts(db: AsyncSession, ticket_id: uuid.UUID, search: str, warehouse_id: uuid.UUID, user) -> list[dict]:
    """What the shop sells by that name, code or barcode, with what the branch has left. For whoever works on tickets:
    the products' own list asks for a sales or stock permission, and knows costs."""
    ticket = await service.own_ticket(db, ticket_id, user)
    on = await P.on_ticket(db, ticket)
    branch = on[0].warehouse_id if on else warehouse_id
    found = await catalogue.list_products(db, search=search, warehouse_id=branch, page_size=8, current_user=user)
    return [{"id": p.id, "name": p.name, "name_en": p.name_en, "code": p.code or p.barcode, "unit": p.unit, "price": money.exact(p.retail_price or ZERO),
             "left": None if p.kind == SERVICE or p.current_qty is None else qty_text(p.current_qty), "service": p.kind == SERVICE}
            for p in found.items]


async def add_part(db: AsyncSession, ticket_id: uuid.UUID, data: PartIn, user) -> dict:
    """Put a part on the ticket: it leaves the branch's shelf now. The same request again adds nothing."""
    ticket = await service.own_ticket(db, ticket_id, user, lock=True)
    if await _find(db, ticket, data.id) is not None:
        return await _view(db, ticket)
    on = await _changeable(db, ticket)
    await verify_warehouse_access(db, user, data.warehouse_id)
    if any(p.warehouse_id != data.warehouse_id for p in on):
        raise HTTPException(status_code=409, detail=OTHER_BRANCH)
    product = await catalogue.get_product(db, data.product_id)
    if not product.is_active:
        raise HTTPException(status_code=409, detail=STOPPED)
    if not product.retail_price:
        raise HTTPException(status_code=409, detail=UNPRICED.format(name=product.name))
    movement = None if product.kind == SERVICE else await ahead.leave(
        db, record=service.RECORD, record_id=ticket.id, product_id=product.id, warehouse_id=data.warehouse_id, qty=data.qty, user_id=user.id)
    db.add(RepairPart(
        id=data.id, tenant_id=ticket.tenant_id, ticket_id=ticket.id, product_id=product.id, warehouse_id=data.warehouse_id,
        movement_id=movement, name=product.name, name_en=product.name_en, unit=product.unit, qty=data.qty,
        list_price=product.retail_price, price=product.retail_price, user_id=user.id, user_name=user.full_name))
    return await _saved(db, ticket)


async def lower_price(db: AsyncSession, ticket_id: uuid.UUID, part_id: uuid.UUID, price: Decimal, user) -> dict:
    """What the customer pays for a part, up to its own price. What is taken off counts as this person's discount."""
    ticket = await service.own_ticket(db, ticket_id, user, lock=True)
    part = next((p for p in await _changeable(db, ticket) if p.id == part_id), None)
    if part is None:
        raise HTTPException(status_code=404, detail=NO_PART)
    await must_work_in(db, user, part.warehouse_id, what="القطعة دي")
    if price > part.list_price:
        raise HTTPException(status_code=422, detail=ABOVE_LIST)
    if price < part.price:
        actor = await checks.load_actor(db, user.id, user)
        await discounts.check(db, [(part.name, part.qty * part.list_price, part.qty * (part.list_price - price))], ZERO, actor)
    part.price = price
    return await _saved(db, ticket)


async def remove_part(db: AsyncSession, ticket_id: uuid.UUID, part_id: uuid.UUID, user) -> dict:
    """Take a part off: it is back on the shelf, at the cost it left at. A second time changes nothing."""
    ticket = await service.own_ticket(db, ticket_id, user, lock=True)
    part = await _find(db, ticket, part_id)
    if part is None:
        raise HTTPException(status_code=404, detail=NO_PART)
    if part.removed_at is None:
        await must_work_in(db, user, part.warehouse_id, what="القطعة دي")
        await _changeable(db, ticket)
        if part.movement_id and part.movement_id not in await P.taken(db, [part]):
            await ahead.come_back(db, part.movement_id, user.id)
        part.removed_at, part.removed_by_name = datetime.now(UTC), user.full_name
    return await _saved(db, ticket)


async def _saved(db: AsyncSession, ticket: RepairTicket) -> dict:
    ticket.updated_at = datetime.now(UTC)
    await db.commit()
    return await _view(db, ticket)


async def _work(db: AsyncSession, key: str, user) -> uuid.UUID:
    """The item labour (or an inspection) is sold as, made the first time one is billed. It is a stopped product: neither the till
    nor the shop's site offers it, and its reports are a product's."""
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"{key}:{bound_tenant_id()}"})
    kept = await db.scalar(select(StoreSetting.value).where(StoreSetting.tenant_id == bound_tenant_id(), StoreSetting.key == key))
    if kept and await db.scalar(select(Product.id).where(Product.tenant_id == bound_tenant_id(), Product.id == uuid.UUID(kept))):
        return uuid.UUID(kept)
    item = await catalogue.add_product(db, ProductCreate(name=WORK[key][0], name_en=WORK[key][1], unit="خدمة", kind=SERVICE), user, by_itself=True)
    item.is_active = False
    await upsert_setting(db, key, str(item.id))
    return item.id


async def _service(db: AsyncSession, price) -> Product | None:
    """The item of the service the price was given for, on sale or not since."""
    if price is None or price.offering_id is None:
        return None
    return await db.scalar(select(Product).where(Product.tenant_id == bound_tenant_id(), Product.offering_id == price.offering_id))


async def _lines(db: AsyncSession, ticket: RepairTicket, on: list[RepairPart], price, free: bool, user) -> list[sales.Line]:
    gone = await P.taken(db, on)  # on an invoice that was returned: they are back on the shelf, and leave again
    lines = [sales.Line(p.product_id, p.qty, ZERO if free else p.price, list_price=p.list_price,
                        left=p.movement_id if p.movement_id not in gone else None) for p in on]
    inspection = ZERO if free else price.inspection_amount or ZERO  # agreed to before the repair, and paid on top of it
    labour = ZERO if free else price.amount - inspection - P.total_of(on)
    if labour < 0:
        shown = [money.format(v, "ar", price.currency) for v in (P.total_of(on), price.amount - inspection)]
        raise HTTPException(status_code=409, detail=OVER_PRICE.format(parts=shown[0], price=shown[1]))
    if labour or not on:
        item = await _service(db, price)
        if item is not None:
            # Less than its own price because of the parts beside it says nothing of the service.
            listed = price.offering_price if not free and (labour > price.offering_price or not on) else None
            note = price.note if price.note and price.note != item.name else ticket.device_label
            lines.append(sales.Line(item.id, Decimal("1"), labour, list_price=listed if listed != labour else None, note=note[:255]))
        else:
            work = INSPECTION_KEY if price is not None and price.purpose == prices.INSPECTION else LABOUR_KEY
            lines.append(sales.Line(await _work(db, work, user), Decimal("1"), labour, note=((price and price.note) or ticket.device_label)[:255]))
    if inspection:
        lines.append(sales.Line(await _work(db, INSPECTION_KEY, user), Decimal("1"), inspection, note=ticket.device_label[:255]))
    return lines


async def make_invoice(db: AsyncSession, ticket_id: uuid.UUID, data: InvoiceIn, user) -> dict:
    """Bill the repair, take its money and, with `stage`, hand the device over, all or nothing. A copy of the same
    request, however late, changes nothing: it answers with what the first one recorded and the ticket as it is. Another
    request for a ticket that has its invoice is refused (AlreadyBilled), whatever it says."""
    ticket = await service.own_ticket(db, ticket_id, user, lock=True)
    await sales.lock_record(db, P.source(ticket))
    if (first := await sales.of_request(db, data.request_id, P.source(ticket))) is not None:
        return await _billed(db, ticket, await service.answer(db, ticket, user), await sales.payments_of(db, first), again=True)
    if (live := await P.invoice_of(db, ticket)) is not None:
        raise sales.AlreadyBilled(live, await sales.payments_of(db, live))
    on, free = await P.on_ticket(db, ticket), data.free_reason is not None
    if not await P.may_bill(db, on, (await P.held_of(db, ticket)).total):
        raise FeatureOff(P.FEATURE)
    if ticket.cancelled_at is not None:
        raise HTTPException(status_code=409, detail=CANCELLED)
    # The inspection on the screen; it becomes the ticket's price again below, once it is sure to be billed.
    price = await prices.agreed_inspection(db, ticket.tenant_id, ticket.id) if data.inspection_only else await _price(db, ticket)
    if data.inspection_only and price is None:
        raise HTTPException(status_code=409, detail=NO_INSPECTION)
    if free and not can(user, "repairs:price"):
        raise HTTPException(status_code=403, detail=FREE_NOT_YOURS)
    if not free and (price is None or prices.state(price) != "approved"):
        raise HTTPException(status_code=409, detail=NOT_APPROVED)
    if not free and price.id != data.price_id:
        raise HTTPException(status_code=409, detail=service.PRICE_CHANGED)
    branch = on[0].warehouse_id if on else data.warehouse_id
    if branch is None:
        raise HTTPException(status_code=422, detail=NO_BRANCH)
    await verify_warehouse_access(db, user, branch)
    if data.inspection_only:
        price = await service.inspection_after_all(db, ticket, user)

    what = "كشف على" if price is not None and price.purpose == prices.INSPECTION else "صيانة"
    said = [f"{what} {ticket.device_label} ({ticket.tracking_code})", *([f"مجانية: {data.free_reason}"] if free else [])]
    done = await sales.record_sale(
        db, user=user, branch=branch, source=P.source(ticket), request=data.request_id, lines=await _lines(db, ticket, on, price, free, user),
        payments=[] if free else [sales.Payment(p.method, p.amount, p.wallet_id, p.safe_id) for p in data.payments],
        customer=data.customer_id, buyer=None if data.customer_id else sales.Buyer(ticket.customer_name, ticket.customer_phone),
        agreed=sales.Agreed(user.full_name, datetime.now(UTC)) if free else sales.Agreed(ticket.customer_name, price.decided_at),
        work_done=True, prices_include_vat=True, notes=" — ".join(said))
    if data.rest and (await P.held_of(db, ticket)).total:
        # Its request follows the invoice's. The work is done by now, so giving it back takes the permission returns take.
        about = {"request": uuid.uuid5(data.request_id, data.rest)}
        if data.rest == "back":
            await held.give_back(db, P.source(ticket), None, user, REST, branch=branch, work_started=True, before_from=P.place(data.before_from), **about)
        else:
            await held.put_on_account(db, P.source(ticket), None, user, customer=data.customer_id, **about)
    P.gone_unbilled(ticket)
    if free:
        agreed = {"agreed_price": money.exact(price.amount)} if price is not None and prices.state(price) == "approved" else {}
        await audit_log(db, P.RECORD, "free_repair", user.id, user.full_name, ticket.id, {"free_reason": data.free_reason, **agreed},
                        ticket.tracking_code, branch_id=ticket.warehouse_id)
    if data.stage and data.stage != ticket.stage:
        await service.to_stage(db, ticket, await service.stages_of(db), data.stage, user, warranty=warranty.said(data))
    answer = await service.written(db, ticket, user)
    await sales.after_sale(db, done.sale)
    return await _billed(db, ticket, answer, done.payments)


async def _billed(db: AsyncSession, ticket: RepairTicket, answer: dict, payments: list[sales.Payment], again: bool = False) -> dict:
    return {**answer, "bill": await _view(db, ticket), "already_recorded": again,
            "payments": [{"method": p.method, "amount": money.exact(p.amount), "wallet_id": p.wallet_id} for p in payments]}


async def printed(db: AsyncSession, ticket: RepairTicket, lang: str | None = None) -> str:
    """The ticket's invoice for the customer to take, on the paper the intake receipt prints on: sales' A4 invoice, or
    the till's receipt on a roll."""
    sale = await P.invoice_of(db, ticket)
    if sale is None:
        raise not_found("الفاتورة")
    lang = lang or lang_of(ticket)
    if (await receipt.settings_of(db)).paper in receipt.SHEETS:
        return (await invoices.document(db, sale.id, lang, dialog=True))[0]
    return await receipts.receipt(db, sale.id, lang)
