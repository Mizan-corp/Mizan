"""The payroll rules on their settings page: said as a shop says them, kept as the engine reads them. An hour late
costs itself and the engine's multiplier on top; the shift of whoever has none is one line; and how the months are
paid is shown as it is, never guessed."""
import os

import pytest
from sqlalchemy import text

from app.platform.tenancy.context import current_tenant_id
from tests.test_hr_ready import _attend, _client, _headers, _session, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _shop(role="admin"):
    ws = await _workspace()
    db, _ = await _session(ws)
    async with db:  # that shop has answered; this one is asked
        await db.execute(text("DELETE FROM hr_settings WHERE tenant_id = :t"), {"t": ws["tid"]})
        await db.commit()
    h = _headers(ws, role)
    c = _client()

    async def page() -> dict:
        got = (await c.get("/settings/pages", headers=h)).json()
        return {name.removeprefix("hr."): v for name, v in got["values"].items() if name.startswith("hr.")} | {"now": got["now"].get("payroll")}

    async def save(**values):
        return await c.put("/settings/values", headers=h, json={"values": {f"hr.{k}": v for k, v in values.items()}})

    return ws, h, c, page, save


async def test_the_page_says_the_rules_as_the_shop_does_and_the_engine_gets_its_own():
    ws, h, c, page, save = await _shop()
    async with c:
        fresh = await page()
        assert (fresh["weekend_day"], fresh["days_in_month"], fresh["late_hour_costs"], fresh["default_shift"]) == ("fri", None, None, "")
        saved = await save(records_attendance="yes", weekend_day="sun", late_hour_costs=1.5, default_shift="10:00-18:30", days_in_month=30)
        assert saved.status_code == 200, saved.text
        kept = (await c.get("/hr/settings", headers=h)).json()
        assert (kept["records_attendance"], kept["weekend_day"], float(kept["late_penalty_multiplier"])) == (True, 6, 0.5)
        assert (kept["default_shift_start_hour"], kept["default_shift_end_hour"], kept["days_in_month"]) == ("10:00", "18:30", 30)
        now = await page()
        assert (now["weekend_day"], now["late_hour_costs"], now["default_shift"]) == ("sun", 1.5, "10:00-18:30")
        assert now["now"] == {"ar": "30 يوم في الشهر", "en": "30 days a month"}
        # Emptied, a rule is gone.
        assert (await save(late_hour_costs=None, default_shift="")).status_code == 200
        kept = (await c.get("/hr/settings", headers=h)).json()
        assert [kept[k] for k in ("late_penalty_multiplier", "default_shift_start_hour", "default_shift_end_hour", "days_in_month")] == [None, None, None, 30]
        # HR's own log says what changed, by the engine's names.
        log = (await c.get("/hr/audit-log", headers=h, params={"entity_type": "payroll_settings"})).json()["items"]
        assert log[0]["details"]["late_penalty_multiplier"] == {"from": 0.5, "to": None}


async def test_the_days_and_the_paid_leave_are_the_shops_to_answer():
    """Neither has a usual one. The rest is saved while they aren't answered; an answer is changed, and never emptied."""
    _, h, c, page, save = await _shop()
    async with c:
        assert (await save(records_attendance="yes", grace_period_minutes=15)).status_code == 200
        now = await page()
        assert (now["days_in_month"], now["paid_leave_days"], now["now"]["en"]) == (None, None, "How many days is a salary divided by?")
        assert (await save(days_in_month=26, paid_leave_days=0)).status_code == 200
        for key in ("days_in_month", "paid_leave_days"):
            got = await save(**{key: None})
            assert got.status_code == 422 and set(got.json()["problems"]) == {f"hr.{key}"}, got.text
        now = await page()
        assert (now["days_in_month"], now["paid_leave_days"]) == (26, 0)


async def test_what_makes_no_sense_is_refused_under_its_own_field():
    _, h, c, page, save = await _shop()
    async with c:
        before = await page()
        for wrong, field in (({"days_in_month": 26.5}, "days_in_month"), ({"late_hour_costs": 0.5}, "late_hour_costs"), ({"default_shift": "10:00-"}, "default_shift"),
                             ({"default_shift": "10:00-10:00"}, "default_shift"), ({"apply_missing_checkout_penalty": True}, "missing_checkout_penalty_hours"),
                             ({"records_attendance": None}, "records_attendance"), ({"weekend_day": "4"}, "weekend_day")):
            got = await save(**wrong)
            assert got.status_code == 422 and set(got.json()["problems"]) == {f"hr.{field}"}, (wrong, got.text)
        assert await page() == before
        assert (await save(apply_missing_checkout_penalty=True, missing_checkout_penalty_hours=2)).status_code == 200


async def test_how_the_months_are_paid_is_shown_as_it_is():
    ws, h, c, page, save = await _shop()
    async with c:
        fresh = await page()  # nothing recorded and nothing said: the page asks
        assert (fresh["records_attendance"], fresh["now"]["en"]) == (None, "Do you record attendance?")
        db, _ = await _session(ws)
        async with db:
            await _attend(db, ws["emps"][0], 3)
            await db.commit()
        assert (await page())["records_attendance"] == "yes"  # the months are counted from it
        assert (await save(days_in_month=28)).status_code == 200
        assert (await c.get("/hr/settings", headers=h)).json()["records_attendance"] is None  # and saving something else decides nothing
        assert (await save(records_attendance="no")).status_code == 200
        now = await page()
        assert (now["records_attendance"], now["days_in_month"], now["now"]["en"]) == ("no", 28, "Full salary, no attendance")


async def test_whoever_has_no_say_in_salaries_doesnt_see_it():
    _, h, c, page, save = await _shop("cashier")
    async with c:
        assert await page() == {"now": None}
        assert (await save(days_in_month=20)).status_code in (403, 404)
