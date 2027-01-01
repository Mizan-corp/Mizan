"""The bill of an order, and paying it. The sale is `record_sale`'s (sales/services/record.py), in one transaction with the
order, so a table is never paid and still open, or closed and not paid."""
import uuid
from dataclasses import replace
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import Warehouse
from app.activities.general.modules.sales.models.sale import Sale
from app.activities.general.modules.sales.services import held
from app.activities.general.modules.sales.services import record as sales
from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.models import RestaurantHallTable, RestaurantOrder, RestaurantOrderLine
from app.activities.restaurant.modules.restaurant.services import orders, shares
from app.activities.restaurant.modules.restaurant.services.words import joined, named, title
from app.core.exceptions import ConflictError, NotFoundError
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User
from app.platform.permissions.branches import must_change
from app.platform.printing import receipt
from app.platform.printing.roll import receipt_words, roll_width
from app.platform.printing.sheet import Html, Line, h, shop_on_paper
from app.platform.tenancy import clock

WORDS = {
    "ar": {"title": "الحساب", "void": "قبل الدفع", "order": "طلب {}",
           "subtotal": "المجموع", "vat": "ضريبة القيمة المضافة", "discount": "خصم", "total": "الإجمالي", "paid": "اتدفع", "left": "الباقي", "share": "إيصال دفع", "bill": "الحساب كله", "on_table": "باقي على الترابيزة",
           "not_bill": "الفاتورة بتطلع لما الحساب كله يتدفع", "cash": "كاش", "wallet": "محفظة", "bank": "بنك"},
    "en": {"title": "Bill", "void": "Not paid yet", "order": "Order {}",
           "subtotal": "Subtotal", "vat": "VAT", "discount": "Discount", "total": "Total", "paid": "Paid", "left": "Left to pay", "share": "Payment receipt", "bill": "The whole bill", "on_table": "Left on the table",
           "not_bill": "The invoice comes when the whole bill is paid", "cash": "Cash", "wallet": "Wallet", "bank": "Bank"},
}


class Changed(Exception):
    """The order isn't what the screen showed: nobody pays an old total."""

    def __init__(self, due: orders.Owed, paid: Decimal = Decimal(0)):
        self.due, self.paid = due, paid


MODULE = "restaurant"
# A table that paid is over: a dish returned later is paid out, and nothing is held for the table again.
held.OVER_ONCE_BILLED.add(MODULE)


def source(order_id: uuid.UUID) -> sales.Source:
    return sales.Source(MODULE, order_id)


async def lines_of(db: AsyncSession, order_id: uuid.UUID) -> list[RestaurantOrderLine]:
    return list(await db.scalars(select(RestaurantOrderLine).where(RestaurantOrderLine.order_id == order_id, RestaurantOrderLine.state != "cancelled")
                                 .order_by(RestaurantOrderLine.sent_at, RestaurantOrderLine.position)))


async def price(db: AsyncSession, user: User, data: schemas.PriceIn) -> schemas.DueOut:
    """What lines that aren't sent yet come to. Nothing is written."""
    return schemas.DueOut(**(await orders.price(db, user, data))._asdict())


async def ready(db: AsyncSession, order: RestaurantOrder, total: Decimal, paid: Decimal) -> tuple[list[RestaurantOrderLine], orders.Owed, shares.Shares]:
    """What is on the bill, what it comes to and what was paid of it, when they are what the screen showed and its discount may stand."""
    lines, less = await lines_of(db, order.id), orders.given(order)
    due, before = (await orders.owed(db, {order.id: lines}, {order.id: less}))[order.id], (await shares.of(db, [order.id]))[order.id]
    if (due.total, before.paid) != (total, paid):
        raise Changed(due, before.paid)
    if less and less.of(due.before) > orders.most(order, due.before):
        raise ConflictError(f"أصناف اتلغت بعد الخصم، وبقى أكبر من المسموح: {orders.most(order, due.before):,.2f}. لازم يتغيّر قبل الدفع.")
    return lines, due, before


async def pay(db: AsyncSession, user: User, order_id: uuid.UUID, data: schemas.PayIn) -> schemas.PaidOut:
    """The whole bill, or what is left of it after the shares (services/split.py). `send`: what the kitchen hasn't got yet goes to it with the money, or not at all."""
    if data.send and (data.send.id != order_id or data.send.table_id):
        raise HTTPException(422, "ابعت طلب الترابيزة الأول وبعدين ادفعه.")
    await sales.lock_record(db, source(order_id))
    if (first := await sales.of_request(db, data.request_id, source(order_id))) is not None:
        order = await db.get(RestaurantOrder, order_id)
        await must_change(db, user, order.branch_id, missing=orders.NO_ORDER, what="الطلب ده")
        return await _paid(db, order, first, await sales.payments_of(db, first), again=True)
    if (live := await sales.sale_of(db, source(order_id))) is not None:
        await must_change(db, user, live.warehouse_id, missing=orders.NO_ORDER, what="الطلب ده")
        raise sales.AlreadyBilled(live, await sales.payments_of(db, live))
    if data.send:
        await orders.write(db, user, data.send)
    order = await orders.open_order(db, user, order_id)
    if order.paid_at:
        raise ConflictError("الطلب ده اتدفع قبل كده وفاتورته رجعت.")
    if data.send and data.discount:
        await orders.set_discount(db, user, order, data.discount)
    lines, due, before = await ready(db, order, data.total, data.paid)
    if before.paid > due.total:
        raise ConflictError(f"اتدفع أكتر من الحساب. رجّع {before.paid - due.total:,.2f} الأول.")

    table = await db.get(RestaurantHallTable, order.table_id) if order.table_id else None
    done = await sales.record_sale(
        db, user=user, branch=order.branch_id, source=source(order.id), request=data.request_id, lines=await _sold(db, lines),
        payments=[sales.Payment(p.method, p.amount, p.wallet_id, p.safe_id) for p in data.payments], customer=data.customer_id,
        discount=due.off, agreed=sales.Agreed(order.discount_by, order.discount_at) if orders.given(order) else None,
        work_done=table is not None or order.handed_over_at is not None, notes=_called(order, table, "ar"))
    order.paid_at = clock.now()
    if table is not None:  # whoever asked for the bill has eaten; of what is on paper nobody ever says it arrived
        await orders.carried(db, user, order, ready=order.bill_asked_at is not None)
    order.bill_asked_at = None
    await orders.settle(db, order)
    await db.commit()
    await sales.after_sale(db, done.sale)
    return await _paid(db, order, done.sale, done.payments)


async def _sold(db: AsyncSession, lines: list[RestaurantOrderLine]) -> list[sales.Line]:
    """Each line as it was priced when it was sent, its options and note under it."""
    options = await orders.picked(db, [x.id for x in lines])
    return [sales.Line(x.product_id, x.qty, x.price, note=_under(options.get(x.id, []), x.note, "ar")[:255] or None) for x in lines]


async def _paid(db: AsyncSession, order: RestaurantOrder, sale: Sale, payments: list[sales.Payment], again: bool = False) -> schemas.PaidOut:
    return schemas.PaidOut(order=await orders.one(db, order), sale_id=sale.id, invoice_number=sale.invoice_number, total=sale.net_total, already_recorded=again,
                           payments=[schemas.PaymentOut(method=p.method, amount=p.amount, wallet_id=p.wallet_id, safe_id=p.safe_id) for p in payments])


def _under(options: list[schemas.Picked], note: str | None, lang: str) -> str:
    return joined([*(named(o, lang) for o in options), note], lang)


def _called(order: RestaurantOrder, table: RestaurantHallTable | None, lang: str) -> str:
    return joined([title(order, table, lang), WORDS[lang]["order"].format(order.number) if table else order.call_out], lang)


async def still_owed(db: AsyncSession, branch_id: uuid.UUID, found: list[dict]) -> None:
    """A drawer is about to be counted: what this branch's orders still owe, whoever took them. First those who have left.
    `to_them`: a table that paid more than its bill is now."""
    rows = (await db.execute(select(RestaurantOrder, RestaurantHallTable).outerjoin(RestaurantHallTable, RestaurantHallTable.id == RestaurantOrder.table_id)
                             .where(RestaurantOrder.branch_id == branch_id, RestaurantOrder.closed_at.is_(None), RestaurantOrder.paid_at.is_(None))
                             .order_by(RestaurantOrder.handed_over_at.is_(None) | RestaurantOrder.table_id.is_not(None), RestaurantOrder.opened_at))).all()
    lines: dict[uuid.UUID, list[RestaurantOrderLine]] = {order.id: [] for order, _ in rows}
    for x in await db.scalars(select(RestaurantOrderLine).where(RestaurantOrderLine.order_id.in_(lines))):
        lines[x.order_id].append(x)
    due, paid = await orders.owed(db, lines, {order.id: orders.given(order) for order, _ in rows}), await shares.of(db, list(lines))
    left = {i: due[i].total - paid[i].paid for i in due}
    found += [{"name": _called(order, table, "ar"), "name_en": _called(order, table, "en"), "total": abs(left[order.id]), "to_them": left[order.id] < 0}
              for order, table in rows if left[order.id]]


def _sums(due: orders.Owed, less: orders.Discount | None, w: dict) -> list[tuple[str, Decimal]]:
    """What stands between the dishes and the total. Nothing, when the total is the dishes."""
    off = [(f"{w['discount']} {less.value.normalize():f}%" if less.kind == "percent" else w["discount"], -due.off)] if less else []
    tax = [(w["vat"], due.tax)] if due.tax else []
    return [(w["subtotal"], due.before), *off, *tax] if off or tax else []


async def printed(db: AsyncSession, user: User, order_id: uuid.UUID, lang: str) -> str:
    """The bill to put on the table, on the till's roll. It says it isn't paid, and has no invoice's number. Who printed it, for
    how much and which time is on record: dishes cancelled after the customer paid what it said would be money nobody sees."""
    order = await db.get(RestaurantOrder, order_id, with_for_update=True)
    if order is None:
        raise NotFoundError(orders.NO_ORDER)
    await must_change(db, user, order.branch_id, missing=orders.NO_ORDER, what="الطلب ده")
    if order.paid_at or order.cancelled_at:
        raise ConflictError("الطلب ده اتدفع. اطبع فاتورته." if order.paid_at else orders.CLOSED)
    lines, w = await lines_of(db, order.id), WORDS[lang]
    paid = (await shares.of(db, [order.id]))[order.id].paid
    options, due = await orders.picked(db, [x.id for x in lines]), (await orders.owed(db, {order.id: lines}, {order.id: orders.given(order)}))[order.id]
    table = await db.get(RestaurantHallTable, order.table_id) if order.table_id else None
    branch, shop, width = await db.get(Warehouse, order.branch_id), await shop_on_paper(db, lang, black=True), await roll_width(db)
    shop = replace(shop, address=branch.address or shop.address, phone=branch.phone or shop.phone)
    rows = [Line(named(x, lang), x.qty, x.price, note=h(_under(options.get(x.id, []), x.note, lang))) for x in lines]
    order.bill_printed += 1
    order.bill_discount = orders.on_paper(orders.given(order))
    called = _called(order, table, "ar")
    await audit_log(db, "restaurant_order", "print_bill", user.id, user.full_name, order.id, {"times": order.bill_printed, "total": str(due.total)},
                    f"طبع حساب {called} بمبلغ {due.total:,.2f}، المرة رقم {order.bill_printed}", branch_id=order.branch_id)
    await db.commit()
    return receipt.page(
        shop, w["title"], "", receipt.heading(shop, (await receipt_words(db, lang))[0]),
        receipt.about(w["title"], "", (Html(f"<b>{h(_called(order, table, lang))}</b>"), receipt.moment(clock.now(), lang)), w["void"]),
        receipt.items(rows, lang),
        receipt.sums(shop, _sums(due, orders.given(order), w), w["total"], due.total,
                     [(w["paid"], -paid), (w["left"], due.total - paid, True)] if paid else ()),
        receipt.foot(None, "", width), width=width)


async def share_receipt(db: AsyncSession, user: User, order_id: uuid.UUID, share_id: uuid.UUID, lang: str) -> str:
    """What one person paid of a bill that isn't finished, for him to keep. It isn't the invoice, and says so."""
    order = await db.get(RestaurantOrder, order_id)
    if order is None:
        raise NotFoundError(orders.NO_ORDER)
    await must_change(db, user, order.branch_id, missing=orders.NO_ORDER, what="الطلب ده")
    lines, now, w = await lines_of(db, order.id), (await shares.of(db, [order.id]))[order.id], WORDS[lang]
    share = next((s for s in now.each if s.id == share_id), None)
    if share is None:
        raise NotFoundError("الدفعة دي مش على الطلب ده.")
    due = (await orders.owed(db, {order.id: lines}, {order.id: orders.given(order)}))[order.id]
    table = await db.get(RestaurantHallTable, order.table_id) if order.table_id else None
    branch, shop, width = await db.get(Warehouse, order.branch_id), await shop_on_paper(db, lang, black=True), await roll_width(db)
    shop = replace(shop, address=branch.address or shop.address, phone=branch.phone or shop.phone)
    his = {x.id: x.qty for x in share.lines}
    dishes = joined([f"{his[x.id].normalize():f} × {named(x, lang)}" for x in lines if x.id in his], lang)
    ways = [(joined([w.get(p.method, p.method), p.wallet], lang), p.amount) for p in share.payments] if len(share.payments) > 1 or share.payments[0].method != "cash" else []
    after = [(w["bill"], due.total), *([(w["on_table"], due.total - now.paid, True)] if now.paid and due.total > now.paid else [])]
    return receipt.page(
        shop, w["share"], "", receipt.heading(shop, (await receipt_words(db, lang))[0]),
        receipt.about(w["share"], "", (Html(f"<b>{h(_called(order, table, lang))}</b>"), receipt.moment(share.taken_at, lang), dishes)),
        receipt.sums(shop, ways, w["paid"], share.amount, after), receipt.foot(w["not_bill"], "", width), width=width)
