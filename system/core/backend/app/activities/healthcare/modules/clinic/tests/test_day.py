"""Reception's day: who is here, what each owes, someone who walked in, and the payment with the next appointment in one step."""
import uuid
from datetime import timedelta

from app.db.base import AsyncSessionLocal
from app.framework import shape
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.test_clinic_patient_access import _client, _env, _patient, _sql, cleanup_db_connections, pytestmark  # noqa: F401


async def _day(c, h) -> dict:
    out = (await c.get("/clinic/day", headers=h)).json()
    return {r["name"]: r for r in out["rows"]} | {"doctors": [d["name"] for d in out["doctors"]]}


async def _walk_in(c, env, name: str = "ليلى كريم", **more):
    return await c.post("/clinic/day/people", headers=env["h"]["reception"], json={
        "name": name, "phone": "01001234567", "doctor_user_id": str(env["users"]["doc_a"].id), **more})


async def _status(c, env, i: str, *statuses: str) -> None:
    for s in statuses:
        r = await c.post(f"/clinic/appointments/{i}/status", headers=env["h"]["reception"], json={"status": s})
        assert r.status_code == 200, r.text


async def _safe(env) -> str:
    """Where a desk with no shift of its own puts what it takes."""
    safe = str(uuid.uuid4())
    await _sql("INSERT INTO safes (id, tenant_id, name, safe_type, balance, is_active) VALUES (:i, :t, 'الخزنة', 'permanent', 0, true)", i=safe, t=env["tenant_id"])
    return safe


async def test_someone_who_walks_in_waits_at_once_with_a_name_and_a_phone():
    async with _client() as c:
        env = await _env()
        made = await _walk_in(c, env)
        assert made.status_code == 200, made.text
        row = (await _day(c, env["h"]["reception"]))["ليلى كريم"]
        assert (row["id"], row["status"], row["at"], row["phone"], row["fee"], row["left"]) == (made.json()["id"], "waiting", "", "01001234567", None, None)
        assert row["since"][:13] in {f"{clock.now() - timedelta(minutes=m):%Y-%m-%dT%H}" for m in (0, 5)}  # the clinic's hour, not UTC's
        assert row["doctor_user_id"] == str(env["users"]["doc_a"].id)
        # Nothing was invented about her, and her doctor may open her file.
        [p] = await _sql("SELECT national_id, gender, date_of_birth, blood_group, allergies FROM clinic_patients WHERE id = :i", i=row["patient_id"])
        assert tuple(p) == ("", "", "", "", "")
        assert (await c.get(f"/clinic/patients/{row['patient_id']}", headers=env["h"]["doc_a"])).status_code == 200
        # Again, with the file she has now.
        again = await _walk_in(c, env, name="", patient_id=row["patient_id"])
        assert again.status_code == 200
        assert (await _sql("SELECT count(*) FROM clinic_patients WHERE tenant_id = :t", t=env["tenant_id"]))[0][0] == 1
        assert (await _walk_in(c, env, name=" ")).status_code == 400


async def test_an_appointment_for_someone_with_no_file_yet_opens_one():
    async with _client() as c:
        env = await _env()
        tomorrow = (clock.today() + timedelta(days=1)).isoformat()
        made = await _walk_in(c, env, at={"date": tomorrow, "time": "10:00"})
        assert made.status_code == 200, made.text
        [row] = await _sql("SELECT patient_name, appointment_date, time_slot, status, consultation_fee, fee_not_said FROM clinic_appointments WHERE id = :i", i=made.json()["id"])
        assert tuple(row) == ("ليلى كريم", tomorrow, "10:00", "scheduled", 0, True)  # never empty: the release before can't read that
        # The time is taken: no second file is left behind.
        assert (await _walk_in(c, env, name="سلمى", at={"date": tomorrow, "time": "10:00"})).status_code == 409
        assert (await _sql("SELECT count(*) FROM clinic_patients WHERE tenant_id = :t", t=env["tenant_id"]))[0][0] == 1


async def test_the_day_says_who_waits_who_is_inside_and_what_is_owed():
    async with _client() as c:
        env = await _env()
        h, pid, today = env["h"]["reception"], await _patient(c, env, "منى حسن"), clock.today().isoformat()
        booked = [(await c.post("/clinic/appointments", headers=h, json={
            "patient_id": pid, "doctor_user_id": str(env["users"]["doc_a"].id), "department": "باطنة", "appointment_date": today, "time_slot": at,
            "consultation_fee": 300})).json()["id"] for at in ("10:00", "11:00", "12:00")]
        await _status(c, env, booked[0], "waiting", "in_consultation", "completed")
        await _status(c, env, booked[1], "waiting", "in_consultation")
        await _status(c, env, booked[2], "cancelled")
        rows = {r["at"]: r for r in (await c.get("/clinic/day", headers=h)).json()["rows"]}
        assert {at: (r["status"], r["left"]) for at, r in rows.items()} == {"10:00": ("completed", "300.00"), "11:00": ("in_consultation", None)}
        # Whoever doesn't take money isn't told any.
        nurse = {r["at"]: r for r in (await c.get("/clinic/day", headers=env["h"]["doc_a"])).json()["rows"]}
        assert nurse["10:00"]["left"] is None and nurse["10:00"]["fee"] is None


async def test_the_payment_and_the_next_appointment_are_one_step():
    async with _client() as c:
        env = await _env()
        h = env["h"]["reception"]
        i = (await _walk_in(c, env)).json()["id"]
        await _status(c, env, i, "in_consultation", "completed")
        later = (clock.today() + timedelta(days=14)).isoformat()
        safe = await _safe(env)
        take = lambda **body: c.post(f"/clinic/day/{i}/collect", headers=h, json={"safe_id": safe, **body})  # noqa: E731
        assert (await take(amount=100)).status_code == 400  # nobody said the price
        # The time was taken meanwhile: no money is taken, and the price isn't kept.
        other = await _patient(c, env, "عمر شريف")
        assert (await c.post("/clinic/appointments", headers=h, json={
            "patient_id": other, "doctor_user_id": str(env["users"]["doc_a"].id), "department": "باطنة", "appointment_date": later, "time_slot": "10:20",
            "consultation_fee": 300})).status_code == 200
        assert (await take(fee=300, amount=300, next={"date": later, "time": "10:20"})).status_code == 409
        assert tuple((await _sql("SELECT consultation_fee, fee_not_said FROM clinic_appointments WHERE id = :i", i=i))[0]) == (0, True)
        assert (await _sql("SELECT count(*) FROM clinic_invoices WHERE tenant_id = :t", t=env["tenant_id"]))[0][0] == 0

        part = await take(fee=300, amount=100, next={"date": later, "time": "11:00"})
        assert part.status_code == 200, part.text
        assert part.json()["left"] == "200.00"
        assert tuple((await _sql("SELECT consultation_fee, fee_not_said FROM clinic_appointments WHERE id = :i", i=i))[0]) == (300, False)
        [after] = await _sql("SELECT patient_name, appointment_date, time_slot, status, consultation_fee, fee_not_said FROM clinic_appointments WHERE id = :i", i=part.json()["next_id"])
        assert tuple(after) == ("ليلى كريم", later, "11:00", "scheduled", 0, True)
        assert (await _day(c, h))["ليلى كريم"]["left"] == "200.00"
        assert (await take(amount=300)).status_code == 400  # more than what is left
        assert (await take(amount=200)).json()["left"] == "0.00"
        assert (await take(amount=200)).status_code == 400  # a second press
        [bill] = await _sql("SELECT paid_amount, status FROM clinic_invoices WHERE tenant_id = :t", t=env["tenant_id"])
        assert tuple(bill) == (300, "paid")
        assert (await c.post(f"/clinic/day/{i}/collect", headers=env["h"]["doc_a"], json={"amount": 1})).status_code == 403


async def test_another_clinic_sees_and_takes_nothing():
    async with _client() as c:
        env, other = await _env(), await _env()
        i = (await _walk_in(c, env)).json()["id"]
        assert (await c.get("/clinic/day", headers=other["h"]["reception"])).json()["rows"] == []
        assert (await c.post(f"/clinic/day/{i}/collect", headers=other["h"]["reception"], json={"amount": 0})).status_code == 404
        assert (await c.post("/clinic/day/people", headers=env["h"]["reception"], json={"name": "سلمى", "doctor_user_id": str(uuid.uuid4())})).status_code in (400, 404)


async def test_an_insured_patient_with_no_price_yet_pays_only_his_part():
    async with _client() as c:
        env = await _env()
        made = (await _walk_in(c, env)).json()["id"]
        await _sql("UPDATE clinic_patients SET copay_percent = 15 WHERE tenant_id = :t", t=env["tenant_id"])
        await _status(c, env, made, "in_consultation", "completed")
        row = (await _day(c, env["h"]["reception"]))["ليلى كريم"]
        assert (row["fee"], row["left"], float(row["insured"])) == (None, None, 15.0)
        safe = await _safe(env)
        pay = lambda amount: c.post(f"/clinic/day/{made}/collect", headers=env["h"]["reception"],  # noqa: E731
                                    json={"fee": "33.30", "amount": amount, "safe_id": safe})
        assert (await pay("33.30")).status_code == 400  # 15% is 4.995: a half piaster goes up, to the insurer
        done = await pay("28.30")
        assert (done.status_code, float(done.json()["left"])) == (200, 0.0)


async def test_twenty_percent_from_the_insurer_leaves_the_patient_eighty():
    async with _client() as c:
        env = await _env()
        h = env["h"]["reception"]
        # What the new patient's window sends when 20 is typed under «التأمين بيدفع %».
        r = await c.post("/clinic/patients", headers=h, json={
            "patient_mrn": "MRN-20", "full_name": "سلمى عادل", "national_id": "29001010101234", "phone": "01001112233", "gender": "أنثى", "date_of_birth": "1990-01-01",
            "blood_group": "", "allergies": "", "chronic_conditions": "", "insurance_provider": "بوبا", "insurance_policy_no": "B-1", "copay_percent": 20})
        assert r.status_code == 200, r.text
        i = (await _walk_in(c, env, name="سلمى عادل", patient_id=r.json()["id"])).json()["id"]
        await _status(c, env, i, "in_consultation", "completed")
        assert float((await _day(c, h))["سلمى عادل"]["insured"]) == 20
        pay = lambda amount, safe: c.post(f"/clinic/day/{i}/collect", headers=h, json={"fee": "300", "amount": amount, "safe_id": safe})  # noqa: E731
        safe = await _safe(env)
        assert (await pay("300", safe)).status_code == 400
        assert (await pay("240", safe)).json()["left"] == "0.00"
        [bill] = await _sql("SELECT total, insurance_amount, patient_amount, paid_amount FROM clinic_invoices WHERE tenant_id = :t", t=env["tenant_id"])
        assert tuple(bill) == (300, 60, 240, 240)


async def test_a_branch_without_a_waiting_list_sends_a_booking_straight_in():
    async with _client() as c:
        env = await _env()
        h, today = env["h"]["reception"], clock.today().isoformat()
        booked = (await _walk_in(c, env, at={"date": today, "time": "23:40"})).json()["id"]
        assert (await _day(c, h))["ليلى كريم"]["waits"]
        await _sql("INSERT INTO workspace_choices (tenant_id, name, place_id, value) VALUES (:t, 'clinic.waiting_list', :t, 'off')", t=env["tenant_id"])
        refused = await c.post(f"/clinic/appointments/{booked}/status", headers=h, json={"status": "waiting"})
        assert (refused.status_code, refused.json()["code"]) == (404, "feature_off")
        # In to the doctor, back when it was pressed by mistake, in again and out: none of it needs the list.
        await _status(c, env, booked, "in_consultation", "waiting", "in_consultation", "completed")
        assert (await _walk_in(c, env, name="سلمى")).status_code == 200
        day = await _day(c, h)
        assert [(day[n]["status"], day[n]["waits"]) for n in ("ليلى كريم", "سلمى")] == [("completed", False), ("waiting", False)]


async def test_who_waits_and_who_is_inside_stop_closing_the_clinic_and_nobody_is_named():
    async with _client() as c:
        env = await _env()
        waits = [(await _walk_in(c, env, name)).json()["id"] for name in ("ليلى كريم", "سلمى", "هدى")]

        async def stops(name: str) -> list[tuple[str, str]]:
            async with AsyncSessionLocal() as s:
                await bind_tenant(s, uuid.UUID(env["tenant_id"]))
                left = (await shape.play(s, [shape.Press(name, False)])).unfinished
                return [(w["text"], w["text_en"]) for w in left.work] if left else []

        assert await stops("clinic.waiting_list") == [("3 مرضى مستنيين", "3 patients are waiting")]
        await _status(c, env, waits[0], "in_consultation")
        assert await stops("clinic") == [("مريض واحد عند الدكتور", "One patient is with the doctor"), ("مريضين مستنيين", "2 patients are waiting")]
        await _status(c, env, waits[0], "completed")
        await _sql("UPDATE clinic_appointments SET appointment_date = '2026-01-05' WHERE tenant_id = :t", t=env["tenant_id"])
        assert await stops("clinic") == []  # nobody is still waiting since then
