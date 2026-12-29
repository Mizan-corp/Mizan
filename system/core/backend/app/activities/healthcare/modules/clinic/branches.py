"""The branch a visit is in. Its bill, its medicine and its cash go by it. The patient's file belongs to every
branch: whoever treats them reads all of it (service.py), wherever each visit was."""
import uuid

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.services.warehouses import ensure_main_branch
from app.activities.healthcare.modules.clinic.models import ClinicAppointment, ClinicEncounter
from app.core.exceptions import BusinessError
from app.platform.permissions.branches import must_change, must_work_in, readable
from app.platform.tenancy.context import bound_tenant_id

NOT_SAID = "اختار الفرع من أول الصفحة، وبعدين جرّب تاني."
NONE_OPEN = "المحل مفيهوش فرع شغال. شغّل فرع من إعدادات الفروع الأول."


async def working_in(db: AsyncSession, user, named: uuid.UUID | None = None) -> uuid.UUID | None:
    """The branch the user is working in: the one the page names, else the shop's only one, else the only one
    they work in, else their usual one. None when that doesn't say, or the shop has no branch."""
    if named and await _several(db):  # nobody has to be added to a clinic's only branch
        await must_work_in(db, user, named)
    active = await _active(db)
    if named or len(active) < 2:
        return next((w for w in active if named in (None, w)), None)
    own = (await db.execute(text("SELECT warehouse_id FROM user_warehouses WHERE user_id = :u"), {"u": user.id})).scalars().all()
    mine = [w for w in active if w in own]
    if len(mine) == 1:
        return mine[0]
    return user.default_warehouse_id if user.default_warehouse_id in mine else None


async def said(db: AsyncSession, user, named: uuid.UUID | None = None) -> uuid.UUID | None:
    """The same for what has to be in a branch, a booking or a bill: refused while nothing says which."""
    branch = await working_in(db, user, named)
    if branch is None and await _active(db):
        raise BusinessError(NOT_SAID)
    return branch


async def of(db: AsyncSession, user, record, named: uuid.UUID | None = None) -> uuid.UUID:
    """The branch of a visit or a bill about to move stock or money. One from before branches were kept takes
    the branch it is finished in, and keeps it."""
    if record.warehouse_id is None:
        branch = await said(db, user, named)
        if branch is None:  # no branch at all: the shop's first, as a new workspace starts with
            made = await ensure_main_branch(db)
            branch = made and made.id
        if branch is None:
            raise BusinessError(NONE_OPEN)
        record.warehouse_id = branch
    return record.warehouse_id


async def _active(db: AsyncSession) -> list[uuid.UUID]:
    return list((await db.execute(text("SELECT id FROM warehouses WHERE tenant_id = :t AND is_active"), {"t": bound_tenant_id()})).scalars())


async def _several(db: AsyncSession) -> bool:
    """With one branch or none, no visit is anyone else's."""
    return await db.scalar(text("SELECT count(*) FROM warehouses WHERE tenant_id = :t"), {"t": bound_tenant_id()}) > 1


async def of_encounter(db: AsyncSession, encounter_ref: str | None) -> uuid.UUID | None:
    """The branch of the visit a prescription or a bill is written from."""
    return await db.scalar(select(ClinicEncounter.warehouse_id).where(
        ClinicEncounter.tenant_id == bound_tenant_id(), ClinicEncounter.encounter_ref == encounter_ref).limit(1)) if encounter_ref else None


async def seen(db: AsyncSession, user, model, named: uuid.UUID | None = None) -> list:
    """The conditions of a list. Who reads every branch also sees what names none, so nothing from before is lost,
    and a doctor sees their own visits in any branch."""
    read = await readable(db, user, named)
    if read.everything or not await _several(db):
        return []
    limit = model.warehouse_id.in_(read.warehouses)
    if named and (await readable(db, user)).everything:
        limit = or_(limit, model.warehouse_id.is_(None))
    if model is ClinicAppointment:
        limit = or_(limit, model.doctor_user_id == user.id)
    return [limit]


async def must_change_visit(db: AsyncSession, user, appt: ClinicAppointment) -> None:
    """A booking about to change: the user works in its branch, or is its doctor."""
    if appt.doctor_user_id != user.id:
        await must_change_in(db, user, appt.warehouse_id, missing="الموعد الطبي غير موجود", what="الموعد ده")


async def must_change_in(db: AsyncSession, user, branch: uuid.UUID | None, *, missing: str, what: str) -> None:
    if await _several(db):
        await must_change(db, user, branch, missing=missing, what=what)
