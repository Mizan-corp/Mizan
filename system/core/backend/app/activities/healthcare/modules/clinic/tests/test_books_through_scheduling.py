"""An appointment and its booking are one record in two tables: the engine decides, and the clinic's old columns follow for one
release. What the release before wrote alone is brought in, by the migration or when it is next looked at."""
import uuid
from datetime import date, time

import pytest
from app.activities.general.modules.scheduling import service as scheduling
from app.activities.healthcare.modules.clinic import onto_scheduling
from app.activities.healthcare.modules.clinic import bookings
from app.activities.healthcare.modules.clinic.seed import seed_clinic_records
from app.db.base import AsyncSessionLocal
from app.framework import composition, samples
from app.platform.tenancy import activity_change, clock
from app.platform.tenancy.clock import TZ
from app.platform.tenancy.context import bind_tenant
from app.platform.tenancy.models import Tenant
from sqlalchemy import text
from tests.test_clinic_patient_access import _client, _env, _patient, _sql, cleanup_db_connections, pytestmark  # noqa: F401

MONDAY = "2027-01-04"
BOOKING = "SELECT b.*, a.status AS old_status, a.time_slot, a.appointment_date FROM clinic_appointments a LEFT JOIN scheduling_bookings b ON b.id::text = a.id WHERE a.id = :i"


async def _book(c, env, pid: str, slot: str = "10:00", **more):
    return await c.post("/clinic/appointments", headers=env["h"]["reception"], json={
        "patient_id": pid, "doctor_user_id": str(env["users"]["doc_a"].id), "department": "باطنة", "appointment_date": MONDAY,
        "time_slot": slot, "consultation_fee": 250, **more})


async def _old_row(env, pid: str, slot: str, *, row_id: str | None = None, status: str = "scheduled", doctor: str = "doc_a", room: str | None = None) -> str:
    """An appointment as the release before wrote it: its own row, and nothing in scheduling."""
    row_id = row_id or str(uuid.uuid4())
    u = env["users"][doctor]
    await _sql("INSERT INTO clinic_appointments (id, tenant_id, appointment_ref, patient_id, patient_name, doctor_name, doctor_user_id, department, room_id, "
               "appointment_date, time_slot, queue_number, status, consultation_fee, chief_complaint, reschedule_count, created_at, updated_at) "
               "VALUES (:i, :t, :r, :p, 'منى', :n, :d, 'باطنة', :room, :day, :slot, 1, :st, 200, '', 0, now(), now())",
               i=row_id, t=env["tenant_id"], r=f"APT-{row_id[:8]}", p=pid, n=u.full_name, d=u.id, day=MONDAY, slot=slot, st=status, room=room)
    return row_id


async def _migrate() -> None:
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await onto_scheduling.run(s)
        await s.commit()


async def test_the_old_columns_follow_the_booking():
    async with _client() as c:
        env = await _env()
        h, pid = env["h"]["reception"], await _patient(c, env, "منى حسن")
        made = await _book(c, env, pid)
        assert made.status_code == 200, made.text
        i = made.json()["id"]
        assert (made.json()["status"], made.json()["time_slot"]) == ("scheduled", "10:00")
        [row] = await _sql(BOOKING, i=i)
        assert (row.status, row.name, row.phone) == ("booked", "منى حسن", "0100000000")

        moved = await c.post(f"/clinic/appointments/{i}/reschedule", headers=h, json={"new_date": "2027-01-05", "new_time_slot": "11:30"})
        assert moved.status_code == 200, moved.text
        out = moved.json()
        assert (out["appointment_date"], out["time_slot"], out["reschedule_count"], out["rescheduled_from"]) == ("2027-01-05", "11:30", 1, f"{MONDAY} 10:00")
        for status, step in (("waiting", "arrived"), ("in_consultation", "started")):
            assert (await c.post(f"/clinic/appointments/{i}/status", headers=h, json={"status": status})).json()["status"] == status
            [row] = await _sql(BOOKING, i=i)
            assert (row.status, row.old_status) == (step, status)
        assert (await c.post(f"/clinic/appointments/{i}/status", headers=h, json={"status": "شغال"})).status_code == 400

        other = (await _book(c, env, pid, "12:00")).json()["id"]
        gone = await c.post(f"/clinic/appointments/{other}/cancel", headers=h, json={"reason": "سافر"})
        assert (gone.json()["status"], gone.json()["cancellation_reason"]) == ("cancelled", "سافر")
        assert (await _book(c, env, pid, "12:00")).status_code == 200


async def test_what_the_release_before_wrote_alone_is_shown_and_keeps_its_time():
    async with _client() as c:
        env = await _env()
        h, pid = env["h"]["reception"], await _patient(c, env, "منى حسن")
        old, words = await _old_row(env, pid, "10:30 AM"), await _old_row(env, pid, "بعد العصر")
        shown = {a["id"] for a in (await c.get("/clinic/appointments", headers=h)).json()["items"]}
        assert {old, words} <= shown
        assert (await _book(c, env, pid, "10:30")).status_code == 409
        [row] = await _sql(BOOKING, i=old)
        assert row.id is None  # the refusal undid the whole request
        assert (await c.post(f"/clinic/appointments/{old}/status", headers=h, json={"status": "waiting"})).json()["status"] == "waiting"
        [row] = await _sql(BOOKING, i=old)
        assert (row.status, row.old_status, row.time_slot, f"{row.starts_at.astimezone(TZ):%H:%M}") == ("arrived", "waiting", "10:30 AM", "10:30")
        # One whose time is in words changes in its own row, and gets a booking when it gets a time.
        assert (await c.post(f"/clinic/appointments/{words}/status", headers=h, json={"status": "waiting"})).json()["status"] == "waiting"
        timed = await c.post(f"/clinic/appointments/{words}/reschedule", headers=h, json={"new_date": MONDAY, "new_time_slot": "13:00"})
        assert timed.status_code == 200, timed.text
        assert (timed.json()["time_slot"], timed.json()["status"], timed.json()["rescheduled_from"]) == ("13:00", "scheduled", f"{MONDAY} بعد العصر")


async def test_what_the_release_before_changed_wins():
    """Booked here, then cancelled or moved by the release before: the time follows the clinic's row."""
    async with _client() as c:
        env = await _env()
        h, pid = env["h"]["reception"], await _patient(c, env, "منى حسن")
        gone, moved = (await _book(c, env, pid, "10:00")).json()["id"], (await _book(c, env, pid, "11:00")).json()["id"]
        await _sql("UPDATE clinic_appointments SET status = 'cancelled', cancellation_reason = 'سافر' WHERE id = :i AND tenant_id = :t", i=gone, t=env["tenant_id"])
        await _sql("UPDATE clinic_appointments SET time_slot = '12:00' WHERE id = :i AND tenant_id = :t", i=moved, t=env["tenant_id"])
        assert (await _book(c, env, pid, "10:00")).status_code == 200
        assert (await _book(c, env, pid, "12:00")).status_code == 409
        assert (await _book(c, env, pid, "11:00")).status_code == 200
        [row] = await _sql(BOOKING, i=gone)
        assert (row.status, row.old_status) == ("cancelled", "cancelled")
        assert (await c.post(f"/clinic/appointments/{moved}/status", headers=h, json={"status": "waiting"})).json()["time_slot"] == "12:00"


async def test_the_samples_leave_nothing_behind_once_their_day_was_opened():
    """Making a sample appointment's booking isn't an edit of it, and the doctor the samples invented goes with them."""
    async with _client() as c:
        env = await _env()
        t, h = env["tenant_id"], env["h"]["reception"]
        async with AsyncSessionLocal() as db:
            await bind_tenant(db, t)
            assert await seed_clinic_records(db, t)
            await db.commit()
        today = clock.today().isoformat()  # as the seeder writes it
        async with AsyncSessionLocal() as db:
            await bind_tenant(db, t)
            assert await bookings.catch_up(db, day=today)
            await db.commit()
        left = "SELECT (SELECT count(*) FROM scheduling_bookings WHERE tenant_id = :t), (SELECT count(*) FROM scheduling_resources WHERE tenant_id = :t)"
        assert (await _sql(left, t=t))[0][0] == 3
        pid = await _patient(c, env, "منى حسن")
        real = (await _book(c, env, pid)).json()["id"]
        async with AsyncSessionLocal() as db:
            await bind_tenant(db, t)
            plan = await samples.plan(db, uuid.UUID(str(t)))
            assert not any(plan.keep.values()) and len(plan.remove["clinic_appointments"]) == 3
            await samples.remove(db, uuid.UUID(str(t)), plan, env["users"]["reception"])
            await db.commit()
        assert tuple((await _sql(left, t=t))[0]) == (1, 1)
        assert [a["id"] for a in (await c.get("/clinic/appointments", headers=h)).json()["items"]] == [real]


async def test_a_deleted_patient_leaves_no_name_behind():
    async with _client() as c:
        env = await _env()
        pid = await _patient(c, env, "منى حسن")
        i = (await _book(c, env, pid)).json()["id"]
        assert (await c.delete(f"/clinic/patients/{pid}", headers=env["h"]["reception"])).status_code in (200, 204)
        assert (await _sql("SELECT count(*) FROM scheduling_bookings WHERE id = :i", i=i))[0][0] == 0


async def _deleted(env, how: str) -> None:
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        tenant = await s.get(Tenant, uuid.UUID(env["tenant_id"]))
        tenant.sector = "healthcare"
        await s.flush()
        if how == "turned off":
            await bind_tenant(s, tenant.id)
            await composition.turn_off(s, tenant, "clinic", None)
            await s.flush()
            await composition.delete_left(s, tenant, "clinic", None)
            await s.commit()
        else:
            change = activity_change.ActivityChange(tenant_id=tenant.id, from_activity="healthcare", to_activity="retail", data_mode="delete", status="requested")
            await activity_change.apply(s, change, tenant, None)


@pytest.mark.parametrize("how", ["turned off", "activity changed"])
async def test_deleting_the_clinics_data_leaves_no_name_behind(how):
    async with _client() as c:
        env, other = await _env(), await _env()
        booked = {}
        for e in (env, other):
            booked[e["tenant_id"]] = (await _book(c, e, await _patient(c, e, "منى حسن"))).json()["id"]
        t, hours, dep = env["tenant_id"], str(uuid.uuid4()), str(uuid.uuid4())
        await _sql("INSERT INTO clinic_departments (id, tenant_id, code, name, specialty_code, active) VALUES (:i, :t, 'IM', 'باطنة', '', true)", i=dep, t=t)
        await _sql("INSERT INTO clinic_doctor_schedules (id, tenant_id, doctor_user_id, department_id, weekday, start_time, end_time, slot_minutes, active) "
                   "VALUES (:i, :t, :d, :dep, 0, '10:00', '12:00', 20, true)", i=hours, t=t, d=env["users"]["doc_a"].id, dep=dep)
        await _migrate()
        async with AsyncSessionLocal() as s:  # booked by another part of the shop, not by the clinic
            await bind_tenant(s, uuid.UUID(t))
            await scheduling.book(s, name="سارة علي", phone="0111111111", by=None, day=date.fromisoformat(MONDAY))
            who = (await scheduling.person(s, name="كوافير")).id
            theirs = (await scheduling.save_hours(s, resource_id=who, weekday=1, starts=time(10), ends=time(12), slot_minutes=30)).id
            await s.commit()

        await _deleted(env, how)

        assert (await _sql("SELECT count(*) FROM clinic_patients WHERE tenant_id = :t", t=t))[0][0] == 0
        assert [tuple(r) for r in await _sql("SELECT name, phone FROM scheduling_bookings WHERE tenant_id = :t", t=t)] == [("سارة علي", "0111111111")]
        # The doctor's hours are over, else the same ones are refused if the clinic comes back. Another part's go on.
        active = "SELECT active FROM scheduling_hours WHERE id = :i"
        assert ((await _sql(active, i=hours))[0][0], (await _sql(active, i=theirs))[0][0]) == (False, True)
        assert (await _sql("SELECT name FROM scheduling_bookings WHERE id = :i", i=booked[other["tenant_id"]]))[0][0] == "منى حسن"


async def test_the_migration_copies_every_row_it_can_read_and_turns_scheduling_on():
    async with _client() as c:
        env = await _env()
        t, h, pid = env["tenant_id"], env["h"]["reception"], await _patient(c, env, "منى حسن")
        await _sql("UPDATE tenants SET active_modules = '[\"clinic\"]' WHERE id = :t", t=t)
        dep, room, hours = (str(uuid.uuid4()) for _ in range(3))
        await _sql("INSERT INTO clinic_departments (id, tenant_id, code, name, specialty_code, active) VALUES (:i, :t, 'IM', 'باطنة', '', true)", i=dep, t=t)
        await _sql("INSERT INTO clinic_rooms (id, tenant_id, name, active) VALUES (:i, :t, 'غرفة 1', true)", i=room, t=t)
        await _sql("INSERT INTO clinic_doctor_schedules (id, tenant_id, doctor_user_id, department_id, room_id, weekday, start_time, end_time, slot_minutes, active) "
                   "VALUES (:i, :t, :d, :dep, :r, 0, '10:00', '12:00', 20, true)", i=hours, t=t, d=env["users"]["doc_a"].id, dep=dep, r=room)
        first = await _old_row(env, pid, "10:00 AM", room=room)
        over = await _old_row(env, pid, "10:10")
        done = await _old_row(env, pid, "10:20", status="completed")
        words, named = await _old_row(env, pid, "بعد العصر"), await _old_row(env, pid, "11:00", row_id=f"old-{uuid.uuid4().hex[:8]}")

        await _migrate()
        await _migrate()  # nothing twice
        assert (await _sql("SELECT active_modules FROM tenants WHERE id = :t", t=t))[0][0] == ["clinic", "scheduling"]
        rows = {str(r.id): r for r in await _sql("SELECT * FROM scheduling_bookings WHERE tenant_id = :t", t=t)}
        assert set(rows) == {first, over, done} and not {words, named} & set(rows)
        assert [(rows[i].status, rows[i].squeezed, (rows[i].ends_at - rows[i].starts_at).seconds // 60) for i in (first, over, done)] == [
            ("booked", False, 20), ("booked", True, 20), ("done", False, 20)]
        takes = await _sql("SELECT booking_id, takes_time FROM scheduling_booking_resources WHERE tenant_id = :t", t=t)
        assert sorted((str(x.booking_id), x.takes_time) for x in takes) == sorted([(first, True), (first, True), (over, False), (done, False)])
        [old] = await _sql("SELECT time_slot, status FROM clinic_appointments WHERE id = :i", i=first)
        assert tuple(old) == ("10:00 AM", "scheduled")  # the clinic's own rows are as they were

        slots = (await c.get("/clinic/schedule/slots", headers=h, params={"doctor_user_id": str(env["users"]["doc_a"].id), "date": MONDAY})).json()["slots"]
        assert [(s["time"], s["available"]) for s in slots][:4] == [("10:00", False), ("10:20", True), ("10:40", True), ("11:00", True)]
        assert (await _book(c, env, pid, "10:00")).status_code == 409
        assert (await _book(c, env, pid, "11:20")).status_code == 200


async def test_a_clinic_that_only_has_the_clinic_on_can_book():
    async with _client() as c:
        env = await _env()
        await _sql("UPDATE tenants SET active_modules = '[\"healthcare_clinic\"]' WHERE id = :t", t=env["tenant_id"])
        pid = await _patient(c, env, "منى حسن")
        made = await _book(c, env, pid)  # before the migration too
        assert made.status_code == 200 and made.json()["time_slot"] == "10:00", made.text
        await _migrate()
        assert (await _sql("SELECT active_modules FROM tenants WHERE id = :t", t=env["tenant_id"]))[0][0] == ["healthcare_clinic", "scheduling"]
