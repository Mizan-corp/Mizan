"""What the clinic records in the audit trail (app/platform/audit/actions.py).

Names here carry a document's number and never a patient, a diagnosis or a result, and no action shows its
note: the rows hold all of these. Only who works with the clinic sees any of it, and only the privacy officer
sees who opened a file (`clinic:privacy`, as on the clinic's own privacy page)."""
from app.platform.audit.actions import MONEY, Action, Detail, Kind

KIND = Kind("clinic", "العيادة", "Clinic")
_CLINIC = ("clinic", "clinic:view")
_FILES = ("clinic:privacy",)
DETAILS = {"amount": Detail("المبلغ", "Amount", money=True), "total": Detail("الإجمالي", "Total", money=True)}
AUDITED = {
    "clinic_patient.create_patient": Action("إضافة مريض", "Added a patient", needs=_CLINIC),
    "clinic_patient.update_patient": Action("تعديل بيانات مريض", "Changed a patient", needs=_CLINIC),
    "clinic_patient.delete_patient": Action("حذف مريض", "Deleted a patient", needs=_CLINIC),
    "clinic_access_grant.break_glass": Action("فتح ملف مريض للطوارئ", "Opened a patient’s file in an emergency", needs=_FILES),
    "clinic_access_grant.review": Action("مراجعة فتح ملف للطوارئ", "Reviewed an emergency opening", needs=_FILES),
    "clinic_access_grant.revoke": Action("قفل فتح ملف للطوارئ", "Ended an emergency opening", needs=_FILES),
    "clinic_care_team.add_member": Action("إضافة حد لفريق علاج مريض", "Added someone to a patient’s care team", needs=_CLINIC),
    "clinic_care_team.remove_member": Action("شيل حد من فريق علاج مريض", "Removed someone from a patient’s care team", needs=_CLINIC),
    "clinic_appointment.create_appointment": Action("حجز ميعاد[ {appointment_ref}]", "Booked an appointment[ {appointment_ref}]", needs=_CLINIC),
    "clinic_appointment.reschedule_appointment": Action("تغيير ميعاد[ {appointment_ref}]", "Moved an appointment[ {appointment_ref}]", needs=_CLINIC),
    "clinic_appointment.cancel_appointment": Action("إلغاء ميعاد[ {appointment_ref}]", "Cancelled an appointment[ {appointment_ref}]", needs=_CLINIC),
    "clinic_appointment.*": Action("تعديل ميعاد[ {appointment_ref}]", "Changed an appointment[ {appointment_ref}]", needs=_CLINIC),
    "clinic_encounter.*": Action("تسجيل كشف[ {encounter_ref}]", "Recorded a visit[ {encounter_ref}]", needs=_CLINIC),
    "clinic_prescription.create_prescription": Action("كتابة روشتة[ {rx_ref}]", "Wrote a prescription[ {rx_ref}]", needs=_CLINIC),
    "clinic_prescription.*": Action("صرف روشتة[ {rx_ref}]", "Dispensed a prescription[ {rx_ref}]", needs=_CLINIC),
    "clinic_lab_order.create_lab_order": Action("طلب تحليل[ {order_ref}]", "Ordered a lab test[ {order_ref}]", needs=_CLINIC),
    "clinic_lab_order.*": Action("تسجيل نتيجة تحليل[ {order_ref}]", "Recorded a lab result[ {order_ref}]", needs=_CLINIC),
    "clinic_bed.admit_bed": Action("دخول مريض على سرير[ {bed_code}]", "Admitted a patient to bed[ {bed_code}]", needs=_CLINIC),
    "clinic_bed.discharge_bed": Action("خروج مريض من سرير[ {bed_code}]", "Discharged a patient from bed[ {bed_code}]", needs=_CLINIC),
    "clinic_bed.*": Action("تجهيز سرير[ {bed_code}]", "Made bed[ {bed_code}] ready", needs=_CLINIC),
    "clinic_invoice.pay_invoice": Action("تحصيل فاتورة كشف[ {invoice_ref}]", "Took the payment of visit invoice[ {invoice_ref}]", shows="amount", needs=_CLINIC, kind=MONEY),
    "clinic_invoice.*": Action("فاتورة كشف[ {invoice_ref}]", "Billed a visit[ {invoice_ref}]", shows="total", needs=_CLINIC, kind=MONEY),
    "clinic_insurance_claim.*": Action("مطالبة تأمين[ {claim_ref}]", "Insurance claim[ {claim_ref}]", needs=_CLINIC, kind=MONEY),
    "clinic_consent.sign": Action("تسجيل موافقة مريض[ {consent_ref}]", "Recorded a patient’s consent[ {consent_ref}]", needs=_CLINIC),
    "clinic_consent.*": Action("إلغاء موافقة مريض[ {consent_ref}]", "Withdrew a patient’s consent[ {consent_ref}]", needs=_CLINIC),
    "clinic_image.upload": Action("رفع صورة أشعة", "Uploaded a scan", needs=_CLINIC),
    "clinic_image.*": Action("حذف صورة أشعة", "Deleted a scan", needs=_CLINIC),
    "clinic_referral.*": Action("تحويل مريض[ {referral_ref}]", "Patient referral[ {referral_ref}]", needs=_CLINIC),
    "clinic_department.*": Action("تعديل قسم", "Changed a department", needs=_CLINIC),
    "clinic_room.*": Action("تعديل غرفة", "Changed a room", needs=_CLINIC),
    "clinic_schedule.*": Action("تعديل مواعيد دكتور", "Changed a doctor’s hours", needs=_CLINIC),
}
