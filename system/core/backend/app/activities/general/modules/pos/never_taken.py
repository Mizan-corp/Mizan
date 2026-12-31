"""A customer's payment recorded in a drawer whose money nobody took, found out after the shift was counted and closed.

The closed shift keeps its own figures: that is what was counted and signed. What they got wrong is corrected today:
- the customer owes the amount again (contacts.reverse_payment): a reversal with no safe, wallet or drawer, since no money moves;
- the shift's shortage goes down by it. What is left over when the shortage was smaller is cash the drawer held for nothing
  recorded, a surplus. Another payment of the same shift is measured against the shortage still left;
- what was deducted from the cashier for it is his salary's to put right: hr hears of it (`customer_payment.reversed`), and
  says before it is done what that comes to ("shift.shortage_changing").
Refused, each with its way out: a drawer that wasn't short (the money was in it), one nobody counted, and the shift's own
cashier, who would lower his own shortage, unless he is the owner.
"""
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.pos.answers import short_shifts
from app.activities.general.modules.pos.models import Shift
from app.framework.questions import ask
from app.platform.tenancy.clock import local_date
from app.platform.tenancy.context import bound_tenant_id

ZERO = Decimal("0")
ANOTHER_CUSTOMER = "لو كانت من عميل تاني، اختار «الفلوس رجعت للعميل» من خزنة، وبعدها سجّلها على حساب العميل الصح في نفس الخزنة."
NOT_SHORT = f"الوردية دي اتقفلت من غير عجز، يعني الفلوس كانت في الدرج. {ANOTHER_CUSTOMER}"
NONE_LEFT = f"عجز الوردية دي اتصحّح كله بدفعة قبل دي، يعني الفلوس دي كانت في الدرج. {ANOTHER_CUSTOMER}"
NOT_COUNTED = "الوردية دي اتقفلت من غير ما حد يعدّ درجها. سجّل العدّ من شاشة الورديات، وبعدها الغي الدفعة من هنا."
HIS_OWN = "دي ورديتك إنت، وإلغاء الدفعة دي هيقلّل العجز اللي عليك. خلّي صاحب المحل أو حد تاني معاه صلاحية المالية يعملها من هنا."


@dataclass
class Effect:
    """What cancelling it does."""
    amount: Decimal
    shortage: Decimal  # what is left of it before this payment
    corrected_before: bool = False
    pay: dict | None = None  # what it changes in the cashier's pay (hr's services/shortages.would)
    refusal: str | None = None
    status: int = 409

    @property
    def corrected(self) -> Decimal:
        return min(self.shortage, self.amount)

    @property
    def out(self) -> dict:
        pay = self.pay or {}
        return {"shortage": self.shortage, "over": self.amount - self.corrected, "pays_back": pay.get("back", ZERO), "left": pay.get("by") == "expense",
                "asks_again": pay.get("asks_again", ZERO), "corrected_before": self.corrected_before, "refusal": self.refusal}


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
    # What of it salaries go by, which has too the cash that was in somebody's name (answers.py); the counting never had that.
    now = (await short_shifts(db, shift_ids=[shift.id]))[0]["short"]
    found.pay = await ask(db, "shift.shortage_changing", shift_id=shift.id, short=max(now - amount, ZERO))
    return found
