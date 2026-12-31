"""Any admin reads the audit trail, whether or not they treat the patient: the clinic writes who, what, when and which record there,
and what it wrote before it knew better is cleaned by migration 20261229_05."""
import ast
import json
import uuid
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import text

from app.activities.healthcare.modules.clinic import audit_without_medical_details as cleaning
from app.db.base import AsyncSessionLocal
from tests.test_clinic_patient_access import _client, _env, _patient, _sql, cleanup_db_connections, pytestmark  # noqa: F401

CLINIC = Path(cleaning.__file__).parent
SAYS = {"audit_log": (6, 7), "_audit": (4, 5)}  # which arguments are the details and the sentence
# Numbers of records, names of people, places and departments, times, steps and money. Never what a patient complains of, has, takes
# or was tested for, and never a sentence somebody typed.
MAY_SAY = {
    "ref", "appointment_ref", "encounter_ref", "rx_ref", "order_ref", "invoice_ref", "claim_ref", "referral_ref", "consent_ref", "bed_code", "code",
    "id", "patient_id", "user_id", "doctor_user_id", "to_doctor", "patient_mrn",
    "full_name", "patient_name", "current_patient_name", "doctor_name", "name", "insurance_provider", "role",
    "appointment_date", "new_date", "time_slot", "old_slot", "start_time", "end_time", "weekday", "WEEKDAYS_AR", "expires_at", "days",
    "status", "old_status", "active", "data",  # `data`: an image's bytes, for its size
    "amount", "total", "total_charge", "total_med_cost", "insurance_amount", "claimed_amount", "approved_amount", "qty_dispensed", "safe_id", "wallet_id",
}


def _said(node: ast.AST) -> Iterator[str]:
    """What an expression reads: `diagnosis` for payload.diagnosis, and for payload.diagnosis.strip() too."""
    called = {id(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)}
    through = {id(n.value) for n in ast.walk(node) if isinstance(n, ast.Attribute) and id(n) not in called}
    through |= {id(n.value) for n in ast.walk(node) if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant)}
    for n in ast.walk(node):
        if id(n) in called or id(n) in through:
            continue
        if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant):
            yield str(n.slice.value)
        elif isinstance(n, ast.Attribute):
            yield n.attr
        elif isinstance(n, ast.Name):
            yield n.id


def _entries(source: str) -> Iterator[tuple[int, set[str]]]:
    tree = ast.parse(source)
    wrapper = {id(n) for f in ast.walk(tree) if isinstance(f, ast.AsyncFunctionDef) and f.name in SAYS for n in ast.walk(f)}
    for call in ast.walk(tree):
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in SAYS and id(call) not in wrapper:
            texts = [a for i, a in enumerate(call.args) if i in SAYS[call.func.id]] + [k.value for k in call.keywords if k.arg in ("changes", "note")]
            yield call.lineno, {word for t in texts for word in _said(t)}


def test_no_action_of_the_clinic_writes_a_medical_detail_to_the_audit_trail():
    found, wrong = 0, []
    for file in sorted(CLINIC.rglob("*.py")):
        if "tests" in file.relative_to(CLINIC).parts:
            continue
        source = file.read_text(encoding="utf-8")
        if "audit.service import" in source:  # one way in, or an entry could be written that is never read here
            assert "import log as audit_log" in source and "log_many" not in source, file
        for line, words in _entries(source):
            found += 1
            wrong += [f"{file.relative_to(CLINIC)}:{line} says {word!r}" for word in sorted(words - MAY_SAY)]
    assert found > 30
    assert not wrong, "The audit trail is read by admins who treat nobody. Leave it on its own record, or add it to MAY_SAY if it says nothing medical."


def test_the_check_sees_a_detail_however_it_is_written():
    source = '''async def f():
    await audit_log(db, "e", "a", u.id, u.full_name, None, {"x": payload.icd10_code, "y": found.strip(), "z": row["result"]}, f"{rx.medication_name[:9]}")
    await _audit(db, u, "e", "a", {}, note)'''
    assert [words for _, words in _entries(source)] == [{"icd10_code", "found", "result", "medication_name"}, {"note"}]


async def test_what_was_written_before_keeps_who_and_which_record_and_loses_the_rest(capsys):
    async with _client() as c:
        env = await _env()
        pid = await _patient(c, env, "منى حسن")
    tenant, branch = env["tenant_id"], str(uuid.uuid4())
    await _sql("INSERT INTO warehouses (id, tenant_id, code, name, warehouse_type, is_active) VALUES (:i, :t, :c, 'المعادي', 'showroom', true)", i=branch, t=tenant, c=branch[:8])
    await _sql("INSERT INTO clinic_encounters (id, tenant_id, encounter_ref, patient_id, patient_name, doctor_name, department, encounter_date, "
               "chief_complaint, icd10_code, icd10_description, clinical_notes, warehouse_id) "
               "VALUES (:i, :t, 'ENC-1', :p, 'منى حسن', 'د. سارة', 'باطنة', '2026-11-14', '', '', '', '', :w)", i=str(uuid.uuid4()), t=tenant, p=pid, w=branch)

    async def wrote(entity: str, action: str, details: dict | str | None, reason: str) -> str:
        made = str(uuid.uuid4())
        await _sql("INSERT INTO audit_log (id, tenant_id, entity_type, action_type, user_name, details, reason) VALUES (:i, :t, :e, :a, 'د. سارة', :d, :r)",
                   i=made, t=tenant, e=entity, a=action, r=reason, d=details if isinstance(details, str | None) else json.dumps(details, ensure_ascii=False))
        return made

    await _sql("DELETE FROM audit_log WHERE tenant_id = :t", t=tenant)
    every = {key: "E11.9" for _, _, others in cleaning.STAYS.values() for key in others} | {"patient_id": pid, "patient_name": "منى حسن", "patient": "منى حسن"}
    medical = {k: "E11.9 سكر" for k in ("icd10", "medication", "test_name", "result", "is_critical", "reason", "note", "ward", "kind", "modality",
                                        "original_name", "to_department", "priority")}
    for (entity, action), (_, ref, others) in cleaning.STAYS.items():
        await wrote(entity, action, medical | {k: every[k] for k in others if k.startswith("patient")} | ({ref: "ENC-1"} if ref else {}), "كشف: E11.9 سكر")
    broken = await wrote("clinic_encounter", "create_encounter", "E11.9 {", "E11.9 سكر")
    booked = await wrote("clinic_appointment", "create_appointment", {"appointment_ref": "APT-1", "doctor": "د. سارة"}, "حجز موعد جديد")
    others = await wrote("product", "update", {"name": "شريط سكر"}, "E11.9 سكر")

    async def clean() -> str:
        async with AsyncSessionLocal() as s:
            await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await cleaning.run(s)
            await s.commit()
        return capsys.readouterr().out

    slug = (await _sql("SELECT slug FROM tenants WHERE id = :t", t=tenant))[0].slug or tenant
    out = await clean()
    assert f"{slug}: {len(cleaning.STAYS) + 1} of the clinic's audit entries changed" in out
    assert "سكر" not in out and "E11" not in out and "منى" not in out

    rows = {str(r.id): r for r in await _sql("SELECT id, entity_type, action_type, user_name, details, reason, branch_id FROM audit_log WHERE tenant_id = :t", t=tenant)}
    assert rows[others].reason == "E11.9 سكر"  # not the clinic's
    assert (rows[booked].reason, json.loads(rows[booked].details)["doctor"]) == ("حجز موعد جديد", "د. سارة")
    assert (rows[broken].details, rows[broken].reason) == (None, "تسجيل كشف سريري جديد")
    ours = [r for i, r in rows.items() if i not in (others, booked, broken)]
    assert len(ours) == len(cleaning.STAYS) and all(r.user_name == "د. سارة" for r in ours)
    assert not [r.reason for r in ours if "سكر" in f"{r.details}{r.reason}" or "E11" in f"{r.details}{r.reason}"]
    visit = next(r for r in ours if r.entity_type == "clinic_encounter")
    assert (json.loads(visit.details), visit.reason, str(visit.branch_id)) == (
        {"encounter_ref": "ENC-1", "patient_name": "منى حسن"}, "تسجيل كشف سريري جديد ENC-1 للمريض منى حسن", branch)
    opened = next(r for r in ours if r.action_type == "break_glass")
    assert (json.loads(opened.details), opened.reason, opened.branch_id) == ({"patient_id": pid}, "وصول طارئ إلى الملف الطبي للمريض منى حسن", None)
    assert slug not in await clean()  # nothing is left to change
