"""Posting rules for payroll and HR advances (ADR-014 D3, step 3). Employees are the lines' parties.

Payroll approved (source 'payroll', id: the approval's salaries expense, event 'approve'), one entry
for the month from its payroll entries, dated today, split per employee by `whole_salaries`:
- earned: what the days worked came to, less lateness and leaving early, plus overtime, extra days and
  bonuses. A day nobody worked (absence, unpaid leave, before joining or after leaving) is no salary, so
  it is neither an expense nor income;
- withheld = earned - net: what was earned and not paid out. Recovered = the advances in it (less what the
  month's pay couldn't cover and was carried to the next month as an open advance, `advances_carried`,
  HR-9); the rest is the deductions. Of these, what was deducted for a shift's shortage isn't income: its closing
  posted the whole shortage as a loss, and this much of it was got back.
What goes back to a cashier, as less of it was short, is that loss again and not a salary. A carried advance
stays in employee advances and is recovered by the month that deducts it.
    Dr salaries expense                       (earned, all employees, less what goes back)
    Dr cash shortage (the shift's branch)     (goes back for a shift's shortage)
    Cr salaries payable (party: employee)     (net)
    Cr employee advances (party: employee)    (advances recovered)
    Cr cash shortage (the shift's branch)     (deducted for a shift's shortage)
    Cr other income                           (the other deductions)
Reopening an approved, unpaid month: the reversing entry of the approval ('payroll.reopened'). One approved before the opening
entry has none, so what that entry carried of it is taken out: Dr salaries payable, Dr employee advances (owed again) / Cr opening
balance equity (event 'reopen').
Payroll paid (source 'payroll', id: the period, event 'pay'): Dr salaries payable (party: employee,
their net) / Cr the safe or wallet it was paid from.
HR advance (سلفة) paid out (source 'hr_advance', event 'pay'): Dr employee advances (party: employee) /
Cr the safe or wallet; cancelling it ('hr_advance.cancelled') reverses that entry, or for one given before the opening entry:
Dr the safe or wallet / Cr employee advances (event 'cancel'). Deductions (خصم) and bonuses (مكافأة) move no cash and post nothing
by themselves: they enter the ledger through payroll.
"""
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import opening_entry, role, source_account, tenant_of
from app.activities.general.modules.accounting.services.posting import cr, dr, find, post, reverse_source, today
from app.platform.tenancy.context import bound_tenant_id

CENT = Decimal("0.01")


def _d(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT)


def _uid(user_id):
    return uuid.UUID(str(user_id)) if user_id else None


async def _entries(db: AsyncSession, period_ids: Sequence) -> list:
    """The months' entries, each with what was `earned`. One calculated before the pay of the days worked was kept (`base_pay`)
    doesn't say what its lateness and absence came to: it counts from the full salary, and they are among what was withheld."""
    return (await db.execute(text("""
        SELECT period_id, employee_id, net_salary, deductions, bonus, advances, advances_carried,
               GREATEST(COALESCE(base_pay - COALESCE(lateness_deduction, 0), base_salary) + COALESCE(overtime_pay, 0) + COALESCE(bonus_payment, 0)
                        + COALESCE(bonus, 0) + GREATEST(COALESCE(drawer_variance, 0), 0), 0) AS earned
        FROM hr_payroll_entries WHERE tenant_id = :tid AND period_id = ANY(:p) ORDER BY period_id, employee_id
    """), {"tid": bound_tenant_id(), "p": list(period_ids)})).all()


async def _for_shortages(db: AsyncSession, period_ids: Sequence) -> dict:
    """What a month's pay counted of what was decided about shifts' shortages: (month, employee) → [(the shift's branch, amount)],
    below zero where it goes back to them. The approval wrote only what the pay covers (hr/services/shortages.py)."""
    counted: dict = {}
    for r in (await db.execute(text("""
        SELECT a.collected_in_period_id AS period_id, sh.employee_id, s.warehouse_id, sum(CASE WHEN sh.deducted > 0 THEN a.amount ELSE -a.amount END) AS amount
          FROM hr_shift_shortages sh JOIN hr_advances a ON a.id = sh.advance_id AND a.tenant_id = :tid JOIN shifts s ON s.id = sh.shift_id AND s.tenant_id = :tid
         WHERE sh.tenant_id = :tid AND a.collected_in_period_id = ANY(:p) AND a.status <> 'cancelled'
         GROUP BY 1, sh.employee_id, s.warehouse_id, sh.deducted > 0 ORDER BY 1, sh.employee_id, s.warehouse_id, sh.deducted > 0
    """), {"tid": bound_tenant_id(), "p": list(period_ids)})).all():
        counted.setdefault((r.period_id, r.employee_id), []).append((r.warehouse_id, _d(r.amount)))
    return counted


@dataclass
class Salary:
    """What one employee's month is to the profit. The expense is all that was earned, what wasn't paid out of it too."""
    period_id: uuid.UUID
    employee_id: uuid.UUID
    net: Decimal
    recovered: Decimal  # of advances
    other: Decimal  # the deductions that are for no shift: other income
    expense: Decimal
    shortages: list[tuple[uuid.UUID, Decimal]] = field(default_factory=list)  # (the shift's branch, off its shortage; below zero: back to them)


async def whole_salaries(db: AsyncSession, period_ids: Sequence) -> list[Salary]:
    """The salaries of these approved months, split once for the entry below and for the profit report of a shop without
    books (reporting/service.py), so the two can't differ."""
    if not period_ids:
        return []
    decided, out = await _for_shortages(db, period_ids), []
    for e in await _entries(db, period_ids):
        net = _d(e.net_salary)
        withheld = max(Decimal("0"), _d(e.earned) - net)
        recovered = min(_d(e.advances) - _d(e.advances_carried), withheld)
        s = Salary(e.period_id, e.employee_id, net, recovered, other=withheld - recovered, expense=net + withheld)
        taken, given = min(s.other, _d(e.deductions)), _d(e.bonus)  # never more than the entry itself deducts, or gives
        for branch, amount in decided.get((e.period_id, e.employee_id), []):
            got = max(min(amount, taken), -given)
            if got > 0:
                taken, s.other = taken - got, s.other - got
            else:
                given, s.expense = given + got, s.expense + got
            s.shortages.append((branch, got))
        out.append(s)
    return out


async def on_payroll_approved(db: AsyncSession, *, period_id, month, expense_id, user_id=None, **_) -> None:
    tid = tenant_of()
    salaries_payable = await role(db, tid, "salaries_payable")
    advances_account = await role(db, tid, "employee_advances")
    expense = total_other = Decimal("0")
    by_branch: dict = {}
    lines = []
    for s in await whole_salaries(db, [period_id]):
        party = {"party_type": "employee", "party_id": s.employee_id}
        expense, total_other = expense + s.expense, total_other + s.other
        for branch, got in s.shortages:
            by_branch[branch] = by_branch.get(branch, Decimal("0")) + got
        if s.net > 0:
            lines.append(cr(salaries_payable, s.net, **party))
        if s.recovered > 0:
            lines.append(cr(advances_account, s.recovered, **party))
    if expense <= 0 and not any(by_branch.values()):
        return
    if expense > 0:
        lines.insert(0, dr(await role(db, tid, "salaries_expense"), expense))
    for branch, got in by_branch.items():
        if got:
            lines.append((cr if got > 0 else dr)(await role(db, tid, "cash_shortage"), abs(got), warehouse_id=branch))
    if total_other > 0:
        lines.append(cr(await role(db, tid, "other_income"), total_other))
    await post(db, tid, "payroll", expense_id, "approve", today(), lines, memo=f"رواتب شهر {month}",
               user_id=_uid(user_id))


async def _begun_with(db: AsyncSession, tid, account_id) -> dict:
    """employee → what the books were begun with on this account (above zero: they owe it): by the opening entry, or by one
    written by hand where that left it out."""
    return dict((await db.execute(text("""
        SELECT l.party_id, SUM(l.debit - l.credit) FROM acc_lines l JOIN acc_entries e ON e.id = l.entry_id
         WHERE l.tenant_id = :tid AND l.account_id = :a AND e.source_type IN ('opening', 'manual') GROUP BY l.party_id
    """), {"tid": tid, "a": account_id})).tuples().all())


async def on_payroll_reopened(db: AsyncSession, *, period_id, month, expense_id, user_id=None, before_opening=False, **_) -> None:
    """`before_opening`: known to have been approved then, though it may have been approved again since (posting/later.py)."""
    tid, memo = tenant_of(), f"إعادة فتح رواتب شهر {month}"
    if await find(db, tid, "payroll", expense_id, "approve") is not None:
        await reverse_source(db, tid, "payroll", expense_id, "approve", user_id=_uid(user_id), memo=memo)
        return
    # Approved before the books opened: the opening entry carried its unpaid salaries, and left out the advances it had taken
    # back. The next approval posts both, so they go to what they were before this one.
    opened = await opening_entry(db, tid)
    if opened is None or not before_opening and not await db.scalar(text("SELECT approved_at IS NULL OR approved_at < :at FROM hr_payroll_periods WHERE tenant_id = :tid AND id = :p"),
                                             {"tid": tid, "p": period_id, "at": opened.created_at}):
        return
    payable = await role(db, tid, "salaries_payable")
    carried = await _begun_with(db, tid, payable)
    advances, lines = await role(db, tid, "employee_advances"), []
    for s in await whole_salaries(db, [period_id]):
        party = {"party_type": "employee", "party_id": s.employee_id}
        lines += [dr(payable, max(min(s.net, -carried.get(s.employee_id, Decimal("0"))), Decimal("0")), **party), dr(advances, max(s.recovered, Decimal("0")), **party)]
    if back := sum((x.debit for x in lines), Decimal("0")):
        await post(db, tid, "payroll", expense_id, "reopen", today(), [*lines, cr(await role(db, tid, "opening_equity"), back)], memo=memo, user_id=_uid(user_id))


async def on_payroll_paid(db: AsyncSession, *, period_id, month, safe_id=None, wallet_id=None, user_id=None, **_) -> None:
    tid = tenant_of()
    salaries_payable = await role(db, tid, "salaries_payable")
    lines, total = [], Decimal("0")
    for e in await _entries(db, [period_id]):
        net = _d(e.net_salary)
        if net > 0:
            total += net
            lines.append(dr(salaries_payable, net, party_type="employee", party_id=e.employee_id))
    if total <= 0:
        return
    lines.append(cr(await source_account(db, tid, safe_id=safe_id, wallet_id=wallet_id), total))
    await post(db, tid, "payroll", period_id, "pay", today(), lines, memo=f"صرف رواتب شهر {month}",
               user_id=_uid(user_id))


async def on_hr_advance_paid(db: AsyncSession, *, advance_id, employee_id, amount, safe_id=None, wallet_id=None,
                             note=None, user_id=None, **_) -> None:
    amount = _d(amount)
    if amount <= 0:
        return
    tid = tenant_of()
    await post(db, tid, "hr_advance", advance_id, "pay", today(),
               [dr(await role(db, tid, "employee_advances"), amount, party_type="employee", party_id=employee_id),
                cr(await source_account(db, tid, safe_id=safe_id, wallet_id=wallet_id), amount)],
               memo="سلفة موظف" + (f" — {note}" if note else ""), user_id=_uid(user_id))


async def on_hr_advance_cancelled(db: AsyncSession, *, advance_id, user_id=None, **_) -> None:
    tid, memo = tenant_of(), "إلغاء سلفة موظف"
    if await find(db, tid, "hr_advance", advance_id, "pay") is not None:
        await reverse_source(db, tid, "hr_advance", advance_id, "pay", user_id=_uid(user_id), memo=memo)
        return
    # Given before the books opened, so it has no entry: its money is back, and what the books began with of it is owed no more.
    opened = await opening_entry(db, tid)
    a = opened and (await db.execute(text("SELECT employee_id, amount, safe_id, wallet_id FROM hr_advances WHERE tenant_id = :tid AND id = :id AND created_at < :at"),
                                     {"tid": tid, "id": advance_id, "at": opened.created_at})).one_or_none()
    if not a:
        return
    amount, advances = _d(a.amount), await role(db, tid, "employee_advances")
    owed = min(amount, max((await _begun_with(db, tid, advances)).get(a.employee_id, Decimal("0")), Decimal("0")))
    await post(db, tid, "hr_advance", advance_id, "cancel", today(),
               [dr(await source_account(db, tid, safe_id=a.safe_id, wallet_id=a.wallet_id), amount),
                cr(advances, owed, party_type="employee", party_id=a.employee_id),
                cr(await role(db, tid, "opening_equity"), amount - owed)], memo=memo, user_id=_uid(user_id))
