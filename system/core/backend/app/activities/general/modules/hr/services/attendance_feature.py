"""Whether the shop records attendance is the feature hr.attendance: one answer, given on the payroll page or with the
shop's other features (ADR-024). What it does to the months, which are said before it is saved (`turning`):

- Turned on: attendance counts from the first of a month, the next one when this one has started (`attendance_from`). The
  days before it were never recorded and would be absences. What is recorded until then is kept and shown, and pays nothing.
- Turned off: every month that isn't approved is paid whole.
- The first answer of a shop that never gave one turns nothing on: attendance counts there as it always did.

An approved month is never touched either way: it is read from its own entries.
"""
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.settings import counted
from app.activities.general.modules.hr.services.audit import audit
from app.activities.general.modules.hr.services.full_salary import MONTHS
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

ATTENDANCE, ADVANCES = "hr.attendance", "hr.advances"
COUNTS_FROM = "attendance_from"  # in hr_settings: "2027-02"
MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
STAYS = ("الشهور المعتمدة زي ما هي.", "Approved months stay as they are.")


def counts_from(today: date) -> str:
    """The month attendance counts from when it is turned on today."""
    if today.day == 1:
        return f"{today:%Y-%m}"
    return f"{today.year + today.month // 12}-{today.month % 12 + 1:02d}"


async def _keep(db: AsyncSession, key: str, value: str | None) -> None:
    if value is None:
        await db.execute(text("DELETE FROM hr_settings WHERE tenant_id = :t AND key = :k"), {"t": bound_tenant_id(), "k": key})
        return
    await db.execute(text("INSERT INTO hr_settings (key, value) VALUES (:k, :v) ON CONFLICT (tenant_id, key) DO UPDATE SET value = EXCLUDED.value"),
                     {"k": key, "v": value})


async def on_feature_turned(db: AsyncSession, *, name: str, on: bool, was: bool | None, user, **_) -> None:
    if name != ATTENDANCE:
        return
    start = counts_from(clock.now().date()) if on and was is False else None
    await _keep(db, COUNTS_FROM, start)
    # Read by the version before this one alone, if a release is taken back. Goes with the release after it.
    await _keep(db, "records_attendance", str(on))
    await audit(db, "update", "payroll_settings", None, user.id, "تعديل إعدادات الرواتب",
                {"records_attendance": {"from": was, "to": on}, **({COUNTS_FROM: {"from": None, "to": start}} if start else {})})


async def _not_approved(db: AsyncSession, now: str) -> list[str]:
    """The months before `now` that turning attendance off would pay whole: calculated or recorded, and not approved."""
    return list((await db.execute(text("""
        SELECT m FROM (
            SELECT p.month AS m FROM hr_payroll_periods p WHERE p.tenant_id = :t
               AND EXISTS (SELECT 1 FROM hr_payroll_entries e WHERE e.tenant_id = :t AND e.period_id = p.id)
            UNION SELECT to_char(a.work_date, 'YYYY-MM') FROM hr_attendance a WHERE a.tenant_id = :t) months
         WHERE m < :now AND NOT EXISTS (SELECT 1 FROM hr_payroll_periods p WHERE p.tenant_id = :t AND p.month = m AND p.status IN ('approved', 'paid'))
         ORDER BY m"""), {"t": bound_tenant_id(), "now": now})).scalars())


def _named(month: str, year: int) -> tuple[str, str]:
    at = int(month[5:]) - 1
    return (MONTHS[at], MONTHS_EN[at]) if int(month[:4]) == year else (f"{MONTHS[at]} {month[:4]}", f"{MONTHS_EN[at]} {month[:4]}")


async def turning(db: AsyncSession, records: bool | None) -> tuple[str, str] | None:
    """What changing the shop's answer now does to its months, in Arabic and English; None when it has none to change."""
    if records is None:
        return None
    today = clock.now().date()
    now = f"{today:%Y-%m}"
    if not records:
        ar, en = _named(start := counts_from(today), today.year)
        whole = ("", "") if start == now else (" الشهر ده بيتدفع كامل.", " This month is paid in full.")
        return f"الحضور هيبدأ يتحسب من 1 {ar}.{whole[0]}", f"Attendance counts from 1 {en}.{whole[1]}"
    status = await db.scalar(text("SELECT status FROM hr_payroll_periods WHERE tenant_id = :t AND month = :m"), {"t": bound_tenant_id(), "m": now})
    earlier = await _not_approved(db, now)
    if len(earlier) > 3:
        said = f"{counted(len(earlier), 'شهر', 'شهرين', 'شهور', 'شهر')} قبل كده لسه من غير اعتماد، وهيتدفعوا كاملين.", f"{len(earlier)} earlier months aren't approved yet, and will be paid in full."
    elif earlier:
        names = [_named(m, today.year) for m in earlier]
        said = (f"{' و'.join(n[0] for n in names)} لسه من غير اعتماد، {'وهيتدفع كامل' if len(names) == 1 else 'وهيتدفعوا كاملين'}.",
                f"{' and '.join(n[1] for n in names)} {'is' if len(names) == 1 else 'are'}n't approved yet, and will be paid in full.")
    else:
        said = "", ""
    this = ("المرتبات بتتدفع كاملة من الشهر الجاي.", "Salaries are paid in full from next month.") if status in ("approved", "paid") \
        else ("الشهر ده هيتدفع كامل.", "This month will be paid in full.")
    return " ".join(filter(None, (this[0], said[0], STAYS[0]))), " ".join(filter(None, (this[1], said[1], STAYS[1])))
