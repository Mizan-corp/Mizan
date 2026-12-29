"""The payslip (hr/services/slip.py): its lines make its net, whatever the month held, on both papers and in both languages."""
import html
import os
import re
from datetime import UTC, date, datetime
from decimal import Decimal as D
from pathlib import Path

import pytest

from sqlalchemy import text

from app.activities.general.modules.hr.services import full_salary, payroll, payslips, slip
from app.platform.printing.sheet import Shop
from app.platform.tenancy.context import current_tenant_id
from tests.test_hr_ready import _client, _headers, _session, _workspace
from tests.test_payroll_recalculation import _entry, _give, _run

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
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<(style|script).*?</\1>", "", page, flags=re.S))))


@pytest.mark.parametrize("change, records, line", [
    ({}, RECORDS, None),
    ({"bonus": 350, "net_salary": 4314.5}, RECORDS, ("Change to the bonuses", D(150), False)),
    ({"deductions": 0, "net_salary": 4264.5}, RECORDS, ("Change to the deductions", D(-100), True)),  # forgiven
    ({"deductions": 130, "net_salary": 4134.5}, [RECORDS[0], RECORDS[2]], ("Change to the deductions", D(130), True)),
    ({"drawer_variance": -75, "net_salary": 4089.5}, RECORDS, ("Drawer difference", D(75), True)),
    ({"drawer_variance": 10, "net_salary": 4174.5}, RECORDS, ("Drawer difference", D(10), False)),
    ({"base_pay": 500, "net_salary": 0, "advances_carried": 335.5}, RECORDS, ("Rest of the advances, deducted next month", D("-335.50"), True)),
    ({"base_pay": 0, "overtime_pay": 0, "bonus": 0, "advances": 0, "net_salary": 0}, [RECORDS[1]], ("Deductions the pay couldn't cover", D("-125.50"), True)),
])
def test_the_lines_make_the_net(change, records, line):
    pay = {**COUNTED, **change}
    items = slip.lines(pay, records, "بدل انتقال", "en")
    assert _sum(items) == D(str(pay["net_salary"]))
    if line:
        [found] = [i for i in items if i.name == line[0]]
        assert (found.name, found.value, found.off) == line
        by_hand = line[0].startswith(("Change", "Drawer"))
        assert ("بدل انتقال" in found.why) is by_hand
        # A note nobody was told is printed: the line says only that it was changed, and by how much.
        old = slip.lines(pay, records, "", "en")
        assert _sum(old) == D(str(pay["net_salary"]))
        assert [i for i in old if i.name == "Changed by management"] == ([slip.Item("Changed by management", "", *line[1:])] if by_hand else [])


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
    pay = result
    for lang, words in (("ar", arabic), ("en", english)):
        for width in (None, "80mm"):
            said = _said(slip.slip(_shop(lang), {"name": "Yasser"}, MONTH, pay, [], width=width))
            assert words in said and "6,000.00" in said and slip.WORDS[lang]["off"] not in said


def test_a_slip_says_when_its_month_was_approved_and_paid():
    pay, at = {**COUNTED}, datetime(2026, 12, 1, 12, tzinfo=UTC)
    who = {"name": "منى"}
    for given, said, void in (({}, "", True), ({"approved": at}, "اتعتمد 1 ديسمبر 2026", False), ({"approved": at, "paid": at}, "اتصرف 1 ديسمبر 2026", False)):
        page = _said(slip.slip(_shop(), who, MONTH, pay, RECORDS, **given))
        assert said in page and ("لسه ما اتعتمدش" in page) is void


@pytest.mark.parametrize("change, records, net, arabic, english", [
    ({"net_salary": 2800.5, "base_pay": 3636}, RECORDS, "2,800.50", "فقط ألفان وثمانمائة جنيه وخمسون قرشًا لا غير",
     "Two thousand eight hundred Egyptian pounds and fifty piastres only"),
    ({k: 0 for k in COUNTED if k not in ("base_salary", "no_shift")}, [], "0.00", "فقط صفر جنيه لا غير", "Zero Egyptian pounds only"),
    ({"net_salary": 0, "base_pay": 500, "deductions": 2000, "advances": 0}, [{**RECORDS[1], "amount": D(2000)}, RECORDS[0]], "0.00",
     "فقط صفر جنيه لا غير", "Zero Egyptian pounds only"),  # the deductions ate it all
])
def test_the_net_is_said_in_words(change, records, net, arabic, english):
    pay = {**COUNTED, **change}
    for lang, words, uncovered in (("ar", arabic, "خصم المرتب ما غطّاهوش"), ("en", english, "Deductions the pay couldn't cover")):
        assert _sum(slip.lines(pay, records, "", lang)) == D(str(pay["net_salary"]))
        for width in (None, "80mm", "58mm"):
            said = _said(slip.slip(_shop(lang), {"name": "منى"}, MONTH, pay, records, width=width))
            assert net in said and words in said and (uncovered in said) is (pay["deductions"] == 2000), said


# ── What the month kept ──────────────────────────────────────────────────────────────────────

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
FEB = "2025-02"


@pytest.fixture
async def shop():
    from app.db.base import engine
    await engine.dispose()
    ws = await _workspace()
    db, user = await _session(ws)
    async with db:
        await db.execute(text("INSERT INTO hr_settings (key, value) VALUES ('records_attendance', 'False')"))
        await db.commit()
        yield ws, db, user
    await engine.dispose()
    current_tenant_id.set(None)


async def _slip(db, emp, lang="ar") -> str:
    return _said(await payslips.employee_report(db, emp, FEB, "ticket", lang))


@needs_db
async def test_a_note_is_printed_only_once_it_was_written_knowing_that(shop):
    ws, db, user = shop
    emp = ws["emps"][0]
    await _run(db, user, FEB, "calculate")
    # As the app before this one sent it, and as one not refreshed yet still does.
    url, said = f"/hr/payroll/{(await _entry(db, emp))['id']}", {"bonus": "200", "deductions": "0", "drawer_variance": "0"}
    await db.commit()

    async def save(**more) -> str:
        async with _client() as c:
            answer = await c.put(url, headers=_headers(ws, "admin"), json={**said, **more})
        assert answer.status_code == 200, answer.text
        await db.rollback()
        return await _slip(db, emp)

    old = await save(notes="غلطة منه وسامحناه")
    assert "تعديل من الإدارة 200.00" in old and "غلطة" not in old and "2,800.00" in old
    # Opened on the new screen and saved with the note as it was: still not printed.
    assert "غلطة" not in await save(notes="غلطة منه وسامحناه", notes_on_slip=False, bonus="250")
    new = await save(notes="بدل انتقال", notes_on_slip=True)
    assert "تعديل على المكافآت" in new and "بدل انتقال" in new and "تعديل من الإدارة" not in new
    # Kept while only the amount changes, and through a recalculation; gone with the note.
    assert "بدل انتقال" in await save(notes="بدل انتقال", bonus="300")
    await _run(db, user, FEB, "calculate")
    assert "بدل انتقال" in await _slip(db, emp)
    assert "تعديل من الإدارة" in await save(notes=None, notes_on_slip=True)


@needs_db
async def test_an_approved_months_slip_prints_what_was_approved_whatever_changes_since(shop):
    ws, db, user = shop
    emp = ws["emps"][0]
    await _give(db, user, ws, "300", date(2025, 2, 6))
    await _give(db, user, ws, "50", date(2025, 2, 7), "مكافأة")
    await _run(db, user, FEB, "calculate", "submit", "approve")
    before = {lang: await _slip(db, emp, lang) for lang in ("ar", "en")}
    assert "2,350.00" in before["ar"]
    await db.execute(text("UPDATE hr_employees SET monthly_salary = 9000, hire_date = '2025-02-20', shift_schedule = NULL WHERE id = :e"), {"e": emp})
    await db.execute(text("UPDATE hr_settings SET value = 'True' WHERE tenant_id = :t AND key = 'records_attendance'"), {"t": ws["tid"]})
    await db.execute(text("UPDATE hr_advances SET amount = amount * 2, note = 'اتغيّرت' WHERE tenant_id = :t"), {"t": ws["tid"]})
    await db.commit()
    await _give(db, user, ws, "70", date(2025, 2, 20), "خصم")
    assert {lang: await _slip(db, emp, lang) for lang in ("ar", "en")} == before


@needs_db
async def test_an_old_month_that_doesnt_add_up_says_by_how_much(shop):
    """Approved before its records and the part of the salary earned were kept: what was stored is printed, and the rest is a line."""
    ws, db, user = shop
    emp = ws["emps"][0]
    await _give(db, user, ws, "50", date(2025, 2, 7), "مكافأة")
    await _run(db, user, FEB, "calculate", "submit", "approve")
    await db.execute(text("""UPDATE hr_payroll_entries SET base_pay = NULL, calculated_from = NULL, daily_breakdown = NULL, actual_working_days = 20,
                             bonus = 80, net_salary = 2080 WHERE tenant_id = :t AND employee_id = :e"""), {"t": ws["tid"], "e": emp})
    await db.commit()
    said = await _slip(db, emp)
    # The bonus as stored: the one recorded (50) isn't all of it, and nobody is said to have changed it.
    for part in ("المرتب 20 يوم حضور 2,600.00", "مكافأة 80.00", "فرق عن الصافي المتسجل تفاصيل الشهر ده مش محفوظة كلها 600.00", "2,080.00"):
        assert part in said, (part, said)
    assert "50.00" not in said and "تعديل من الإدارة" not in said
    assert "Difference from the net on record" in await _slip(db, emp, "en")
    # And the other way: a net above its lines.
    await db.execute(text("UPDATE hr_payroll_entries SET net_salary = 2700 WHERE tenant_id = :t AND employee_id = :e"), {"t": ws["tid"], "e": emp})
    await db.commit()
    said = await _slip(db, emp)
    assert "فرق عن الصافي المتسجل" in said and " 20.00" in said and "المخصوم" not in said
