"""Tracking: how a customer follows one of the shop's records on its site, without the site knowing
the module that owns the record.

The site's tracking page (website/backend: public_track.py), its one-time tokens and rate limits are
the platform's. Which record a code and a phone number open, and what a visitor may read of it, is
the owning module's. A module that has such a record ships a `tracking.py` with
    TRACKERS = [Tracker(record="repair_ticket", …)]
found here the way framework/events.py finds listeners, so no platform code imports a module.
Trackers of modules that aren't active in the workspace never run.

The other way round, a module that prints or sends a record's code asks `page_url` where the customer
follows it. The module that serves the page answers, in its own `tracking.py`: PAGE = page_url.
"""
from __future__ import annotations

import importlib
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import ModuleType

from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class Tracker:
    record: str
    # Who of the team may see that a customer looked their record up.
    permission: str
    # The shape of its codes: anything else is refused before the database is read.
    code: re.Pattern
    # (db, code, phone digits) -> the record's id, or None. One answer for a wrong code and a wrong
    # phone, and the phone compared in constant time.
    find: Callable[[AsyncSession, str, str], Awaitable[uuid.UUID | None]]
    # (db, id) -> what the visitor may read, or None: the public minimum, never a name or a phone.
    visitor_view: Callable[[AsyncSession, uuid.UUID], Awaitable[dict | None]]
    # (db, ids) -> {id: the record in the team's words} for the site's «اللي وصلك» list.
    team_view: Callable[[AsyncSession, list[uuid.UUID]], Awaitable[dict[uuid.UUID, dict]]]
    # For a record whose visitor_view may hold a "price" ({"id", "amount", "currency", "note", "on" and
    # "state": "asked", "approved" or "declined"}): (db, that price's id, "approved" | "declined") ->
    # (the record's id, whether the answer was taken), or None when there is no such price. The answer
    # is to the exact price the page showed. The caller commits.
    answer_price: Callable[[AsyncSession, uuid.UUID, str], Awaitable[tuple[uuid.UUID, bool] | None]] | None = None


def digits(value: str) -> str:
    """A phone as its digits; Arabic-Indic and Persian ones count as their ASCII twins."""
    return "".join(str(int(ch)) for ch in value if ch.isdecimal())


@lru_cache(maxsize=1)
def _sources() -> tuple[tuple[str, ModuleType], ...]:
    """(module id, its tracking.py), for every module that has one."""
    from app.framework.loader import module_dirs

    app_root = Path(__file__).resolve().parents[1]
    return tuple((module_id, importlib.import_module(".".join(("app", *path.relative_to(app_root).parts, "tracking"))))
                 for module_id, path in sorted(module_dirs().items()) if (path / "tracking.py").is_file())


def _trackers() -> list[tuple[str, Tracker]]:
    return [(module_id, t) for module_id, mod in _sources() for t in getattr(mod, "TRACKERS", ())]


async def page_url(db: AsyncSession, lang: str) -> str | None:
    """The address where the workspace's customers follow a record by its code and their phone, in
    `lang` when the page speaks it; None when there is no such page to open."""
    for _, mod in _sources():
        page = getattr(mod, "PAGE", None)
        url = await page(db, lang) if page is not None else None
        if url:
            return url
    return None


def is_code(value: str) -> bool:
    """Whether a code has the shape of some module's (no database read)."""
    return any(t.code.fullmatch(value) for _, t in _trackers())


async def trackers(db: AsyncSession) -> list[Tracker]:
    """The trackers of the bound workspace's active modules."""
    from app.framework.activation import get_active_modules

    active = set(await get_active_modules(db))
    return [t for module_id, t in _trackers() if module_id in active]


async def tracker(db: AsyncSession, record: str) -> Tracker | None:
    return next((t for t in await trackers(db) if t.record == record), None)
