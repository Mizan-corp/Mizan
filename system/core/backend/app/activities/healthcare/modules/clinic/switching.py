"""What goes with the clinic's records when they are deleted after it is turned off (framework/composition.py)."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.scheduling import service as scheduling
from app.activities.healthcare.modules.clinic.bookings import id_of
from app.activities.healthcare.modules.clinic.models import ClinicAppointment, ClinicDoctorSchedule
from app.platform.tenancy.context import bound_tenant_id


async def before_deleting(db: AsyncSession) -> None:
    """Its appointments' bookings, which hold the patients' names and phones. And nobody is booked in its doctors' hours."""
    async def ids(model) -> list:
        return [i for v in (await db.execute(select(model.id).where(model.tenant_id == bound_tenant_id()))).scalars() if (i := id_of(v))]

    await scheduling.forget(db, await ids(ClinicAppointment))
    for hours in await ids(ClinicDoctorSchedule):
        await scheduling.stop_hours(db, hours)
