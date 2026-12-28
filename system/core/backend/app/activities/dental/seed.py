"""dental: demo data for a new workspace (ERP-GAPS §3.2, «عيادة أسنان»).

CATALOG (category -> (item name, retail price in EGP)) becomes products through
modules/general/inventory/seed.py: the oral care products a clinic sells at its desk. seed() then
adds the clinic's own records: the dental department, a few patients and today's appointments, and
the treatments the clinic lists on its site with their starting prices (helpdesk offerings).
"""
from datetime import date
from decimal import Decimal

CATALOG: list[tuple[str, list]] = [
    ('العناية بالفم', [('فرشاة أسنان ناعمة', 45), ('معجون أسنان للأسنان الحساسة 75 مل', 95), ('خيط أسنان 50 متر', 70),
                       ('غسول فم بدون كحول 250 مل', 120), ('فرشاة ما بين الأسنان', 60)]),
    ('بعد العلاج', [('جل لثة مهدئ', 85), ('شمع تقويم', 40), ('علبة حفظ تقويم شفاف', 55)]),
]

# (name, English name, starting price in EGP)
TREATMENTS: list[tuple[str, str, int]] = [
    ("كشف واستشارة", "Examination and consultation", 300),
    ("تنظيف وإزالة الجير", "Scaling and cleaning", 600),
    ("حشو تجميلي", "Tooth-coloured filling", 800),
    ("علاج عصب", "Root canal treatment", 1800),
    ("خلع ضرس", "Tooth extraction", 500),
    ("تبييض الأسنان", "Teeth whitening", 3500),
    ("تركيبة زيركون للسن", "Zirconia crown, per tooth", 4500),
]
TREATMENT_NOTE = ("السعر يبدأ من، والتكلفة النهائية بتتحدد بعد الكشف.",
                  "A starting price; the final cost is set after the examination.")

# (name, phone, gender, date of birth, allergies, insurance)
PATIENTS = [
    ("منى عبد الله", "01012345678", "أنثى", "1992-04-18", "بنسلين (Penicillin)", "نقدي / غير مؤمن"),
    ("كريم سامي", "01123456789", "ذكر", "1987-09-02", "لا توجد حساسيات مسجلة", "نقدي / غير مؤمن"),
    ("سلمى حسن", "01234567890", "أنثى", "2009-01-27", "لا توجد حساسيات مسجلة", "نقدي / غير مؤمن"),
]
# (patient index, time, status, chief complaint)
APPOINTMENTS = [
    (0, "10:00", "completed", "تنظيف وإزالة جير"),
    (1, "10:30", "waiting", "ألم في ضرس العقل"),
    (2, "11:00", "scheduled", "متابعة تقويم"),
]


async def seed(db, ctx) -> None:
    """Units for the demo products, then the clinic's department, patients, appointments and treatments."""
    from app.activities.general.modules.helpdesk.models import HelpdeskOffering
    from app.activities.healthcare.modules.healthcare_clinic import scheduling
    from app.activities.healthcare.modules.healthcare_clinic.models import ClinicAppointment, ClinicDepartment, ClinicPatient
    from app.framework import samples

    for product in ctx.products:
        product.unit = "عدد"
    await db.flush()

    tenant_id = str(ctx.tenant_id)
    # The departments the clinic's screens would make on first read (without their commit: the demo
    # runs in one savepoint).
    departments = [ClinicDepartment(tenant_id=tenant_id, code=code, name=name, specialty_code=spec)
                   for code, name, spec in await scheduling.default_departments(db, ctx.tenant_id)]
    db.add_all(departments)
    await db.flush()
    dent = next((d for d in departments if d.code == "DENT"), None)
    patients = []
    for i, (name, phone, gender, born, allergies, insurance) in enumerate(PATIENTS, start=1):
        patients.append(ClinicPatient(tenant_id=tenant_id, patient_mrn=f"MRN-{i:04d}", full_name=name, national_id="",
                                      phone=phone, gender=gender, date_of_birth=born, blood_group="",
                                      allergies=allergies, insurance_provider=insurance, created_by="بيانات تجريبية"))
    db.add_all(patients)
    await db.flush()
    today = date.today().isoformat()
    appointments = [ClinicAppointment(tenant_id=tenant_id, appointment_ref=f"APT-{i:04d}", patient_id=patients[p].id,
                                  patient_name=patients[p].full_name, doctor_name="د. ريم فؤاد",
                                  department=dent.name if dent else "الأسنان", department_id=dent.id if dent else None,
                                  appointment_date=today, time_slot=at, queue_number=i, status=status,
                                  consultation_fee=300.0, chief_complaint=complaint, created_by="بيانات تجريبية")
                for i, (p, at, status, complaint) in enumerate(APPOINTMENTS, start=1)]
    treatments = [HelpdeskOffering(tenant_id=ctx.tenant_id, name=name, name_en=name_en, description=TREATMENT_NOTE[0],
                                 description_en=TREATMENT_NOTE[1], starting_amount=Decimal(price), currency="EGP")
                for name, name_en, price in TREATMENTS]
    db.add_all([*appointments, *treatments])
    await db.flush()
    for table, rows in (("clinic_departments", departments), ("clinic_patients", patients), ("clinic_appointments", appointments),
                        ("helpdesk_offerings", treatments)):
        await samples.mark(db, ctx.tenant_id, table, [r.id for r in rows])
