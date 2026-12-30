"""Clinic: the sample patients and their records, for framework/samples.py. Who opened a patient's file is
written down each time, and isn't use of it."""
from contextlib import asynccontextmanager

from app.activities.general.modules.scheduling import service as scheduling
from app.activities.healthcare.modules.clinic import bookings
from app.framework.samples import Samples, Table


# A sample appointment's booking has its id, and isn't listed as a sample itself.
_OF_A_SAMPLE = ("EXISTS (SELECT 1 FROM sample_records r WHERE r.tenant_id = scheduling_bookings.tenant_id "
                "AND r.table_name = 'clinic_appointments' AND r.record_id = scheduling_bookings.id::text)")


@asynccontextmanager
async def _bookings(db, tid, plan, *_):
    """The bookings of the sample appointments go first: they name the branch, which may be a sample too."""
    await scheduling.forget(db, [i for a in plan.remove.get("clinic_appointments", ()) if (i := bookings.id_of(a))], who_too=True)
    yield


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
    echoes=(("scheduling_bookings", _OF_A_SAMPLE),),
    around=_bookings,
)
