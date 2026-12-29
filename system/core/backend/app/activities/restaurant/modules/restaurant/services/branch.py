"""The branch a restaurant's record is in: there, and one the user works in."""
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import Warehouse
from app.core.exceptions import NotFoundError
from app.platform.auth.models.user import User
from app.platform.permissions.branches import must_change, must_work_in

NO_BRANCH = "الفرع ده مش موجود."


async def branch(db: AsyncSession, user: User, branch_id: uuid.UUID) -> uuid.UUID:
    if await db.scalar(select(Warehouse.id).where(Warehouse.id == branch_id)) is None:
        raise NotFoundError(NO_BRANCH)
    await must_work_in(db, user, branch_id)
    return branch_id


async def record(db: AsyncSession, user: User, model, record_id: uuid.UUID, missing: str, what: str):
    """A record that isn't archived, held until the change is saved."""
    row = await db.scalar(select(model).where(model.id == record_id, model.archived.is_(False)).with_for_update())
    if row is None:
        raise NotFoundError(missing)
    await must_change(db, user, row.branch_id, missing=missing, what=what)
    return row
