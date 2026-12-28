"""What a clinic left empty is asked for or stays empty: a visit was billed 250, a lab test 150 and a bed
1,200 without anyone setting a price, in the name of a doctor who doesn't work there."""
import os
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.db.base import AsyncSessionLocal
from tests.test_clinic_patient_access import _book, _client, _encounter, _env, _lab, _next_slot, _patient, _rx, _sql

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()


def _without(body: dict, *keys: str) -> dict:
    return {k: v for k, v in body.items() if k not in keys}


async def _invoices(pid: str) -> list[float]:
    return [float(r[0]) for r in await _sql("SELECT total FROM clinic_invoices WHERE patient_id = :p ORDER BY created_at", p=pid)]


async def test_a_visit_is_billed_only_the_fee_typed():
    env = await _env()
    h = env["h"]["reception"]
    async with _client() as c:
        pid = await _patient(c, env, "مريض الأتعاب")
        visit = {"patient_id": pid, "doctor_user_id": str(env["users"]["doc_a"].id), "department": "باطنة",
                 "appointment_date": "2026-11-14"}
        for wrong in ({}, {"consultation_fee": None}, {"consultation_fee": -5}):
            r = await c.post("/clinic/appointments", headers=h, json={**visit, "time_slot": _next_slot(), **wrong})
            assert r.status_code == 422, wrong
        for fee in (0, 175.5):
            r = await c.post("/clinic/appointments", headers=h, json={**visit, "time_slot": _next_slot(), "consultation_fee": fee})
            assert r.status_code == 200 and r.json()["consultation_fee"] == fee
            assert (await c.post(f"/clinic/appointments/{r.json()['id']}/status", headers=h, json={"status": "completed"})).status_code == 200
        assert await _invoices(pid) == [175.5]  # the free visit has none


async def test_a_lab_test_is_billed_only_the_price_typed():
    env = await _env()
    h = env["h"]
    async with _client() as c:
        pid = await _patient(c, env, "مريض التحاليل")
        assert (await _book(c, env, pid, "doc_a")).status_code == 200
        assert (await c.post("/clinic/lab-orders", json=_without(_lab(pid), "test_fee"), headers=h["doc_a"])).status_code == 422
        for fee in (0, 90):
            order = {**_without(_lab(pid), "specimen_barcode"), "test_fee": fee}
            r = await c.post("/clinic/lab-orders", json=order, headers=h["doc_a"])
            assert r.status_code == 200, r.text
            # No range was entered, and the sample carries its order's own number.
            assert r.json()["reference_range"] == "" and r.json()["specimen_barcode"] == r.json()["order_ref"]
            assert (await c.post(f"/clinic/lab-orders/{r.json()['id']}/result", headers=h["lab"],
                                 json={"result_value": "سليم"})).status_code == 200
        assert await _invoices(pid) == [90]


async def test_a_prescription_has_the_dose_the_doctor_wrote():
    env = await _env()
    async with _client() as c:
        pid = await _patient(c, env, "مريض الروشتة")
        assert (await _book(c, env, pid, "doc_a")).status_code == 200
        for wrong in ({"dosage": ""}, {"frequency": ""}, {"duration_days": 0}, {"duration_days": None}):
            assert (await c.post("/clinic/prescriptions", json={**_rx(pid), **wrong}, headers=env["h"]["doc_a"])).status_code == 422, wrong
        assert (await c.post("/clinic/prescriptions", json=_without(_rx(pid), "duration_days"), headers=env["h"]["doc_a"])).status_code == 422


async def test_the_doctor_is_the_one_signed_in_or_the_one_chosen():
    env = await _env()
    h, users = env["h"], env["users"]
    async with _client() as c:
        pid = await _patient(c, env, "مريض الطبيب")
        assert (await _book(c, env, pid, "doc_a")).status_code == 200
        for path, body in (("encounters", _encounter(pid)), ("prescriptions", _rx(pid)), ("lab-orders", _lab(pid))):
            mine = await c.post(f"/clinic/{path}", json=_without(body, "doctor_name"), headers=h["doc_a"])
            assert mine.status_code == 200, mine.text
            assert (mine.json()["doctor_name"], mine.json()["doctor_user_id"]) == (users["doc_a"].full_name, str(users["doc_a"].id))
            other = await c.post(f"/clinic/{path}", json={**body, "doctor_user_id": str(users["doc_b"].id)}, headers=h["doc_a"])
            assert (other.json()["doctor_name"], other.json()["doctor_user_id"]) == (users["doc_b"].full_name, str(users["doc_b"].id))
            nurse = await c.post(f"/clinic/{path}", json={**body, "doctor_user_id": str(users["nurse"].id)}, headers=h["doc_a"])
            assert nurse.status_code == 400


async def test_a_manager_says_which_doctor():
    """Managers hold every clinic permission without being the doctor."""
    from app.activities.healthcare.modules.healthcare_clinic.service import writing_doctor
    env = await _env()
    doc = env["users"]["doc_a"]
    manager = SimpleNamespace(id=env["users"]["manager"].id, tenant_id=env["tenant_id"], full_name="مدير العيادة", username="m",
                              effective_permissions=frozenset({"clinic", "clinic:doctor"}))
    async with AsyncSessionLocal() as s:
        with pytest.raises(HTTPException) as refused:
            await writing_doctor(s, manager, None)
        assert refused.value.status_code == 400
        assert await writing_doctor(s, manager, str(doc.id)) == (doc.id, doc.full_name)


async def test_a_new_file_says_nothing_nobody_recorded():
    env = await _env()
    async with _client() as c:
        r = await c.post("/clinic/patients", headers=env["h"]["reception"], json={
            "patient_mrn": "MRN-EMPTY", "full_name": "مريض جديد", "national_id": "1", "phone": "0100", "gender": "أنثى",
            "date_of_birth": ""})
        assert r.status_code == 200, r.text
        assert await _sql("SELECT blood_group, allergies, chronic_conditions, date_of_birth, insurance_provider FROM clinic_patients WHERE id = :p",
                          p=r.json()["id"]) == [("", "", "", "", "")]


@pytest.mark.parametrize("currency, written", [(None, "ج.م"), ("SAR", "ر.س")])
async def test_a_bed_is_billed_at_its_rate_in_the_shops_currency(currency, written):
    from app.activities.healthcare.modules.healthcare_clinic.models import ClinicInpatientBed
    env = await _env()
    h = env["h"]
    bed = {"tenant_id": env["tenant_id"], "bed_code": "B-1", "ward_name": "الباطنة", "room_number": "1", "bed_type": "عادي"}
    async with AsyncSessionLocal() as s:
        s.add(ClinicInpatientBed(**bed))
        with pytest.raises(IntegrityError):  # a bed with no rate isn't given one
            await s.commit()
    async with AsyncSessionLocal() as s:
        row = ClinicInpatientBed(**bed, daily_rate=850)
        s.add(row)
        await s.commit()
        bed_id = row.id
    if currency:
        await _sql("INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, 'currency', :c)", t=env["tenant_id"], c=currency)
    async with _client() as c:
        pid = await _patient(c, env, "مريض التنويم")
        assert (await c.post(f"/clinic/beds/{bed_id}/admit", headers=h["nurse"], json={
            "patient_id": pid, "patient_name": "x", "admission_date": date.today().isoformat()})).status_code == 200
        r = await c.post(f"/clinic/beds/{bed_id}/discharge", headers=h["nurse"])
        assert r.status_code == 200, r.text
        assert r.json()["charge"] == 850
        assert f"850 {written}" in r.json()["invoice"]["charges"][0]["description"]
