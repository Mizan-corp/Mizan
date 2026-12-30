"""Contacts: customer receipts (and their reversal), balance adjustments, and the customer's
statement. Callers commit."""
import uuid
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.framework.events import notify
from app.activities.general.modules.contacts import settlements
from app.activities.general.modules.contacts.models.customer_payment import CustomerPayment
from app.activities.general.modules.contacts.models.party import Customer
from app.activities.general.modules.sales.models.sale import Sale
from app.platform.audit.service import log as audit_log
from app.platform.settings import countries
from app.platform.settings.countries import phone as phones
from app.platform.site.phone_match import phone_digits, phone_tail_expr
from app.platform.tenancy.context import bound_tenant_id

CUSTOMER_NOT_FOUND = "العميل غير موجود"
# Written either way: «أحمد» and «احمد», «مكتبة» and «مكتبه», and the digits of an Arabic keyboard.
EITHER = ("أإآىة٠١٢٣٤٥٦٧٨٩", "ااايه0123456789")


async def known_customers(db: AsyncSession, name: str, phone: str) -> dict:
    """The customers with this number, however either was written, or, with no number, of exactly this name. Stopped ones
    too: a second record would hide what the first still owes."""
    if phone.strip():
        country = await countries.workspace_country(db)
        number = phones.callable_number(phone, country)
        if number is None:
            return {"wrong": phones.uncallable(country)}
        tail = phone_digits(number)
        same = phone_tail_expr(Customer.phone) == tail if tail else func.regexp_replace(Customer.phone, "[^0-9]", "", "g") == number
    elif words := " ".join(name.lower().split()).translate(str.maketrans(*EITHER)):
        number = None
        same = func.translate(func.lower(func.regexp_replace(func.trim(Customer.name), r"\s+", " ", "g")), *EITHER) == words
    else:
        return {}
    found = (await db.execute(select(Customer).where(same).order_by(Customer.is_active.desc(), Customer.created_at).limit(5))).scalars()
    return {"phone": number, "customers": [{k: getattr(c, k) for k in ("id", "name", "phone", "balance", "credit_limit", "is_active")} for c in found]}


async def default_credit_limit(db: AsyncSession) -> Decimal | None:
    """The workspace's `default_credit_limit` (manifest setting): the limit a new customer gets when
    none is given. 0, empty or unreadable: no limit."""
    from decimal import InvalidOperation

    from app.framework.loader import registry

    try:
        value = (await registry.get_settings(db, "contacts"))["values"].get("default_credit_limit")
        limit = Decimal(str(value)).quantize(Decimal("0.01")) if value not in (None, "") else None
    except (KeyError, InvalidOperation, ValueError):
        return None
    return limit if limit is not None and Decimal("0") < limit < Decimal("1e12") else None


async def _payable_invoice(db: AsyncSession, customer_id: uuid.UUID, sale_id: uuid.UUID, amount: Decimal) -> Sale:
    """The invoice a receipt pays: a confirmed credit sale of this customer (not cancelled, not a
    return), locked, with at least `amount` still due on it."""
    from app.activities.general.modules.sales.models.sale import SaleStatus

    sale = (await db.execute(select(Sale).where(Sale.id == sale_id).with_for_update())).scalar_one_or_none()
    if not sale:
        raise HTTPException(404, "الفاتورة غير موجودة")
    if str(sale.customer_id) != str(customer_id):
        raise HTTPException(400, "الفاتورة لا تخص هذا العميل")
    if sale.return_of is not None or sale.status != SaleStatus.confirmed:
        raise HTTPException(409, "لا يُسدَّد إلا على فاتورة مؤكدة (ليست ملغاة ولا مرتجعة)")
    if not sale.is_credit:
        raise HTTPException(409, "الفاتورة ليست آجلة: لا يوجد عليها مبلغ مستحق للعميل")
    due = (sale.net_total or 0) - (sale.returns_total or 0) - (sale.paid_amount or 0)
    if amount > due:
        raise HTTPException(409, f"المبلغ أكبر من المتبقي على الفاتورة ({max(due, Decimal('0'))} ج.م)")
    return sale


async def receive_payment(db: AsyncSession, customer_id: uuid.UUID, amount: Decimal, user, *,
                          sale_id: uuid.UUID | None = None, note: str | None = None, method: str | None = None,
                          safe_id: uuid.UUID | None = None, wallet_id: uuid.UUID | None = None,
                          warehouse_id: uuid.UUID | None = None) -> CustomerPayment:
    """Money received from a customer: lowers their balance, settles the invoice given, else their
    oldest debts (settlements.py), and goes where the payment says (ADR-014 D4): into the chosen safe or wallet, or, for cash with
    no source chosen, into the cashier's own open drawer in `warehouse_id`, the branch he works in. He may have one open in
    another branch too, and the invoice may be of another: the cash is in neither. Without any of them it is refused."""
    from app.activities.general.modules.finance.services import payments

    if amount <= 0:
        raise HTTPException(400, "المبلغ يجب أن يكون أكبر من 0")
    if safe_id and wallet_id:
        raise HTTPException(400, payments.ONE_SOURCE)
    method = payments.method_of(safe_id, wallet_id, method)
    shift = None
    if not safe_id and not wallet_id:
        if method != "cash":
            raise HTTPException(400, "حدد الخزنة (أو الحساب البنكي) أو المحفظة التي استلمت المبلغ")
        from app.activities.general.modules.pos.service import own_drawer

        shift = await own_drawer(db, user.id, warehouse_id)  # locked before the customer, as undoing a payment does
    customer = (await db.execute(select(Customer).where(Customer.id == customer_id).with_for_update())).scalar_one_or_none()
    if not customer:
        raise NotFoundError(CUSTOMER_NOT_FOUND)
    sale_warehouse = None
    if sale_id:
        sale = await _payable_invoice(db, customer_id, sale_id, amount)
        sale_warehouse = sale.warehouse_id

    payment = CustomerPayment(customer_id=customer_id, sale_id=sale_id, amount=amount, note=note, created_by=user.id,
                              method=method, safe_id=safe_id, wallet_id=wallet_id, shift_id=shift.id if shift else None)
    db.add(payment)
    customer.balance = (customer.balance or 0) - amount
    await db.flush()  # the payment has its id before the audit entry and the money movement refer to it
    await audit_log(db, "customer_payment", "create", user.id, user.full_name, payment.id,
                    {"customer_id": str(customer_id), "amount": float(amount), "sale_id": str(sale_id) if sale_id else None,
                     "method": method, "safe_id": str(safe_id) if safe_id else None,
                     "wallet_id": str(wallet_id) if wallet_id else None},
                    f"دفعة من {customer.name}", branch_id=shift.warehouse_id if shift else sale_warehouse)

    label = f"دفعة من {customer.name}" + (f" — {note}" if note else "")
    if shift is not None:
        from app.activities.general.modules.pos.models import DrawerTransaction, DrawerTxType

        # Linked to the receipt, so cancelling the drawer row reverses the receipt.
        db.add(DrawerTransaction(shift_id=shift.id, type=DrawerTxType.deposit, amount=amount, note=label, created_by=user.id,
                                 customer_payment_id=payment.id))
    else:
        await payments.money_in(db, amount, safe_id=safe_id, wallet_id=wallet_id, ref_type="customer_payment",
                                ref_id=payment.id, note=label, user_id=user.id)
    await notify("customer_payment.received", db, payment=payment, user_id=user.id)
    return payment


async def receive_held(db: AsyncSession, customer_id: uuid.UUID, amount: Decimal, user, *, note: str) -> CustomerPayment:
    """Money already taken for a record of his (sales/services/held.py) that he leaves on his account: a receipt
    that moves no cash, since it came in when it was taken."""
    customer = (await db.execute(select(Customer).where(Customer.id == customer_id).with_for_update())).scalar_one_or_none()
    if not customer:
        raise NotFoundError(CUSTOMER_NOT_FOUND)
    payment = CustomerPayment(customer_id=customer_id, amount=amount, note=note, created_by=user.id, method="held")
    db.add(payment)
    customer.balance = (customer.balance or 0) - amount
    await db.flush()
    await audit_log(db, "customer_payment", "create", user.id, user.full_name, payment.id,
                    {"customer_id": str(customer_id), "amount": float(amount), "method": "held"}, f"دفعة من {customer.name}")
    await notify("customer_payment.received", db, payment=payment, user_id=user.id)
    return payment


async def adjust_balance(db: AsyncSession, customer_id: uuid.UUID, new_balance: Decimal, note: str | None, user) -> dict:
    """Set a customer's balance by recording an adjustment for the difference: the opening balance
    when the customer has no history yet, a correction otherwise. Nothing is overwritten silently."""
    from app.activities.general.modules.contacts.models.customer_payment import CustomerAdjustment

    customer = (await db.execute(select(Customer).where(Customer.id == customer_id).with_for_update())).scalar_one_or_none()
    if not customer:
        raise NotFoundError(CUSTOMER_NOT_FOUND)
    before = Decimal(str(customer.balance or 0))
    new_balance = Decimal(str(new_balance))
    delta = new_balance - before
    adjustment = None
    if delta != 0:
        kind = "adjustment" if await has_transactions(db, customer_id) else "opening"
        adjustment = CustomerAdjustment(customer_id=customer_id, kind=kind, amount=delta, balance_before=before,
                                        balance_after=new_balance, note=note, created_by=user.id)
        db.add(adjustment)
        customer.balance = new_balance
        await db.flush()
        await audit_log(db, "customer_adjustment", "create", user.id, user.full_name, adjustment.id,
                        {"customer_id": str(customer_id), "kind": kind, "amount": float(delta),
                         "balance_before": float(before), "balance_after": float(new_balance)},
                        f"تسوية رصيد {customer.name}")
        await notify("customer_adjustment.created", db, adjustment=adjustment, user_id=user.id)
    return {"id": str(customer_id), "balance": float(new_balance),
            "adjustment_id": str(adjustment.id) if adjustment else None,
            "kind": adjustment.kind if adjustment else None, "amount": float(delta)}


async def has_transactions(db: AsyncSession, customer_id: uuid.UUID) -> bool:
    """Whether the customer has any sales, payments or balance adjustments."""
    return bool((await db.execute(text("""
        SELECT EXISTS (SELECT 1 FROM sales WHERE tenant_id = :tid AND customer_id = :id)
            OR EXISTS (SELECT 1 FROM customer_payments WHERE tenant_id = :tid AND customer_id = :id)
            OR EXISTS (SELECT 1 FROM customer_adjustments WHERE tenant_id = :tid AND customer_id = :id)
    """), {"tid": bound_tenant_id(), "id": customer_id})).scalar())


ALREADY_REVERSED = "الدفعة دي اتلغت قبل كده"


async def _never_taken(db: AsyncSession, payment_id: uuid.UUID, user, *, lock: bool = False):
    """The payment, its closed shift, and what cancelling it as never taken does. Locked in the order of reverse_payment."""
    from app.activities.general.modules.pos import never_taken
    from app.activities.general.modules.pos.models import Shift
    from app.platform.permissions.branches import must_work_in

    of_shift = select(Shift).where(Shift.id == select(CustomerPayment.shift_id).where(CustomerPayment.id == payment_id).scalar_subquery())
    of_payment = select(CustomerPayment).where(CustomerPayment.id == payment_id)
    shift = await db.scalar(of_shift.with_for_update() if lock else of_shift)
    paid = await db.scalar(of_payment.with_for_update() if lock else of_payment)
    if paid is None:
        raise HTTPException(404, "الدفعة غير موجودة")
    if await db.scalar(text("SELECT 1 FROM customer_payments WHERE tenant_id = :tid AND reverses_id = :id"),
                       {"tid": bound_tenant_id(), "id": payment_id}):
        raise HTTPException(409, ALREADY_REVERSED)
    if shift is None or shift.closed_at is None or paid.wallet_id or paid.reverses_id or (paid.amount or 0) <= 0:
        raise HTTPException(409, "ده للدفعة اللي دخلت درج ورديته اتقفلت بس. حدّث الصفحة وجرّب تاني")
    # The debt is the company's, but the shortage and the pay are that branch's.
    await must_work_in(db, user, shift.warehouse_id, what="الدفعة دي")
    return paid, shift, await never_taken.effect(db, shift, Decimal(str(paid.amount)), user)


async def never_taken(db: AsyncSession, payment_id: uuid.UUID, user) -> dict:
    return (await _never_taken(db, payment_id, user))[2].out


async def cancel_never_taken(db: AsyncSession, payment_id: uuid.UUID, reason: str, user) -> tuple[CustomerPayment, uuid.UUID | None]:
    """Undo a receipt whose money nobody took, once the shift that recorded it is closed (for `finance`): no money moves, and
    the shift's shortage and what its cashier was charged for it are corrected today (pos/never_taken.py). With the draft
    expense of what he is owed, when he left (hr writes it)."""
    paid, shift, found = await _never_taken(db, payment_id, user, lock=True)
    if found.refusal:
        raise HTTPException(found.status, found.refusal)
    customer = (await db.execute(select(Customer).where(Customer.id == paid.customer_id).with_for_update())).scalar_one()
    reversal = CustomerPayment(customer_id=paid.customer_id, sale_id=paid.sale_id, amount=-found.amount, method=paid.method,
                               note=f"دفعة ما اتاخدتش من {customer.name} — {reason}", created_by=user.id, reverses_id=paid.id)
    db.add(reversal)
    await db.flush()
    customer.balance = (customer.balance or 0) + found.amount
    did = found.out
    await audit_log(db, "customer_payment", "never_taken", user.id, user.full_name, paid.id,
                    {"customer_id": str(paid.customer_id), "amount": float(found.amount), "reversal_id": str(reversal.id), "reason": reason,
                     "shift_id": str(shift.id), "shortage_corrected": str(found.corrected), "paid_back": str(did["pays_back"]),
                     "over": str(did["over"])}, f"دفعة ما اتاخدتش من {customer.name}", branch_id=shift.warehouse_id)
    await notify("customer_payment.reversed", db, payment=paid, reversal=reversal, user_id=user.id, shortage=found.corrected)
    return reversal, await db.scalar(text("SELECT id FROM expenses WHERE tenant_id = :t AND correction_id = :r"), {"t": bound_tenant_id(), "r": reversal.id})


async def reverse_payment(db: AsyncSession, payment_id: uuid.UUID, reason: str, user, *, safe_id: uuid.UUID | None = None,
                          shift_id: uuid.UUID | None = None) -> CustomerPayment:
    """Undo a receipt: the money goes back out of the safe or wallet that took it (for `finance`), the customer owes
    the amount again (and so do the invoices it settled), and the ledger entry is reversed. Recorded as
    a reversal (a negative receipt pointing to the original), never by deleting or editing it.

    A receipt into a cashier's drawer is undone with its drawer movement while its shift is open, as on the shift screen
    (pos.cancel_movement). Once the shift is closed, its drawer was counted with the money in it, so its figures stay:
    the money is given back today (for `finance`), out of the safe or the open drawer (`shift_id`) the user names."""
    from app.activities.general.modules.finance.services import payments, safes
    from app.activities.general.modules.pos import service as pos
    from app.platform.permissions.access import can

    drawer = (await db.execute(text("""
        SELECT sh.status::text AS status, dt.id AS movement FROM customer_payments p JOIN shifts sh ON sh.id = p.shift_id AND sh.tenant_id = :tid
          LEFT JOIN drawer_transactions dt ON dt.tenant_id = :tid AND dt.shift_id = p.shift_id AND dt.customer_payment_id = p.id
         WHERE p.tenant_id = :tid AND p.id = :id"""), {"tid": bound_tenant_id(), "id": payment_id})).first()
    closed = drawer is not None and drawer.status == "closed"
    if drawer is not None and not closed and drawer.movement:
        if safe_id or shift_id:
            raise HTTPException(409, "وردية الدفعة دي لسه مفتوحة، فالمبلغ بيطلع من درجها. حدّث الصفحة وجرّب تاني")
        await pos.cancel_movement(db, drawer.movement, user, reason)
        return (await db.execute(select(CustomerPayment).where(CustomerPayment.reverses_id == payment_id))).scalar_one()
    if not can(user, "finance"):
        raise ForbiddenError("رد دفعة ورديتها اتقفلت محتاج حد معاه صلاحية المالية" if closed else "إلغاء دفعة من خزنة أو محفظة لمن معه صلاحية المالية")
    given_from = await pos.drawer_to_give_from(db, shift_id, user) if shift_id else None  # its row is locked before the customer's
    paid = (await db.execute(select(CustomerPayment).where(CustomerPayment.id == payment_id).with_for_update())).scalar_one_or_none()
    if paid is None:
        raise HTTPException(404, "الدفعة غير موجودة")
    if paid.amount is None or Decimal(str(paid.amount)) <= 0 or paid.reverses_id is not None:
        raise HTTPException(409, "السطر ده إلغاء دفعة، ومينفعش يتلغي")
    if await db.scalar(text("SELECT 1 FROM customer_payments WHERE tenant_id = :tid AND reverses_id = :id"),
                       {"tid": bound_tenant_id(), "id": payment_id}):
        raise HTTPException(409, ALREADY_REVERSED)
    if drawer is not None and not closed:
        raise HTTPException(409, "استُلمت هذه الدفعة في درج وردية: ألغِ حركة الدرج من شاشة الوردية")
    if paid.method == "held":
        raise HTTPException(409, "الفلوس دي كانت مدفوعة قبل الفاتورة واتحطت على حسابه، فمش بتتلغي من هنا")
    choose = closed and not paid.wallet_id
    if not choose and (safe_id or shift_id):
        raise HTTPException(400, "الدفعة دي بترجع من المكان اللي دخلته")
    if safe_id and shift_id:
        raise HTTPException(400, "اختار خزنة أو درج، واحد بس")
    if choose and not safe_id and not shift_id:
        raise HTTPException(409, "وردية الدفعة دي اتقفلت. اختار الفلوس رجعت للعميل من أنهي خزنة أو درج مفتوح")
    if not choose and not paid.safe_id and not paid.wallet_id:
        raise HTTPException(409, "لا يُعرف أين دخل مبلغ هذه الدفعة، فلا يمكن إلغاؤها. سجّل تسوية رصيد بدلاً من ذلك")
    customer = (await db.execute(select(Customer).where(Customer.id == paid.customer_id).with_for_update())).scalar_one()
    amount = Decimal(str(paid.amount))
    note = f"{'رد' if closed else 'إلغاء'} دفعة من {customer.name} — {reason}"
    reversal = CustomerPayment(customer_id=paid.customer_id, sale_id=paid.sale_id, amount=-amount, note=note,
                               created_by=user.id, method="cash" if choose else paid.method, safe_id=safe_id if choose else paid.safe_id,
                               wallet_id=paid.wallet_id, shift_id=shift_id, reverses_id=paid.id)
    db.add(reversal)
    await db.flush()
    if given_from is not None:
        await pos.give_from_drawer(db, given_from, amount, note, user, reversal.id)
    elif choose:
        await safes.pay_out(db, safe_id, amount, note, user.id, ref_type="customer_payment_reversal", ref_id=reversal.id,
                            allow_overdraft=not await safes.strict_balance(db))
    else:
        await payments.money_out(db, amount, safe_id=paid.safe_id, wallet_id=paid.wallet_id,
                                 ref_type="customer_payment_reversal", ref_id=reversal.id, note=note, user_id=user.id)
    customer.balance = (customer.balance or 0) + amount
    await audit_log(db, "customer_payment", "reverse", user.id, user.full_name, paid.id,
                    {"customer_id": str(paid.customer_id), "amount": float(amount), "reversal_id": str(reversal.id), "reason": reason,
                     **({"safe_id": str(safe_id)} if safe_id else {}), **({"shift_id": str(shift_id)} if shift_id else {})},
                    f"{'رد' if closed else 'إلغاء'} دفعة من {customer.name}")
    await notify("customer_payment.reversed", db, payment=paid, reversal=reversal, user_id=user.id)
    return reversal


async def give_back_from(db: AsyncSession, user) -> dict:
    """Where a payment whose shift was closed may be given back from: the working safes, and the open drawers of the
    branches the user works in, with what each holds. `strict`: none of them may go below zero."""
    from app.activities.general.modules.finance.services import safes
    from app.activities.general.modules.pos import service as pos

    rows = (await db.execute(text("SELECT id, name, balance FROM safes WHERE tenant_id = :tid AND is_active AND safe_type <> 'person' ORDER BY name"),
                             {"tid": bound_tenant_id()})).mappings().all()
    return {"strict": await safes.strict_balance(db), "safes": rows, "drawers": await pos.open_drawers(db, user)}


async def reverse_drawer_receipt(db: AsyncSession, payment_id: uuid.UUID, user_id: uuid.UUID, reason: str | None = None) -> CustomerPayment | None:
    """Undo a receipt whose drawer movement is being cancelled (pos): the customer
    owes the amount again, and so do the invoices it settled,
    recorded as a reversal pointing to the receipt. The drawer's own cancel reverses the cash (or
    wallet) side and the ledger entry. None for a row that isn't a receipt; a receipt already
    reversed is a 409."""
    paid = (await db.execute(select(CustomerPayment).where(CustomerPayment.id == payment_id).with_for_update())).scalar_one_or_none()
    if paid is None or paid.amount is None or Decimal(str(paid.amount)) <= 0 or paid.reverses_id is not None:
        return None
    if await db.scalar(text("SELECT 1 FROM customer_payments WHERE tenant_id = :tid AND reverses_id = :id"),
                       {"tid": bound_tenant_id(), "id": payment_id}):
        raise HTTPException(409, ALREADY_REVERSED)
    customer = (await db.execute(select(Customer).where(Customer.id == paid.customer_id).with_for_update())).scalar_one()
    amount = Decimal(str(paid.amount))
    reversal = CustomerPayment(customer_id=paid.customer_id, sale_id=paid.sale_id, amount=-amount,
                               note=" — ".join(filter(None, ("إلغاء دفعة من الدرج", paid.note, reason))), created_by=user_id,
                               method=paid.method, wallet_id=paid.wallet_id, shift_id=paid.shift_id, reverses_id=paid.id)
    db.add(reversal)
    customer.balance = (customer.balance or 0) + amount
    await settlements.settle(db, paid.customer_id)
    return reversal


# A customer's statement: every line that changed what they owe, oldest first. `signed` is the change
# (+ owes more, − owes less); `amount` is what the line shows (adjustments keep their sign). `ref` is
# what a person reads: the invoice number, or the receipt's or adjustment's number on this
# customer's account (1, 2, …), never an internal id.
STATEMENT = """
    WITH lines AS (
        SELECT s.id, s.created_at AS at,
               CASE WHEN s.status = 'returned' THEN 'return' ELSE 'invoice' END AS type,
               s.invoice_number AS ref, NULL::text AS note, s.payment_method AS method, s.id AS sale_id,
               s.net_total AS document_total, d.amount,
               CASE WHEN s.status = 'returned' THEN -d.amount ELSE d.amount END AS signed,
               false AS can_reverse, false AS in_drawer, false AS shift_closed
        FROM sales s
        LEFT JOIN LATERAL (SELECT SUM(sp.amount) FILTER (WHERE sp.method = 'credit') AS amount, COUNT(*) AS n
                           FROM sale_payments sp WHERE sp.sale_id = s.id) cr ON true
        LEFT JOIN LATERAL (SELECT SUM(si.qty * si.unit_price - si.discount) AS lines FROM sale_items si
                           WHERE si.sale_id = s.id) it ON true
        CROSS JOIN LATERAL (SELECT COALESCE(cr.amount, CASE WHEN cr.n = 0 AND COALESCE(s.is_credit, false)
                                   THEN COALESCE(it.lines, 0) - COALESCE(s.discount_amount, 0) ELSE 0 END) AS amount) d
        WHERE s.tenant_id = :tid AND s.customer_id = :cid AND d.amount > 0
          AND ((s.status = 'confirmed' AND s.return_of IS NULL) OR (s.status = 'returned' AND s.return_of IS NOT NULL))
        UNION ALL
        SELECT p.id, p.created_at, CASE WHEN p.amount < 0 THEN 'payment_reversal' ELSE 'payment' END,
               (ROW_NUMBER() OVER (ORDER BY p.created_at, p.id))::text, p.note, p.method, p.sale_id, NULL, ABS(p.amount), -p.amount,
               (p.amount > 0 AND num_nonnulls(p.shift_id, p.safe_id, p.wallet_id) > 0
                AND NOT EXISTS (SELECT 1 FROM customer_payments r WHERE r.reverses_id = p.id)), p.shift_id IS NOT NULL,
               EXISTS (SELECT 1 FROM shifts sh WHERE sh.tenant_id = :tid AND sh.id = p.shift_id AND sh.status = 'closed')
        FROM customer_payments p WHERE p.tenant_id = :tid AND p.customer_id = :cid
        UNION ALL
        SELECT a.id, a.created_at, a.kind, (ROW_NUMBER() OVER (ORDER BY a.created_at, a.id))::text, a.note, NULL, NULL, NULL, a.amount, a.amount, false, false, false
        FROM customer_adjustments a WHERE a.tenant_id = :tid AND a.customer_id = :cid
    )
"""


async def _customer(db: AsyncSession, customer_id: uuid.UUID) -> Customer:
    c = (await db.execute(select(Customer).where(Customer.id == customer_id))).scalar_one_or_none()
    if c is None:
        raise NotFoundError(CUSTOMER_NOT_FOUND)
    return c


async def statement(db: AsyncSession, customer_id: uuid.UUID, page: int, page_size: int, user, newest_first: bool = False) -> dict:
    """One page of the statement, with the balance after each line (over the whole statement), what is
    still owed on each invoice, what each payment settled, and whether `user` may reverse it."""
    from app.activities.general.modules.pos.service import can_approve
    from app.platform.permissions.access import can

    finance, approver = can(user, "finance"), can_approve(user)

    def may_reverse(line) -> bool:  # as reverse_payment asks; after the closing an approver is told who gives it back
        if not line["in_drawer"]:
            return finance
        return (finance or approver and line["method"] != "wallet") if line["shift_closed"] else approver

    await _customer(db, customer_id)
    total = (await db.execute(text(STATEMENT + "SELECT COUNT(*) FROM lines"),
                              {"tid": bound_tenant_id(), "cid": customer_id})).scalar_one()
    order = "DESC" if newest_first else "ASC"
    rows = (await db.execute(text(STATEMENT + f"""
        SELECT l.*, SUM(l.signed) OVER (ORDER BY l.at, l.id) AS balance FROM lines l
        ORDER BY l.at {order}, l.id {order} LIMIT :lim OFFSET :off
    """), {"tid": bound_tenant_id(), "cid": customer_id, "lim": page_size, "off": (page - 1) * page_size})).mappings().all()
    items = [{"id": str(r["id"]), "type": r["type"], "ref": r["ref"], "note": r["note"], "method": r["method"],
              "sale_id": str(r["sale_id"]) if r["sale_id"] else None, "date": r["at"].isoformat(),
              "amount": float(r["amount"]), "debit": float(r["signed"]) if r["signed"] > 0 else 0.0,
              "credit": float(-r["signed"]) if r["signed"] < 0 else 0.0, "balance": float(r["balance"]),
              "document_total": float(r["document_total"]) if r["document_total"] is not None else None,
              "can_reverse": bool(r["can_reverse"]) and may_reverse(r), "in_drawer": bool(r["in_drawer"]),
              "shift_closed": bool(r["shift_closed"]), "remaining": None} for r in rows]
    owed = await settlements.owed_on(db, [r["id"] for r in rows if r["type"] == "invoice"])
    paid = await settlements.of_payments(db, [r["id"] for r in rows if r["type"] == "payment"])
    for item, r in zip(items, rows, strict=True):
        if r["type"] == "invoice":
            item["remaining"] = owed[r["id"]]
        elif r["type"] == "payment":
            item.update(paid[r["id"]])
    return {"items": items, "total": total, "page": page, "page_size": page_size,
            "pages": max(1, (total + page_size - 1) // page_size)}


async def account(db: AsyncSession, customer_id: uuid.UUID) -> dict:
    """The statement's totals: what was invoiced on credit, returned, paid and adjusted."""
    c = await _customer(db, customer_id)
    agg = (await db.execute(text(STATEMENT + """
        SELECT COALESCE(SUM(amount) FILTER (WHERE type = 'invoice'), 0) AS total_invoiced,
               COALESCE(SUM(amount) FILTER (WHERE type = 'return'), 0) AS total_returned,
               COALESCE(SUM(-signed) FILTER (WHERE type IN ('payment', 'payment_reversal')), 0) AS total_paid,
               COALESCE(SUM(signed) FILTER (WHERE type IN ('opening', 'adjustment')), 0) AS total_adjustments,
               COALESCE(SUM(signed), 0) AS balance_due
        FROM lines
    """), {"tid": bound_tenant_id(), "cid": customer_id})).mappings().one()
    return {
        "customer_id": str(customer_id),
        "customer_name": c.name,
        "phone": c.phone,
        "total_invoiced": float(agg["total_invoiced"]),
        "total_returned": float(agg["total_returned"]),
        "total_paid": float(agg["total_paid"]),
        "total_adjustments": float(agg["total_adjustments"]),
        "balance_due": float(agg["balance_due"]),
        "balance": float(c.balance or 0),
        "credit_limit": float(c.credit_limit) if c.credit_limit else None,
    }
