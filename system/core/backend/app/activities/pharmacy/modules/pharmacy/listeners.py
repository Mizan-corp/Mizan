"""What was sold and comes back: the register of controlled medicines says it (register.py). While the module is off too, for what
was dispensed is already in the register."""
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.pharmacy.modules.pharmacy.register import came_back
from app.framework.events import always


@always
async def on_sale_returned(db: AsyncSession, *, sale, returned, **_) -> None:
    await came_back(db, sale.tenant_id, sale.id, returned.id)


@always
async def on_sale_cancelled(db: AsyncSession, *, sale, **_) -> None:
    await came_back(db, sale.tenant_id, sale.id, sale.id)


LISTENERS = {"sale.returned": on_sale_returned, "sale.cancelled": on_sale_cancelled}
