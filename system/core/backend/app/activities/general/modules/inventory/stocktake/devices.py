"""The phones a stocktake is counted on. One is a browser with a login in it: the same person on two phones is
two of these, and two people on one phone are two as well. A phone says it is here when it opens the count and
while it stays, so the owner sees the one whose counts haven't arrived. Functions don't commit.
"""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import StocktakeDevice
from app.platform.auth.models.user import User

UNNAMED = uuid.UUID(int=0)  # a page from before phones had names
Me = tuple[uuid.UUID, uuid.UUID]  # the person and the phone in their hand
ONLINE = timedelta(seconds=75)  # a phone with the count open says it is here twice a minute


async def seen(db: AsyncSession, stocktake_id: uuid.UUID, me: Me, *, kind: str | None = None, waiting: int = 0,
               opened: bool = False, counted: bool = False) -> None:
    """The phone was heard from, with `waiting` counts still on it. Opening the count again, counting, or
    holding something takes back «خلّصت»."""
    now = datetime.now(UTC)
    row = {"last_seen_at": now, "waiting": waiting, **({"kind": kind} if kind else {}), **({"last_entry_at": now} if counted else {})}
    again = {"done_at": None} if opened or counted or waiting else {}
    q = insert(StocktakeDevice).values(stocktake_id=stocktake_id, user_id=me[0], device_id=me[1], **row)
    await db.execute(q.on_conflict_do_update(
        index_elements=[StocktakeDevice.stocktake_id, StocktakeDevice.user_id, StocktakeDevice.device_id], set_=row | again))


async def holds(db: AsyncSession, stocktake_id: uuid.UUID, device_id: uuid.UUID, others: dict[uuid.UUID, int]) -> None:
    """What a shared phone still holds of the people who were signed in on it before."""
    for user_id, waiting in others.items():
        await db.execute(update(StocktakeDevice).where(
            StocktakeDevice.stocktake_id == stocktake_id, StocktakeDevice.device_id == device_id, StocktakeDevice.user_id == user_id)
            .values(waiting=waiting, done_at=case((waiting > 0, None), else_=StocktakeDevice.done_at)))


async def done(db: AsyncSession, stocktake_id: uuid.UUID, me: Me) -> None:
    now = datetime.now(UTC)
    q = insert(StocktakeDevice).values(stocktake_id=stocktake_id, user_id=me[0], device_id=me[1], done_at=now)
    await db.execute(q.on_conflict_do_update(
        index_elements=[StocktakeDevice.stocktake_id, StocktakeDevice.user_id, StocktakeDevice.device_id],
        set_={"done_at": now, "last_seen_at": now, "waiting": 0}))


def _rows(stocktake_id: uuid.UUID):
    d = StocktakeDevice
    return select(d.user_id, User.full_name, d.device_id, d.kind, d.opened_at, d.last_seen_at, d.last_entry_at, d.waiting).join(
        User, User.id == d.user_id).where(d.stocktake_id == stocktake_id).order_by(d.opened_at, d.device_id)


async def unfinished(db: AsyncSession, stocktake_id: uuid.UUID) -> list[dict]:
    """The phones that haven't said «خلّصت»."""
    return [dict(r._mapping) for r in (await db.execute(_rows(stocktake_id).where(StocktakeDevice.done_at.is_(None)))).all()]


async def awaited(db: AsyncSession, stocktake_id: uuid.UUID, me: Me | None) -> list[dict]:
    """Of those, the ones an approval may leave a count on. Not the one he looks from (`me`), which sends what it holds
    before it approves; and not one online now that counted nothing and holds nothing."""
    now = datetime.now(UTC)
    return [p for p in await unfinished(db, stocktake_id) if (p["user_id"], p["device_id"]) != me
            and (p["last_entry_at"] or p["waiting"] or now - p["last_seen_at"] > ONLINE)]


async def kinds(db: AsyncSession, stocktake_id: uuid.UUID) -> dict[Me, str]:
    d = StocktakeDevice
    return {(r.user_id, r.device_id): r.kind for r in (await db.execute(
        select(d.user_id, d.device_id, d.kind).where(d.stocktake_id == stocktake_id))).all()}


async def left_out(db: AsyncSession, stocktake_id: uuid.UUID) -> list[dict]:
    """The phones it was approved without."""
    return [dict(r._mapping) for r in (await db.execute(_rows(stocktake_id).where(StocktakeDevice.left_out_at.is_not(None)))).all()]


async def leave_out(db: AsyncSession, stocktake_id: uuid.UUID, phones: list[dict]) -> None:
    for p in phones:
        await db.execute(update(StocktakeDevice).where(
            StocktakeDevice.stocktake_id == stocktake_id, StocktakeDevice.user_id == p["user_id"],
            StocktakeDevice.device_id == p["device_id"]).values(left_out_at=func.now()))
