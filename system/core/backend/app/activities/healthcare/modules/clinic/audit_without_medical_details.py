"""Migration 20261229_05: the clinic's old audit entries keep who, what, when and which record, and lose what was medical in them.

They said the diagnosis code, the medicine, the test and its result, and whatever was typed as a reason. Any admin reads the audit
trail, whether or not they treat the patient. Each of those things is still on its own record, where the file's own rules apply.
An entry whose record names a branch takes that branch. The log says how many changed in each workspace, and nothing of what they said.

It keeps its own copy of the words, so it does the same whatever the code becomes.
"""
import json
from collections import Counter

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# (entity, action) → what the entry says, the key of its record's number, and the other keys that stay.
STAYS: dict[tuple[str, str], tuple[str, str, tuple[str, ...]]] = {
    ("clinic_encounter", "create_encounter"): ("تسجيل كشف سريري جديد", "encounter_ref", ("patient_name",)),
    ("clinic_prescription", "create_prescription"): ("إصدار روشتة طبية رقم", "rx_ref", ("patient",)),
    ("clinic_prescription", "dispense_prescription"): ("صرف روشتة طبية رقم", "rx_ref", ("quantity", "cost")),
    ("clinic_lab_order", "create_lab_order"): ("طلب تحليل مخبري جديد", "order_ref", ("patient",)),
    ("clinic_lab_order", "record_lab_result"): ("تسجيل واعتماد نتيجة الفحص المخبري", "order_ref", ()),
    ("clinic_appointment", "cancel_appointment"): ("إلغاء الموعد", "appointment_ref", ()),
    ("clinic_access_grant", "break_glass"): ("وصول طارئ إلى الملف الطبي", "", ("grant_id", "patient_id", "expires_at")),
    ("clinic_access_grant", "review"): ("مراجعة وصول طارئ إلى ملف طبي", "", ("grant_id",)),
    ("clinic_referral", "create"): ("إحالة جديدة", "referral_ref", ("patient_id", "to_doctor")),
    ("clinic_referral", "decline"): ("الاعتذار عن الإحالة", "referral_ref", ()),
    ("clinic_consent", "sign"): ("توقيع الموافقة", "consent_ref", ("patient_id",)),
    ("clinic_consent", "revoke"): ("سحب الموافقة", "consent_ref", ()),
    ("clinic_image", "upload"): ("رفع صورة طبية", "", ("image_id", "patient_id", "size")),
    ("clinic_image", "delete"): ("حذف صورة طبية", "", ("image_id", "patient_id")),
    ("clinic_bed", "admit_bed"): ("تنويم في السرير", "bed_code", ("patient",)),
}
# Where the record with that number keeps its branch.
RECORDS = {"appointment_ref": "clinic_appointments", "encounter_ref": "clinic_encounters", "rx_ref": "clinic_prescriptions",
           "order_ref": "clinic_lab_orders", "invoice_ref": "clinic_invoices"}


async def run(db: AsyncSession) -> None:
    await db.execute(text("SET LOCAL lock_timeout = '3s'"))
    entries = (await db.execute(text(
        "SELECT id, tenant_id, entity_type, action_type, details, reason, branch_id FROM audit_log WHERE entity_type LIKE 'clinic\\_%'"))).all()
    if not entries:
        return
    names = {(r.tenant_id, r.id): r.full_name for r in (await db.execute(text("SELECT tenant_id, id, full_name FROM clinic_patients"))).all()}
    branches = {}
    for key, table in RECORDS.items():  # a number two records share says nothing
        for r in (await db.execute(text(
                f"SELECT tenant_id, {key} AS ref, min(warehouse_id::text) AS branch FROM {table} GROUP BY 1, 2 HAVING count(*) = 1"))).all():
            branches[(r.tenant_id, key, r.ref)] = r.branch
    changed, per = [], Counter()
    for e in entries:
        said, details, reason, branch = _read(e.details), e.details, e.reason, e.branch_id and str(e.branch_id)
        if rule := STAYS.get((e.entity_type, e.action_type)):
            what, ref, others = rule
            kept = {k: said[k] for k in (ref, *others) if k in said}
            if kept != said or not said:  # with nothing readable in it, nothing of it stays
                details = json.dumps(kept, ensure_ascii=False) if kept else None
            name = said.get("patient_name") or said.get("patient") or names.get((e.tenant_id, said.get("patient_id")))
            reason = " ".join(str(x) for x in (what, said.get(ref), name and f"للمريض {name}") if x)
        branch = branch or next((b for k in RECORDS if (b := branches.get((e.tenant_id, k, said.get(k))))), None)
        if (details, reason, branch) != (e.details, e.reason, e.branch_id and str(e.branch_id)):
            changed.append({"i": e.id, "d": details, "r": reason, "b": branch})
            per[e.tenant_id] += 1
    if not changed:
        return
    await db.execute(text("UPDATE audit_log SET details = :d, reason = :r, branch_id = CAST(:b AS uuid) WHERE id = :i AND entity_type LIKE 'clinic\\_%'"), changed)
    slugs = dict((await db.execute(text("SELECT id, slug FROM tenants"))).tuples().all())
    for tenant, count in sorted(per.items(), key=lambda p: str(slugs.get(p[0]))):
        print(f"    {slugs.get(tenant) or tenant}: {count} of the clinic's audit entries changed", flush=True)


def _read(details: str | None) -> dict:
    try:
        said = json.loads(details or "{}")
    except ValueError:
        return {}
    return said if isinstance(said, dict) else {}
