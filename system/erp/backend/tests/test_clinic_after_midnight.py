"""Between midnight and 2 am the server's own clock (UTC) is still on yesterday: the clinic works on Cairo's day."""
import os
from datetime import datetime

import pytest

from app.activities.healthcare.modules.clinic.models import ClinicInpatientBed
from app.activities.healthcare.modules.clinic.routes.charts import _day
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from tests.test_clinic_patient_access import _book, _client, _env, _lab, _patient, _sql

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

HALF_PAST_MIDNIGHT = datetime(2030, 1, 15, 0, 30, tzinfo=clock.TZ)


@pytest.fixture(autouse=True)
async def at_half_past_midnight(monkeypatch):
    from app.db.base import engine
    await engine.dispose()
    monkeypatch.setattr(clock, "now", lambda: HALF_PAST_MIDNIGHT)
    yield
    await engine.dispose()


async def test_the_summary_counts_the_day_that_began():
    env = await _env()
    async with _client() as c:
        for name, day in (("مريض النهارده", "2030-01-15"), ("مريض امبارح", "2030-01-14")):
            r = await _book(c, env, await _patient(c, env, name), "doc_a")
            assert r.status_code == 200, r.text
            await _sql("UPDATE clinic_appointments SET appointment_date = :d, status = 'waiting' WHERE id = :i", d=day, i=r.json()["id"])
        await _sql("UPDATE clinic_appointments SET status = 'completed' WHERE appointment_date = '2030-01-14' AND tenant_id = :t", t=env["tenant_id"])
        seen = (await c.get("/clinic/summary", headers=env["h"]["reception"])).json()
        assert (seen["today_appointments_count"], seen["waiting_queue_count"]) == (1, 1)


async def test_a_bed_is_taken_and_charged_by_the_day_that_began():
    env = await _env()
    async with AsyncSessionLocal() as s:
        bed = ClinicInpatientBed(tenant_id=env["tenant_id"], bed_code="B-1", ward_name="الباطنة", room_number="1", bed_type="عادي", daily_rate=100)
        s.add(bed)
        await s.commit()
        bed_id = bed.id
    async with _client() as c:
        pid, h = await _patient(c, env, "مريض التنويم"), env["h"]["nurse"]
        r = await c.post(f"/clinic/beds/{bed_id}/admit", headers=h, json={"patient_id": pid, "patient_name": "x", "admission_date": ""})
        assert r.status_code == 200 and r.json()["admission_date"] == "2030-01-15", r.text
        await _sql("UPDATE clinic_inpatient_beds SET admission_date = '2030-01-13' WHERE id = :i", i=bed_id)
        r = await c.post(f"/clinic/beds/{bed_id}/discharge", headers=h)
        assert r.status_code == 200 and (r.json()["billed_days"], r.json()["charge"]) == (2, 200), r.text


async def test_a_result_is_dated_the_day_it_was_signed():
    env = await _env()
    h = env["h"]
    async with _client() as c:
        pid = await _patient(c, env, "مريض السكر")
        assert (await _book(c, env, pid, "doc_a")).status_code == 200
        lab = await c.post("/clinic/lab-orders", json={**_lab(pid), "test_name": "سكر صائم FBS"}, headers=h["doc_a"])
        r = await c.post(f"/clinic/lab-orders/{lab.json()['id']}/result", headers=h["lab"],
                         json={"result_value": "126", "numeric_value": 126, "unit": "mg/dL", "is_signed_off": True})
        assert r.status_code == 200, r.text
        await _sql("UPDATE clinic_lab_orders SET signed_off_at = :at WHERE id = :i", at=HALF_PAST_MIDNIGHT, i=lab.json()["id"])
        seen = (await c.get(f"/clinic/patients/{pid}/vitals-history", headers=h["doc_a"])).json()
        assert [g["date"] for g in seen["glucose_labs"]] == ["2030-01-15"]
    assert _day("", HALF_PAST_MIDNIGHT.astimezone(clock.ZoneInfo("UTC"))) == "2030-01-15"  # a visit with no date of its own
