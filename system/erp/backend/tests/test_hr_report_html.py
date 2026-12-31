"""HR's papers (services/papers.py): what somebody typed is escaped, a row of the payroll adds up to its net, a sum is
printed only when it comes to the stored amount, and an English paper says nothing of Mizan's in Arabic."""
import html
import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.activities.general.modules.hr.services import full_salary, papers, payslips, slip
from app.activities.general.modules.hr.services.day_notes import day_note
from app.activities.general.modules.hr.services.payroll_engine import calculate_payroll
from app.platform.printing.sheet import Shop

MONTH = "2026-11"
RULES = {"records_attendance": "true", "late_penalty_multiplier": "2", "days_in_month": "26", "paid_leave_days": "4", "weekend_day": "4"}
MONA = {"id": "1", "name": "Mona", "position": "Cashier", "emp_code": "107", "monthly_salary": D(6000), "shift_schedule": "09:00-17:00", "shift_id": None,
        "hire_date": None, "left_on": None, "ignore_lateness": False}
KARIM = {**MONA, "id": "2", "name": "Karim", "emp_code": "", "shift_schedule": None}


def _at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=UTC)


def _day(day: int, start=None, end=None, status: str = "present", **more) -> dict:
    return {"work_date": date(2026, 11, day), "check_in": start, "check_out": end, "status": status, "edited": False, "edit_reason": None, "notes": None,
            "shift_override": None, "excuse_no_late": False, "excuse_no_early": False, "excuse_allow_overtime": False, **more}


def _month(employee: dict, *odd: dict, **more) -> dict:
    """November calculated by the engine: on time every working day, but for `odd`."""
    odd = {d["work_date"].day: d for d in odd}
    days = [odd.get(n) or _day(n, _at(n, 9), _at(n, 17)) for n in range(1, 31) if n in odd or date(2026, 11, n).weekday() != 4]
    return {**calculate_payroll(employee, days, RULES, {}, month=MONTH, **more), "calculated_from": None}


def _shop(lang: str) -> Shop:
    return Shop(lang=lang, name="Nour", currency="EGP")


def _said(page: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<(style|script).*?</\1>", "", page, flags=re.S))))


def _detailed(employee: dict, pay: dict, lang: str = "ar", records=()) -> str:
    return papers.detailed(_shop(lang), employee, MONTH, pay, list(records), payslips._basis(pay, employee, RULES, {}))


# ── PLAT-5: every text is escaped ────────────────────────────────────────────

def test_report_html_escapes_what_users_typed():
    x = "<img src=x onerror=alert(1)>"
    who = {**MONA, "name": x, "position": x, "emp_code": x}
    pay = _month(MONA, _day(2, _at(2, 9), _at(2, 17), edited=True, edit_reason=x), advance=5, deduction=5, bonus=5)
    pay["daily_breakdown"] += [{"date": x, "status": x, "check_in": x, "check_out": x, "work_hours": 1, "note": x}]
    records = [{"kind": kind, "amount": 5, "date": date(2026, 11, 3), "note": x} for kind in ("advance", "deduction", "bonus")]
    days = [{**_day(3, _at(3, 9), status=x, edited=True, edit_reason=x, notes=x), "employee_id": 1, "name": x, "emp_code": x, "position": x}]
    pages = []
    for lang in ("ar", "en"):
        shop = Shop(lang=lang, name=x, address=x)
        pages += [papers.payroll(shop, MONTH, [(who, pay)]), papers.attendance(shop, MONTH, days, 4),
                  papers.detailed(shop, who, MONTH, pay, records, payslips._basis(pay, MONA, RULES, {}), note=x),
                  *(slip.slip(shop, who, MONTH, pay, records, note=x, width=width) for width in (None, "80mm"))]
    for page in pages:
        assert "<img" not in page and "&lt;img" in page
        assert "&lt;bdi" not in page and "&lt;b" not in page  # nor is anything of ours escaped


# ── The month's payroll ──────────────────────────────────────────────────────

@pytest.mark.parametrize("change", [
    {}, {"bonus": D(500), "deductions": D(250)}, {"drawer_variance": D(-120)}, {"advances": D(9000), "advances_carried": D("3000.55")},
    {"base_pay": None}, {"net_salary": D(0)},
])
def test_a_row_of_the_payroll_adds_up_to_its_net(change):
    pay = {**_month(MONA, _day(3, _at(3, 9, 40), _at(3, 19)), _day(10, status="absent")), **change}
    if "net_salary" not in change:
        was = {"bonus": 1, "deductions": -1, "drawer_variance": 1, "advances": -1, "advances_carried": 1}
        pay["net_salary"] += sum(sign * D(change.get(k) or 0) for k, sign in was.items())
    page = papers.payroll(_shop("en"), MONTH, [(MONA, pay), (KARIM, _month(KARIM))])
    keys = re.findall(r'<th class="n">(.*?)</th>', page)
    assert keys[0] == "Monthly salary" and keys[-1] == "Net pay"
    rows = re.findall(r"<tr[^>]*><td class=\"ix\">\d*</td>.*?</tr>", page)
    assert len(rows) == 3  # two employees and the sums
    for row in rows:
        monthly, *parts, net = (D((re.sub(r"<[^>]+>|,", "", x) or "0").replace("−", "-")) for x in re.findall(r'<td class="n(?: \w+)?">(.*?)</td>', row))
        assert sum(parts if "Earned" in keys else [monthly, *parts]) == net
    assert ("Differences" in keys) is ("base_pay" in change or "net_salary" in change)


def test_a_column_is_there_only_when_someone_has_it():
    page = papers.payroll(_shop("ar"), MONTH, [(MONA, _month(MONA))])
    assert re.findall(r'<th class="n">(.*?)</th>', page) == ["المرتب الشهري", "الصافي"]
    assert "25 يوم" in _said(page) or "26 يوم" in _said(page)
    assert "مفيش مرتبات في الشهر ده." in papers.payroll(_shop("ar"), MONTH, [])


def test_large_figures_are_written_smaller_so_the_net_stays_on_the_page():
    pay = {**_month(MONA, _day(3, _at(3, 9, 40), _at(3, 19)), _day(10, status="absent")), "bonus": D(500), "deductions": D(250), "advances": D(100), "drawer_variance": D(-20)}
    large = {k: v * 1000 if isinstance(v, D) else v for k, v in pay.items()}
    size = lambda *rows: float(re.search(r"--n:([\d.]+)pt", papers.payroll(_shop("en"), MONTH, [(MONA, r) for r in rows]))[1])  # noqa: E731
    assert size(_month(MONA)) == size(pay) == 9.5 and 6 < size(large) < 9.5


# ── One employee's salary in detail ──────────────────────────────────────────

def test_a_sum_is_printed_only_when_it_comes_to_the_stored_amount():
    pay = _month(MONA, _day(3, _at(3, 9, 40), _at(3, 17)), _day(4, _at(4, 9), _at(4, 20)))
    basis = payslips._basis(pay, MONA, RULES, {})
    sums = papers.worked_out(pay, basis, "en")
    assert sums["late"] == "late 40 minutes × 2 · 28.8462 an hour" and sums["overtime"] == "28.8462 an hour"
    assert sums["base"] == "207 hours 20 minutes × 28.8462"  # stored as 207.33, which comes to 9 piastres less
    assert papers.worked_out(pay, basis, "ar")["base"] == "207 ساعة و20 دقيقة × 28.8462"
    changed = {**pay, "overtime_pay": pay["overtime_pay"] + 10, "lateness_deduction": pay["lateness_deduction"] + 5, "base_pay": pay["base_pay"] - 100}
    assert papers.worked_out(changed, basis, "en") == {}  # a sum that comes to another figure is no explanation
    said = _said(_detailed(MONA, pay, "en"))
    for part in ("Working days in the month 26", "Hours in a shift 8 hours", "Pay for an hour 28.8462", "Lateness deduction × 2", "40 min", "9:40 AM", "The month's days"):
        assert part in said, (part, said)


def test_the_time_a_shop_doesnt_deduct_is_in_the_sum():
    """No rule for lateness: the month is paid whole, and its sum says which hours weren't worked."""
    rules = {k: v for k, v in RULES.items() if k != "late_penalty_multiplier"}
    days = [_day(n, _at(n, 9, 7 if n % 2 else 0), _at(n, 17)) for n in range(1, 31) if date(2026, 11, n).weekday() != 4]
    pay = {**calculate_payroll(MONA, days, rules, {}, month=MONTH), "calculated_from": None}
    basis = payslips._basis(pay, MONA, rules, {})
    assert pay["base_pay"] == 6000 and basis.lateness is None
    counted, credited = re.fullmatch(r"\(([\d.]+) hours \+ ([\d.]+) not deducted\) × 28\.8462", papers.worked_out(pay, basis, "en")["base"]).groups()
    assert D(counted) + D(credited) == 208 and D(credited) > 1


def test_a_salary_with_no_shift_is_counted_by_days():
    said = _said(_detailed(KARIM, _month(KARIM, _day(9, _at(9, 9))), "ar"))
    assert "مالوش وردية متحددة، فكل يوم حضور بيوم كامل." in said and "أجر اليوم 230.77" in said and "× 230.77" in said
    assert "أجر الساعة" not in said and "ساعات الوردية" not in said


def test_a_salary_without_attendance_shows_none():
    pay = {**full_salary.calculate({**MONA, "hire_date": date(2026, 11, 11)}, MONTH), "calculated_from": None}
    page = _detailed(MONA, pay, "ar")
    assert '<bdi class="m">6,000.00 × 20 ÷ 30</bdi>' in page and "من غير حضور" in page
    assert "أيام الشهر" not in page and "أجر الساعة" not in page and "خصم التأخير" not in page


# ── The month's attendance, and English ──────────────────────────────────────

def test_an_english_report_says_nothing_of_mizans_in_arabic():
    odd = (_day(3, _at(3, 9, 40), _at(3, 15), edited=True, edit_reason="تعديل يدوي"), _day(4, _at(4, 9)), _day(5, status="leave"), _day(8, status="absent"),
           _day(9, status="mission"), _day(6, _at(6, 9), _at(6, 17)), _day(10, _at(10, 9), _at(10, 21)), _day(11, _at(11, 9), _at(11, 17), shift_override="10:00-18:00"),
           _day(12, _at(12, 11), _at(12, 17), status="excuse", excuse_no_late=True))
    pay = _month(MONA, *odd, bonus=100)
    whole = {**full_salary.calculate({**MONA, "hire_date": date(2026, 11, 11)}, MONTH), "calculated_from": None}
    days = [{**d, "employee_id": 1, "name": "Mona", "emp_code": "107", "position": "Cashier"} for d in odd]
    records = [{"kind": "bonus", "amount": D(100), "date": date(2026, 11, 3), "note": ""}]
    for page in (papers.payroll(_shop("en"), MONTH, [(MONA, pay), (KARIM, _month(KARIM)), ({**MONA, "name": "Ali"}, whole)]), papers.payroll(_shop("en"), MONTH, []),
                 _detailed(MONA, pay, "en", records), _detailed(MONA, whole, "en"), papers.attendance(_shop("en"), MONTH, days, 4), papers.attendance(_shop("en"), MONTH, [], 4)):
        said = _said(page)
        assert not re.search("[\u0600-\u06ff]", said), re.findall("[\u0600-\u06ff ]+", said)


def test_what_a_manager_wrote_on_a_day_stays_as_typed():
    assert day_note("[البصمة عطلانة] / غياب", "en") == "البصمة عطلانة\u00a0· Absent" and day_note("[تعديل يدوي] / مأمورية عمل", "ar") == "مأمورية عمل"
    assert day_note("راح البنك / غياب", "en") == "راح البنك\u00a0· Absent" and day_note("[تعديل يدوي]", "en") == ""


def _of_each_day(page: str) -> dict[str, tuple]:
    """Day → its hours and its note."""
    return {_said(day): (_said(hours), _said(note)) for day, hours, note in re.findall(r'<td class="d">(.*?)</td>.*?<td class="n">(.*?)</td>.*?<td class="nt">(.*?)</td>', page)}


TAKEN = {"apply_missing_checkout_penalty": "true", "missing_checkout_penalty_hours": "2"}


@pytest.mark.parametrize("lang, employee, rules, missed", [
    ("ar", MONA, {}, ("7.98", "ماسجّلش انصراف، اتحسب لآخر الوردية")),
    ("en", MONA, {}, ("7.98", "No check-out, counted to the shift's end")),
    ("ar", MONA, TAKEN, ("7.98", "ماسجّلش انصراف، اتحسب لآخر الوردية واتخصم ساعتين")),
    ("en", MONA, TAKEN, ("7.98", "No check-out, counted to the shift's end, 2 hours deducted")),
    ("ar", KARIM, {}, ("0", "ماسجّلش انصراف، اتحسب يوم كامل")),
    ("en", KARIM, {}, ("0", "No check-out, counted as a whole day")),
])
def test_a_day_is_the_same_on_the_attendance_and_the_detailed_report(lang, employee, rules, missed):
    """The day with no check-out had no hours on one and 7.98 on the other, each in other words, and the leave none and 8."""
    odd = {18: _day(18, _at(18, 9, 1)), 10: _day(10, status="leave"), 11: _day(11, None, _at(11, 17)), 9: _day(9, _at(9, 9, 1), edited=True), 6: _day(6, _at(6, 9), _at(6, 12))}
    days = [odd.get(n) or _day(n, _at(n, 9), _at(n, 17)) for n in range(1, 31) if n in odd or date(2026, 11, n).weekday() != 4]
    pay = {**calculate_payroll(employee, days, {**RULES, **rules}, {}, month=MONTH), "calculated_from": None}
    rows = [{**d, "employee_id": 1, "name": "Mona", "emp_code": "", "position": ""} for d in days]
    page, detailed = papers.attendance(_shop(lang), MONTH, rows, 4, {1: pay}), _detailed(employee, pay, lang)
    here, there = _of_each_day(page), _of_each_day(detailed)
    said = {"ar": ("الأربعاء، 18 نوفمبر", "الجمعة، 6 نوفمبر", "الاثنين، 9 نوفمبر", "عطلة أسبوعية", "يدوي"), "en": ("Wed, 18 November", "Fri, 6 November", "Mon, 9 November", "Weekly day off", "By hand")}[lang]
    assert here[said[0]] == there[said[0]] == missed
    assert here.pop(said[1]) == ("3", said[3]) and there.pop(said[1]) == ("3", "")
    by_hand, changed = here.pop(said[2]), there.pop(said[2])
    assert by_hand == (changed[0], f"{changed[1]} · {said[4]}")
    assert len(here) == 25 and here == {day: there[day] for day in here}
    total = f"{pay['total_hours']:g}"
    assert _said(page).count(total) == 2 and (employee is KARIM or total in _said(detailed))


def test_the_attendance_report_counts_each_ones_days():
    days = [{**d, "employee_id": n, "name": name, "emp_code": "", "position": ""} for n, name in ((1, "منى"), (2, "كريم"))
            for d in (_day(3, _at(3, 9), _at(3, 17, 30)), _day(4, _at(4, 9)), _day(5, status="leave"), _day(6, _at(6, 10), _at(6, 10) + timedelta(hours=2)))]
    said = _said(papers.attendance(_shop("ar"), MONTH, days, 4))
    assert said.count("3 أيام حضور") == 2 and "6 أيام حضور" in said and said.count("10.5 ساعة") == 2 and "إجمالي الساعات 21" in said
    assert "بصمة ناقصة في يومين" in said and said.count("ماسجّلش انصراف") == 2 and said.count("عطلة أسبوعية") == 2 and "الجمعة، 6 نوفمبر" in said


@pytest.mark.parametrize("lang, came, one, errand, alone_is", [
    ("ar", ("4 أيام حضور · ", "إجازة يومين · يوم فوق حد الإجازات"), "يوم واحد حضور", "مأمورية عمل", "مأمورية"), ("en", ("4 days attended · ", "leave 2 days · 1 day over the leave limit"), "1 day attended", "Work errand", "Work errand")])
def test_the_days_are_as_many_on_the_three_reports(lang, came, one, errand, alone_is):
    """An errand with no time on it was counted by the salary and not by the attendance report, which counted a leave beyond the
    paid ones where the salary didn't. That one has words of its own, or the counts come to less than the days listed."""
    odd = [_day(8, status="mission"), *(_day(n, status="leave") for n in (9, 10, 11))]
    days = [*(_day(n, _at(n, 9), _at(n, 17)) for n in (2, 3, 4)), *odd]
    pay = {**calculate_payroll(MONA, days, {**RULES, "paid_leave_days": "2"}, {}, month=MONTH), "calculated_from": None}
    rows = [{**d, "employee_id": 1, "name": "Mona", "emp_code": "", "position": ""} for d in days]
    entry = {"net_salary": 0, "base_salary": 0, "overtime_pay": 0, "bonus_payment": 0, "bonus": 0, "lateness_deduction": 0, "deductions": 0, "advances": 0, **pay}
    page = papers.attendance(_shop(lang), MONTH, rows, 4, {1: pay})
    for said in (_said(page), _said(_detailed(MONA, pay, lang)), _said(papers.payroll(_shop(lang), MONTH, [({"name": "Mona", "emp_code": "", "position": ""}, entry)]))):
        assert all(x in said for x in came), said[:600]
    assert errand in _of_each_day(page)[{"ar": "الأحد، 8 نوفمبر", "en": "Sun, 8 November"}[lang]][1]
    # Two people's together, and nobody over it.
    two = _said(papers.attendance(_shop(lang), MONTH, [*rows, *({**r, "employee_id": 2} for r in rows)], 4, {1: pay, 2: pay}))
    assert {"ar": "8 أيام حضور · إجازة 4 أيام · يومين فوق حد الإجازات", "en": "8 days attended · leave 4 days · 2 days over the leave limit"}[lang] in two
    within = {**calculate_payroll(MONA, days, RULES, {}, month=MONTH), "calculated_from": None}
    for said in (_said(papers.attendance(_shop(lang), MONTH, rows, 4, {1: within})), _said(_detailed(MONA, within, lang))):
        assert not any(x in said for x in ("فوق حد", "over the leave limit")), said[:600]
    # A shop whose salaries aren't counted from attendance: every leave recorded, and the errand is a day attended all the same.
    alone = _said(papers.attendance(_shop(lang), MONTH, [{**rows[3]}, {**rows[4]}], 4))
    assert one in alone and alone_is in alone
