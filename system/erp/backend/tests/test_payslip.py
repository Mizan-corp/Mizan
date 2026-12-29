"""The payslip (hr/services/slip.py): its lines make its net, whatever the month held, on both papers and in both languages."""
import re
from datetime import UTC, date, datetime
from decimal import Decimal as D
from pathlib import Path

import pytest

from app.activities.general.modules.hr.services import full_salary, payroll, slip
from app.platform.printing.sheet import Shop

MONTH = "2026-11"
COUNTED = {"base_salary": 6000, "base_pay": 5000, "actual_working_days": 22, "vacation_days": 1, "total_hours": 176, "no_shift": False,
           "overtime_hours": 3, "overtime_pay": 90, "bonus_days": 0, "bonus_payment": 0, "bonus": 200, "lateness_minutes": 40,
           "early_leave_minutes": 5, "missing_scan_minutes": 0, "lateness_deduction": 25.5, "deductions": 100, "advances": 1000,
           "advances_carried": 0, "drawer_variance": 0, "net_salary": 4164.5}
RECORDS = [{"kind": "bonus", "amount": D(200), "date": date(2026, 11, 20), "note": "أحسن مبيعات"},
           {"kind": "deduction", "amount": D(100), "date": date(2026, 11, 3), "note": "كسر جراب"},
           {"kind": "advance", "amount": D(1000), "date": date(2026, 10, 28), "note": ""}]


def _shop(lang: str = "ar") -> Shop:
    return Shop(lang=lang, name="Nour", currency="EGP")


def _sum(items) -> D:
    return sum((-i.value if i.off else i.value for i in items), D(0))


def _said(page: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<(style|script).*?</\1>", "", page, flags=re.S)))


@pytest.mark.parametrize("change, records, line", [
    ({}, RECORDS, None),
    ({"bonus": 350, "net_salary": 4314.5}, RECORDS, ("Change to the bonuses", D(150), False)),
    ({"deductions": 0, "net_salary": 4264.5}, RECORDS, ("Change to the deductions", D(-100), True)),  # forgiven
    ({"deductions": 130, "net_salary": 4134.5}, [RECORDS[0], RECORDS[2]], ("Deduction", D(130), True)),
    ({"drawer_variance": -75, "net_salary": 4089.5}, RECORDS, ("Drawer difference", D(75), True)),
    ({"drawer_variance": 10, "net_salary": 4174.5}, RECORDS, ("Drawer difference", D(10), False)),
    ({"base_pay": 500, "net_salary": 0, "advances_carried": 335.5}, RECORDS, ("Rest of the advances, deducted next month", D("-335.50"), True)),
    ({"base_pay": 0, "overtime_pay": 0, "bonus": 0, "advances": 0, "net_salary": 0}, [RECORDS[1]], ("Deductions the pay couldn't cover", D("-125.50"), True)),
    ({"advances": 700, "net_salary": 4464.5}, RECORDS, ("Advance", D(700), True)),  # a month from before its records were kept
])
def test_the_lines_make_the_net(change, records, line):
    pay = {**COUNTED, **change}
    items = slip.lines(pay, records, "بدل انتقال", "en")
    assert _sum(items) == D(str(pay["net_salary"]))
    if line:
        [found] = [i for i in items if i.name == line[0]]
        assert (found.name, found.value, found.off) == line
        assert ("بدل انتقال" in found.why) is (line[0] in ("Change to the bonuses", "Change to the deductions", "Deduction", "Drawer difference"))


@pytest.mark.parametrize("width", [None, "80mm", "58mm"])
def test_an_english_slip_says_nothing_of_mizans_in_arabic(width):
    """The notes Mizan writes by itself on a record are in the paper's language; what somebody typed stays as typed."""
    till = "فرق عجز/زيادة الدرج — وردية"
    pos = Path(payroll.__file__).parents[2] / "pos"
    assert f'f"{till} {{' in (pos / "service.py").read_text(encoding="utf-8")
    assert "، تعديل لوصول الفاتورة {sale.invoice_number} بعد الإغلاق" in (pos / "recount.py").read_text(encoding="utf-8")
    records = [{"kind": "advance", "amount": D(400), "date": date(2026, 11, 1), "note": payroll.CARRIED_NOTE.format(month="2026-10")},
               {"kind": "deduction", "amount": D(60), "date": date(2026, 11, 3), "note": f"{till} Dokki 2026-11-03"},
               {"kind": "deduction", "amount": D(40), "date": date(2026, 11, 5), "note": f"{till} Dokki 2026-11-04، تعديل لوصول الفاتورة INV-9 بعد الإغلاق"}]
    pay = {**COUNTED, "bonus": 0, "advances": 400, "net_salary": 4564.5}
    page = slip.slip(_shop("en"), {"name": "Karim", "position": "Reception", "emp_code": "A-9"}, MONTH, pay, records, width=width)
    said = _said(page)
    assert not re.search("[\u0600-\u06ff]", said), said
    for part in ("Rest of an advance from October 2026's pay", "3 November 2026 · Dokki", "4 November 2026 · Dokki · INV-9", "22 days attended · 176 hours · leave 1 day",
                 "Net pay 4,564.50 EGP", "Paid by", "Received by", "Not approved yet"):
        assert part in said, (part, said)
    assert "باقي سلفة من مرتب أكتوبر 2026" in _said(slip.slip(_shop(), {"name": "كريم"}, MONTH, pay, records, width=width))


@pytest.mark.parametrize("hired, left, arabic, english", [
    (None, None, "الشهر كامل", "The whole month"),
    (None, date(2026, 11, 14), "من أول الشهر لحد 14 نوفمبر: 14 يوم من 30", "Up to 14 November: 14 of 30 days"),
    (date(2026, 11, 11), None, "من 11 نوفمبر لآخر الشهر: 20 يوم من 30", "From 11 November: 20 of 30 days"),
    (date(2026, 11, 2), date(2026, 11, 4), "من 2 نوفمبر لحد 4 نوفمبر: 3 أيام من 30", "From 2 November to 4 November: 3 of 30 days"),
    (date(2026, 11, 5), date(2026, 11, 5), "5 نوفمبر بس: يوم واحد من 30", "5 November only: 1 of 30 days"),
])
def test_a_slip_says_which_days_it_pays(hired, left, arabic, english):
    result = full_salary.calculate({"monthly_salary": 6000, "hire_date": hired, "left_on": left}, MONTH)
    pay = {**{k: v or 0 for k, v in result.items()}, "without_attendance": full_salary.worked(result["daily_breakdown"])}
    for lang, words in (("ar", arabic), ("en", english)):
        for width in (None, "80mm"):
            said = _said(slip.slip(_shop(lang), {"name": "Yasser"}, MONTH, pay, [], width=width))
            assert words in said and "6,000.00" in said and slip.WORDS[lang]["off"] not in said


def test_a_slip_says_when_its_month_was_approved_and_paid():
    pay, at = {**COUNTED}, datetime(2026, 12, 1, 12, tzinfo=UTC)
    who = {"name": "منى"}
    for given, said, void in (({}, "", True), ({"approved": at}, "اتعتمد 1 ديسمبر 2026", False), ({"approved": at, "paid": at}, "اتصرف 1 ديسمبر 2026", False)):
        page = _said(slip.slip(_shop(), who, MONTH, pay, RECORDS, **given))
        assert said in page and ("لسه ماتعتمدش" in page) is void
