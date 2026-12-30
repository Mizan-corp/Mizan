"""What an open order holds in place: its table, its station, its dish's size."""
import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.restaurant.modules.restaurant.models import RestaurantOrder, RestaurantOrderLine, RestaurantOrderLineOption, RestaurantTicket


async def table_is_busy(db: AsyncSession, table_id: uuid.UUID) -> bool:
    return await db.scalar(select(RestaurantOrder.id).where(RestaurantOrder.table_id == table_id, RestaurantOrder.closed_at.is_(None)).limit(1)) is not None


async def station_is_busy(db: AsyncSession, station_id: uuid.UUID) -> bool:
    """Something it was asked for isn't finished."""
    return await db.scalar(select(RestaurantTicket.id).where(RestaurantTicket.station_id == station_id, RestaurantTicket.done_at.is_(None)).limit(1)) is not None


async def option_in_use(db: AsyncSession, options: Iterable[uuid.UUID]) -> str | None:
    """The name of one of these options that is on an open order."""
    return await db.scalar(select(RestaurantOrderLineOption.name).join(RestaurantOrderLine, RestaurantOrderLine.id == RestaurantOrderLineOption.line_id)
                           .join(RestaurantOrder, RestaurantOrder.id == RestaurantOrderLine.order_id)
                           .where(RestaurantOrderLineOption.option_id.in_(list(options)), RestaurantOrderLine.state != "cancelled", RestaurantOrder.closed_at.is_(None)).limit(1))
