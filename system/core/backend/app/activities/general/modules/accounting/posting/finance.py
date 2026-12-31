"""Posting rules for expenses, safes and wallets (ADR-014 D3).

Expense approved (source 'expense', event 'approve'), dated the expense's date (today if later):
    Dr the category's expense account, else other expenses (the amount less its tax_amount), Dr VAT
    input (the expense's tax_amount, ADR-014 D6) / Cr the safe or wallet it was paid from
    what the correction of a shift's shortage owes its cashier who left (correction_id): Dr cash shortage, which the
    correction credited, so the two leave the profit as if the payment had never been entered
Expense cancelled: the reversing entry of the approval.

Safe and wallet movements made by hand (source 'safe_movement' / 'wallet_movement'). Movements
that belong to a document (a sale, an expense, a customer receipt…) are posted with the document,
never here, so nothing is posted twice:
    deposit into a safe for a shift (shift_id given):  Dr safe / Cr that branch's drawer; a safe is also somebody who took the
                                                        cash by name
    other deposit into a safe:                          Dr safe / Cr the owner's current account, or
                                                        other income when it was entered as income
    withdrawal from a safe:                             Dr the owner's current account / Cr safe
    from a safe, or who holds the cash, to another:     Dr safe / Cr safe
    what somebody was said to hold, settled:            Dr the branch's drawer, or cash shortage / Cr their account
    wallet → safe transfer:                             Dr safe / Cr wallet
    wallet balance reset to zero:                       Dr other expenses / Cr wallet (or the opposite)
"""
from datetime import date
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import drawer_account, role, shift_warehouse, tenant_of, undo
from app.activities.general.modules.accounting.services import chart
from app.activities.general.modules.accounting.services.posting import cr, dr, post, today


def _is_payroll(expense: dict) -> bool:
    return expense.get("payment_method") == "payroll" or (expense.get("notes") or "").startswith("HR payroll month")


async def _expense_lines(db: AsyncSession, tid, expense: dict) -> list:
    amount = Decimal(str(expense["amount"] or 0))
    if amount <= 0 or _is_payroll(expense):  # payroll is posted with payroll (ADR-014 D12 step 3)
        return []
    if expense.get("wallet_id"):
        money = await chart.money_account(db, tid, "wallet", expense["wallet_id"])
    else:
        money = await chart.money_account(db, tid, "safe", expense["safe_id"])
    account = await (role(db, tid, "cash_shortage") if expense.get("correction_id")
                     else chart.category_account(db, tid, expense.get("category_id"), "expense"))
    # Input VAT on the expense's invoice (ADR-014 D6): the category gets the amount without it.
    tax = min(Decimal(str(expense.get("tax_amount") or 0)), amount)
    lines = [dr(account, amount - tax), cr(money, amount)]
    if tax > 0:
        lines.append(dr(await role(db, tid, "vat_input"), tax))
    return lines


async def on_expense_approved(db: AsyncSession, *, expense: dict, user_id=None, **_) -> None:
    tid = tenant_of(expense)
    on = expense.get("date") or today()
    if isinstance(on, date) and on > today():
        on = today()
    await post(db, tid, "expense", expense["id"], "approve", on, await _expense_lines(db, tid, expense),
               memo=f"مصروف: {expense.get('description') or ''}".strip(), warehouse_id=expense.get("warehouse_id"),
               user_id=user_id)


async def on_expense_cancelled(db: AsyncSession, *, expense: dict, user_id=None, **_) -> None:
    tid = tenant_of(expense)
    await undo(db, tid, "expense", expense["id"], "approve", made_at=expense.get("approved_at") or expense.get("created_at"), lines=lambda _bank: _expense_lines(db, tid, expense),
               memo=f"إلغاء مصروف: {expense.get('description') or ''}".strip(), warehouse_id=expense.get("warehouse_id"), user_id=user_id)


async def on_safe_deposited(db: AsyncSession, *, movement_id, safe_id, amount, shift_id=None, income=False, note=None,
                            user_id=None, **_) -> None:
    tid = tenant_of()
    amount = Decimal(str(amount))
    safe = await chart.money_account(db, tid, "safe", safe_id)
    wh = await shift_warehouse(db, shift_id)
    if shift_id:
        source, memo = await drawer_account(db, tid, wh), "إيداع نقدية وردية في الخزنة"
    elif income:
        source, memo = await role(db, tid, "other_income"), "إيراد آخر في الخزنة"
    else:
        source, memo = await role(db, tid, "owner_current"), "إيداع في الخزنة"
    await post(db, tid, "safe_movement", movement_id, "deposit", today(), [dr(safe, amount), cr(source, amount)],
               memo=memo + (f" — {note}" if note else ""), warehouse_id=wh, user_id=user_id)


async def on_safe_withdrawn(db: AsyncSession, *, movement_id, safe_id, amount, note=None, user_id=None, **_) -> None:
    tid = tenant_of()
    amount = Decimal(str(amount))
    safe = await chart.money_account(db, tid, "safe", safe_id)
    await post(db, tid, "safe_movement", movement_id, "withdraw", today(),
               [dr(await role(db, tid, "owner_current"), amount), cr(safe, amount)],
               memo="سحب من الخزنة" + (f" — {note}" if note else ""), user_id=user_id)


async def on_safe_moved(db: AsyncSession, *, movement_id, from_safe_id, safe_id, amount, note=None, user_id=None, **_) -> None:
    tid, amount = tenant_of(), Decimal(str(amount))
    await post(db, tid, "safe_movement", movement_id, "move", today(),
               [dr(await chart.money_account(db, tid, "safe", safe_id), amount), cr(await chart.money_account(db, tid, "safe", from_safe_id), amount)],
               memo="نقل بين الخزن" + (f" — {note}" if note else ""), user_id=user_id)


async def on_held_settled(db: AsyncSession, *, movement_id, safe_id, amount, to, shift, name, user_id=None, **_) -> None:
    tid, amount = tenant_of(shift), Decimal(str(amount))
    goes = await (drawer_account(db, tid, shift.warehouse_id) if to == "drawer" else role(db, tid, "cash_shortage"))
    await post(db, tid, "safe_movement", movement_id, f"held_{to}", today(), [dr(goes, amount), cr(await chart.money_account(db, tid, "safe", safe_id), amount)],
               memo=("رجعت للدرج: " if to == "drawer" else "عجز على الوردية: ") + f"نقدية كانت مكتوبة مع {name}", warehouse_id=shift.warehouse_id, user_id=user_id)


async def on_wallet_to_safe(db: AsyncSession, *, movement_id, wallet_id, safe_id, amount, note=None,
                            user_id=None, **_) -> None:
    tid = tenant_of()
    amount = Decimal(str(amount))
    safe = await chart.money_account(db, tid, "safe", safe_id)
    wallet = await chart.money_account(db, tid, "wallet", wallet_id)
    await post(db, tid, "wallet_movement", movement_id, "transfer", today(), [dr(safe, amount), cr(wallet, amount)],
               memo="تحويل من المحفظة إلى الخزنة" + (f" — {note}" if note else ""), user_id=user_id)


async def on_wallet_reset(db: AsyncSession, *, movement_id, wallet_id, old_balance, user_id=None, **_) -> None:
    tid = tenant_of()
    old = Decimal(str(old_balance or 0))
    if not old:
        return
    wallet = await chart.money_account(db, tid, "wallet", wallet_id)
    if old > 0:
        lines = [dr(await role(db, tid, "other_expenses"), old), cr(wallet, old)]
    else:
        lines = [dr(wallet, -old), cr(await role(db, tid, "other_income"), -old)]
    await post(db, tid, "wallet_movement", movement_id, "reset", today(), lines, memo="تصفير رصيد المحفظة", user_id=user_id)
