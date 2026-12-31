"""Who prepares what in a branch, and how the orders reach them."""
import uuid

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.product import Category
from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.models import RestaurantStation, RestaurantStationItem
from app.activities.restaurant.modules.restaurant.services import paper
from app.activities.restaurant.modules.restaurant.services.branch import branch, record
from app.activities.restaurant.modules.restaurant.services.in_use import station_is_busy
from app.core.exceptions import ConflictError, NotFoundError
from app.framework.features import must_have
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bound_tenant_id

FEATURE = "restaurant.stations"
NO_STATION = "المكان ده مش موجود."


async def stations(db: AsyncSession, user: User, branch_id: uuid.UUID) -> schemas.StationsOut:
    await branch(db, user, branch_id)
    makes: dict[uuid.UUID, list[uuid.UUID]] = {}
    for item in await db.scalars(select(RestaurantStationItem).where(RestaurantStationItem.branch_id == branch_id,
                                                                    RestaurantStationItem.category_id.is_not(None))):
        makes.setdefault(item.station_id, []).append(item.category_id)
    rows = await db.scalars(select(RestaurantStation).where(RestaurantStation.branch_id == branch_id, RestaurantStation.archived.is_(False))
                            .order_by(RestaurantStation.main.desc(), RestaurantStation.position))
    return schemas.StationsOut(stations=[schemas.StationOut(id=s.id, name=s.name, how=s.how, main=s.main, sections=makes.get(s.id, [])) for s in rows])


async def _main(db: AsyncSession, branch_id: uuid.UUID) -> RestaurantStation | None:
    return await db.scalar(select(RestaurantStation).where(RestaurantStation.branch_id == branch_id, RestaurantStation.main,
                                                          RestaurantStation.archived.is_(False)))


async def _saved(db: AsyncSession, name: str) -> None:
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ConflictError(f"في مكان بيجهز اسمه «{name}» في الفرع ده.") from None


async def save_main(db: AsyncSession, user: User, data: schemas.MainStationIn) -> schemas.StationsOut:
    """The branch's first station, which is there before anybody writes it: saving it is what makes the row."""
    await branch(db, user, data.branch_id)
    main = await _main(db, data.branch_id)
    if main is None:
        main = RestaurantStation(branch_id=data.branch_id, main=True, name=data.name)
        db.add(main)
    else:
        await _may_become(db, main, data.how)
    main.name, main.how = data.name, data.how
    await _saved(db, data.name)
    return await stations(db, user, data.branch_id)


async def _give(db: AsyncSession, station: RestaurantStation, sections: list[uuid.UUID]) -> None:
    """`sections` are this station's now, whoever had them; what it had and isn't among them goes back to the main one."""
    wanted = set(sections)
    known = set(await db.scalars(select(Category.id).where(Category.id.in_(wanted)))) if wanted else set()
    if wanted - known:
        raise NotFoundError("قسم من اللي اخترتهم مش موجود. افتح الصفحة تاني.")
    await db.execute(delete(RestaurantStationItem).where(
        RestaurantStationItem.tenant_id == bound_tenant_id(), RestaurantStationItem.branch_id == station.branch_id,
        RestaurantStationItem.category_id.is_not(None),
        or_(RestaurantStationItem.station_id == station.id, RestaurantStationItem.category_id.in_(wanted))))
    db.add_all(RestaurantStationItem(branch_id=station.branch_id, station_id=station.id, category_id=c) for c in wanted)


async def add_station(db: AsyncSession, user: User, data: schemas.StationNew) -> schemas.StationsOut:
    await branch(db, user, data.branch_id)
    await must_have(db, FEATURE, data.branch_id)
    if await _main(db, data.branch_id) is None:
        db.add(RestaurantStation(branch_id=data.branch_id, main=True, name=data.main_name))
    last = await db.scalar(select(func.max(RestaurantStation.position)).where(RestaurantStation.branch_id == data.branch_id))
    station = RestaurantStation(id=uuid.uuid4(), branch_id=data.branch_id, name=data.name, how=data.how, position=(last or 0) + 1)
    db.add(station)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ConflictError(f"في مكان بيجهز اسمه «{data.name}» في الفرع ده.") from None
    await _give(db, station, data.sections)
    await _saved(db, data.name)
    return await stations(db, user, data.branch_id)


async def _may_become(db: AsyncSession, station: RestaurantStation, how: str | None) -> None:
    """Orders waiting on its screen have to be finished there. Papers that wait have no printer any more."""
    if how != station.how and how in ("paper", "none") and await station_is_busy(db, station.id):
        raise ConflictError(f"«{station.name}» عنده طلبات لسه ما خلصتش. خلّصها الأول وبعدين غيّر الطريقة.")
    if station.how in paper.ON_PAPER and how not in paper.ON_PAPER:
        await paper.no_longer(db, station)


async def save_station(db: AsyncSession, user: User, station_id: uuid.UUID, data: schemas.StationIn) -> schemas.StationsOut:
    station = await record(db, user, RestaurantStation, station_id, NO_STATION, "المكان ده")
    branch_id = station.branch_id
    if not station.main:
        await must_have(db, FEATURE, branch_id)
        await _give(db, station, data.sections)
    await _may_become(db, station, data.how)
    station.name, station.how = data.name, data.how
    await _saved(db, data.name)
    return await stations(db, user, branch_id)


async def remove_station(db: AsyncSession, user: User, station_id: uuid.UUID) -> schemas.StationsOut:
    """What it made goes back to the main one."""
    station = await record(db, user, RestaurantStation, station_id, NO_STATION, "المكان ده")
    if station.main:
        raise ConflictError(f"«{station.name}» هو اللي بيجهز كل حاجة مالهاش مكان، فمينفعش يتشال.")
    await must_have(db, FEATURE, station.branch_id)
    if await station_is_busy(db, station.id):
        raise ConflictError(f"«{station.name}» عنده طلبات لسه ما خلصتش. خلّصها الأول.")
    await db.execute(delete(RestaurantStationItem).where(RestaurantStationItem.tenant_id == bound_tenant_id(),
                                                         RestaurantStationItem.station_id == station.id))
    station.archived = True
    await db.commit()
    return await stations(db, user, station.branch_id)


async def set_dish_station(db: AsyncSession, user: User, product_id: uuid.UUID, branch_id: uuid.UUID, station_id: uuid.UUID | None) -> None:
    """One dish against its section, or with it again. The caller commits."""
    await branch(db, user, branch_id)
    await must_have(db, FEATURE, branch_id)
    await db.execute(delete(RestaurantStationItem).where(RestaurantStationItem.tenant_id == bound_tenant_id(),
                                                         RestaurantStationItem.branch_id == branch_id, RestaurantStationItem.product_id == product_id))
    if station_id is None:
        return
    station = await record(db, user, RestaurantStation, station_id, NO_STATION, "المكان ده")
    if station.branch_id != branch_id:
        raise ConflictError("المكان ده في فرع تاني.")
    db.add(RestaurantStationItem(branch_id=branch_id, station_id=station_id, product_id=product_id))
