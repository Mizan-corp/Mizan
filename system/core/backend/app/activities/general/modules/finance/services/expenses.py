"""Expenses: approving one is the moment money leaves its wallet or safe; cancelling an approved
one puts the money back. An approved expense is never deleted (ADR-014 D4). Callers commit."""
import uuid
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessError, NotFoundError
from app.framework.events import notify
from app.activities.general.modules.finance.services import accounts, recurring, safes
from app.activities.general.modules.finance.services.periods import is_closed
from app.activities.general.modules.finance.services.wallets import record_wallet_tx
from app.platform.audit.service import log as audit_log
from app.platform.permissions.branches import must_change
from app.platform.printing.sheet import AR_MONTHS
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

NOT_FOUND = "المصروف غير موجود"
OWED = "المصروف ده حق {name} من تصحيح دفعة، فمبلغه وبياناته ما بتتغيّرش. تقدر تكتب ملاحظات بس"
SOURCE_REQUIRED = "حدد الخزنة أو المحفظة التي يُصرف منها المصروف قبل اعتماده"
PAYROLL_MANAGED = "مصروف الرواتب يُدار من شاشة الرواتب"
FINAL_STATUSES = ("approved", "cancelled")
# What a decision may leave: approving or rejecting only a draft. A rejected expense is closed (it
# can be deleted, or entered again as a new draft); approving it later would pay what was refused.
DECIDABLE = ("draft",)


RECURRENCE_FIELDS = ("is_recurring", "recurring_interval", "recurring_end_date")


async def in_reach(db: AsyncSession, user, branch) -> None:
    """The expense is of a branch the user works in: another branch's, or the company's, is one that isn't there."""
    await must_change(db, user, branch, missing=NOT_FOUND, what="المصروف ده")


class MonthClosed(BusinessError):
    """A draft dated in a closed month: it can be recorded as of today instead (the answer's `can_date_today`)."""


def recurrence(current, changes: dict) -> dict:
    """The recurrence fields an edit leaves, checked as on create: a recurring expense has an
    interval (monthly by default), one that stops recurring keeps none, and the series doesn't end
    before the expense's date. `current` is the stored row."""
    if not any(k in changes for k in (*RECURRENCE_FIELDS, "date")):
        return {}
    recurring = changes.get("is_recurring", current.is_recurring)
    if not recurring:
        return {"is_recurring": False, "recurring_interval": None, "recurring_end_date": None} \
            if any(k in changes for k in RECURRENCE_FIELDS) else {}
    interval = changes.get("recurring_interval") or current.recurring_interval or "monthly"
    end = changes["recurring_end_date"] if "recurring_end_date" in changes else current.recurring_end_date
    if end and end < changes.get("date", current.date):
        raise HTTPException(400, "تاريخ انتهاء التكرار قبل تاريخ المصروف")
    return {"is_recurring": True, "recurring_interval": interval, "recurring_end_date": end}


async def check_tax(db: AsyncSession, amount, tax) -> Decimal:
    """An expense's input VAT (ADR-014 D6): optional, only in a VAT-registered workspace, and less
    than the amount it is part of."""
    tax = Decimal(str(tax or 0))
    if not tax:
        return Decimal("0")
    from app.platform.settings.vat import vat_settings

    if not (await vat_settings(db)).registered:
        raise HTTPException(400, "المنشأة غير مسجلة في ضريبة القيمة المضافة: لا تُسجَّل ضريبة على المصروف")
    if tax >= Decimal(str(amount or 0)):
        raise HTTPException(400, "ضريبة المصروف يجب أن تكون أقل من مبلغه (المبلغ شامل الضريبة)")
    return tax.quantize(Decimal("0.01"))


async def record(db: AsyncSession, user, action: str, expense, changes: dict | None = None, reason: str | None = None) -> None:
    """The audit row of what was done to an expense (a stored row), in its branch; the caller commits."""
    await audit_log(db, "expense", action, user.id, user.full_name, expense["id"],
                    {"amount": str(expense["amount"]), "description": expense["description"], **(changes or {})},
                    reason, branch_id=expense["warehouse_id"])


async def owe(db: AsyncSession, user, *, correction_id: uuid.UUID, owed_to: str, amount: Decimal, description: str,
              warehouse_id: uuid.UUID | None) -> uuid.UUID:
    """The draft of what a correction owes someone who left: nothing leaves a safe until it is approved, when he is handed it."""
    row = (await db.execute(text("""
        INSERT INTO expenses (warehouse_id, amount, tax_amount, description, date, created_by, status, is_recurring, correction_id, owed_to)
        VALUES (:wh, :amount, 0, :description, :on, :by, 'draft', false, :correction, :to) RETURNING *
    """), {"wh": warehouse_id, "amount": amount, "description": description, "on": clock.today(), "by": user.id,
           "correction": correction_id, "to": owed_to})).mappings().one()
    await record(db, user, "create", row)
    return row["id"]


async def decide(db: AsyncSession, expense_id: uuid.UUID, approved: bool, notes: str | None, user, *,
                 safe_id: uuid.UUID | None = None, wallet_id: uuid.UUID | None = None, date_today: bool = False) -> dict:
    """Approve (and pay) or reject an expense, in one transaction.

    Only a draft is decided. An approved expense is final: approving or rejecting it again would pay
    twice or leave the money spent on a rejected expense; a rejected one is closed too. Approving needs the money's source: a wallet, or a safe
    (a bank account is a safe of type bank); the source can be given here if the draft lacks it.
    A draft of a closed month is refused, or with `date_today` recorded as of today, its own date kept in the notes.
    """
    current = (await db.execute(text("SELECT * FROM expenses WHERE id = :id FOR UPDATE"), {"id": expense_id})).mappings().first()
    if current is None:
        raise NotFoundError(NOT_FOUND)
    await in_reach(db, user, current["warehouse_id"])
    if current["status"] == "approved":
        raise HTTPException(409, "المصروف معتمد بالفعل وتم صرفه")
    if current["status"] == "cancelled":
        raise HTTPException(409, "المصروف ملغى")
    if current["status"] == "rejected":
        raise HTTPException(409, "المصروف مرفوض. سجّله من جديد كمسودة إن أردت اعتماده")
    if current["status"] not in DECIDABLE:
        raise HTTPException(409, "لا يمكن اتخاذ قرار في هذا المصروف")

    if not approved:
        row = (await db.execute(text("""
            UPDATE expenses SET status = 'rejected', approved_by = :by, approved_at = now(), notes = COALESCE(:notes, notes)
            WHERE id = :id RETURNING *
        """), {"by": user.id, "notes": notes, "id": expense_id})).mappings().first()
        await record(db, user, "reject", row, reason=notes)
        return dict(row)

    method = current["payment_method"]
    safe_id = safe_id or current["safe_id"]
    wallet_id = wallet_id or current["wallet_id"]
    if wallet_id and (method == "wallet" or not safe_id):
        method, safe_id = "wallet", None
    elif safe_id:
        wallet_id = None
        if method in (None, "", "wallet"):
            method = "cash"
    else:
        raise HTTPException(400, SOURCE_REQUIRED)
    await accounts.must_run(db, user, safe_id, wallet_id)

    on, notes = current["date"], current["notes"] if notes is None else notes
    if await is_closed(db, bound_tenant_id(), on):
        if not date_today:
            raise MonthClosed(f"المصروف «{current['description'] or ''}» من شهر {on:%Y-%m}، وهو مغلق، فمش هيتعتمد بتاريخه. "
                              "سجّله بتاريخ النهارده، وتاريخه الأصلي هيفضل مكتوب في الملاحظات.")
        await recurring.keep_series(db, expense_id)
        notes = " · ".join(filter(None, (notes, f"تاريخه الأصلي {on.day} {AR_MONTHS[on.month - 1]} {on.year}")))
        on = clock.today()

    row = (await db.execute(text("""
        UPDATE expenses SET status = 'approved', approved_by = :by, approved_at = now(), notes = :notes, date = :on,
            payment_method = :method, safe_id = :sid, wallet_id = :wid
        WHERE id = :id RETURNING *
    """), {"by": user.id, "notes": notes, "on": on, "id": expense_id, "method": method, "sid": safe_id, "wid": wallet_id})).mappings().first()

    amount = Decimal(str(row["amount"]))
    note = row["description"] or "مصروف"
    if wallet_id:
        await record_wallet_tx(db, wallet_id, -amount, "expense", expense_id, note, user.id)
        source = {"wallet": await db.scalar(text("SELECT name FROM payment_wallets WHERE id = :id"), {"id": wallet_id})}
    else:
        source = {"safe": await db.scalar(text("SELECT name FROM safes WHERE id = :id"), {"id": safe_id})}
        await safes.pay_expense(db, safe_id, amount, note, user.id, expense_id,
                                allow_overdraft=not await safes.strict_balance(db))
    await notify("expense.approved", db, expense=dict(row), user_id=user.id)
    await record(db, user, "approve", row, source, notes)
    return dict(row)


async def cancel(db: AsyncSession, expense_id: uuid.UUID, reason: str | None, user) -> dict:
    """Cancel an approved expense: the money it took goes back to the same safe or wallet, and the
    expense stays on record as cancelled, with who cancelled it and when. Not one of a closed month.
    What a correction owes someone is still his: a new draft of it waits."""
    row = (await db.execute(text("SELECT * FROM expenses WHERE id = :id FOR UPDATE"), {"id": expense_id})).mappings().first()
    if row is None:
        raise NotFoundError(NOT_FOUND)
    await in_reach(db, user, row["warehouse_id"])
    if row["status"] == "cancelled":
        raise HTTPException(409, "المصروف ملغى بالفعل")
    if row["status"] != "approved":
        raise HTTPException(409, "لا يُلغى إلا مصروف معتمد. المسودة أو المرفوض يمكن حذفه")
    if row["payment_method"] == "payroll" or (row["notes"] or "").startswith("HR payroll month"):
        raise HTTPException(409, PAYROLL_MANAGED)
    if await is_closed(db, bound_tenant_id(), row["date"]):  # cancelling would take it out of that month's reports
        raise BusinessError(f"المصروف «{row['description'] or ''}» من شهر {row['date']:%Y-%m}، وهو مغلق، فمش هيتلغي. "
                            "لو فلوسه رجعت، سجّلها إيراد من الوردية، وهتتسجل بتاريخ النهارده.")

    note = f"إلغاء مصروف: {row['description'] or ''}".strip()
    wallet_moves = (await db.execute(text(
        "SELECT wallet_id, amount FROM wallet_transactions "
        "WHERE tenant_id = :tid AND ref_id = :id AND tx_type = 'expense'"
    ), {"tid": bound_tenant_id(), "id": expense_id})).all()
    for wallet_id, amount in wallet_moves:
        await record_wallet_tx(db, wallet_id, -Decimal(str(amount)), "expense_reversed", expense_id, note, user.id)

    safe_moves = (await db.execute(text(
        "SELECT safe_id, amount FROM safe_transactions "
        "WHERE tenant_id = :tid AND ref_type = 'expense' AND ref_id = :id AND tx_type = 'withdraw'"
    ), {"tid": bound_tenant_id(), "id": expense_id})).all()
    if not wallet_moves and not safe_moves and row["payment_method"] == "safe" and row["safe_id"]:
        # Approved before safe movements carried their document (v81): the safe paid the amount.
        safe_moves = [(row["safe_id"], row["amount"])]
    for safe_id, amount in safe_moves:
        await safes._lock_safe(db, safe_id)
        await safes._post(db, safe_id, "deposit", Decimal(str(amount)), note, user.id, "expense_cancel", expense_id)

    updated = (await db.execute(text("""
        UPDATE expenses SET status = 'cancelled', cancelled_at = now(), cancelled_by = :by, cancel_reason = :reason
        WHERE id = :id RETURNING *
    """), {"by": user.id, "reason": reason, "id": expense_id})).mappings().first()
    await notify("expense.cancelled", db, expense=dict(updated), user_id=user.id)
    await record(db, user, "cancel", updated, reason=reason)
    if updated["correction_id"]:
        await owe(db, user, **{k: updated[k] for k in ("correction_id", "owed_to", "amount", "description", "warehouse_id")})
    return dict(updated)
