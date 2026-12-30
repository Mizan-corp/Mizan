"""A customer's payment recorded in a drawer whose money nobody took, found out after the shift was counted and closed.

The closed shift keeps its own figures: that is what was counted and signed. What they got wrong is corrected today:
- the customer owes the amount again (contacts.reverse_payment): a reversal with no safe, wallet or drawer, since no money moves;
- the shift's shortage goes down by it. What is left over when the shortage was smaller is cash the drawer held for nothing
  recorded, a surplus. Another payment of the same shift is measured against the shortage still left;
- the cashier gets back what the shift charged him and still stands (`hr_advances.shift_id`), never the surplus. It is a
  record of today: an approved salary isn't touched, and the first one approved after it takes it (hr's payroll.load_records).
  Someone who left has no next salary: it is a draft expense in his name, paid out when it is approved from a safe.
  A deduction made before they named their shift, which no one shift fitted, may be this one's (`_unsure`): nothing goes back
  to him by itself, and whoever cancels it is told to look at his pay.
Refused, each with its way out: a drawer that wasn't short (the money was in it), one nobody counted, and the shift's own
cashier, who would lower his own shortage, unless he is the owner.
"""
import uuid
from dataclasses import dataclass
from datetime import UTC
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.pos.models import Shift
from app.activities.general.modules.pos.service import _record_payroll_variance
from app.platform.tenancy.clock import local_date, today
from app.platform.tenancy.context import bound_tenant_id

ZERO = Decimal("0")
ANOTHER_CUSTOMER = "لو كانت من عميل تاني، اختار «الفلوس رجعت للعميل» من خزنة، وبعدها سجّلها على حساب العميل الصح في نفس الخزنة."
NOT_SHORT = f"الوردية دي اتقفلت من غير عجز، يعني الفلوس كانت في الدرج. {ANOTHER_CUSTOMER}"
NONE_LEFT = f"عجز الوردية دي اتصحّح كله بدفعة قبل دي، يعني الفلوس دي كانت في الدرج. {ANOTHER_CUSTOMER}"
NOT_COUNTED = "الوردية دي اتقفلت من غير ما حد يعدّ درجها. سجّل العدّ من شاشة الورديات، وبعدها الغي الدفعة من هنا."
HIS_OWN = "دي ورديتك إنت، وإلغاء الدفعة دي هيقلّل العجز اللي عليك. خلّي صاحب المحل أو حد تاني معاه صلاحية المالية يعملها من هنا."


@dataclass
class Effect:
    """What cancelling it does. `charged` is what stands on the cashier's pay for the part of the shortage it explains."""
    amount: Decimal
    shortage: Decimal  # what is left of it before this payment
    corrected_before: bool = False
    charged: Decimal = ZERO
    employee_id: uuid.UUID | None = None
    paid_by: str = "none"  # salary, expense (he left), unsure, or none: nothing was charged, or it was never taken from him
    refusal: str | None = None
    status: int = 409

    @property
    def corrected(self) -> Decimal:
        return min(self.shortage, self.amount)

    @property
    def out(self) -> dict:
        return {"shortage": self.shortage, "over": self.amount - self.corrected, "pays_back": self.charged if self.paid_by != "none" else ZERO,
                "corrected_before": self.corrected_before, "left": self.paid_by == "expense", "unsure": self.paid_by == "unsure", "refusal": self.refusal}


async def corrections(db: AsyncSession, shift: Shift) -> list[dict]:
    """The payments of this shift found never taken, in order, each with the part of its shortage it explained."""
    if shift.closed_at is None or not shift.difference:
        return []
    rows = (await db.execute(text("""
        SELECT r.created_at, p.amount, c.name AS customer FROM customer_payments r
          JOIN customer_payments p ON p.id = r.reverses_id AND p.tenant_id = :t
          LEFT JOIN customers c ON c.id = p.customer_id AND c.tenant_id = :t
         WHERE r.tenant_id = :t AND p.shift_id = :s AND num_nonnulls(r.safe_id, r.wallet_id, r.shift_id) = 0
         ORDER BY r.created_at, r.id"""), {"t": bound_tenant_id(), "s": shift.id})).all()
    left, out = max(-Decimal(shift.difference), ZERO), []
    for r in rows:
        part = min(left, r.amount)
        left -= part
        out.append({"amount": part, "on": local_date(r.created_at), "customer": r.customer})
    return out


async def _unsure(db: AsyncSession, shift: Shift) -> bool:
    """Whether a deduction that names no shift may be this one's: the same cashier's, for a drawer, and of the day this shift
    was opened or the minute it was closed. Not when what its closing charged is known."""
    # As service._record_payroll_variance writes it. Until 30 December 2026 it wrote the day in UTC, and those stand as they are.
    days = {local_date(shift.started_at), shift.started_at.astimezone(UTC).date()}
    return await db.scalar(text("""
        SELECT NOT EXISTS (SELECT 1 FROM hr_advances WHERE tenant_id = :t AND shift_id = :s AND note LIKE ANY(:closing))
           AND EXISTS (SELECT 1 FROM hr_advances a JOIN hr_employees e ON e.id = a.employee_id AND e.tenant_id = :t
                 WHERE a.tenant_id = :t AND a.shift_id IS NULL AND a.status <> 'cancelled' AND a.record_type IN ('خصم', 'deduction')
                   AND a.note LIKE 'فرق عجز/زيادة الدرج — وردية %' AND (e.user_id = :cashier OR e.emp_code = :code)
                   AND (a.note LIKE ANY(:day) OR a.created_at BETWEEN CAST(:closed AS timestamptz) - interval '1 minute' AND CAST(:closed AS timestamptz) + interval '1 minute'))"""),
        {"t": bound_tenant_id(), "s": shift.id, "cashier": shift.cashier_id, "code": str(shift.cashier_id), "closed": shift.closed_at,
         "closing": [f"% {d}" for d in days], "day": [f"% {d}%" for d in days]})


async def effect(db: AsyncSession, shift: Shift, amount: Decimal, user) -> Effect:
    if shift.closing_balance is None:
        return Effect(amount, ZERO, refusal=NOT_COUNTED)
    before = await corrections(db, shift)
    found = Effect(amount, max(-Decimal(shift.difference or 0), ZERO) - sum((c["amount"] for c in before), ZERO), bool(before))
    if not found.shortage:
        found.refusal = NONE_LEFT if shift.difference and shift.difference < 0 else NOT_SHORT
    elif shift.cashier_id == user.id and user.owner_account_id is None:
        found.refusal, found.status = HIS_OWN, 403
    if found.refusal:
        return found
    if await _unsure(db, shift):
        found.paid_by = "unsure"
        return found
    # A salary being prepared still takes in whoever left since (payroll.load_month_employees).
    pay = (await db.execute(text("""
        SELECT a.employee_id, SUM(CASE WHEN a.record_type IN ('خصم', 'deduction') THEN a.amount ELSE -a.amount END) AS charged,
               bool_or(a.record_type IN ('خصم', 'deduction') AND num_nonnulls(a.collected_in_period_id, a.settled_in_period_id) > 0) AS taken,
               e.is_active OR EXISTS (SELECT 1 FROM hr_payroll_entries pe JOIN hr_payroll_periods p ON p.id = pe.period_id
                   WHERE pe.tenant_id = :t AND pe.employee_id = a.employee_id AND p.status IN ('draft', 'review')
                     AND p.month >= to_char(CAST(:today AS date), 'YYYY-MM')) AS has_a_salary
          FROM hr_advances a JOIN hr_employees e ON e.id = a.employee_id AND e.tenant_id = :t
         WHERE a.tenant_id = :t AND a.shift_id = :s AND a.status <> 'cancelled' GROUP BY a.employee_id, e.is_active"""),
        {"t": bound_tenant_id(), "s": shift.id, "today": today()})).first()
    if pay is not None and pay.charged > 0:
        found.employee_id, found.charged = pay.employee_id, min(found.corrected, pay.charged)
        found.paid_by = "salary" if pay.has_a_salary else "expense" if pay.taken else "none"
    return found


async def pay_back(db: AsyncSession, shift: Shift, found: Effect, customer: str, user, correction_id: uuid.UUID) -> uuid.UUID | None:
    """The draft expense, when he left. `correction_id`: the payment's reversal."""
    if not found.charged:
        return None
    why = f"دفعة {customer} ما اتاخدتش"
    if found.paid_by == "expense":
        from app.activities.general.modules.finance.services import expenses

        name = await db.scalar(text("SELECT name FROM hr_employees WHERE tenant_id = :t AND id = :e"), {"t": bound_tenant_id(), "e": found.employee_id})
        return await expenses.owe(db, user, correction_id=correction_id, owed_to=name, amount=found.charged,
                                  description=f"رد خصم عجز وردية لـ {name}: {why}", warehouse_id=shift.warehouse_id)
    # Also for who left before the deduction was ever taken from him: the two cancel out if he comes back.
    await _record_payroll_variance(db, shift.id, found.charged, user.id, why=f"، تصحيح: {why}", employee_id=found.employee_id)
    return None
