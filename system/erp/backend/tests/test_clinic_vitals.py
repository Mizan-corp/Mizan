"""Vitals trends (#42): GET /clinic/patients/{id}/vitals-history is a clinical read."""
import os

import pytest

from tests.test_clinic_patient_access import _book, _client, _encounter, _env, _lab, _patient, _sql
from tests.test_clinic_referrals import _departments

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()


async def test_vitals_history_needs_the_record_and_is_logged():
    env = await _env()
    h = env["h"]
    async with _client() as c:
        pid = await _patient(c, env, "مريض السكر")
        assert (await _book(c, env, pid, "doc_a")).status_code == 200
        # Two visits, entered out of order; the second without glucose.
        second = {**_encounter(pid), "encounter_date": "2026-11-10", "bp_systolic": 150, "bp_diastolic": 95,
                  "heart_rate": 88, "spo2": 96, "temperature": 37.4}
        first = {**_encounter(pid), "encounter_date": "2026-10-01", "bp_systolic": 135, "bp_diastolic": 85,
                 "heart_rate": 76, "blood_glucose": 182}
        assert (await c.post("/clinic/encounters", json=second, headers=h["doc_a"])).status_code == 200
        assert (await c.post("/clinic/encounters", json=first, headers=h["doc_a"])).status_code == 200
        assert (await c.post("/clinic/encounters", json={**first, "blood_glucose": 5000}, headers=h["doc_a"])).status_code == 422
        lab = await c.post("/clinic/lab-orders", json={**_lab(pid), "test_name": "سكر صائم FBS"}, headers=h["doc_a"])
        await c.post(f"/clinic/lab-orders/{lab.json()['id']}/result", headers=h["lab"],
                     json={"result_value": "126", "numeric_value": 126, "unit": "mg/dL", "is_signed_off": True})

        # Not on the care team, and reception / lab: refused.
        for who in ("doc_b", "reception", "lab", "pharmacist"):
            r = await c.get(f"/clinic/patients/{pid}/vitals-history", headers=h[who])
            assert r.status_code == 403, who

        r = await c.get(f"/clinic/patients/{pid}/vitals-history", headers=h["doc_a"])
        assert r.status_code == 200, r.text
        data = r.json()
        assert [p["date"] for p in data["points"]] == ["2026-10-01", "2026-11-10"]
        assert data["points"][0]["blood_glucose"] == 182 and data["points"][1]["blood_glucose"] is None
        assert data["points"][1]["bp_systolic"] == 150 and data["points"][1]["bp_diastolic"] == 95
        assert data["points"][1]["spo2"] == 96 and data["points"][1]["temperature"] == 37.4
        assert [g["value"] for g in data["glucose_labs"]] == [126]

        logged = await _sql("SELECT how, rows FROM clinic_access_log WHERE patient_id = :p AND resource = 'vitals'", p=pid)
        assert logged == [("team", 3)]

        # Break-glass opens it for doc_b, and that is what the log says.
        assert (await c.post(f"/clinic/patients/{pid}/break-glass", json={"reason": "حالة طارئة في الطوارئ"},
                             headers=h["doc_b"])).status_code == 200
        assert (await c.get(f"/clinic/patients/{pid}/vitals-history", headers=h["doc_b"])).status_code == 200
        hows = {row[0] for row in await _sql("SELECT how FROM clinic_access_log WHERE patient_id = :p AND resource = 'vitals'", p=pid)}
        assert hows == {"team", "break_glass"}


VITALS = ("bp_systolic", "bp_diastolic", "heart_rate", "temperature", "spo2", "blood_glucose")


async def test_a_vital_nobody_measured_stays_empty():
    """Left empty, a visit was saved with 120/80, 72, 37 and 98 as if they had been measured."""
    env = await _env()
    h = env["h"]
    async with _client() as c:
        pid = await _patient(c, env, "مريض بلا قياسات")
        assert (await _book(c, env, pid, "doc_a")).status_code == 200
        visit = {k: v for k, v in _encounter(pid).items() if k not in VITALS}

        # Not sent at all, sent empty, and only the temperature taken.
        for sent, saved in (({}, {}), (dict.fromkeys(VITALS), {}), ({"temperature": 38.6}, {"temperature": 38.6})):
            r = await c.post("/clinic/encounters", json={**visit, **sent}, headers=h["doc_a"])
            assert r.status_code == 200, r.text
            expected = {**dict.fromkeys(VITALS), **saved}
            assert {k: r.json()[k] for k in VITALS} == expected
            listed = (await c.get("/clinic/encounters", params={"patient_id": pid}, headers=h["doc_a"])).json()
            row = next(e for e in listed if e["id"] == r.json()["id"])
            assert {k: row[k] for k in VITALS} == expected
        assert await _sql("SELECT count(bp_systolic), count(bp_diastolic), count(heart_rate), count(temperature), count(spo2) "
                          "FROM clinic_encounters WHERE patient_id = :p", p=pid) == [(0, 0, 0, 1, 0)]

        points = (await c.get(f"/clinic/patients/{pid}/vitals-history", headers=h["doc_a"])).json()["points"]
        assert [p["temperature"] for p in points if p["temperature"] is not None] == [38.6]
        assert all(p[k] is None for p in points for k in VITALS if k != "temperature")

        # What a referred doctor reads about the last visit.
        ped = (await _departments(c, env))["PED"]["id"]
        assert (await c.post("/clinic/schedules", headers=h["reception"], json={
            "doctor_user_id": str(env["users"]["doc_b"].id), "department_id": ped, "weekday": 2,
            "start_time": "10:00", "end_time": "12:00"})).status_code == 200
        r = await c.post("/clinic/referrals", headers=h["doc_a"], json={
            "patient_id": pid, "to_department_id": ped, "priority": "routine", "reason": "متابعة الحرارة"})
        assert r.status_code == 200, r.text
        assert (await c.post(f"/clinic/referrals/{r.json()['id']}/accept", json={}, headers=h["doc_b"])).status_code == 200
        last = (await c.get(f"/clinic/referrals/{r.json()['id']}", headers=h["doc_b"])).json()["last_encounter"]
        assert last["temperature"] == 38.6 and last["bp_systolic"] is None and last["spo2"] is None


async def test_what_cannot_be_a_reading_is_refused():
    env = await _env()
    h = env["h"]
    async with _client() as c:
        pid = await _patient(c, env, "مريض القراءات")
        assert (await _book(c, env, pid, "doc_a")).status_code == 200
        for wrong in ({"bp_systolic": 0}, {"bp_diastolic": 800}, {"heart_rate": 7}, {"temperature": 370}, {"spo2": 990}):
            r = await c.post("/clinic/encounters", json={**_encounter(pid), **wrong}, headers=h["doc_a"])
            assert r.status_code == 422, wrong
