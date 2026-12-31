"""Which branch each employee works in, by the day, and whose attendance a branch's manager records (ADR-025).

An employee is in one branch or in none; then only who reaches every branch sees their days. A move starts on a day, and the days
before it stay with the branch they were in: its manager still reads and corrects them, and they are in its report. An attendance day
names no branch, so each reading asks where the employee was on it. The salary counts the whole month, wherever they were.

Nobody who works in some branches only writes their own days: another manager of the branch does, or who reaches every one."""
import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from typing import NamedTuple

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Refusal
from app.platform.permissions.branches import Branches, called, every_branch, in_order, one_place, readable
from app.platform.printing import sheet
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

NOT_FOUND = "الموظف غير موجود"


class Move(NamedTuple):
    since: date | None  # None: from the start
    branch: uuid.UUID | None


def on_day(employee: str, day: str) -> str:
    """SQL: the branch `employee` was in on `day` (NULL: none). It asks for `:tid`."""
    return (f"(SELECT eb.warehouse_id FROM hr_employee_branches eb WHERE eb.tenant_id = :tid AND eb.employee_id = {employee}"
            f" AND (eb.from_day IS NULL OR eb.from_day <= {day}) ORDER BY eb.from_day DESC NULLS LAST LIMIT 1)")


async def moves(db: AsyncSession, employees: Iterable[uuid.UUID] | None = None) -> dict[uuid.UUID, list[Move]]:
    """Each employee's branches, the last first; one who never had any isn't there."""
    out = defaultdict(list)
    for r in (await db.execute(text("""
        SELECT employee_id, from_day, warehouse_id FROM hr_employee_branches
         WHERE tenant_id = :tid AND (CAST(:ids AS uuid[]) IS NULL OR employee_id = ANY(:ids)) ORDER BY from_day DESC NULLS LAST"""),
            {"tid": bound_tenant_id(), "ids": None if employees is None else list(employees)})).all():
        out[r.employee_id].append(Move(r.from_day, r.warehouse_id))
    return dict(out)


def branch_on(of: list[Move], day: date) -> uuid.UUID | None:
    return next((m.branch for m in of if m.since is None or m.since <= day), None)


async def limits(db: AsyncSession, user, branch: uuid.UUID | None = None) -> Branches:
    """The branches whose people's days `user` reads and writes; without a user (the system itself), every one."""
    return Branches(None) if user is None else await readable(db, user, branch)


async def must_record(db: AsyncSession, user, employee: dict, day: date) -> None:
    """`user` may write this employee's attendance of `day`. One who was never in their branches doesn't exist for them."""
    theirs = await limits(db, user)
    if theirs.everything:
        return
    of = (await moves(db, [employee["id"]])).get(employee["id"], [])
    if not theirs.cover(branch_on(of, day)):
        if not any(theirs.cover(m.branch) for m in of):
            raise HTTPException(404, NOT_FOUND)
        raise Refusal(403, f"{employee['name']} ماكانش في فروعك يوم {sheet.day(day, 'ar')}، فاليوم ده مش عندك.",
                      f"\u2068{employee['name']}\u2069 wasn't in your branches on {sheet.day(day, 'en')}, so that day isn't yours to record.", field="work_date")
    if employee["user_id"] == user.id:
        raise Refusal(403, "ده يومك إنت، فحد تاني اللي يعدّله.", "This day is yours, so someone else changes it.")


async def move(db: AsyncSession, employee_id: uuid.UUID, branch: uuid.UUID | None, since: date | None, user) -> dict | None:
    """The employee works in `branch` from `since` on, today when no day is given. Their first branch holds from the start: nobody
    else had their days. Naming the one they are in with another day corrects the day. What changed, for the log; None: nothing."""
    of = (await moves(db, [employee_id])).get(employee_id, [])
    now = of[0] if of else Move(None, None)
    if branch == now.branch and (since is None or since == now.since or len(of) < 2):
        return None
    names = await _names(db, {branch, now.branch})
    if branch and branch not in names:
        raise Refusal(404, "الفرع ده مابقاش موجود", "This branch is no longer there", field="branch_id")
    before = of[1:] if of and branch == now.branch else of
    since = (since or clock.today()) if before else None
    if before:
        before = [m for m in before if m.since is None or m.since < since]
    await db.execute(text("""DELETE FROM hr_employee_branches WHERE tenant_id = :tid AND employee_id = :e
                              AND (from_day IS NOT NULL OR NOT :keep) AND (from_day IS NULL OR from_day > COALESCE(:kept, DATE '-infinity'))"""),
                     {"tid": bound_tenant_id(), "e": employee_id, "keep": any(m.since is None for m in before), "kept": before[0].since if before else None})
    if branch != (before[0].branch if before else None):
        await db.execute(text("INSERT INTO hr_employee_branches (employee_id, warehouse_id, from_day, set_by) VALUES (:e, :w, :since, :by)"),
                         {"e": employee_id, "w": branch, "since": since, "by": getattr(user, "id", None)})
    return {"branch": {"from": names.get(now.branch), "to": names.get(branch)}, **({"branch_from": since} if since else {})}


async def _names(db: AsyncSession, branches: set) -> dict[uuid.UUID, str]:
    return dict((await db.execute(text("SELECT id, name FROM warehouses WHERE tenant_id = :tid AND id = ANY(:ids)"),
                                  {"tid": bound_tenant_id(), "ids": [b for b in branches if b]})).all())


async def said(db: AsyncSession, scope: Branches, lang: str) -> str:
    """The branches a report is of: «فرع المعادي وفرع المهندسين». Nothing for every one of them."""
    if scope.everything:
        return ""
    names = (await db.execute(text(f"SELECT w.name FROM warehouses w WHERE w.tenant_id = :tid AND w.id = ANY(:ids) ORDER BY {in_order()}"),
                              {"tid": bound_tenant_id(), "ids": list(scope.warehouses)})).scalars().all()
    return ", ".join(names) if lang == "en" else " و".join(called(n) for n in names)


async def choices(db: AsyncSession) -> list[dict]:
    """The branches an employee's form chooses from; none in a shop of one place, which is never asked."""
    if await one_place(db):
        return []
    return [dict(r) for r in (await db.execute(text(f"SELECT w.id, w.name FROM warehouses w WHERE w.tenant_id = :tid AND w.is_active ORDER BY {in_order()}"),
                                               {"tid": bound_tenant_id()})).mappings()]


async def now(db: AsyncSession, employees: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """For an employee's form: the branch they work in, from which day, and the one before it, where the earlier days stay."""
    of = await moves(db, employees)
    names = await _names(db, {m.branch for found in of.values() for m in found[:2]})
    out = {}
    for employee in employees:
        last, before, *_ = [*of.get(employee, []), Move(None, None), Move(None, None)]
        out[employee] = {"branch_id": last.branch, "branch_name": names.get(last.branch), "branch_from": last.since,
                         "branch_before": names.get(before.branch)}
    return out


async def without(db: AsyncSession) -> int:
    """How many working employees are in no branch, so that no branch's manager sees their days."""
    if await one_place(db):
        return 0
    return await db.scalar(text(f"SELECT count(*) FROM hr_employees e WHERE e.tenant_id = :tid AND e.is_active AND {on_day('e.id', ':today')} IS NULL"),
                           {"tid": bound_tenant_id(), "today": clock.today()})


async def people(db: AsyncSession, user, start: date, end: date, branch: uuid.UUID | None = None) -> list[dict]:
    """The working employees who were in these branches on any day from `start` until `end`, for the attendance page to choose from: who
    they are and their shift, and nothing of their pay. `own`: the user themself, whose days somebody else writes."""
    scope = await limits(db, user, branch)
    params = {"tid": bound_tenant_id(), "start": start, "end": end, "me": user.id, "limited": not every_branch(user)}
    then, since = scope.sql(on_day("e.id", ":start"), params), scope.sql("mv.warehouse_id", params)
    moved = f"""AND ({then.removeprefix(' AND ')} OR EXISTS (SELECT 1 FROM hr_employee_branches mv WHERE mv.tenant_id = :tid AND mv.employee_id = e.id
                     AND mv.from_day > :start AND mv.from_day < :end{since}))""" if then else ""
    rows = (await db.execute(text(f"""
        SELECT e.id, e.name, e.emp_code, e.position, e.shift_schedule, s.name AS shift_name, s.start_time AS shift_start, s.end_time AS shift_end,
               (:limited AND e.user_id = :me) IS TRUE AS own
          FROM hr_employees e LEFT JOIN hr_shifts s ON s.id = e.shift_id
         WHERE e.tenant_id = :tid AND e.is_active {moved}
         ORDER BY e.name, e.id"""), params)).mappings()
    return [dict(r) for r in rows]
