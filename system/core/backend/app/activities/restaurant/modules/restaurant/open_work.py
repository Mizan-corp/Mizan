"""What isn't finished in the restaurant, for whoever turns it off, or its tables or stations (framework/shape.py): orders nobody
has paid for and handed over, and what a station is still making. A table's order is the tables' work, any other is the module's."""
import uuid
from collections import Counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.restaurant.modules.restaurant.models import RestaurantHallTable, RestaurantOrder, RestaurantStation, RestaurantTicket
from app.framework.settings import counted
from app.platform.tenancy.context import bound_tenant_id

HALL = {"to": "/restaurant/tables", "open": "افتح الصالة والطلبات", "open_en": "Open the hall and orders"}
KITCHEN = {"to": "/restaurant/kitchen", "open": "افتح المطبخ", "open_en": "Open the kitchen"}


async def open_work(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(select(RestaurantOrder, Warehouse.name).join(Warehouse, Warehouse.id == RestaurantOrder.branch_id)
                             .where(RestaurantOrder.tenant_id == bound_tenant_id(), RestaurantOrder.closed_at.is_(None), RestaurantOrder.table_id.is_(None))
                             .order_by(RestaurantOrder.opened_at))).all()
    return [{"names": [n for n in (o.call_out, branch) if n], "text": f"طلب {o.number} مفتوح من {{at}}", "text_en": f"Order {o.number} open since {{at}}",
             "at": o.opened_at.isoformat(), **HALL} for o, branch in rows]


async def open_work_of(db: AsyncSession, feature: str, branch: uuid.UUID | None = None) -> list[dict]:
    return await {"tables": _tables, "stations": _stations}[feature](db, branch)


async def _tables(db: AsyncSession, branch: uuid.UUID | None) -> list[dict]:
    q = (select(RestaurantHallTable.name, Warehouse.name, RestaurantOrder.opened_at).join(RestaurantOrder, RestaurantOrder.table_id == RestaurantHallTable.id)
         .join(Warehouse, Warehouse.id == RestaurantOrder.branch_id)
         .where(RestaurantOrder.tenant_id == bound_tenant_id(), RestaurantOrder.closed_at.is_(None)).order_by(RestaurantOrder.opened_at))
    rows = (await db.execute(q.where(RestaurantOrder.branch_id == branch) if branch else q)).all()
    return [{"names": [table, place], "text": "ترابيزة مفتوحة من {at}", "text_en": "Table open since {at}", "at": at.isoformat(), **HALL} for table, place, at in rows]


async def _stations(db: AsyncSession, branch: uuid.UUID | None) -> list[dict]:
    """The branch's first station stays when the others go, and what it is making with it."""
    q = (select(RestaurantStation.name, Warehouse.name).join(RestaurantTicket, RestaurantTicket.station_id == RestaurantStation.id)
         .join(Warehouse, Warehouse.id == RestaurantStation.branch_id)
         .where(RestaurantTicket.tenant_id == bound_tenant_id(), RestaurantTicket.done_at.is_(None), RestaurantStation.main.is_(False))
         .order_by(Warehouse.name, RestaurantStation.position))
    making = Counter((station, place) for station, place in (await db.execute(q.where(RestaurantStation.branch_id == branch) if branch else q)).all())
    return [{"names": [station, place], "text": counted(n, "طلب واحد لسه بيتجهّز", "طلبين لسه بيتجهّزوا", "طلبات لسه بتتجهّز", "طلب لسه بيتجهّز"),
             "text_en": "One order still being made" if n == 1 else f"{n} orders still being made", **KITCHEN} for (station, place), n in making.items()]
