"""A sale is recorded here, whoever makes it: the till (`sales.create_sale`), a website order (`orders.py`) or a module
whose work ends in an invoice (a repair, a visit, a table). One path, so prices, stock, money, VAT and the books work
the same.

A module calls `record_sale` as the last thing in its own transaction and commits; if it fails after the call,
nothing of the sale is left. Then its route calls `after_sale`. It says which record the sale is the invoice of
(`Source`), and which press of the button this is (`request`, an id from the screen). The same press again, however
late, gets its own first sale back. Another press, or another device, on a record that has its invoice is refused with
that invoice's number and how it was paid (`AlreadyBilled`). So nobody pays twice, or is told "done" about what wasn't
recorded.

    done = await record_sale(db, user=user, branch=branch, source=Source("repairs", ticket.id), request=body.request_id,
                             lines=[Line(product_id, qty, price, left=movement.id)], payments=[Payment("cash")])
    await db.commit()
    await after_sale(db, done.sale)

The module works its prices out itself and checks the caller's permission and branch. A recorded sale is never
edited or cancelled by its module: `undo_sale` returns it. A sale is live until it is cancelled or returned in full
(a part return keeps it live); its source is then free for a corrected one.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal

from sqlalchemy import event, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.activities.general.modules.finance.services import accounts
from app.activities.general.modules.inventory.services import stock
from app.activities.general.modules.pos.models import Shift, ShiftStatus
from app.activities.general.modules.pos.offline import waited
from app.activities.general.modules.pos.recount import recount
from app.activities.general.modules.pos.service import own_drawer
from app.activities.general.modules.sales.models.sale import Sale, SaleItem, SaleSource, SaleStatus
from app.activities.general.modules.sales.services import checks, discounts, short, sold_at
from app.activities.general.modules.sales.services import sales as S
from app.activities.general.modules.sales.services.papers import WORDS
from app.core.exceptions import BusinessError, ConflictError, ForbiddenError, NotFoundError, Refusal
from app.framework.hooks import emit
from app.platform.tenancy.clock import local_date
from app.platform.tenancy.context import bound_tenant_id

logger = logging.getLogger(__name__)
_CENT, _GRAM, ZERO = Decimal("0.01"), Decimal("0.001"), Decimal("0")
# `held`, money taken before the bill, is never the caller's to say: the sale finds it (services/held.py).
# `cod` is still to collect, from the courier or at pickup: it is in no drawer and belongs to no shift.
COD = "cod"
METHODS = {"cash", "wallet", "credit", "bank", "card", "cheque", COD}
WEBSITE = "website"  # the module a website order's sale comes from: its record is the order


@dataclass(frozen=True)
class Source:
    """The record a sale is the invoice of. Work added after it was billed is another part of the record."""
    module: str
    record: uuid.UUID
    part: str = "sale"
    number: str | None = None  # what the team calls it (the order's number), for the audit trail


@dataclass(frozen=True)
class Line:
    """One line, as the module priced it. Everything sold is a product: labour and fees are service items."""
    product_id: uuid.UUID
    qty: Decimal
    unit_price: Decimal
    discount: Decimal = ZERO
    # The price before the module lowered it: the difference counts against the seller's discount limit.
    list_price: Decimal | None = None
    note: str | None = None
    # The stock movement the goods already left by (a part put on a repair): they don't leave again, and the line
    # costs what that movement did.
    left: uuid.UUID | None = None
    # Or the goods left by the module's own movement, which stays its own, at this cost (a website order's).
    cost: Decimal | None = None

    def __post_init__(self):
        money = [self.unit_price, self.discount, *([self.list_price] if self.list_price is not None else [])]
        if self.qty <= 0 or self.qty != self.qty.quantize(_GRAM) or any(m < 0 or m != m.quantize(_CENT) for m in money):
            raise ValueError(f"not a sale line: {self}")


@dataclass(frozen=True)
class Payment:
    """Cash, wallet, bank, card, cheque, credit (the customer's account) or cod. Without an amount: the rest of the total.
    `safe_id`: the safe that took the cash, or the bank account that took the rest (finance/services/accounts.py). Cash with
    none is in the drawer; a transfer or a cheque with none is only recorded, and a card always names one."""
    method: str
    amount: Decimal | None = None
    wallet_id: uuid.UUID | None = None
    safe_id: uuid.UUID | None = None

    def __post_init__(self):
        if self.method not in METHODS:
            raise ValueError(f"not a way to pay: {self.method}")


@dataclass(frozen=True)
class HeldMoney:
    """The payment line for what was paid before the bill."""
    amount: Decimal
    method: str = "held"
    wallet_id: uuid.UUID | None = None
    safe_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Buyer:
    """Who bought, when he isn't in the shop's customers. A tax receipt asks for the national id from 150,000 EGP."""
    name: str | None = None
    phone: str | None = None
    national_id: str | None = None


@dataclass(frozen=True)
class TillMoney:
    """How a till says a sale was paid when it lists no payments: one method, or on credit with a first payment."""
    method: str = "cash"
    wallet_id: uuid.UUID | None = None
    paid_amount: Decimal | None = None
    is_credit: bool = False
    safe_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Agreed:
    """Who accepted the lowered price, and when: it then isn't a discount of the seller's."""
    by: str
    at: datetime


@dataclass(frozen=True)
class Recorded:
    sale: Sale
    new: bool  # False: this same request made it before, whatever it says now
    payments: list[Payment | HeldMoney]  # how it was paid: what a screen shows when it wasn't new


class AlreadyBilled(ConflictError):
    """Another press, or another device, for a record that has a live sale. Nothing was recorded, nor taken. `sale` and
    `payments` are what was recorded before; `en` is for an English screen."""

    def __init__(self, sale: Sale, payments: list[Payment | HeldMoney]):
        self.sale, self.payments = sale, payments
        total = f"{S._d(sale.net_total):,.2f}"

        def paid(lang: str, credit: str) -> str:
            how = {**WORDS[lang]["how"], "credit": credit}
            return f" ({' + '.join(f'{how[p.method]} {p.amount:,.2f}' for p in payments)})" if payments else ""

        super().__init__(f"اتعملت لها فاتورة قبل كده: {sale.invoice_number} بإجمالي {total}{paid('ar', 'على الحساب')}. "
                         "راجعها، ولو فيها غلط اعملها مرتجع الأول.")
        self.en = (f"This already has an invoice: {sale.invoice_number}, total {total}{paid('en', 'On account')}. "
                   "Check it, and if it is wrong, return it first.")


async def _one_at_a_time(db: AsyncSession, key: str) -> None:
    """Two copies of one thing arriving at once wait for each other; the second finds the first."""
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"sale:{bound_tenant_id()}:{key}"})


async def lock_record(db: AsyncSession, source: Source) -> None:
    """The money of a module's record, all its parts, one call at a time. Always the first lock taken, before the
    customer's row. A lock by name: a sale or a payment that isn't there yet has no row to lock."""
    await _one_at_a_time(db, f"{source.module}:{source.record}")


async def of_request(db: AsyncSession, request: uuid.UUID, source: Source | None) -> Sale | None:
    """The sale this same press of the button made, live or not. A module whose own checks could refuse a late retry
    asks this first, after `lock_record`."""
    await _one_at_a_time(db, f"request:{request}")
    sale = await db.scalar(select(Sale).options(selectinload(Sale.items)).where(
        Sale.tenant_id == bound_tenant_id(), Sale.local_id == request))
    if sale is not None and (sale.from_module, sale.from_record, sale.from_part) != (
            (source.module, source.record, source.part) if source else (None, None, None)):
        raise ConflictError(f"الطلب ده متسجّل قبل كده على فاتورة تانية ({sale.invoice_number})")
    return sale


def _live(source: Source):
    return (Sale.tenant_id == bound_tenant_id(), Sale.from_module == source.module, Sale.from_record == source.record,
            Sale.from_part == source.part, Sale.from_live)


async def sale_of(db: AsyncSession, source: Source) -> Sale | None:
    """The live sale of a module's record, with its lines."""
    return (await db.execute(select(Sale).options(selectinload(Sale.items)).where(*_live(source)))).scalar_one_or_none()


async def billed(db: AsyncSession, module: str, records: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """Those of a module's records that have a live sale."""
    return set((await db.execute(select(Sale.from_record).where(
        Sale.tenant_id == bound_tenant_id(), Sale.from_module == module, Sale.from_record.in_(list(records)), Sale.from_live))).scalars())


async def payments_of(db: AsyncSession, sale: Sale) -> list[Payment | HeldMoney]:
    """How a sale was paid when it was made, with what was paid before it."""
    return [HeldMoney(amount) if method == "held" else Payment(method, amount, wallet_id, safe_id)
            for method, amount, wallet_id, safe_id in await S._payment_lines(db, sale)]


async def _check_module_lines(db: AsyncSession, lines: list[Line], discount: Decimal, agreed: Agreed | None, actor) -> list[dict]:
    """The lines are the shop's own products, and what was taken off them is the seller's to give. The lines whose
    price the module lowered, as the audit trail keeps them (like checks.check_prices)."""
    ids = {line.product_id for line in lines}
    names = dict((await db.execute(text("SELECT id, name FROM products WHERE tenant_id = :t AND id = ANY(:ids)"),
                                   {"t": bound_tenant_id(), "ids": list(ids)})).all())
    if ids - names.keys():
        raise NotFoundError("الصنف غير موجود")
    if agreed is None:
        listed = [(names[i.product_id], i.qty * max(i.list_price or ZERO, i.unit_price), i.qty * i.unit_price - i.discount) for i in lines]
        await discounts.check(db, [(name, full, full - asked) for name, full, asked in listed], discount, actor)
    return [{"product": names[i.product_id], "from": f"{i.list_price.normalize():f}", "to": f"{i.unit_price.normalize():f}"}
            for i in lines if i.list_price is not None and i.list_price != i.unit_price]


def _rest_filled(payments: list[Payment], total: Decimal, before: Decimal = ZERO) -> list[Payment]:
    """The payment without an amount takes what the others leave of the total, less what was paid `before`."""
    total -= before
    given = sum((p.amount for p in payments if p.amount is not None), ZERO)
    if sum(p.amount is None for p in payments) > 1:
        raise ValueError("one payment at most can take the rest")
    if given > total:
        raise BusinessError(f"المدفوع ({given}) أكبر من {'الباقي على' if before else 'إجمالي'} الفاتورة ({total})")
    filled = [p if p.amount is not None else replace(p, amount=total - given) for p in payments]
    return [p for p in filled if p.amount]


async def _placed(db: AsyncSession, payment: Payment, branch: uuid.UUID, *, at_till: bool, sent_later: bool) -> Payment:
    """The payment with the account it goes into, which can take it; else it is refused. The till's cash and wallets have their own
    checks. One `sent_later` isn't refused: it is kept, in no account."""
    payment = replace(payment, safe_id=await accounts.into(db, payment.method, payment.safe_id, payment.wallet_id, branch))
    if at_till and payment.method not in accounts.INTO_BANK and not payment.safe_id:
        return payment
    try:
        await accounts.check(db, payment.method, payment.safe_id, payment.wallet_id)
    except Refusal:
        if not sent_later:
            raise
        return replace(payment, safe_id=None)
    return payment


async def record_sale(
    db: AsyncSession, *, user, branch: uuid.UUID, lines: list, source: Source | None = None, request: uuid.UUID | None = None,
    payments: list | None = None, held_also: Sequence[Source] = (), customer: uuid.UUID | None = None, buyer: Buyer | None = None,
    discount: Decimal = ZERO, delivery: Decimal = ZERO,
    agreed: Agreed | None = None, work_done: bool = False, shift_needed: bool = True, prices_include_vat: bool | None = None,
    rules: dict | None = None,
    notes: str | None = None, sale_mode: str = "retail",
    till: TillMoney | None = None, till_time: datetime | None = None, shift: uuid.UUID | None = None, extra: dict | None = None,
    seller: uuid.UUID | None = None, kept_at: datetime | None = None, sent_later: bool = False,
) -> Recorded:
    """A confirmed sale, in the caller's transaction. It never commits.

    With a `source` (a module's sale):
    - `lines` are charged as given. A price under `list_price`, a line's discount and `discount` need the seller's
      discount limit, unless the customer `agreed` to them.
    - What was paid for the record before (services/held.py) comes off first, then what is held for the records in
      `held_also`, of the same `customer`. Only what the bill needs is used; the rest stays held.
    - `payments` cover what is left. Money goes into the user's open shift in the branch; a sale that takes none (all
      on the customer's account, or a total of zero) needs no shift, and one to collect later (`cod`) has none. Money paid beside
      `cod` is money like any other.
    - `shift_needed` False, which the module says on purpose: what goes into a safe, a bank account or a wallet it names is
      taken with no shift open. With one open, the sale is on it all the same. Cash it names no safe for needs one always.
    - `delivery` is charged beside the goods, its VAT inside it.
    - `rules`: what the activity's sale rules are told besides the sale (the website order it is for).
    - `work_done`: a customer past his credit limit is billed all the same, and the sale says by how much.
    - `prices_include_vat`: True when the prices are what the customer pays, whatever the shop's own setting.
    - Another request for a source that has a live sale is refused (`AlreadyBilled`), whatever it says.

    Without one it is the till's (`sales.create_sale`): prices are the products' own, `till` says how it was paid when
    there are no `payments`, and `till_time` when it was made, for one sent later (sold_at.py). `seller` is whose sale
    it is, when `user` is the manager sending what a stopped cashier's till kept (pos/stopped_till.py): the sale, its shift
    and its money are the seller's, and it is allowed what the manager is. `kept_at` is when a till without a connection
    kept it, as far as that can be proven (pos/offline.saved_at): what had expired is judged by that day, and what
    the stock lacks by now doesn't refuse it (short.py). `sent_later`: such a till sends it now, so its money is already
    in the account it names, and it is recorded whatever that is: a transfer into none, or into one that can't take it, is a
    payment with no account. A till says `till_time` of every sale, also of one made with a connection, whose account is
    asked about.

    The same `request` again returns the first sale whatever it says now, also one returned since."""
    actor = await checks.load_actor(db, user.id, user)
    seller = seller or actor.id
    if source is not None:
        if request is None:
            raise ValueError("a module's sale says which request it is")
        for one in sorted({source, *held_also}, key=lambda s: (s.module, str(s.record))):
            await lock_record(db, one)
    if request is not None and (first := await of_request(db, request, source)) is not None:
        return Recorded(first, new=False, payments=await payments_of(db, first))
    if source is not None:
        if (first := await sale_of(db, source)) is not None:
            raise AlreadyBilled(first, await payments_of(db, first))
        from app.dependencies import require_open_period

        await require_open_period(db, actor)  # the till's route asks this itself

    money = till or TillMoney()
    payments = [await _placed(db, p, branch, at_till=source is None, sent_later=sent_later) for p in payments or []]
    if not payments and not money.is_credit and not money.wallet_id:
        money = replace(money, safe_id=(await _placed(db, Payment(money.method, safe_id=money.safe_id), branch, at_till=True, sent_later=sent_later)).safe_id)
    wallets, safes = [money.wallet_id, *[p.wallet_id for p in payments]], [money.safe_id, *[p.safe_id for p in payments]]
    await checks.check_references(db, warehouse_id=branch, customer_id=customer, wallet_ids=wallets)
    if not sent_later:  # its money is there already: it is recorded where the till put it
        await accounts.must_reach(db, actor, *wallets, *safes)
    if source is not None:
        other_prices = await _check_module_lines(db, lines, discount, agreed, actor)
        cash = any(p.method == "cash" and not p.safe_id for p in payments)
        takes_money = any(p.method not in ("credit", COD) and (shift_needed or not (p.safe_id or p.wallet_id)) for p in payments)
        if cash and not shift_needed:
            await own_drawer(db, seller, branch)  # says which branch, and that a safe would do
    else:
        other_prices = await checks.check_prices(db, lines, sale_mode, discount, actor)
        takes_money = True
        cash = checks.cash_involved(payments=payments, is_credit=money.is_credit, paid_amount=money.paid_amount,
                                    wallet_id=money.wallet_id, payment_method=money.method)
    checks.totals(lines, discount)
    to_collect = any(p.method == COD for p in payments)
    shift_id = None if to_collect and not takes_money else await checks.sale_shift(
        db, seller, branch, shift, cash=cash, require_setting=takes_money, sold_at=till_time)
    if money.is_credit or any(p.method == "credit" for p in payments):
        await S._lock_account(db, customer)
    received = await db.scalar(select(func.now()))

    sale = Sale(
        created_at=await sold_at.sold_time(db, till_time, shift or shift_id, received) or received, received_at=received,
        tenant_id=bound_tenant_id(), local_id=request, customer_id=customer, warehouse_id=branch, cashier_id=seller,
        created_by=seller, sent_by=actor.id if actor.id != seller else None, shift_id=shift_id, sale_mode=sale_mode,
        discount_amount=discount, is_credit=money.is_credit,
        payment_method=COD if to_collect else money.method or "cash", wallet_id=money.wallet_id, notes=notes or None, status=SaleStatus.confirmed,
        **({"from_module": source.module, "from_record": source.record, "from_part": source.part} if source else {}),
        **({"source": SaleSource.website, "order_id": source.record} if source and source.module == WEBSITE else {}),
        **({"buyer_name": buyer.name, "buyer_phone": buyer.phone, "buyer_national_id": buyer.national_id} if buyer else {}))
    # Made offline and sent later: its stock leaves at the time it was made, and a count made in between keeps its number.
    left = {i.left: (i.product_id, i.qty) for i in lines if getattr(i, "left", None)}
    gone = [bool(getattr(i, "left", None)) or getattr(i, "cost", None) is not None for i in lines]
    leaving = [i for i, before in zip(lines, gone, strict=True) if not before]
    missing: dict[uuid.UUID, Decimal] | None = {} if waited(kept_at) else None
    allow_neg = await S._check_stock(db, leaving, branch, actor, sale.sold_offline_at, missing)
    sale.invoice_number = await S._invoice_number(db)
    await S._lock_money(db, wallets, safes)
    if extra:
        from app.framework.fields import clean_extra
        from app.framework.hooks import workspace_activity

        sale.extra = await clean_extra(db, "sale", extra, await workspace_activity(db), partial=True)
    db.add(sale)
    await db.flush()

    starts = await checks.start_prices(db, lines, sale_mode) if source is None else [i.list_price for i in lines]
    # The cost of a line is set when its stock leaves (ADR-014 D5), never by the caller.
    items = [SaleItem(sale_id=sale.id, product_id=i.product_id, qty=i.qty, small=getattr(i, "small", False), unit_price=i.unit_price, unit_cost=ZERO,
                      discount=i.discount, note=getattr(i, "note", None), list_price=start) for i, start in zip(lines, starts, strict=True)]
    db.add_all(items)
    await db.flush()
    # The activity's sale rules (ADR-006 phase 4): e.g. a pharmacy's prescription checks.
    await emit("pos.before_confirm", db, sale=sale, lines=items, **(rules or {}))
    costs = await stock.put_on_sale(db, left, sale.id) if left else {}
    no_batch: dict[uuid.UUID, Decimal] = {}  # what the batches didn't have
    # The balances are locked already (_check_stock); goods leave in the same order all the same.
    for line, item in sorted(zip(lines, items, strict=True), key=lambda pair: str(pair[0].product_id)):
        if getattr(line, "left", None):
            item.unit_cost = costs[line.left]
        elif getattr(line, "cost", None) is not None:
            item.unit_cost = line.cost
        else:
            lots = await S._take_stock(db, item, branch, sale.id, seller, allow_negative=allow_neg, sold_at=sale.sold_offline_at,
                                       sold_on=local_date(kept_at) if kept_at else None, waited=missing is not None)
            no_batch[item.product_id] = no_batch.get(item.product_id, ZERO) + sum((x["qty"] for x in lots if x.get("missing")), ZERO)
    await emit("pos.after_confirm", db, sale=sale, lines=items)

    sale.total = sum((S._d(i.qty) * S._d(i.unit_price) for i in lines), ZERO)
    sale.net_total = sale.total - sum((S._d(i.discount) for i in lines), ZERO) - S._d(discount)
    await S._apply_vat(db, sale, items, inclusive=prices_include_vat)
    if delivery:
        await S._add_delivery(db, sale, delivery)
    if source is not None:
        from app.activities.general.modules.sales.services import held

        shares = await held.for_sale(db, source, held_also, S._d(sale.net_total), customer)
        before = sum((step for _, step in shares), ZERO)
        payments = _rest_filled(payments, S._d(sale.net_total), before)
        # Last, so that a bill paid partly now is listed under how the rest was paid.
        payments += [HeldMoney(before)] if before else []
        if not payments and sale.net_total:
            raise BusinessError("حدد العميل هيدفع إزاي")
    await S._accept_gap(db, sale, items, payments=payments, paid_amount=money.paid_amount, inclusive=prices_include_vat)
    if source is None or payments:
        await S._record_payments(db, sale, seller, payments=payments, paid_amount=money.paid_amount, work_done=work_done, safe_id=money.safe_id)
    else:
        sale.paid_amount = ZERO
    if source is not None:
        await held.use(db, sale, shares, actor)
    if shift_id and await db.scalar(select(Shift.status).where(Shift.id == shift_id)) == ShiftStatus.closed:
        await recount(db, sale)

    # Auto-archive within the same transaction
    from app.platform.archive.models import ArchivedDocument, DocType

    db.add(ArchivedDocument(doc_number=sale.invoice_number, doc_type=DocType.sale_invoice, amount=sale.net_total, ref_id=sale.id,
                            created_by=seller, created_at=sale.created_at, metadata_={"items_count": len(lines), "mode": str(sale_mode)}))
    changes = {"invoice_number": sale.invoice_number, "total": float(sale.total), "net_total": float(sale.net_total),
               **S._price_changes(other_prices, sum((S._d(i.discount) for i in lines), S._d(discount)))}
    if till_time is not None:
        changes |= {"till_time": till_time.isoformat()}
    if source is not None:
        changes |= {"from": f"{source.module}:{source.record}:{source.part}", **({"from_number": source.number} if source.number else {})}
    if agreed is not None:
        changes |= {"price_agreed_by": agreed.by, "price_agreed_at": agreed.at.isoformat()}
    said = f" — {source.number}" if source and source.number else ""
    if sale.sent_by:
        name = await db.scalar(text("SELECT full_name FROM users WHERE id = :u AND tenant_id = :t"), {"u": seller, "t": bound_tenant_id()})
        changes, said = {**changes, "sold_by": name}, f" للبائع {name}، أُرسلت بحساب {actor.full_name}"
    await S._audit(db, actor, "sale", "create", sale.id, changes, f"فاتورة {sale.invoice_number}{said}", branch)
    if missing is not None:
        await short.record(db, sale, actor, {p: max(missing.get(p, ZERO), n) for p, n in no_batch.items()}, seller, kept_at)
    _send_after_commit(db, sale, await S._sale_event(db, "sale.confirmed", sale, items, user_id=seller))
    await db.flush()
    sale = await S._sale_with_items(db, sale.id)
    return Recorded(sale, new=True, payments=await payments_of(db, sale))


def _send_after_commit(db: AsyncSession, document: Sale, hooks: list) -> None:
    """The webhooks go out once the caller has committed, and never for a sale that was rolled back. The events also
    come for a savepoint, which decides nothing yet; one rolled back takes `document` out of the session."""
    if not hooks:
        return
    session, waiting = db.sync_session, [hooks]

    def when_over(committed: bool):
        def over(_session) -> None:
            if waiting and not session.in_nested_transaction():
                ready = waiting.pop()
                if committed and document in session:
                    S._send(ready)
        return over

    event.listen(session, "after_commit", when_over(True))
    event.listen(session, "after_rollback", when_over(False))


async def undo_sale(db: AsyncSession, source: Source, *, user, reason: str, work_started: bool,
                    instead: dict[uuid.UUID, accounts.Place] | None = None, out_of: accounts.Place | None = None) -> Sale:
    """Take a module's whole sale back: a return like any other, with its reason, in the caller's transaction. Who
    made it needs nobody's permission while the shift it went into is still open and his, and the work hasn't
    started (a coffee not begun). Anything else takes the permission returns take. `instead`: another place for the money that went
    into an account that can't give it back now, by the account's id. `out_of`: the one place the money leaves from when it was
    paid in shares and the record is over (held.OVER_ONCE_BILLED). Returns the return document."""
    await lock_record(db, source)
    sale_id = await db.scalar(select(Sale.id).where(*_live(source)))
    if sale_id:
        await S._lock_account(db, sale_id=sale_id)
    sale = (await db.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale_id, Sale.from_live)
                             .with_for_update())).scalar_one_or_none()
    if sale is None:
        raise NotFoundError("مفيش فاتورة ترجع")
    actor = await checks.load_actor(db, user.id, user)
    if not checks.can(actor, "sales:return"):
        shift = await db.get(Shift, sale.shift_id) if sale.shift_id else None
        if work_started or sale.created_by != actor.id or shift is None or shift.cashier_id != actor.id or shift.status != ShiftStatus.open:
            raise ForbiddenError("إرجاع الفاتورة دي محتاج حد معاه صلاحية المرتجعات")
    ret, hooks = await S.return_all(db, sale, actor, reason=reason, instead=instead, out_of=out_of)
    _send_after_commit(db, ret, hooks)
    return ret


async def after_sale(db: AsyncSession, sale: Sale) -> None:
    """What follows a recorded sale, once its transaction is committed: those who run the workspace hear when the
    month nears the plan's invoices, and when goods run low. The sale is made: whatever fails here is only logged."""
    from app.platform.billing.services import invoice_notice

    tenant_id, branch, products = sale.tenant_id, sale.warehouse_id, [i.product_id for i in sale.items]
    await invoice_notice.after_sale(db, tenant_id)
    try:
        await stock.check_low_stock_and_notify(db, tenant_id, products, branch)
    except Exception as e:
        logger.warning("Failed low stock alert check: %s", e)
