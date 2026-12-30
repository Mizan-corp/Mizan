"""Clinic: the sample patients and their records, for framework/samples.py. Who opened a patient's file is
written down each time, and isn't use of it."""
from app.framework.samples import Samples, Table

SAMPLES = Samples(
    tables=(
        Table("clinic_patients", column="patient_id", headline=True),
        Table("clinic_appointments", column="appointment_id"),
        Table("clinic_invoices", column="invoice_id"),
        Table("clinic_insurance_claims", column="claim_id"),
        Table("clinic_inpatient_beds", column="bed_id"),
        Table("clinic_departments", column="department_id"),
    ),
    passive=("clinic_access_log",),
)
