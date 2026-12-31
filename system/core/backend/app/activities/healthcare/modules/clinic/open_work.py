"""What isn't finished in the clinic today, for whoever turns it off, or its waiting list (framework/shape.py): who is with a
doctor, and who is waiting. Counted, never named: whoever changes the shop's settings may not be let into patients' records."""
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.healthcare.modules.clinic.models import ClinicAppointment
from app.framework.settings import counted
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

DAY = {"to": "/clinic/day", "open": "افتح يوم العيادة", "open_en": "Open the clinic's day"}


async def _today(db: AsyncSession, status: str, branch: uuid.UUID | None = None) -> list[tuple[list[str], int]]:
    a = ClinicAppointment
    q = (select(Warehouse.name, func.count()).select_from(a).outerjoin(Warehouse, Warehouse.id == a.warehouse_id)
         .where(a.tenant_id == bound_tenant_id(), a.status == status, a.appointment_date == clock.today().isoformat()).group_by(Warehouse.name).order_by(Warehouse.name))
    return [([place] if place else [], n) for place, n in (await db.execute(q.where(a.warehouse_id == branch) if branch else q)).all()]


async def open_work(db: AsyncSession) -> list[dict]:
    return [{"names": where, "text": counted(n, "مريض واحد عند الدكتور", "مريضين عند الدكتور", "مرضى عند الدكتور", "مريض عند الدكتور"),
             "text_en": "One patient is with the doctor" if n == 1 else f"{n} patients are with the doctor", **DAY}
            for where, n in await _today(db, "in_consultation")]


async def open_work_of(db: AsyncSession, feature: str, branch: uuid.UUID | None = None) -> list[dict]:
    """`waiting_list`, the one feature that can."""
    return [{"names": where, "text": counted(n, "مريض واحد مستني", "مريضين مستنيين", "مرضى مستنيين", "مريض مستنيين"),
             "text_en": "One patient is waiting" if n == 1 else f"{n} patients are waiting", **DAY}
            for where, n in await _today(db, "waiting", branch)]
