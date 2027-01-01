"""Nobody is left out of a month's payroll in silence.

Old code: an employee added after the month was calculated, or whose start date was moved back into it, had no pay in it, and
neither sending nor approving it said so: it was approved a whole salary short. Now whoever the calculation would put in the month
and has no pay in it is a change like the others (recalculation.py), by the calculation's own choice of people
(payroll.load_month_employees), so nobody else is named.
"""
import os
import uuid
from datetime import date

import pytest
from sqlalchemy import text

from tests.test_hr_ready import MONTH, _client, _headers, _scalar, _session, _workspace, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

NEXT = "2025-03"
WITH_AND_WITHOUT = pytest.mark.parametrize("records", [False, True], ids=["whole salaries", "attendance"])


class Shop:
    """Two employees of 2600 each, their February 2025 calculated."""

    def __init__(self, c, ws):
        self.c, self.ws, self.h = c, ws, _headers(ws, "admin")

    async def ok(self, method: str, path: str, body: dict | None = None, **params):
        r = await self.c.request(method, path, json=body, params=params, headers=self.h)
        assert r.status_code < 300, r.text
        return r.json() if r.content else None

    async def records(self, yes: bool) -> None:
        await self.ok("PUT", "/hr/settings", {"settings": {"records_attendance": yes}})

    async def calculate(self) -> float:
        return (await self.ok("POST", "/hr/payroll/calculate", {"month": MONTH}))["total"]

    async def step(self, name: str):
        body = {"safe_id": str(self.ws["safe_id"])} if name == "pay" else None
        return await self.c.post(f"/hr/payroll/period/{name}", params={"month": MONTH}, json=body, headers=self.h)

    async def until(self, status: str) -> None:
        reached = ["draft", "review", "approved", "paid"]
        for name in ("submit", "approve", "pay")[reached.index((await self.period())["status"]):reached.index(status)]:
            r = await self.step(name)
            assert r.status_code == 200, r.text
        assert (await self.period())["status"] == status

    async def period(self) -> dict:
        return await self.ok("GET", "/hr/payroll/period", month=MONTH)

    async def changed(self) -> dict[str, list]:
        return {p["name"]: [(c["what"], c.get("hired", c.get("to"))) for c in p["changes"]] for p in (await self.period())["changed"]}

    async def paid(self) -> dict[str, float]:
        return {e["emp_name"]: float(e["net_salary"]) for e in await self.ok("GET", "/hr/payroll", month=MONTH)}

    async def hire(self, name: str, on: str | None = None, salary: str = "7800") -> str:
        return (await self.ok("POST", "/hr/employees", {"name": name, "monthly_salary": salary, "hire_date": on}))["id"]

    async def edit(self, who: str, **values) -> None:
        await self.ok("PUT", f"/hr/employees/{who}", values)

    async def stop(self, who: str, day: str | None = None) -> None:
        await self.ok("DELETE", f"/hr/employees/{who}", **({"last_day": day} if day else {}))


@pytest.fixture
async def shop():
    ws = await _workspace()
    async with _client() as c:
        yield Shop(c, ws)


@WITH_AND_WITHOUT
async def test_who_was_added_after_the_calculation_is_named_until_it_is_done_again(shop, records):
    await shop.records(records)
    later = await shop.hire("ياسر", "2025-03-05")
    await shop.calculate()
    before = await shop.paid()
    assert len(before) == 2 and await shop.changed() == {}

    await shop.hire("سارة", "2025-02-01")
    assert await shop.changed() == {"سارة": [("missing", "2025-02-01")]}
    refused = await shop.step("submit")
    assert refused.status_code == 409 and "سارة (اتضاف بعد الحساب)" in refused.json()["detail"]
    assert (await shop.period())["status"] == "draft"
    await shop.calculate()
    assert (await shop.paid()).keys() == {*before, "سارة"} and await shop.changed() == {}
    assert (await shop.step("submit")).status_code == 200

    # A start date moved back into the month, while it waits for the approval.
    await shop.edit(later, hire_date="2025-02-15")
    refused = await shop.step("approve")
    assert refused.status_code == 409 and "ياسر (اتضاف بعد الحساب)" in refused.json()["detail"]
    assert (await shop.period())["status"] == "review"
    total = await shop.calculate()
    approved = await shop.step("approve")
    assert approved.status_code == 200 and approved.json()["total"] == total == sum((await shop.paid()).values())
    if not records:
        assert total == 2 * 2600 + 7800 + 3900  # 14 days of 28


@WITH_AND_WITHOUT
async def test_an_approved_month_says_who_isnt_in_it_and_is_paid_as_approved(shop, records):
    await shop.records(records)
    await shop.calculate()
    await shop.until("approved")
    before, total = await shop.paid(), (await shop.period())["approved_amount"]
    await shop.hire("سارة", "2025-02-01")
    await shop.edit(str(shop.ws["emps"][0]), monthly_salary="9000")
    said = await shop.changed()
    assert said.pop("سارة") == [("missing", "2025-02-01")] and [w for [(w, _)] in said.values()] == ["salary"]
    await shop.until("paid")
    # Paid as it was approved. What changed for who is in it is the next month's; who isn't in it is still said.
    assert await shop.changed() == {"سارة": [("missing", "2025-02-01")]}
    assert await shop.paid() == before and (await shop.period())["approved_amount"] == total
    db, _ = await _session(shop.ws)
    async with db:
        assert await _scalar(db, "SELECT count(*) FROM hr_payroll_entries WHERE tenant_id = :t", t=shop.ws["tid"]) == 2
        assert float(await _scalar(db, "SELECT balance FROM safes WHERE id = :s", s=shop.ws["safe_id"])) == 10000 - sum(before.values())


@WITH_AND_WITHOUT
async def test_opened_again_it_takes_them_in(shop, records):
    await shop.records(records)
    await shop.calculate()
    await shop.until("approved")
    await shop.hire("سارة", "2025-02-01")
    await shop.ok("POST", "/hr/payroll/period/reopen", month=MONTH)
    await shop.calculate()
    assert "سارة" in await shop.paid() and await shop.changed() == {}
    await shop.until("approved")


@WITH_AND_WITHOUT
@pytest.mark.parametrize("status", ["draft", "approved", "paid"])
async def test_nobody_else_is_named(shop, records, status):
    """Whoever is named is whom calculating again puts in the month, and nobody else."""
    await shop.records(records)
    away = await shop.hire("كان سايب ورجع", "2024-01-01")
    await shop.stop(away, "2025-01-20")
    await shop.calculate()
    before = await shop.paid()
    await shop.until(status)

    await shop.hire("بدأ بعده", "2025-03-01")
    left = await shop.hire("ساب قبله", "2024-01-01")
    await shop.stop(left, "2025-01-31")
    inside = await shop.hire("ساب في نصه", "2024-01-01")
    await shop.stop(inside, "2025-02-10")
    unknown = await shop.hire("موقوف من غير تاريخ", "2024-01-01")
    await shop.stop(unknown)
    await shop.edit(away, is_active=True)  # back now, long after the month
    await shop.hire("من غير تاريخ تعيين")
    db, _ = await _session(shop.ws)
    async with db:
        await db.execute(text("UPDATE hr_employees SET left_on = NULL WHERE id = :e"), {"e": unknown})
        await db.commit()
    another = await _workspace()  # nor anybody of another shop
    assert another["tid"] != shop.ws["tid"]

    # Whole salaries pay who left inside the month by their days; attendance leaves out whoever is stopped, and the page says so apart.
    expected = {} if records else {"ساب في نصه": [("left", "2025-02-10")] if status == "draft" else [("missing", "2024-01-01")]}
    if status == "draft":  # the calculation takes both, so they are asked about; an approved month knows of neither
        expected["من غير تاريخ تعيين"], expected["كان سايب ورجع"] = [("missing", None)], [("missing", "2024-01-01")]
    assert await shop.changed() == expected
    if status == "draft":
        refused = (await shop.step("submit")).json()["detail"]
        assert "من غير تاريخ تعيين (اتضاف بعد الحساب، ومن غير تاريخ تعيين)" in refused and "كان سايب ورجع (رجع الشغل بعد الحساب)" in refused
        await shop.calculate()
        assert (await shop.paid()).keys() - before.keys() == expected.keys() and await shop.changed() == {}
        assert (await shop.step("submit")).status_code == 200


@WITH_AND_WITHOUT
async def test_a_start_date_answers_who_has_none(shop, records):
    await shop.records(records)
    await shop.calculate()
    new = await shop.hire("جديد")
    assert (await shop.step("submit")).status_code == 409
    await shop.edit(new, hire_date="2025-03-02")
    assert await shop.changed() == {} and (await shop.step("submit")).status_code == 200


async def test_who_was_added_during_an_approved_month_with_no_start_date_is_named(shop):
    await shop.records(False)
    await shop.calculate()
    await shop.until("approved")
    new = await shop.hire("جديد")
    assert await shop.changed() == {}
    db, _ = await _session(shop.ws)
    async with db:  # added on the month's last evening in Cairo, not after it
        await db.execute(text("UPDATE hr_employees SET created_at = '2025-02-28 21:30+00' WHERE id = :e"), {"e": new})
        await db.commit()
        assert await shop.changed() == {"جديد": [("missing", None)]}
        await db.execute(text("UPDATE hr_employees SET created_at = '2025-02-28 22:30+00' WHERE id = :e"), {"e": new})
        await db.commit()
        assert await shop.changed() == {}


async def test_who_came_back_before_the_month_ended_is_named_in_an_approved_one(shop):
    await shop.records(False)
    back = await shop.hire("رجع", "2024-01-01")
    await shop.stop(back, "2025-01-20")
    await shop.calculate()
    await shop.until("paid")
    await shop.edit(back, is_active=True)
    assert await shop.changed() == {}
    db, _ = await _session(shop.ws)
    async with db:
        await db.execute(text("UPDATE hr_audit_log SET created_at = '2025-02-11 09:00+00' "
                              "WHERE tenant_id = :t AND entity_id = :e AND action_type = 'start'"), {"t": shop.ws["tid"], "e": back})
        await db.commit()
    assert await shop.changed() == {"رجع": [("missing", "2024-01-01")]}


@WITH_AND_WITHOUT
async def test_a_month_calculated_by_older_code(shop, records):
    """Its entries don't say what they were calculated from."""
    await shop.records(records)
    await shop.calculate()
    db, _ = await _session(shop.ws)
    async with db:
        await db.execute(text("UPDATE hr_payroll_entries SET calculated_from = NULL WHERE tenant_id = :t"), {"t": shop.ws["tid"]})
        await db.commit()
    assert await shop.changed() == {}
    await shop.hire("سارة", "2025-02-01")
    assert await shop.changed() == {"سارة": [("missing", "2025-02-01")]}
    assert (await shop.step("submit")).status_code == 409


async def test_a_month_paid_by_attendance_stays_so_when_the_shop_stops_recording_it(shop):
    """Attendance left out who had stopped, and whole salaries wouldn't have: the month isn't read by today's rule."""
    await shop.records(True)
    gone = await shop.hire("ساب في نصه", "2024-01-01")
    await shop.stop(gone, "2025-02-10")
    await shop.calculate()
    await shop.until("paid")
    await shop.records(False)
    assert await shop.changed() == {}


async def test_a_month_calculated_with_nobody_in_it_isnt_sent_empty(shop):
    await shop.records(False)
    for who in shop.ws["emps"]:
        await shop.edit(str(who), hire_date="2025-03-01")
    await shop.calculate()
    assert await shop.paid() == {}
    await shop.edit(str(shop.ws["emps"][0]), hire_date="2025-02-01")
    assert (await shop.step("submit")).status_code == 409 and len(await shop.changed()) == 1
    await shop.calculate()
    assert (await shop.step("submit")).status_code == 200


async def test_a_branchs_manager_reads_no_name_or_salary_here(shop):
    await shop.records(False)
    await shop.calculate()
    await shop.hire("سارة", "2025-02-01")
    db, _ = await _session(shop.ws)
    async with db:
        for code in ("B1", "B2"):
            await db.execute(text("INSERT INTO warehouses (id, tenant_id, code, name, is_active) VALUES (:i, :t, :c, :c, true)"),
                             {"i": uuid.uuid4(), "t": shop.ws["tid"], "c": code})
        await db.execute(text("UPDATE users SET all_branches = false WHERE id = :u"), {"u": shop.ws["users"]["accountant"]})
        await db.commit()
    theirs = _headers(shop.ws, "accountant")
    for r in (await shop.c.get("/hr/payroll/period", params={"month": MONTH}, headers=theirs),
              await shop.c.post("/hr/payroll/period/submit", params={"month": MONTH}, headers=theirs),
              await shop.c.get("/hr/payroll", params={"month": MONTH}, headers=theirs)):
        assert r.status_code == 403 and "سارة" not in r.text and "7800" not in r.text


def test_it_is_said_as_the_page_says_it():
    from app.activities.general.modules.hr.services.recalculation import _say

    assert _say({"what": "missing", "hired": date(2025, 2, 1).isoformat(), "back": False}) == "اتضاف بعد الحساب"
    assert _say({"what": "missing", "hired": None, "back": False}) == "اتضاف بعد الحساب، ومن غير تاريخ تعيين"
    assert _say({"what": "missing", "hired": "2024-01-01", "back": True}) == "رجع الشغل بعد الحساب"
