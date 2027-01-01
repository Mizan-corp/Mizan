"""Money taken before there is a bill: a deposit on a repair, a visit paid at the door, a table's share.

A module takes it for one of its records (`Source`; its part means nothing here: what is held is the record's).
It is in the taker's open drawer, or in the safe, bank account or wallet named, at once. Until a sale uses it, it is owed
to whoever paid:

- not income, and not on the customer's balance: there it would pay his oldest debt (contacts/settlements.py);
- on the shift's report on lines of its own (pos/service.py), never with the deposits entered by hand;
- in the ledger, in «دفعات مقدمة من العملاء» (accounting/posting/held.py).

Paid before the shop had Mizan (`write_before`, method `before`), it is owed the same way and comes off the bill, but nothing
here took it: no drawer, account, shift or cash report has it. Given back, it is real money out of a place somebody names.

The record's sale uses it by itself (`record.record_sale`), as a payment line of its own, `held`; a return puts that
share back here, unless the record is over (`OVER_ONCE_BILLED`). `request` is an id from the screen, one for each press of a button: the same one twice is the first
answer again, and with other figures it is refused. A payment is never edited (HeldPayment, HeldUse).

Everything that touches a record's money first takes that record's lock (`lock_record`), before a customer's row or a
shift's, and all the wallets it moves money in at once, before the first of them (#809). Callers commit; the module's route checks who may."""
import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.finance.services import accounts
from app.activities.general.modules.finance.services import payments as money
from app.activities.general.modules.finance.services.accounts import DRAWER, Place
from app.activities.general.modules.finance.services.wallets import record_wallet_tx
from app.activities.general.modules.pos.models import DrawerTransaction, DrawerTxType, Shift, ShiftStatus
from app.activities.general.modules.pos.service import own_drawer
from app.activities.general.modules.sales.models.held_payment import HeldPayment, HeldUse
from app.activities.general.modules.sales.services import checks
from app.activities.general.modules.sales.services.record import Payment as Paid
from app.activities.general.modules.sales.services.record import Source, lock_record
from app.activities.general.modules.sales.services.sales import _lock_money, drawer_must_hold, may_pay_from_elsewhere
from app.core.exceptions import BusinessError, ConflictError, ForbiddenError, NotFoundError, Refusal
from app.framework.activation import get_active_modules
from app.framework.events import ModuleOff, notify
from app.platform.audit.service import log as audit_log
from app.platform.tenancy.clock import today
from app.platform.tenancy.context import bound_tenant_id

METHODS = ("cash", "wallet", "bank", "card")
BEFORE = "before"  # paid before the shop had Mizan
# Modules whose record is over once it is billed (a table that paid), each added by the module itself. Nothing is held again for
# one: what a return gives back of the money taken before the bill is paid out, from one place (sales.py `_out_of_one`).
OVER_ONCE_BILLED: set[str] = set()
MAX_AMOUNT = Decimal("999999999.99")
_CENT = Decimal("0.01")

NO_SHIFT = "افتح ورديتك في الفرع ده الأول، عشان الفلوس تتحسب عليها"
OTHER_FIGURES = "العملية دي اتسجلت قبل كده بأرقام مختلفة. حدّث الصفحة وراجعها"
NEEDS_REASON = "اكتب السبب"
SOMEONE_ELSES = "الفلوس دي بتاعة عميل تاني"
NOT_YOURS = "رد الفلوس دي محتاج حد معاه صلاحية المرتجعات"
NOT_YOURS_TO_WRITE = (403, "اللي اتدفع قبل ميزان بيكتبه المدير أو حد معاه صلاحية المالية.",
                      "Money paid before Mizan is written down by the manager or someone with the finance permission.")
BEFORE_TODAY = (400, "اكتب اليوم اللي العميل دفع فيه، قبل النهارده.", "Write the day the customer paid, before today.", "paid_on")
STAYS_WHAT_IT_IS = (409, "اللي اتدفع قبل ميزان واللي اتاخد هنا مابيتقلبوش لبعض.", "Money paid before Mizan and money taken here don’t turn into each other.")
OUT_OF_WHERE = (400, "الفلوس دي اتدفعت قبل ميزان، فمش في درج ولا حساب هنا. اختار هترجع منين.",
                "This was paid before Mizan, so no drawer or account here has it. Choose where it comes out of.", "before_from")
NOT_YOURS_TO_CORRECT = "الدفعة دي اتاخدت من غير وردية، فتصحيحها محتاج حد معاه صلاحية المرتجعات"

# What is left of each payment: what was taken, less what became of it.
_LEFT = """
    SELECT p.*, p.amount - COALESCE((SELECT SUM(u.amount) FROM held_uses u WHERE u.tenant_id = :tid AND u.payment_id = p.id), 0) AS left_over
    FROM held_payments p WHERE p.tenant_id = :tid AND p.cancelled_at IS NULL
"""


@dataclass(frozen=True)
class Payment:
    id: uuid.UUID
    amount: Decimal
    left: Decimal
    method: str
    wallet_name: str | None
    label: str
    taken_at: datetime
    taken_by: uuid.UUID | None
    taken_by_name: str | None
    # The safe or bank account it went into, when one was named.
    safe_id: uuid.UUID | None = None
    safe_name: str | None = None
    # The day it was paid, when that was before the shop had Mizan.
    paid_on: date | None = None


def _place(payment) -> Place:
    return Place(payment.method, payment.safe_id, payment.wallet_id)


_BEFORE = Place(BEFORE, None, None)


@dataclass(frozen=True)
class Held:
    total: Decimal = Decimal("0")
    payments: list[Payment] = field(default_factory=list)


async def held_for(db: AsyncSession, module: str, records: Iterable[uuid.UUID]) -> dict[uuid.UUID, Held]:
    """What is held for each of a module's records, and its payments, oldest first (paid before Mizan, before any). In one query."""
    records = list(records)
    rows = (await db.execute(text(f"""
        WITH held AS ({_LEFT} AND p.module = :module AND p.record = ANY(:records))
        SELECT h.*, w.name AS wallet_name, s.name AS safe_name, u.full_name AS taken_by_name FROM held h
        LEFT JOIN payment_wallets w ON w.tenant_id = :tid AND w.id = h.wallet_id
        LEFT JOIN safes s ON s.tenant_id = :tid AND s.id = h.safe_id
        LEFT JOIN users u ON u.id = h.created_by ORDER BY h.paid_on, h.created_at, h.line, h.id
    """), {"tid": bound_tenant_id(), "module": module, "records": records})).all()
    paid: dict[uuid.UUID, list[Payment]] = {r: [] for r in records}
    for r in rows:
        paid[r.record].append(Payment(r.id, r.amount, r.left_over, r.method, r.wallet_name, r.label, r.created_at, r.created_by,
                                      r.taken_by_name, r.safe_id, r.safe_name, r.paid_on))
    return {k: Held(sum((p.left for p in v), Decimal("0")), v) for k, v in paid.items()}


def _money(amount) -> Decimal:
    try:
        amount = Decimal(str(amount)).quantize(_CENT)
    except InvalidOperation:
        raise BusinessError("المبلغ غير صحيح") from None
    if not Decimal("0") < amount <= MAX_AMOUNT:
        raise BusinessError("المبلغ لازم يكون أكبر من صفر")
    return amount


def _why(reason: str | None) -> str:
    if not (reason or "").strip():
        raise BusinessError(NEEDS_REASON)
    return reason.strip()[:500]


async def _open_month(db: AsyncSession, user) -> None:
    from app.dependencies import require_open_period

    await require_open_period(db, user)


async def _own_shift(db: AsyncSession, user, warehouse_id) -> Shift | None:
    """The user's open shift in that branch, held so that it can't close under us."""
    return (await db.execute(select(Shift).where(
        Shift.cashier_id == user.id, Shift.warehouse_id == warehouse_id, Shift.status == ShiftStatus.open)
        .order_by(Shift.started_at.desc()).limit(1).with_for_update(read=True))).scalar_one_or_none()


async def _no_shift(db: AsyncSession) -> BusinessError | ModuleOff:
    """Without the till no shift opens (pos/offline.py), so asking for one would lead nowhere."""
    if "pos" in await get_active_modules(db):
        return BusinessError(NO_SHIFT)
    return ModuleOff("pos", "درج الكاشير محتاجها", "the cash drawer needs it")


def _known(method: str) -> None:
    """Neither on account nor by cheque: it goes back the way it came, and those don't."""
    if method not in METHODS:
        raise BusinessError("طريقة الدفع كاش أو محفظة أو بنك أو كارت")


async def _in_its_account(db: AsyncSession, place: Place, branch: uuid.UUID) -> Place:
    return replace(place, safe_id=await accounts.into(db, place.method, place.safe_id, place.wallet_id, branch))


def _same(kept: Place, asked: Place) -> bool:
    """The same press again: one that named no bank account went into the only one there was."""
    return kept == asked or asked.method in accounts.INTO_BANK and asked == Place(kept.method)


async def _check_way(db: AsyncSession, place: Place, user, *, out: bool = False) -> None:
    _known(place.method)
    await accounts.check(db, place.method, place.safe_id, place.wallet_id)
    await (accounts.must_run if out else accounts.must_reach)(db, user, place.safe_id, place.wallet_id)


async def _move(db: AsyncSession, place: Place, amount: Decimal, kind: str, ref: uuid.UUID, note: str, user) -> None:
    """Into (or, below zero, out of) the wallet, safe or bank account of `place`. A transfer from before each named its account
    was in none, and moves none going back."""
    if place.wallet_id:
        await record_wallet_tx(db, place.wallet_id, amount, kind, ref, note, user.id)
    elif place.safe_id:
        await (money.money_in if amount > 0 else money.money_out)(db, abs(amount), safe_id=place.safe_id, wallet_id=None, ref_type=kind,
                                                                  ref_id=ref, note=note, user_id=user.id)


async def take_payment(db: AsyncSession, source: Source, amount: Decimal, method: str, user, *, wallet_id: uuid.UUID | None = None,
                       safe_id: uuid.UUID | None = None, **about) -> HeldPayment:
    """One payment in one way: `take_payments` with a list of one, told the rest of what it takes."""
    _known(method)
    return (await take_payments(db, source, [Paid(method, _money(amount), wallet_id, safe_id)], user, **about))[0]


async def take_payments(db: AsyncSession, source: Source, payments: Sequence[Paid], user, *, request: uuid.UUID, branch: uuid.UUID, label: str,
                        shift_needed: bool = True, customer: uuid.UUID | None = None, name: str | None = None, phone: str | None = None
                        ) -> list[HeldPayment]:
    """Money taken for a record with no sale yet, into the user's own open shift in that branch: one press of the button, paid
    in one way or several (100 cash and 62 by wallet), all of it or none. `label` is what people read on the receipt, the
    drawer and the shift's report. No customer record is needed: a name and a phone will do.

    Each says its amount: before a bill there is no rest of it to pay. The `safe_id` it names is the safe that took the cash,
    or the bank account that took a transfer or a card's payment: the drawer then doesn't have it, and the shift's report says
    where it went. `shift_needed` False, which the module says on purpose: into a safe, a bank account or a wallet it names,
    it is taken with no shift open. The same `request` again answers with the first, and is refused if anything differs."""
    await _open_month(db, user)
    if not payments or any(p.amount is None for p in payments):
        raise ValueError("each payment taken before a bill says its amount")
    asked = [(_money(p.amount), _place(p)) for p in payments]
    await lock_record(db, source)
    before = (await db.execute(select(HeldPayment).where(HeldPayment.request == request).order_by(HeldPayment.line))).scalars().all()
    if before:
        if any((p.module, p.record) != (source.module, source.record) for p in before) or len(before) != len(asked) or not all(
                p.amount == amount and _same(_place(p), place) for p, (amount, place) in zip(before, asked, strict=True)):
            raise ConflictError(OTHER_FIGURES)
        return list(before)
    asked = [(amount, await _in_its_account(db, place, branch)) for amount, place in asked]
    return await _take(db, user, [HeldPayment(
        module=source.module, record=source.record, request=request, line=line, amount=amount, method=place.method, wallet_id=place.wallet_id,
        safe_id=place.safe_id, warehouse_id=branch, customer_id=customer, name=(name or "").strip()[:200] or None,
        phone=(phone or "").strip()[:32] or None, label=label) for line, (amount, place) in enumerate(asked)], shift_needed)


async def _take(db: AsyncSession, user, payments: list[HeldPayment], shift_needed: bool = True) -> list[HeldPayment]:
    """Everything is checked, and every wallet and safe locked, before the first is written."""
    places, one = [_place(p) for p in payments], payments[0]
    for place in places:
        await _check_way(db, place, user)
    await checks.check_references(db, warehouse_id=one.warehouse_id, customer_id=one.customer_id)
    shift = await _own_shift(db, user, one.warehouse_id)
    if shift is None and (shift_needed or any(not (x.safe_id or x.wallet_id) for x in places)):
        if not shift_needed and "pos" in await get_active_modules(db):
            await own_drawer(db, user.id, one.warehouse_id)  # refuses: says which branch, and that a safe would do
        raise await _no_shift(db)
    await _lock_money(db, [x.wallet_id for x in places], [x.safe_id for x in places])
    for payment, place in zip(payments, places, strict=True):
        payment.shift_id, payment.created_by = shift.id if shift else None, user.id
        db.add(payment)
        await db.flush()
        if place == DRAWER:
            db.add(DrawerTransaction(shift_id=shift.id, type=DrawerTxType.deposit, amount=payment.amount, note=payment.label,
                                     created_by=user.id, held_payment_id=payment.id))
        else:
            await _move(db, place, payment.amount, "held", payment.id, payment.label, user)
        await _audit(db, "take", user, payment, payment.amount, payment.label)
        await notify("held.taken", db, payment=payment, user_id=user.id)
    return payments


async def write_before(db: AsyncSession, source: Source, amount: Decimal, paid_on: date, user, *, request: uuid.UUID, branch: uuid.UUID,
                       label: str, customer: uuid.UUID | None = None, name: str | None = None, phone: str | None = None) -> HeldPayment:
    """What was paid for a record before the shop had Mizan, on that day. Nothing says it but the word of who writes it, so it takes
    what a customer's old balance takes. The same `request` again answers with the first, as in `take_payments`."""
    await _open_month(db, user)
    _may_write_before(user, paid_on)
    amount = _money(amount)
    await lock_record(db, source)
    was = (await db.execute(select(HeldPayment).where(HeldPayment.request == request))).scalars().first()
    if was is not None:
        if (was.module, was.record, was.amount, was.paid_on) != (source.module, source.record, amount, paid_on):
            raise ConflictError(OTHER_FIGURES)
        return was
    return await _write_before(db, user, HeldPayment(
        module=source.module, record=source.record, request=request, amount=amount, method=BEFORE, paid_on=paid_on, warehouse_id=branch,
        customer_id=customer, name=(name or "").strip()[:200] or None, phone=(phone or "").strip()[:32] or None, label=label))


def _may_write_before(user, paid_on: date | None) -> None:
    if not (checks.can(user, "finance") or user.is_manager):
        raise Refusal(*NOT_YOURS_TO_WRITE)
    if paid_on is None or paid_on >= today():
        raise Refusal(*BEFORE_TODAY)


async def _write_before(db: AsyncSession, user, payment: HeldPayment) -> HeldPayment:
    """In no shift, even with one open: its report would count it."""
    await checks.check_references(db, warehouse_id=payment.warehouse_id, customer_id=payment.customer_id)
    payment.created_by = user.id
    db.add(payment)
    await db.flush()
    await _audit(db, "before", user, payment, payment.amount, payment.label, paid_on=payment.paid_on.isoformat())
    await notify("held.taken", db, payment=payment, user_id=user.id)
    return payment


async def correct_payment(db: AsyncSession, source: Source, payment_id: uuid.UUID, user, reason: str, *, request: uuid.UUID, amount: Decimal | None,
                          method: str, wallet_id: uuid.UUID | None = None, safe_id: uuid.UUID | None = None, paid_on: date | None = None
                          ) -> HeldPayment:
    """300 typed for 200, or cash for a wallet: the payment is cancelled and kept, and the right one takes its
    place. Only by whoever took it, in the shift still open, while nothing has been used of it. Taken with no shift, there is
    none to be open: it takes the permission returns take.

    What was paid before Mizan is put right by who may write it, and stays what it is. It alone may have no `amount`: he never
    paid it, so nothing takes its place. Giving it back instead would take real money out."""
    await _open_month(db, user)
    reason, before = _why(reason), method == BEFORE
    if amount is not None or not before:
        amount = _money(amount)
    await lock_record(db, source)
    wrong = (await db.execute(select(HeldPayment).where(HeldPayment.id == payment_id, HeldPayment.module == source.module,
                                                        HeldPayment.record == source.record))).scalar_one_or_none()
    if wrong is None:
        raise NotFoundError("الدفعة غير موجودة")
    if wrong.cancelled_at is not None:
        right = (await db.execute(select(HeldPayment).where(HeldPayment.replaces_id == wrong.id))).scalar_one_or_none()
        if right is not None and (right.request, right.amount, right.paid_on) == (request, amount, paid_on or wrong.paid_on) \
                and _same(_place(right), Place(method, safe_id, wallet_id)):
            return right
        if right is None and before and amount is None:
            return wrong
        raise ConflictError("الدفعة دي اتصحّحت قبل كده")
    if before != (wrong.method == BEFORE):
        raise Refusal(*STAYS_WHAT_IT_IS)
    if before:
        _may_write_before(user, paid_on or wrong.paid_on)
    elif wrong.created_by != user.id:
        raise ForbiddenError("اللي استلم الدفعة هو اللي يصحّحها")
    if (await db.execute(text("SELECT 1 FROM held_uses WHERE tenant_id = :tid AND payment_id = :p LIMIT 1"),
                         {"tid": bound_tenant_id(), "p": wrong.id})).first() is not None:
        raise ConflictError("الدفعة دي اتستخدم أو اترد جزء منها، فمش هينفع تتصحّح")
    if before:
        pass
    elif wrong.shift_id is None:
        if not checks.can(user, "sales:return"):
            raise ForbiddenError(NOT_YOURS_TO_CORRECT)
    else:
        shift = (await db.execute(select(Shift).where(Shift.id == wrong.shift_id).with_for_update(read=True))).scalar_one()
        if shift.status != ShiftStatus.open or shift.cashier_id != user.id:
            raise ConflictError("الوردية اللي استلمت الدفعة اتقفلت. ردّها وسجّلها من جديد")
    safe_id = (await _in_its_account(db, Place(method, safe_id, wallet_id), wrong.warehouse_id)).safe_id
    await _lock_money(db, [wrong.wallet_id, wallet_id], [wrong.safe_id, safe_id])

    wrong.cancelled_at, wrong.cancelled_by, wrong.cancel_reason = datetime.now(UTC), user.id, reason
    if _place(wrong) == DRAWER:
        await db.execute(text("UPDATE drawer_transactions SET cancelled_at = now(), cancelled_by = :u "
                              "WHERE tenant_id = :tid AND held_payment_id = :p AND cancelled_at IS NULL"),
                         {"tid": bound_tenant_id(), "u": user.id, "p": wrong.id})
    elif not before:
        await _move(db, _place(wrong), -wrong.amount, "held_corrected", wrong.id, f"{wrong.label} — {reason}", user)
    await db.flush()
    if amount is not None:
        await _audit(db, "correct", user, wrong, wrong.amount, reason)
    else:  # nothing takes its place: what the shop owes him is gone on one person's word
        await _audit(db, "before_off", user, wrong, wrong.amount, reason)
    await notify("held.cancelled", db, payment=wrong, user_id=user.id)
    if amount is None:
        return wrong
    right = HeldPayment(
        module=wrong.module, record=wrong.record, request=request, amount=amount, method=method, wallet_id=wallet_id, safe_id=safe_id,
        paid_on=(paid_on or wrong.paid_on) if before else None, warehouse_id=wrong.warehouse_id, customer_id=wrong.customer_id, name=wrong.name,
        phone=wrong.phone, label=wrong.label, replaces_id=wrong.id)
    if before:
        return await _write_before(db, user, right)
    return (await _take(db, user, [right], shift_needed=wrong.shift_id is not None))[0]


async def _unused(db: AsyncSession, source: Source) -> list:
    """The record's payments with something left of them, the oldest first."""
    return (await db.execute(text(f"WITH held AS ({_LEFT} AND p.module = :m AND p.record = :r) "
                                  "SELECT * FROM held WHERE left_over > 0 ORDER BY paid_on, created_at, line, id"),
                             {"tid": bound_tenant_id(), "m": source.module, "r": source.record})).all()


def _spread(rows: Iterable, amount: Decimal) -> list[tuple]:
    """Which payments `amount` comes from, in their order: [(payment, how much)]."""
    out = []
    for r in rows:
        step = min(r.left_over, amount)
        if step > 0:
            out.append((r, step))
            amount -= step
    return out


async def _share(db: AsyncSession, source: Source, request: uuid.UUID, amount: Decimal | None, kind: str,
                 named: Collection[uuid.UUID] | None = None) -> tuple[list[HeldUse], list]:
    """What this request did before (then nothing more is done), or which payments `amount` comes from, the
    newest first: of those `named`, or of all the record's. No amount: all that is left of them."""
    await lock_record(db, source)
    before = (await db.execute(select(HeldUse, HeldPayment.module, HeldPayment.record).join(
        HeldPayment, HeldPayment.id == HeldUse.payment_id).where(HeldUse.request == request))).all()
    if before:
        uses = [b[0] for b in before]
        if any((u.kind, module, record) != (kind, source.module, source.record) for u, module, record in before) or (
                amount is not None and sum(u.amount for u in uses) != amount) or (
                named is not None and any(u.payment_id not in named for u in uses)):
            raise ConflictError(OTHER_FIGURES)
        return uses, []
    rows = await _unused(db, source)
    if named is not None:
        his = set((await db.execute(select(HeldPayment.id).where(
            HeldPayment.id.in_(named), HeldPayment.module == source.module, HeldPayment.record == source.record))).scalars())
        if not named or his != set(named):
            raise NotFoundError("الدفعة غير موجودة")
        rows = [r for r in rows if r.id in his]
    total = sum((r.left_over for r in rows), Decimal("0"))
    if named is not None and (not total or amount is not None and amount > total):
        raise ConflictError(f"الباقي من الدفعة دي {total} ج.م بس")
    if not total:
        raise ConflictError("مفيش فلوس مدفوعة قبل الفاتورة هنا")
    if amount is not None and amount > total:
        raise ConflictError(f"المدفوع قبل الفاتورة {total} ج.م بس")
    return [], _spread(reversed(rows), total if amount is None else amount)


async def give_back(db: AsyncSession, source: Source, amount: Decimal | None, user, reason: str, *, request: uuid.UUID, branch: uuid.UUID,
                    work_started: bool, payments: Collection[uuid.UUID] | None = None, to: Place | None = None,
                    before_from: Place | None = None) -> list[HeldUse]:
    """Give back what is held for a record, or part of it, the newest payment first. `payments` names whose money it is: one
    payment, or those of one press (100 cash and 62 by wallet), and no more than is left of them. Each goes back the way it
    came: out of the safe, bank account or wallet that took it, or, `to` naming another by choice, out of that one, by someone with `finance`. Cash leaves the user's
    own open shift in that branch. Whoever took it needs no manager while his shift is still open and the module
    says the work hasn't started; anything else needs the permission returns need.

    What was paid before Mizan is in no place here to go back to: that share comes out of `before_from`, and is refused with none
    named. That is no choice of another place, so it doesn't take `finance`."""
    await _open_month(db, user)
    reason, before_from = _why(reason), to or before_from
    done, shares = await _share(db, source, request, None if amount is None else _money(amount), "back", payments)
    if done:
        for use in done:
            took = _place(await db.get(HeldPayment, use.payment_id))
            named = before_from if took.method == BEFORE else to
            if named and (_place(use) if use.method else took) != named:
                raise ConflictError(OTHER_FIGURES)
        return done
    before = sum((step for p, step in shares if p.method == BEFORE), Decimal("0"))
    if before and (before_from is None or before_from.method not in ("cash", "wallet", "bank")
                   or before_from.method == "bank" and not before_from.safe_id):
        raise Refusal(*OUT_OF_WHERE)
    elsewhere = to is not None and any(_place(p) != to for p, _ in shares if p.method != BEFORE)
    if elsewhere:
        await _check_way(db, to, user, out=True)
    if before:
        await _check_way(db, before_from, user, out=True)
    shift = await _own_shift(db, user, branch)
    if not checks.can(user, "sales:return"):
        open_now = set((await db.execute(select(Shift.id).where(
            Shift.id.in_({p.shift_id for p, _ in shares}), Shift.cashier_id == user.id, Shift.status == ShiftStatus.open))).scalars())
        if work_started or any(p.created_by != user.id or p.shift_id not in open_now for p, _ in shares):
            raise ForbiddenError(NOT_YOURS)
    places = [before_from if p.method == BEFORE else to or _place(p) for p, _ in shares]
    if shift is None and DRAWER in places:
        raise await _no_shift(db)
    if before and before_from == DRAWER:
        await drawer_must_hold(db, shift.id, sum(step for place, (_, step) in zip(places, shares, strict=True) if place == DRAWER), user)
    took = [_place(p) for p, _ in shares]
    await _lock_money(db, [x.wallet_id for x in places + took], [x.safe_id for x in places + took])
    if elsewhere:
        await may_pay_from_elsewhere(db, user, [(x.wallet_id, x.safe_id, step) for x, (_, step) in zip(took, shares, strict=True)
                                                if x not in (to, _BEFORE)])
    await accounts.can_give_back(db, [(x.wallet_id, x.safe_id, step) for x, (_, step) in zip(places, shares, strict=True)], user)
    out = []
    for (p, step), place in zip(shares, places, strict=True):
        other = {} if place == _place(p) else {"method": place.method, "wallet_id": place.wallet_id, "safe_id": place.safe_id}
        use = HeldUse(payment_id=p.id, kind="back", amount=step, request=request, warehouse_id=branch,
                      shift_id=shift.id if shift else None, reason=reason, created_by=user.id, **other)
        db.add(use)
        await db.flush()
        note = f"رد: {p.label} — {reason}"
        if place == DRAWER:
            db.add(DrawerTransaction(shift_id=shift.id, type=DrawerTxType.withdrawal, amount=step, note=note, created_by=user.id,
                                     held_payment_id=p.id))
        else:
            await _move(db, place, -step, "held_back", use.id, note, user)
        await _audit(db, "give_back", user, p, step, reason, branch, **await _in_and_out(db, _place(p), place, step))
        await notify("held.given_back", db, use=use, payment=p, user_id=user.id)
        out.append(use)
    await db.flush()
    return out


async def put_on_account(db: AsyncSession, source: Source, amount: Decimal | None, user, *, request: uuid.UUID,
                         customer: uuid.UUID | None = None) -> list[HeldUse]:
    """What is over stays on the customer's account: from then on it is his money like any other, so it pays
    his oldest debt first. No money moves: it came in when it was taken."""
    from app.activities.general.modules.contacts.service import receive_held

    await _open_month(db, user)
    done, shares = await _share(db, source, request, None if amount is None else _money(amount), "account")
    if done:
        return done
    customers = {p.customer_id for p, _ in shares if p.customer_id}
    customer = customer or (next(iter(customers)) if len(customers) == 1 else None)
    if customer is None:
        raise BusinessError("اختار العميل اللي هيتحط المبلغ على حسابه")
    if customers - {customer}:
        raise BusinessError(SOMEONE_ELSES)
    total = sum((step for _, step in shares), Decimal("0"))
    receipt = await receive_held(db, customer, total, user, note=shares[0][0].label)
    out = [HeldUse(payment_id=p.id, kind="account", amount=step, request=request, customer_payment_id=receipt.id, created_by=user.id)
           for p, step in shares]
    db.add_all(out)
    await db.flush()
    for p, step in shares:
        await _audit(db, "put_on_account", user, p, step, p.label)
    return out


async def for_sale(db: AsyncSession, source: Source, others: Sequence[Source], total: Decimal, customer: uuid.UUID | None) -> list[tuple]:
    """Which payments a sale of `source` is paid from, up to `total`: the record's own first, then those of the
    `others`, which must be the same customer's. Their records are locked by the caller (record_sale)."""
    rows = list(await _unused(db, source))
    for other in others:
        theirs = await _unused(db, other)
        if any(customer is None or p.customer_id != customer for p in theirs):
            raise BusinessError(SOMEONE_ELSES)
        rows += theirs
    return _spread(rows, total)


async def use(db: AsyncSession, sale, shares: list[tuple], user) -> None:
    """The sale is paid from these. Its books and its payment line are the sale's own."""
    db.add_all(HeldUse(payment_id=p.id, kind="sale", amount=step, sale_id=sale.id, created_by=user.id) for p, step in shares)
    await db.flush()


async def paid_before(db: AsyncSession, sale_ids: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """How much of these sales was money held before them, for the screens that list them."""
    rows = await db.execute(text("SELECT sale_id, SUM(amount) FROM sale_payments WHERE tenant_id = :tid AND method = 'held' "
                                 "AND sale_id = ANY(:ids) GROUP BY sale_id"), {"tid": bound_tenant_id(), "ids": sale_ids})
    return {sale_id: amount for sale_id, amount in rows.all()}


async def put_back(db: AsyncSession, sale, amount: Decimal, document_id: uuid.UUID, user_id) -> None:
    """A return (`document_id`) of a sale paid from held money: that share is held again, for the record it was taken for."""
    rows = (await db.execute(text("""
        SELECT u.payment_id AS id, SUM(u.amount) AS left_over FROM held_uses u JOIN held_payments p ON p.id = u.payment_id
        WHERE u.tenant_id = :tid AND u.sale_id IN (SELECT id FROM sales WHERE tenant_id = :tid AND (id = :sale OR return_of = :sale))
        GROUP BY u.payment_id, p.paid_on, p.created_at, p.line HAVING SUM(u.amount) > 0
        ORDER BY p.paid_on DESC, p.created_at DESC, p.line DESC, u.payment_id
    """), {"tid": bound_tenant_id(), "sale": sale.id})).all()
    db.add_all(HeldUse(payment_id=p.id, kind="sale", amount=-step, sale_id=document_id, created_by=user_id)
               for p, step in _spread(rows, amount))
    await db.flush()


async def waiting(db: AsyncSession, page: int, page_size: int, warehouses: Sequence[uuid.UUID] | None = None) -> dict:
    """The records money is held for with no bill yet, the oldest first, and how much in all. `warehouses`:
    only what these branches took."""
    params: dict = {"tid": bound_tenant_id(), "lim": page_size, "off": (page - 1) * page_size, "whs": None if warehouses is None else list(warehouses)}
    held = f"WITH held AS ({_LEFT}{'' if warehouses is None else ' AND p.warehouse_id = ANY(:whs)'})"
    count, total = (await db.execute(text(f"""{held}
        SELECT COUNT(DISTINCT (module, record)), COALESCE(SUM(left_over), 0) FROM held WHERE left_over > 0"""), params)).one()
    rows = (await db.execute(text(f"""{held}
        SELECT h.module, h.record, SUM(h.left_over) AS held, MIN(h.created_at) AS since, COUNT(*) AS payments,
               (array_agg(h.label ORDER BY h.created_at))[1] AS label,
               COALESCE(MAX(c.name), (array_agg(h.name ORDER BY h.created_at) FILTER (WHERE h.name IS NOT NULL))[1]) AS name,
               COALESCE((array_agg(h.phone ORDER BY h.created_at) FILTER (WHERE h.phone IS NOT NULL))[1], MAX(c.phone)) AS phone
        FROM held h LEFT JOIN customers c ON c.tenant_id = :tid AND c.id = h.customer_id
        WHERE h.left_over > 0 GROUP BY h.module, h.record ORDER BY since, h.record LIMIT :lim OFFSET :off"""), params)).mappings().all()
    return {"items": [dict(r) for r in rows], "count": count, "total": total, "page": page, "page_size": page_size}


async def _in_and_out(db: AsyncSession, took: Place, gave: Place, amount: Decimal) -> dict:
    """For the audit trail: where money given back from another place than it went into came in and where it left."""
    if gave == took or took == _BEFORE:  # what was paid before Mizan came in nowhere
        return {}
    first, second = [(await db.execute(text(
        f"SELECT name, is_active AND balance >= :a AS has FROM {'payment_wallets' if x.wallet_id else 'safes'} WHERE id = :i AND tenant_id = :t"),
        {"i": x.wallet_id or x.safe_id, "a": amount, "t": bound_tenant_id()})).one_or_none() for x in (took, gave)]
    return {"paid_into": first.name if first else "drawer", "paid_from": second.name if second else "drawer",
            **({"first_place": "had_it"} if first and first.has else {})}


async def _audit(db: AsyncSession, action: str, user, payment, amount: Decimal, note: str, branch: uuid.UUID | None = None, **more) -> None:
    """`branch`: where it happened, when that isn't the branch that took the money."""
    await audit_log(db, "held_payment", action, user.id, user.full_name, payment.id,
                    {"module": payment.module, "record": str(payment.record), "amount": str(amount), "method": payment.method, **more}, note,
                    branch_id=branch or payment.warehouse_id)
