"""HR's reports on A4, in the payslip's look (slip.py) from the shared parts of a document (platform/printing/sheet.py): the
month's payroll, one employee's salary in detail, and the month's attendance.

What is paid is printed as it was stored, never worked out again. A row of the payroll always adds up to its net, and how
a line was worked out («184 ساعة × 28.8462») is printed only when it comes to the stored amount."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from itertools import groupby

from app.activities.general.modules.hr.services import full_salary, slip
from app.activities.general.modules.hr.services.day_notes import NO_REASON, missed_punch, note_of, status_word
from app.activities.general.modules.hr.services.slip import cents, days_of, hours_of, minutes_of, month_name
from app.activities.general.modules.hr.services.shift_words import AR_WEEKDAYS, EN_WEEKDAYS
from app.platform.printing import sheet
from app.platform.printing.amount_words import in_words
from app.platform.printing.sheet import Html, Shop, amount, h, quantity, text

WORDS = {
    "ar": {"payroll": "تقرير المرتبات", "detailed": "تقرير المرتب بالتفصيل", "attendance": "تقرير الحضور",
           "people": "عدد الموظفين", "all_net": "صافي المرتبات", "all": "الإجمالي", "none_paid": "مفيش مرتبات في الشهر ده.",
           "without": "المرتبات محسوبة من غير حضور.", "one_without": "من غير حضور", "name": "الموظف", "monthly": "المرتب الشهري", "base": "المستحق",
           "overtime": "إضافي", "extra_days": "أيام زيادة", "bonus": "مكافآت", "drawer": "فرق الدرج", "late": "تأخير", "deduction": "خصومات",
           "advance": "سلف", "other": "فروق", "net": "الصافي", "carried": "باقي السلف {amount} بيتخصم الشهر الجاي",
           "lateness": "تأخير {time}", "early": "انصراف بدري {time}", "missing": "بصمة ناقصة {time}", "over": "إضافي {time}",
           "month_days": "أيام الشغل في الشهر", "shift": "ساعات الوردية", "month_hours": "ساعات الشهر", "hour": "أجر الساعة", "day_pay": "أجر اليوم",
           "late_rule": "خصم التأخير", "no_rule": "مفيش", "ignored": "مش بيتحسب عليه", "days": "أيام الشهر", "at_hour": "الساعة بـ {rate}", "at_day": "اليوم بـ {rate}",
           "not_taken": "ما اتخصمتش", "no_shift": "مالوش وردية متحددة، فكل يوم حضور بيوم كامل.",
           "day": "اليوم", "in": "الحضور", "out": "الانصراف", "hours": "الساعات", "early_col": "انصراف بدري", "note": "ملاحظات",
           "all_hours": "إجمالي الساعات", "by_hand": "يدوي", "day_off": "عطلة أسبوعية", "min": "{n} د", "hr": "{n} س",
           "half": "بصمة ناقصة في {days}", "on_days_off": "{days} شغل في الإجازة الأسبوعية", "none_attended": "مفيش حضور متسجل في الشهر ده."},
    "en": {"payroll": "Payroll report", "detailed": "Detailed salary report", "attendance": "Attendance report",
           "people": "Employees", "all_net": "Total net pay", "all": "Total", "none_paid": "No salaries in this month.",
           "without": "The salaries are paid without attendance.", "one_without": "Without attendance", "name": "Employee", "monthly": "Monthly salary", "base": "Earned",
           "overtime": "Overtime", "extra_days": "Extra days", "bonus": "Bonuses", "drawer": "Drawer", "late": "Lateness", "deduction": "Deductions",
           "advance": "Advances", "other": "Differences", "net": "Net pay", "carried": "The rest of the advances, {amount}, is deducted next month",
           "lateness": "late {time}", "early": "left early {time}", "missing": "missed punch {time}", "over": "overtime {time}",
           "month_days": "Working days in the month", "shift": "Hours in a shift", "month_hours": "Hours in the month", "hour": "Pay for an hour", "day_pay": "Pay for a day",
           "late_rule": "Lateness deduction", "no_rule": "None", "ignored": "Not counted for them", "days": "The month's days", "at_hour": "{rate} an hour", "at_day": "{rate} a day",
           "not_taken": "not deducted", "no_shift": "No shift is set for them, so a day attended is a whole day.",
           "day": "Day", "in": "In", "out": "Out", "hours": "Hours", "early_col": "Left early", "note": "Notes",
           "all_hours": "Total hours", "by_hand": "By hand", "day_off": "Weekly day off", "min": "{n} min", "hr": "{n} h",
           "half": "a missed punch on {days}", "on_days_off": "{days} worked on the weekly day off", "none_attended": "No attendance is recorded in this month."},
}
# A long title goes under a shop's name that leaves it no room.
_CSS = """<style>.top{flex-wrap:wrap;row-gap:3mm}.brand{flex:1 1 auto;margin-END:8mm}.brand p{width:0;min-width:100%}.doc{margin-START:auto}.doc h1{font-size:24pt}.month{font-size:14pt;color:#111}.none{padding:4mm 0;color:#4d4d4d}.said{margin-top:4mm;color:#4d4d4d;font-size:9.5pt}
.sheet .roll>*>tr>td.n,.sheet .roll>*>tr>th.n{padding-START:3mm}.roll td.n{font-size:var(--n)}.roll th.n{font-size:min(9pt,var(--n))}.roll .ix{min-width:6mm}.roll .nm{min-width:62mm}.roll.many .nm{min-width:46mm}.roll.many th{white-space:normal;vertical-align:bottom}.roll .nm small{color:#4d4d4d}.roll .nm b+small{display:inline;margin-START:2mm}.roll .net{font-weight:700}.roll .muted{color:#4d4d4d}
.roll .all td{border-top:.45mm solid #111;border-bottom:.45mm solid #111;font-weight:700}.roll .all small{font-weight:400}.roll .all .net{color:SHOP;font-size:calc(1.2*var(--n))}
.facts{display:flex;justify-content:space-between;border:solid #c9c9c9;border-width:.2mm 0;padding:2.5mm 0;margin-bottom:7mm}
.facts span{display:block;font-size:9pt;color:#4d4d4d}.facts b{font-weight:600}
h2{font-size:13.5pt;font-weight:700;margin-bottom:4mm;break-before:page;break-after:avoid}
.sheet .days>*>tr>td{padding-top:.9mm;padding-bottom:.9mm;font-size:9.5pt;line-height:1.45}.days .d{white-space:nowrap;width:37mm}.days .t{width:19mm;font-weight:400;white-space:nowrap;text-align:START}
.sheet .days>*>tr>td.n,.sheet .days>*>tr>th.n{padding-START:4mm;width:1%}.days .nt{padding-START:7mm;overflow-wrap:anywhere;width:auto}.days .off td{color:#6b6b6b}
.sheet .days>*>.who>td{padding:5mm 0 1.2mm;border-bottom:.3mm solid #111;font-size:10.5pt}.days .who b{font-weight:700}.sheet .days>tbody:first-of-type>.who>td{padding-top:2.5mm}
.days .who p{display:flex;justify-content:space-between;align-items:baseline}.days .who span{color:#4d4d4d;font-size:9.5pt}</style>"""


@dataclass(frozen=True)
class Basis:
    """What a month was priced by."""
    days: int  # working days in a month
    minutes: int  # of the shift, 0 without one
    rate: Decimal  # an hour's pay
    by_day: bool  # no shift: a day attended is a whole day
    lateness: Decimal | None  # how many times a late minute is deducted; None without the rule
    ignored: bool  # their lateness isn't counted


def _heading(shop: Shop, title: str, month: str, said: str = "", void: str = "") -> Html:
    return sheet.heading(shop, title, under=(Html(f'<b class="month">{h(month_name(month, shop.lang))}</b>'), said), void=void)


def _money(shop: Shop, value) -> Html:
    return Html(f"{amount(value)} <small>{h(sheet.currency(shop))}</small>")


def _line(*parts) -> str:
    return "\u00a0· ".join(text(x) for x in parts if x)  # a line never starts with the dot


# ── The month's payroll ───────────────────────────────────────────────────────

_PARTS = ("overtime", "extra_days", "bonus", "drawer", "late", "deduction", "advance", "other")
_COUNTED = ("lateness_minutes", "early_leave_minutes", "missing_scan_minutes", "overtime_hours")


def _parts(pay: dict) -> dict[str, Decimal]:
    """What makes the net, each with its sign. `other`: what isn't in the rest, a month from before all its figures were
    kept or a pay that couldn't cover what was taken off it."""
    earned = pay["base_pay"] if pay.get("base_pay") is not None else pay["base_salary"]
    parts = {"base": cents(earned), "overtime": cents(pay["overtime_pay"]), "extra_days": cents(pay["bonus_payment"]), "bonus": cents(pay["bonus"]),
             "drawer": cents(pay.get("drawer_variance")), "late": -cents(pay["lateness_deduction"]), "deduction": -cents(pay["deductions"]),
             "advance": cents(pay.get("advances_carried")) - cents(pay["advances"])}
    return {**parts, "other": cents(pay["net_salary"]) - sum(parts.values())}


def _counted(pays: list[dict], lang: str) -> list[str]:
    """What the attendance came to, in words: of one, or of everybody together."""
    w, n = WORDS[lang], {k: sum((Decimal(str(pay[k] or 0)) for pay in pays), Decimal(0)) for k in _COUNTED}
    said = slip.days_said([slip.day_counts(pay) for pay in pays], lang)
    said += [w[word].format(time=minutes_of(int(n[key]), lang)) for word, key in
             (("lateness", "lateness_minutes"), ("early", "early_leave_minutes"), ("missing", "missing_scan_minutes")) if n[key]]
    return said + ([w["over"].format(time=hours_of(n["overtime_hours"], lang))] if n["overtime_hours"] else [])


def _fitted(columns: list[tuple[str, list[Decimal]]], last: str, net: Decimal) -> tuple[bool, float]:
    """Whether the figures leave a narrow place for the names, and the points they are written in: the net must never run off
    the page, however many columns there are and however large the sums under them."""
    def of(title: str, figure: Decimal, em: float) -> float:  # millimetres at 9.5 points, from the digits and the title's longest word
        return max(em * sum(1 if x.isdigit() or x == "-" else 0.45 for x in f"{figure:,.2f}"), 1.8 * max(map(len, title.split())))

    wide = sum(of(title, sum(values, Decimal(0)), 2.15) for title, values in columns) + of(last, net, 2.6)
    room = 261 - 3 * (len(columns) + 1)  # A4 on its side, less the numbers' column and the space before each figure
    return wide > room - 62, round(min(9.5, 9.5 * (room - 46) / wide), 1)


def payroll(shop: Shop, month: str, rows: list[tuple[dict, dict]], *, approved=None, paid=None) -> str:
    """`rows`: each employee with their entry, or the engine's result for a month not calculated yet."""
    lang, w = shop.lang, WORDS[shop.lang]
    said = slip.said_of(approved, paid, lang)
    parts = [_parts(pay) for _, pay in rows]
    whole = [full_salary.worked(pay.get("daily_breakdown")) for _, pay in rows]
    monthly = [cents(pay["base_salary"]) for _, pay in rows]
    keys = [k for k in ("base", *_PARTS) if any(p[k] for p in parts) and (k != "base" or any(p[k] != m for p, m in zip(parts, monthly, strict=True)))]
    net = sum((cents(pay["net_salary"]) for _, pay in rows), Decimal(0))

    def cells(salary: Decimal, figures: dict, total: Decimal) -> str:
        return (f'<td class="n muted">{amount(salary)}</td>' + "".join(f'<td class="n">{amount(figures[k]) if figures[k] else ""}</td>' for k in keys)
                + f'<td class="n net">{amount(total)}</td>')

    def under(employee: dict, pay: dict, p: dict, full: dict | None) -> str:
        if full:
            how = [w["one_without"] if not all(whole) else "", full_salary.words(full, lang) if full["days"] < full["of"] else ""]
        else:
            how = _counted([pay], lang)
        slips = slip.WORDS[lang]
        why = [slips["uncovered" if p["other"] > 0 and not cents(pay["net_salary"]) else "rest"]] if p["other"] else []
        if cents(pay.get("advances_carried")):
            why.append(w["carried"].format(amount=f"{cents(pay['advances_carried']):,.2f}"))
        return "".join(f"<small>{line}</small>" for line in (_line(*slip.who(employee, lang)), _line(*how), _line(*why)) if line)

    body = [f'<tr><td class="ix">{at}</td><td class="nm"><b dir="auto">{h(employee["name"])}</b>{under(employee, pay, p, full)}</td>{cells(salary, p, cents(pay["net_salary"]))}</tr>'
            for at, ((employee, pay), p, full, salary) in enumerate(zip(rows, parts, whole, monthly, strict=True), 1)]
    if body:
        attended = [pay for (_, pay), full in zip(rows, whole, strict=True) if not full]
        came_to = _line(*_counted(attended, lang)) if attended else ""
        sums = {k: sum((p[k] for p in parts), Decimal(0)) for k in keys}
        body[-1:] = ['</tbody><tbody class="last">', *body[-1:],
                     f'<tr class="all"><td class="ix"></td><td class="nm">{h(w["all"])}{f"<small>{came_to}</small>" if came_to else ""}</td>{cells(sum(monthly, Decimal(0)), sums, net)}</tr>',
                     f'<tr><td class="end" colspan="{4 + len(keys)}"><p class="said">{h(in_words(net, lang, shop.currency))}</p></td></tr>']
    head = "".join(f'<th class="n">{h(w[k])}</th>' for k in ("monthly", *keys, "net"))
    tight, size = _fitted([(w["monthly"], monthly), *((w[k], [p[k] for p in parts]) for k in keys)], w["net"], net)
    return sheet.page(
        shop, w["payroll"], month_name(month, lang), sheet.style(shop, _CSS), _heading(shop, w["payroll"], month, said, "" if said else slip.WORDS[lang]["open"]),
        sheet.party(w["people"], str(len(rows)), (w["without"] if rows and all(whole) else "",), state=(w["all_net"], _money(shop, net), "")),
        f'<table class="lines roll{" many" if tight else ""}" style="--n:{size:.1f}pt"><thead><tr><th class="ix">#</th><th>{h(w["name"])}</th>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>'
        if body else f'<p class="none">{h(w["none_paid"])}</p>',
        many=True, dialog=True, wide=True)


# ── One employee's salary in detail ───────────────────────────────────────────

def _rate(value: Decimal) -> str:
    """An hour's pay to the four decimals it is worked out with, two for one that needs no more."""
    said = f"{value:,.4f}"
    return said[:-2] if said.endswith("00") else said


def _pure(said: str) -> Html:
    """A sum of numbers alone reads left to right in both languages."""
    return Html(f'<bdi class="m">{h(said)}</bdi>')


def _time(hours: Decimal, rate: Decimal, lang: str) -> str:
    """Hours that were paid: in hours and minutes when they come to whole ones, which two decimals can't say (20 minutes are 0.33)."""
    minutes = round(hours * 60)
    if not minutes % 60 or cents(minutes * rate / 60) != cents(hours * rate):
        return hours_of(round(hours, 2), lang)
    return f"{hours_of(minutes // 60, lang)}{' ' if lang == 'en' else ' و'}{minutes_of(minutes % 60, lang)}"


def worked_out(pay: dict, basis: Basis, lang: str) -> dict[str, str]:
    """How each line of the slip comes to its amount, for those it does come to."""
    w, days = WORDS[lang], pay.get("daily_breakdown") or []
    salary, base, out = cents(pay["base_salary"]), cents(pay.get("base_pay")), {}

    def when(key: str, said: str, value, stored) -> None:
        if cents(stored) and abs(Decimal(value) - cents(stored)) <= Decimal("0.02"):
            out[key] = said

    if full := full_salary.worked(days):
        if full["days"] < full["of"]:
            when("base", _pure(f"{salary:,.2f} × {full['days']} ÷ {full['of']}"), salary * full["days"] / full["of"], base)
        return out
    a_day = salary / basis.days
    when("extra_days", w["at_day"].format(rate=f"{a_day:,.2f}"), a_day * int(pay["bonus_days"] or 0), pay["bonus_payment"])
    if basis.by_day:
        attended = Decimal(int(pay["actual_working_days"] or 0) + int(pay["vacation_days"] or 0))
        when("base", f"{days_of(int(attended), lang)} × {a_day:,.2f}", a_day * attended, base)
        return out
    over = Decimal(str(pay["overtime_hours"] or 0))
    if not basis.rate:
        return out
    # Hours are kept to two decimals and were paid to the second: what was paid says exactly how many.
    credited = sum((Decimal(str(d.get("credited_hours") or 0)) for d in days), Decimal(0))
    counted, paid = max(Decimal(0), Decimal(str(pay["total_hours"] or 0)) - over), base / basis.rate
    if base and abs(paid - counted - credited) <= Decimal("0.015") + (Decimal("0.005") * len(days) if credited else 0):
        of = f"({hours_of(counted, lang)} + {quantity(round(paid - counted, 2))} {w['not_taken']})" if credited else _time(paid, basis.rate, lang)
        out["base"] = f"{of} × {_rate(basis.rate)}"
    if cents(pay["overtime_pay"]) and abs(cents(pay["overtime_pay"]) / basis.rate - over) <= Decimal("0.015"):
        out["overtime"] = w["at_hour"].format(rate=_rate(basis.rate))
    late, early, missing = (int(pay.get(k) or 0) for k in ("lateness_minutes", "early_leave_minutes", "missing_scan_minutes"))
    times = basis.lateness if basis.lateness is not None else Decimal(1)
    said = [f"{w['lateness'].format(time=minutes_of(late, lang))} × {quantity(times)}" if late else "", w["early"].format(time=minutes_of(early, lang)) if early else "",
            w["missing"].format(time=minutes_of(missing, lang)) if missing else ""]
    when("late", " · ".join(x for x in (*said, w["at_hour"].format(rate=_rate(basis.rate))) if x), (late * times + early + missing) / 60 * basis.rate, pay["lateness_deduction"])
    return out


def _clock(value, lang: str) -> str:
    """The time on the shop's clock: it is stored as it was, marked UTC."""
    if not value:
        return ""
    try:
        at = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    except ValueError:
        return h(value)
    return f'<bdi>{at.hour % 12 or 12}:{at:%M} {sheet.WORDS[lang]["pm" if at.hour >= 12 else "am"]}</bdi>'


def _day(value, lang: str) -> str:
    try:
        on = value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
    except ValueError:
        return h(value)
    month = (sheet.EN_MONTHS if lang == "en" else sheet.AR_MONTHS)[on.month - 1]
    return f"{(EN_WEEKDAYS if lang == 'en' else AR_WEEKDAYS)[on.weekday()]}{', ' if lang == 'en' else '، '}{on.day} {month}"


def _facts(shop: Shop, pay: dict, basis: Basis) -> str:
    lang, w = shop.lang, WORDS[shop.lang]
    said = [(w["month_days"], str(basis.days))]
    if basis.by_day:
        said.append((w["day_pay"], amount(cents(pay["base_salary"]) / basis.days)))
    else:
        hours = Decimal(basis.minutes) / 60
        rule = w["ignored"] if basis.ignored else w["no_rule"] if basis.lateness is None else _pure(f"× {quantity(basis.lateness)}")
        said += [(w["shift"], hours_of(round(hours, 2), lang)), (w["month_hours"], hours_of(round(hours * basis.days, 2), lang)),
                 (w["hour"], _pure(_rate(basis.rate))), (w["late_rule"], rule)]
    return f'<section class="facts">{"".join(f"<div><span>{h(name)}</span><b>{text(value)}</b></div>" for name, value in said)}</section>'


def _hours(d: dict) -> str:
    """The hours a day of the `daily_breakdown` was counted for."""
    return quantity(round(Decimal(str(d.get("work_hours") or 0)), 2)) if d.get("check_in") or d.get("check_out") or d.get("work_hours") else ""


def _days(pay: dict, lang: str) -> str:
    """The month's days as they were counted, with a column for lateness and the like only when a day has some."""
    w, days = WORDS[lang], [d for d in pay.get("daily_breakdown") or [] if d.get("date")]
    extra = [(key, name, said) for key, name, said in (("late_minutes", "late", "min"), ("early_minutes", "early_col", "min"), ("overtime_hours", "overtime", "hr"))
             if any(d.get(key) for d in days)]
    rows = []
    for d in sorted(days, key=lambda d: str(d["date"])):
        worked = d.get("check_in") or d.get("check_out") or d.get("work_hours")
        rows.append(f'<tr{"" if worked else " class=off"}><td class="d">{_day(d["date"], lang)}</td><td class="t">{_clock(d.get("check_in"), lang)}</td>'
                    f'<td class="t">{_clock(d.get("check_out"), lang)}</td><td class="n">{_hours(d)}</td>'
                    + "".join(f'<td class="n">{h(w[said].format(n=quantity(d[key]))) if d.get(key) else ""}</td>' for key, _, said in extra) + f'<td class="nt">{h(note_of(d, lang))}</td></tr>')
    head = "".join(f'<th class="n">{h(w[name])}</th>' for _, name, _ in extra)
    return (f'<h2>{h(w["days"])}</h2><table class="lines days"><thead><tr><th>{h(w["day"])}</th><th>{h(w["in"])}</th><th>{h(w["out"])}</th>'
            f'<th class="n">{h(w["hours"])}</th>{head}<th class="nt">{h(w["note"])}</th></tr></thead><tbody>{"".join(rows)}</tbody></table>') if rows else ""


def detailed(shop: Shop, employee: dict, month: str, pay: dict, records: list[dict], basis: Basis, *, kept: bool = True, note: str = "",
             approved=None, paid=None) -> str:
    """The payslip's lines with how each was worked out, what the month was priced by, and its days (slip.slip has the
    same arguments)."""
    lang, w = shop.lang, WORDS[shop.lang]
    said, counted = slip.said_of(approved, paid, lang), not full_salary.worked(pay.get("daily_breakdown"))
    items = slip.lines(pay, records, (note or "").strip(), lang, kept=kept, sums=worked_out(pay, basis, lang))
    after = [slip.not_deducted(pay, lang), w["no_shift"] if counted and basis.by_day else ""]
    return sheet.page(
        shop, w["detailed"], f"{employee['name']} · {month_name(month, lang)}", sheet.style(shop, _CSS.replace("<style>", "<style>.lines .n{width:34mm;padding-START:4mm}.lines td.n{font-weight:700}.days td.n{font-weight:400}[dir=rtl] .lines .n:last-child{width:1%}[dir=rtl] .made tr:not(.grand) .m{width:var(--wide)}")),
        _heading(shop, w["detailed"], month, said, "" if said else slip.WORDS[lang]["open"]),
        sheet.party(slip.WORDS[lang]["for"], employee["name"], (Html(_line(*slip.who(employee, lang))), "" if counted else w["one_without"]),
                    state=(w["monthly"], _money(shop, pay["base_salary"]), "")),
        _facts(shop, pay, basis) if counted else "",
        slip.table(shop, items, cents(pay["net_salary"]), "".join(f'<p class="said">{h(x)}</p>' for x in after if x)),
        _days(pay, lang) if counted else "", many=len(items) > slip.MANY, dialog=True)


# ── The month's attendance ────────────────────────────────────────────────────

def _worked(row: dict) -> Decimal | None:
    """The hours between the two punches; None without both."""
    if not (row["check_in"] and row["check_out"]):
        return None
    return round(Decimal((row["check_out"] - row["check_in"]).total_seconds()) / 3600, 2)


def _recorded(days: list[dict]) -> dict[str, int]:
    """`slip.day_counts` of someone whose salary isn't counted from attendance, as the engine would: an errand is a day attended."""
    came = sum(1 for d in days if d["status"] == "mission" or d["status"] != "leave" and (d["check_in"] or d["check_out"]))
    return {"attended": came, "leave": sum(1 for d in days if d["status"] == "leave"), "over": 0}


def attendance(shop: Shop, month: str, rows: list[dict], day_off: int, salaries: dict | None = None, of_branches: str = "") -> str:
    """`rows`: the days recorded, an employee's together, each with `employee_id`, `name`, `emp_code`, `position` and the
    day's own columns; `day_off`: the shop's weekly one (Monday is 0). `salaries`: of each employee, what their days came to
    in the salary, so the days counted, the hours and the notes here are those of their detailed report. `of_branches`: whose people
    they are, when it isn't everybody."""
    lang, w, salaries = shop.lang, WORDS[shop.lang], salaries or {}
    counted = {(who, d["date"]): d for who, pay in salaries.items() for d in pay["daily_breakdown"] if d.get("date")}

    by_person = {who: list(days) for who, days in groupby(rows, key=lambda r: r["employee_id"])}
    of = {who: slip.day_counts(salaries[who]) if who in salaries else _recorded(days) for who, days in by_person.items()}

    def came_to(days: list[dict], *who) -> list[str]:
        punched = [d for d in days if d["check_in"] or d["check_out"]]
        half = sum(1 for d in punched if _worked(d) is None)
        off = sum(1 for d in punched if d["work_date"].weekday() == day_off)
        return [*slip.days_said([of[x] for x in who], lang),
                w["half"].format(days=days_of(half, lang)) if half else "", w["on_days_off"].format(days=days_of(off, lang)) if off else ""]

    def hours(who, days: list[dict]) -> Decimal:
        return Decimal(str(salaries[who]["total_hours"] or 0)) if who in salaries else sum((_worked(d) or Decimal(0) for d in days), Decimal(0))

    def day(d: dict) -> str:
        punched, worked, reason = d["check_in"] or d["check_out"], _worked(d), (d["edit_reason"] or "").strip()
        off, paid = d["work_date"].weekday() == day_off, counted.get((d["employee_id"], d["work_date"].isoformat()))
        if paid and not (off and paid.get("status") == "weekend"):
            time, said = _hours(paid), [note_of(paid, lang, typed=False)]
        else:
            time = "" if worked is None else quantity(worked)
            said = ["" if (d["status"] or "present") == "present" else status_word(d["status"], lang), missed_punch(d["check_in"], d["check_out"], lang)]
        note = [w["day_off"] if off else "", *said, w["by_hand"] if d["edited"] else "", "" if reason == NO_REASON else reason, (d["notes"] or "").strip()]
        return (f'<tr{"" if punched else " class=off"}><td class="d">{_day(d["work_date"], lang)}</td><td class="t">{_clock(d["check_in"], lang)}</td>'
                f'<td class="t">{_clock(d["check_out"], lang)}</td><td class="n">{time}</td><td class="nt">{_line(*note)}</td></tr>')

    people, all_hours, body = 0, Decimal(0), []
    for who, days in by_person.items():
        people += 1
        all_hours += (worked := hours(who, days))
        about = _line(Html(f'<b dir="auto">{h(days[0]["name"])}</b>'), Html(f"<span>{_line(*slip.who(days[0], lang))}</span>") if any(slip.who(days[0], lang)) else "")
        total = _line(*came_to(days, who), hours_of(worked, lang) if worked else "")
        # The name never stands at the foot of a page without its first days.
        body.append(f'<tbody class="last"><tr class="who"><td colspan="5"><p><span>{about}</span><span>{total}</span></p></td></tr>{"".join(day(d) for d in days[:2])}</tbody>'
                    f'<tbody>{"".join(day(d) for d in days[2:])}</tbody>')
    return sheet.page(
        shop, w["attendance"], month_name(month, lang), sheet.style(shop, _CSS), _heading(shop, w["attendance"], month, of_branches),
        sheet.party(w["people"], str(people), (Html(_line(*came_to(rows, *of))) if rows else "",), state=(w["all_hours"], quantity(all_hours), "")),
        f'<table class="lines days"><thead><tr><th>{h(w["day"])}</th><th>{h(w["in"])}</th><th>{h(w["out"])}</th><th class="n">{h(w["hours"])}</th><th class="nt">{h(w["note"])}</th></tr></thead>{"".join(body)}</table>'
        if rows else f'<p class="none">{h(w["none_attended"])}</p>', dialog=True)
