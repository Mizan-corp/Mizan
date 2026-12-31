"""HR's two features (ADR-024): attendance and shifts, and cash advances. Whether the shop records attendance is one answer,
given on the payroll page or with the features. In the middle of a month it changes the pay of whole months only, says which
before it is saved, and never touches an approved one."""
import os
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.framework import features, questions
from app.framework.features import of_workspace
from app.platform.settings.audited import detail_of
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_hr_ready import MONTH, _client, _headers, _records, _scalar, _session, _workspace
from tests.test_hr_ready import cleanup_db_connections  # noqa: F401  (each test its own connections)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

BEFORE, NEXT = "2025-01", "2025-03"  # around MONTH, 2025-02


@pytest.fixture
def on_the_tenth(monkeypatch):
    """It is the 10th of MONTH, and can be moved."""
    def at(month: str, day: int) -> None:
        monkeypatch.setattr(clock, "now", lambda: datetime(int(month[:4]), int(month[5:]), day, 12, tzinfo=clock.TZ))
    at(MONTH, 10)
    return at


async def _punch(db, emp, month: str, *days: int) -> None:
    for day in days:
        at = date(int(month[:4]), int(month[5:]), day)
        await db.execute(text("INSERT INTO hr_attendance (id, tenant_id, employee_id, work_date, check_in, check_out, status) VALUES (:i, :t, :e, :d, :a, :b, 'present')"),
                         {"i": uuid.uuid4(), "t": current_tenant_id.get(), "e": emp, "d": at,
                          "a": datetime(at.year, at.month, at.day, 9, tzinfo=UTC), "b": datetime(at.year, at.month, at.day, 17, tzinfo=UTC)})
    await db.commit()


class Shop:
    def __init__(self, ws):
        self.ws, self.h = ws, _headers(ws, "admin")

    async def ok(self, method, path, **kw):
        async with _client() as c:
            r = await c.request(method, path, headers=self.h, **kw)
        assert r.status_code < 300, (path, r.status_code, r.text)
        return r.json() if r.content else None

    async def code(self, method, path, **kw) -> tuple[int, str | None]:
        async with _client() as c:
            r = await c.request(method, path, headers=self.h, **kw)
        return r.status_code, r.json().get("code") if "json" in r.headers.get("content-type", "") and isinstance(r.json(), dict) else None

    async def answer(self, yes: bool) -> None:
        await self.ok("PUT", "/settings/values", json={"values": {"hr.records_attendance": "yes" if yes else "no"}})

    async def calculated(self, month: str) -> dict:
        """{the first employee's net, and what the month is counted by}."""
        await self.ok("POST", "/hr/payroll/calculate", json={"month": month})
        row = next(e for e in await self.ok("GET", "/hr/payroll", params={"month": month}) if e["employee_id"] == str(self.ws["emps"][0]))
        return {"net": Decimal(str(row["net_salary"])), "whole": bool(row["without_attendance"])}

    async def approve(self, month: str) -> None:
        await self.ok("POST", "/hr/payroll/period/submit", params={"month": month})
        await self.ok("POST", "/hr/payroll/period/approve", params={"month": month})

    async def period(self, month: str) -> dict:
        return await self.ok("GET", "/hr/payroll/period", params={"month": month})


@pytest.fixture
async def shop():
    return Shop(await _workspace())


async def test_it_is_one_answer_wherever_it_is_given(shop, on_the_tenth):
    async def seen() -> tuple:
        values = (await shop.ok("GET", "/settings/pages"))["values"]
        return values["hr.records_attendance"], (await shop.ok("GET", "/hr/settings"))["records_attendance"], (await shop.ok("GET", "/settings/screens"))["features"].get("hr.attendance", False)

    assert await seen() == (None, None, True)  # never said: asked, and all there until it says no
    await shop.answer(False)
    assert await seen() == ("no", False, False)
    db, user = await _session(shop.ws)
    async with db:
        assert await features.turn(db, "hr.attendance", True, user)
        await db.commit()
    assert await seen() == ("yes", True, True)
    await shop.ok("PUT", "/hr/settings", json={"settings": {"records_attendance": False}})
    assert await seen() == ("no", False, False)
    # What the version before this one reads, for a release that is taken back.
    db, _ = await _session(shop.ws)
    async with db:
        assert await _scalar(db, "SELECT value FROM hr_settings WHERE tenant_id = :t AND key = 'records_attendance'", t=shop.ws["tid"]) == "False"
        # Once in the shop's audit trail for each change, by the name it was changed under.
        kept = (await db.execute(text("SELECT details FROM audit_log WHERE tenant_id = :t AND entity_type = 'settings' ORDER BY created_at"), {"t": shop.ws["tid"]})).scalars().all()
    assert ["hr.records_attendance" in d for d in kept] == [True, False, False] and all("hr.attendance" in d for d in kept[1:])
    said = detail_of("hr.attendance")  # and «مين عمل إيه» says it by its name
    assert said and (said.ar, said.words["True"], said.words["False"]) == ("الحضور والشيفتات", ("شغال", "On"), ("مقفول", "Off"))


async def test_turned_on_in_the_middle_of_a_month_it_counts_from_the_next(shop, on_the_tenth):
    a = shop.ws["emps"][0]
    await shop.answer(False)
    assert (await shop.calculated(BEFORE)) == {"net": Decimal("2600"), "whole": True}
    await shop.approve(BEFORE)

    said = await shop.ok("GET", "/hr/attendance/turning")
    assert said == {"records": False, "then": {"ar": "الحضور هيبدأ يتحسب من 1 مارس. الشهر ده بيتدفع كامل.", "en": "Attendance counts from 1 March. This month is paid in full."}}
    await shop.answer(True)
    assert (await shop.period(MONTH)) | {"basis": "full", "attendance_from": NEXT} == await shop.period(MONTH)

    # Recorded meanwhile: kept, shown, and this month's pay is what it was.
    db, _ = await _session(shop.ws)
    async with db:
        await _punch(db, a, MONTH, 11, 12)
        await _punch(db, a, NEXT, 3, 4)
    assert (await shop.ok("GET", "/hr/attendance", params={"month": MONTH}))["total"] == 2
    assert (await shop.calculated(MONTH)) == {"net": Decimal("2600"), "whole": True}
    assert (await shop.calculated(BEFORE) if (await shop.period(BEFORE))["status"] == "draft" else None) is None

    on_the_tenth(NEXT, 31)
    march = await shop.calculated(NEXT)
    assert not march["whole"] and 0 < march["net"] < 2600
    assert (await shop.period(NEXT))["attendance_from"] is None
    # The approved month is as it was approved.
    january = await shop.period(BEFORE)
    assert (january["status"], january["changed"], january["changed_rules"]) == ("approved", [], [])


async def test_turned_on_on_the_first_it_counts_from_that_day(shop, on_the_tenth):
    await shop.answer(False)
    on_the_tenth(MONTH, 1)
    assert (await shop.ok("GET", "/hr/attendance/turning"))["then"]["en"] == "Attendance counts from 1 February."
    await shop.answer(True)
    assert (await shop.period(MONTH))["basis"] == "attendance" and (await shop.period(BEFORE))["basis"] == "full"


async def test_turned_off_in_the_middle_of_a_month_what_isnt_approved_is_paid_whole(shop, on_the_tenth):
    a = shop.ws["emps"][0]
    db, _ = await _session(shop.ws)
    async with db:
        await _records(db, True)
        for month in ("2024-12", BEFORE, MONTH):
            await _punch(db, a, month, 2, 3, 4)
    december = await shop.calculated("2024-12")
    assert not december["whole"] and december["net"] < 2600
    await shop.approve("2024-12")
    assert not (await shop.calculated(BEFORE))["whole"]

    said = (await shop.ok("GET", "/hr/attendance/turning"))["then"]
    assert said == {"ar": "الشهر ده هيتدفع كامل. يناير لسه من غير اعتماد، وهيتدفع كامل. الشهور المعتمدة زي ما هي.",
                    "en": "This month will be paid in full. January isn't approved yet, and will be paid in full. Approved months stay as they are."}
    await shop.answer(False)
    january = await shop.period(BEFORE)
    assert january["basis"] == "full" and january["changed_rules"] == ["records_attendance"]
    for month in (BEFORE, MONTH):
        assert (await shop.calculated(month)) == {"net": Decimal("2600"), "whole": True}
    approved = await shop.period("2024-12")
    assert (approved["changed"], approved["changed_rules"]) == ([], [])
    kept = next(e for e in await shop.ok("GET", "/hr/payroll", params={"month": "2024-12"}) if e["employee_id"] == str(a))
    assert Decimal(str(kept["net_salary"])) == december["net"] and not kept["without_attendance"]


async def test_the_first_answer_turns_nothing_on(shop, on_the_tenth):
    """A shop never asked before says yes on the 10th: its file holds the month's days, and they count."""
    assert (await shop.ok("GET", "/hr/attendance/turning")) == {"records": None, "then": None}
    await shop.answer(True)
    found = await shop.period(MONTH)
    assert (found["basis"], found["attendance_from"]) == ("attendance", None)


async def test_off_closes_what_is_new_and_leaves_what_was_recorded(shop, on_the_tenth):
    a = str(shop.ws["emps"][0])
    db, _ = await _session(shop.ws)
    async with db:
        await _punch(db, a, MONTH, 2)
    shift = await shop.ok("POST", "/hr/shifts", json={"name": "صباحي", "start_time": "09:00", "end_time": "17:00"})
    await shop.answer(False)
    off = (404, "feature_off")
    assert await shop.code("POST", "/hr/attendance", json={"employee_id": a, "work_date": f"{MONTH}-03", "check_in": "09:00"}) == off
    assert await shop.code("GET", "/hr/attendance/sample-file") == off
    assert await shop.code("POST", "/hr/attendance/import-csv", files={"file": ("x.csv", b"a,b")}) == off
    assert await shop.code("POST", "/hr/shifts", json={"name": "مسائي", "start_time": "12:00", "end_time": "20:00"}) == off
    assert await shop.code("DELETE", f"/hr/shifts/{shift['id']}") == off
    assert (await shop.ok("GET", "/hr/attendance", params={"employee_id": a}))["total"] == 1
    assert len(await shop.ok("GET", "/hr/shifts")) == 1


async def test_without_advances_no_cash_is_given_and_the_rest_goes_on(shop, on_the_tenth):
    a = str(shop.ws["emps"][0])
    give = {"employee_id": a, "date": f"{MONTH}-05", "safe_id": str(shop.ws["safe_id"])}
    await shop.answer(False)
    await shop.ok("POST", "/hr/advances", json={**give, "amount": 100, "record_type": "سلفة"})
    db, user = await _session(shop.ws)
    async with db:
        await features.turn(db, "hr.advances", False, user)
        await db.commit()
    assert await shop.code("POST", "/hr/advances", json={**give, "amount": 50, "record_type": "سلفة"}) == (404, "feature_off")
    for kind, amount in (("خصم", 30), ("مكافأة", 20)):
        await shop.ok("POST", "/hr/advances", json={"employee_id": a, "date": f"{MONTH}-06", "amount": amount, "record_type": kind})
    assert (await shop.calculated(MONTH))["net"] == Decimal("2490")  # 2600 - 100 already given - 30 + 20
    assert (await shop.ok("GET", "/hr/advances", params={"employee_id": a}))["total"] == 3


async def test_whether_someone_has_a_monthly_salary_is_answered_and_never_how_much(shop):
    a, b = shop.ws["emps"]
    person, stranger = shop.ws["users"]["cashier"], shop.ws["users"]["accountant"]
    db, _ = await _session(shop.ws)
    async with db:
        async def on(day: str, user=person):
            return await questions.ask(db, "person.salaried", user_id=user, day=date.fromisoformat(day))

        await db.execute(text("UPDATE hr_employees SET user_id = :u, hire_date = '2025-01-10' WHERE id = :e"), {"u": person, "e": a})
        assert [await on(d) for d in ("2025-01-09", "2025-01-10", "2025-06-01")] == [False, True, True]
        assert await on("2025-06-01", stranger) is False
        # Who left on the 14th had one up to the 14th.
        await db.execute(text("UPDATE hr_employees SET is_active = false, left_on = '2025-02-14' WHERE id = :e"), {"e": a})
        assert [await on(d) for d in ("2025-02-14", "2025-02-15")] == [True, False]
        await db.execute(text("UPDATE hr_employees SET user_id = :u, monthly_salary = 0 WHERE id = :e"), {"u": person, "e": b})
        assert await on("2025-02-15") is False
        # HR off: nobody knows, and that isn't a no.
        await db.execute(text("UPDATE tenants SET active_modules = active_modules - 'hr' WHERE id = :t"), {"t": shop.ws["tid"]})
        await db.commit()
        await bind_tenant(db, shop.ws["tid"])
        assert await on("2025-02-14") is None


async def test_a_shop_that_answered_before_the_feature_keeps_its_answer():
    from pathlib import Path

    from app.activities.general.modules import hr
    from app.db.base import engine
    from app.db.migrate import _execute_script

    sql = (Path(hr.__path__[0]) / "migrations/20261230_02_attendance_is_a_feature.sql").read_text(encoding="utf-8")
    shops = {value: await _workspace() for value in ("True", "False", "", "no row")}  # "": a row that says nothing
    for value, ws in shops.items():
        db, _ = await _session(ws)
        async with db:
            if value != "no row":
                await db.execute(text("INSERT INTO hr_settings (key, value) VALUES ('records_attendance', :v)"), {"v": value or None})
            await db.commit()
    async with engine.begin() as conn:
        for _ in range(2):  # a second time changes nothing
            await _execute_script(conn, sql)
    for value, ws in shops.items():
        db, _ = await _session(ws)
        async with db:
            assert (await of_workspace(db)).answered("hr.attendance") is {"True": True, "False": False}.get(value)
