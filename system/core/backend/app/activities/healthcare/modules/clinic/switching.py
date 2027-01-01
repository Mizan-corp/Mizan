"""What the clinic recorded, as a clinic calls it, for whoever deletes it once it is off (framework/shape.py), and what goes with it."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.scheduling import service as scheduling
from app.activities.healthcare.modules.clinic.bookings import id_of
from app.activities.healthcare.modules.clinic.models import ClinicAppointment, ClinicDoctorSchedule
from app.platform.tenancy.context import bound_tenant_id

RECORDS = (
    ("clinic_patients", "المرضى", "Patients"),
    ("clinic_appointments", "المواعيد", "Appointments"),
    ("clinic_encounters", "الزيارات", "Visits"),
    ("clinic_prescriptions", "الروشتات", "Prescriptions"),
    ("clinic_lab_orders", "طلبات التحاليل", "Lab requests"),
    ("clinic_images", "الصور والأشعة", "Images and scans"),
    ("clinic_consent_forms", "الموافقات", "Consent forms"),
    ("clinic_referrals", "التحويلات", "Referrals"),
    ("clinic_invoices", "فواتير العيادة", "Clinic invoices"),
    ("clinic_insurance_claims", "مطالبات التأمين", "Insurance claims"),
    ("clinic_access_log", "سجل مين فتح ملفات المرضى", "Log of who opened patients' files"),
)
FILES = ("clinic_image", "clinic_signature")
NOT_IN_THE_COPY = (
    "الصور والأشعة مش في النسخة. نزّلها الأول لو محتاجها. عشان تنزّلها، شغّل العيادة تاني وافتح ملف المريض.",
    "Images and scans aren't in the copy. Download them first if you need them. To download them, turn the clinic on again and open the patient's file.",
)


async def before_deleting(db: AsyncSession) -> None:
    """Its appointments' bookings, which hold the patients' names and phones. And nobody is booked in its doctors' hours."""
    async def ids(model) -> list:
        return [i for v in (await db.execute(select(model.id).where(model.tenant_id == bound_tenant_id()))).scalars() if (i := id_of(v))]

    await scheduling.forget(db, await ids(ClinicAppointment))
    for hours in await ids(ClinicDoctorSchedule):
        await scheduling.stop_hours(db, hours)
