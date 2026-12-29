"""What changed since a month was calculated. Each entry keeps what it was calculated from: the salary, the
advances, deductions and bonuses, and a digest of the month's attendance. Submitting and approving compare
them with what is there now and refuse on any difference (`refuse_if_changed`), so an advance given after the
calculation can't leave the safe and be missing from the net. An approved month is paid as approved, whatever
changed since: the page only says what (`changed`), and the next month counts it."""
import hashlib
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError
from app.platform.tenancy.context import bound_tenant_id

MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")
KINDS = {"advance": "سلفة", "deduction": "خصم", "bonus": "مكافأة"}
# What the engine reads of a day; who edited it and why doesn't change the pay.
DAY = ("work_date", "check_in", "check_out", "status", "edited", "excuse_no_late", "excuse_no_early",
       "excuse_allow_overtime", "shift_override")
NAMED = 3


def _digest(days: list[dict] | None) -> str:
    return hashlib.md5("|".join(str(d[k]) for d in days or [] for k in DAY).encode(), usedforsecurity=False).hexdigest()


def calculated_from(salary, records: list[dict], days: list[dict] | None, by_attendance: bool) -> dict:
    """What an entry is calculated from, as it is kept on it (JSON)."""
    return {"salary": str(Decimal(str(salary or 0))), "attendance": _digest(days) if by_attendance else None,
            "records": [{"id": str(r["id"]), "kind": r["kind"], "amount": str(r["amount"]), "date": r["date"].isoformat(),
                         "note": r["note"]} for r in records]}


def total(source: dict | None, kind: str) -> Decimal:
    return sum((Decimal(r["amount"]) for r in (source or {}).get("records", ()) if r["kind"] == kind), Decimal("0"))


def _compare(entry: dict, now: dict) -> list[dict]:
    before, out = entry["calculated_from"], []
    salary = Decimal(before["salary"]) if before else entry["base_salary"]
    if salary != Decimal(now["salary"]):
        out.append({"what": "salary", "from": str(salary), "to": now["salary"]})
    if before is None:  # calculated before entries kept this: the advances' total is what can be compared
        if (entry["advances"] or 0) != total(now, "advance"):
            out.append({"what": "advances", "from": str(entry["advances"] or 0), "to": str(total(now, "advance"))})
        return out
    was, is_ = ({(r["id"], Decimal(r["amount"])): r for r in side["records"]} for side in (before, now))
    for change, here, there in (("added", is_, was), ("removed", was, is_)):
        out += [{"what": r["kind"], "change": change, "amount": r["amount"], "date": r["date"]} for k, r in here.items() if k not in there]
    if before["attendance"] and now["attendance"] and before["attendance"] != now["attendance"]:
        out.append({"what": "attendance"})
    return out


async def changed(db: AsyncSession, period: dict | None, month: str) -> list[dict]:
    """Of the month's entries, each employee something changed for after the calculation, and what."""
    return (await _changed(db, period, month))[0]


async def _changed(db: AsyncSession, period: dict | None, month: str) -> tuple[list[dict], dict]:
    """`changed`, with the records it compared (payroll.load_records)."""
    from app.activities.general.modules.hr.services import payroll

    if not period or not period.get("id") or period["status"] == "paid":
        return [], {}
    entries = (await db.execute(text("""
        SELECT pe.employee_id, pe.base_salary, pe.advances, pe.calculated_from, e.name, e.monthly_salary
        FROM hr_payroll_entries pe JOIN hr_employees e ON e.id = pe.employee_id
        WHERE pe.tenant_id = :tid AND pe.period_id = :p ORDER BY e.name
    """), {"tid": bound_tenant_id(), "p": period["id"]})).mappings().all()
    if not entries:
        return [], {}
    records = await payroll.load_records(db, month)
    by_attendance = any((e["calculated_from"] or {}).get("attendance") for e in entries)
    attendance = await payroll.load_attendance_by_employee(db, month) if by_attendance else {}
    out = []
    for e in entries:
        now = calculated_from(e["monthly_salary"], records.get(e["employee_id"], []), attendance.get(e["employee_id"]), by_attendance)
        if changes := _compare(dict(e), now):
            out.append({"employee_id": str(e["employee_id"]), "name": e["name"], "changes": changes})
    return out, records


def _say(c: dict) -> str:
    if c["what"] == "salary":
        return f"المرتب كان {Decimal(c['from']):,.2f} وبقى {Decimal(c['to']):,.2f}"
    if c["what"] == "attendance":
        return "الحضور"
    if c["what"] == "advances":
        return f"السلف كانت {Decimal(c['from']):,.2f} وبقت {Decimal(c['to']):,.2f}"
    day = f"{int(c['date'][8:10])} {MONTHS[int(c['date'][5:7]) - 1]}"
    return f"{KINDS[c['what']]} {Decimal(c['amount']):,.2f} بتاريخ {day}" + (" اتشالت" if c["change"] == "removed" else "")


async def refuse_if_changed(db: AsyncSession, period: dict, month: str) -> dict:
    """The records the month was compared by. An advance can be given while the caller decides, so it goes by these
    and doesn't read them again."""
    people, records = await _changed(db, period, month)
    if people:
        named = "، ".join(f"{p['name']} ({'، '.join(_say(c) for c in p['changes'])})" for p in people[:NAMED])
        more = f" و{len(people) - NAMED} كمان" if len(people) > NAMED else ""
        raise ConflictError(f"في حاجة اتغيرت بعد الحساب: {named}{more}. احسب تاني.")
    return records
