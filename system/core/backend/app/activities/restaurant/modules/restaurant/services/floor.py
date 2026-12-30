"""Halls and tables: how many there are, what they are called, and where they stand."""
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.models import RestaurantHall, RestaurantHallTable
from app.activities.restaurant.modules.restaurant.services.branch import branch, record
from app.activities.restaurant.modules.restaurant.services.in_use import table_is_busy
from app.core.exceptions import ConflictError
from app.framework.features import must_have
from app.platform.auth.models.user import User

FEATURE = "restaurant.tables"
MOST = 200
NO_HALL, NO_TABLE = "المكان ده مش موجود.", "الترابيزة دي مش موجودة."


async def floor(db: AsyncSession, user: User, branch_id: uuid.UUID) -> schemas.FloorOut:
    await branch(db, user, branch_id)
    await must_have(db, FEATURE, branch_id)
    halls = (await db.scalars(select(RestaurantHall).where(RestaurantHall.branch_id == branch_id, RestaurantHall.archived.is_(False))
                              .order_by(RestaurantHall.position, RestaurantHall.name))).all()
    tables: dict[uuid.UUID, list[schemas.TableOut]] = {}
    for t in await db.scalars(select(RestaurantHallTable)
                              .where(RestaurantHallTable.branch_id == branch_id, RestaurantHallTable.archived.is_(False))
                              .order_by(RestaurantHallTable.position, RestaurantHallTable.name)):
        tables.setdefault(t.hall_id, []).append(schemas.TableOut(id=t.id, name=t.name, seats=t.seats))
    return schemas.FloorOut(halls=[schemas.HallOut(id=h.id, name=h.name, tables=tables.get(h.id, [])) for h in halls])


async def _saved(db: AsyncSession, taken: str) -> None:
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ConflictError(taken) from None


def _hall_taken(name: str) -> str:
    return f"في مكان اسمه «{name}» في الفرع ده."


async def _hall(db: AsyncSession, user: User, hall_id: uuid.UUID) -> RestaurantHall:
    hall = await record(db, user, RestaurantHall, hall_id, NO_HALL, "المكان ده")
    await must_have(db, FEATURE, hall.branch_id)
    return hall


async def _table(db: AsyncSession, user: User, table_id: uuid.UUID) -> RestaurantHallTable:
    table = await record(db, user, RestaurantHallTable, table_id, NO_TABLE, "الترابيزة دي")
    await must_have(db, FEATURE, table.branch_id)
    return table


def _new_hall(db: AsyncSession, branch_id: uuid.UUID, name: str, position: int) -> RestaurantHall:
    hall = RestaurantHall(id=uuid.uuid4(), branch_id=branch_id, name=name, position=position)
    db.add(hall)
    return hall


async def add_hall(db: AsyncSession, user: User, data: schemas.HallNew) -> schemas.FloorOut:
    await branch(db, user, data.branch_id)
    await must_have(db, FEATURE, data.branch_id)
    last = await db.scalar(select(func.max(RestaurantHall.position)).where(RestaurantHall.branch_id == data.branch_id))
    _new_hall(db, data.branch_id, data.name, (last or 0) + 1)
    await _saved(db, _hall_taken(data.name))
    return await floor(db, user, data.branch_id)


async def rename_hall(db: AsyncSession, user: User, hall_id: uuid.UUID, name: str) -> schemas.FloorOut:
    hall = await _hall(db, user, hall_id)
    branch_id, hall.name = hall.branch_id, name
    await _saved(db, _hall_taken(name))
    return await floor(db, user, branch_id)


async def remove_hall(db: AsyncSession, user: User, hall_id: uuid.UUID) -> schemas.FloorOut:
    hall = await _hall(db, user, hall_id)
    if await db.scalar(select(RestaurantHallTable.id).where(RestaurantHallTable.hall_id == hall_id, RestaurantHallTable.archived.is_(False)).limit(1)):
        raise ConflictError(f"«{hall.name}» لسه فيه ترابيزات. انقلهم أو شيلهم الأول.")
    hall.archived = True
    await db.commit()
    return await floor(db, user, hall.branch_id)


async def add_tables(db: AsyncSession, user: User, data: schemas.TablesNew) -> schemas.FloorOut:
    """`count` tables more, numbered after the branch's last one."""
    await branch(db, user, data.branch_id)
    await must_have(db, FEATURE, data.branch_id)
    if data.hall_id:
        hall = await _hall(db, user, data.hall_id)
        if hall.branch_id != data.branch_id:
            raise ConflictError("المكان ده في فرع تاني.")
    else:
        # The same first question answered twice (a second tap, another device) adds to the same hall.
        hall = await db.scalar(select(RestaurantHall).where(RestaurantHall.branch_id == data.branch_id, RestaurantHall.archived.is_(False))
                               .order_by(RestaurantHall.position).limit(1)) or _new_hall(db, data.branch_id, data.hall_name, 1)
        await db.flush()
    there = (await db.execute(select(RestaurantHallTable.name, RestaurantHallTable.position)
                              .where(RestaurantHallTable.branch_id == data.branch_id, RestaurantHallTable.archived.is_(False)))).all()
    if len(there) + data.count > MOST:
        raise ConflictError(f"الفرع بياخد {MOST} ترابيزة بالكتير، وعنده {len(there)}.")
    number = max((int(name) for name, _ in there if name.isdecimal()), default=0)
    position = max((p for _, p in there), default=0)
    db.add_all(RestaurantHallTable(branch_id=data.branch_id, hall_id=hall.id, name=str(number + i), seats=data.seats, position=position + i)
               for i in range(1, data.count + 1))
    await _saved(db, "حد تاني بيضيف ترابيزات دلوقتي. افتح الصفحة تاني وشوف.")
    return await floor(db, user, data.branch_id)


async def save_table(db: AsyncSession, user: User, table_id: uuid.UUID, data: schemas.TableIn) -> schemas.FloorOut:
    table = await _table(db, user, table_id)
    branch_id = table.branch_id
    if data.hall_id != table.hall_id and (await _hall(db, user, data.hall_id)).branch_id != branch_id:
        raise ConflictError("المكان ده في فرع تاني.")
    table.name, table.seats, table.hall_id = data.name, data.seats, data.hall_id
    await _saved(db, f"في ترابيزة تانية اسمها «{data.name}» في الفرع ده.")
    return await floor(db, user, branch_id)


async def remove_table(db: AsyncSession, user: User, table_id: uuid.UUID) -> schemas.FloorOut:
    table = await _table(db, user, table_id)
    if await table_is_busy(db, table.id):
        raise ConflictError(f"ترابيزة {table.name} عليها طلب مفتوح. اقفله الأول.")
    table.archived = True
    await db.commit()
    return await floor(db, user, table.branch_id)


async def order_tables(db: AsyncSession, user: User, hall_id: uuid.UUID, ids: list[uuid.UUID]) -> schemas.FloorOut:
    """The hall's tables as they stand on the screen. One added meanwhile keeps its place after them."""
    hall = await _hall(db, user, hall_id)
    place = {table: i for i, table in enumerate(ids, 1)}
    for t in await db.scalars(select(RestaurantHallTable).where(RestaurantHallTable.hall_id == hall_id, RestaurantHallTable.archived.is_(False))):
        t.position = place.get(t.id, len(ids) + t.position)
    await db.commit()
    return await floor(db, user, hall.branch_id)
