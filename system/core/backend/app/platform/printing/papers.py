"""Papers that print by themselves, on the printer of a place (the kitchen, the bar): what a module uses.

A module says which places it prints in, in its `papers.py`:

    async def places(db, branch_ids): return [Place(branch_id, f"restaurant.{s.id}", s.name, "restaurant:kitchen"), …]
    PAPERS = Papers(places)

and sends a paper in the same transaction as what it tells of, so there is never one without the other:

    await send_paper(db, place, key=f"restaurant.ticket.{ticket.id}", title="ترابيزة 4", body=html, sent_by=user.id)

The device beside the printer prints it (stations.py). A paper waits when that device is off."""
import importlib
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.printing.engine import Html
from app.platform.printing.models import PrintPaper, PrintStation
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id


@dataclass(frozen=True)
class Place:
    """Somewhere with a printer. `id` starts with its module's; `permission`: who may open the page that prints for it."""
    branch_id: uuid.UUID
    id: str
    name: str
    permission: str


@dataclass(frozen=True)
class Papers:
    """What a module says in its papers.py: its places in these branches, in the order people know them."""
    places: Callable[[AsyncSession, list[uuid.UUID]], Awaitable[list[Place]]]


@lru_cache(maxsize=1)
def modules() -> dict[str, Papers]:
    from app.framework.loader import code_in, module_dirs

    return {m: importlib.import_module(dotted).PAPERS for m, folder in sorted(module_dirs().items()) if (dotted := code_in(folder, "papers"))}


async def send_paper(db: AsyncSession, place: Place, *, key: str, title: str, body: Html, sent_by: uuid.UUID | None,
                     lang: str = "ar", test: bool = False, ordered_at: datetime | None = None) -> None:
    """Queue a paper; the caller commits. The same `key` again adds nothing. `ordered_at`: the time printed on it, when it isn't now (an
    order taken without internet, a cancellation)."""
    moment = clock.now()
    await db.execute(insert(PrintPaper).values(
        id=uuid.uuid4(), tenant_id=bound_tenant_id(), branch_id=place.branch_id, place=place.id, place_name=place.name, key=key,
        title=title[:160], lang=lang, body=str(body), test=test, sent_by=sent_by, sent_at=ordered_at or moment, asked_at=moment,
    ).on_conflict_do_nothing(constraint="uq_print_papers_key"))


async def withdraw(db: AsyncSession, key: str) -> bool:
    """Take back a paper no device has had yet; the caller commits. False: the place may know of it, from the paper or from somebody who told
    them, so say so on another one."""
    found = await db.execute(update(PrintPaper).where(
        PrintPaper.tenant_id == bound_tenant_id(), PrintPaper.key == key, PrintPaper.times == 0, PrintPaper.printed_at.is_(None),
        PrintPaper.dropped_at.is_(None), PrintPaper.known_at.is_(None)).values(dropped_at=clock.now()))
    return bool(found.rowcount)


async def drop_waiting(db: AsyncSession, place: Place) -> None:
    """The place doesn't print any more; the caller commits. Its papers that wait would be told as late for ever."""
    await db.execute(update(PrintPaper).where(
        PrintPaper.tenant_id == bound_tenant_id(), PrintPaper.branch_id == place.branch_id, PrintPaper.place == place.id, PrintPaper.printed_at.is_(None),
        PrintPaper.dropped_at.is_(None)).values(dropped_at=clock.now()))


async def working(db: AsyncSession, places: set[str]) -> set[str]:
    """Which of these places somebody has seen a paper come out in."""
    return set(await db.scalars(select(PrintStation.place).where(PrintStation.place.in_(places), PrintStation.works_at.is_not(None)))) if places else set()
