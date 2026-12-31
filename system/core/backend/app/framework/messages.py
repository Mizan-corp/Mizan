"""Messages: what the shop tells a customer about one of its records, without the platform knowing the
module that owns the record.

The queue, who sends and what the customer agreed to are the platform's (platform/messaging). Which
message fits a record now, and its words, are the owning module's. A module that has such a record
ships a `messages.py` with
    MESSAGES = Messages(record="repair_ticket", …)
found here the way framework/tracking.py finds trackers, so no platform code imports a module.
Messages of modules that aren't active in the workspace are never offered.
"""
from __future__ import annotations

import importlib
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession

LANGS = ("ar", "en")
_FIELD = re.compile(r"{(\w+)}")
_PART = re.compile(r"\[([^\[\]]*)\]")


def fill(body: str, values: dict[str, str | None]) -> str:
    """`body` with its {fields}. A [part in brackets] stays only when each of its fields has a value."""
    kept = _PART.sub(lambda m: m[1] if all(values.get(f) for f in _FIELD.findall(m[1])) else "", body)
    return _FIELD.sub(lambda m: values.get(m[1]) or "", kept)


@dataclass(frozen=True)
class Message:
    """One message in both languages. The words are fixed and only the {fields} change, because a
    provider that sends by itself has each text approved beforehand: change them with a new `version`."""
    id: str
    name: str
    name_en: str
    ar: str
    en: str
    # Whether it is queued until the shop chooses; None: only a person picks it, it is never queued.
    on: bool | None = None
    # How long it stays worth sending.
    lasts: timedelta = timedelta(days=2)
    version: int = 1

    def text(self, lang: str, values: dict[str, dict[str, str | None]]) -> str:
        return fill(self.en if lang == "en" else self.ar, values[lang])


@dataclass(frozen=True)
class Ready:
    """What there is to tell the customer of one record, as it stands now."""
    customer: str = field(repr=False)
    phone: str | None = field(repr=False)
    lang: str | None  # the language they wrote in; None: they wrote no letters
    ref: str          # the order's number, the ticket's code
    link: str         # the record's page in the ERP
    # The ids of the messages that are true of it now, the one that fits best first.
    says: tuple[str, ...]
    values: dict[str, dict[str, str | None]] = field(repr=False)  # {"ar": {field: value}, "en": …}
    # Tells apart two messages of the same kind about one record (the price asked about).
    about: str = ""


@dataclass(frozen=True)
class Messages:
    record: str
    # Who of the team may send them.
    permission: str
    messages: tuple[Message, ...]
    # (db, ids) -> {id: Ready} for the workspace's records among them.
    ready: Callable[[AsyncSession, list[uuid.UUID]], Awaitable[dict[uuid.UUID, Ready]]]
    # What the settings call them together, and values to show each as a customer would read it: {"ar": {field: value}, "en": …}.
    title: str
    title_en: str
    sample: dict[str, dict[str, str | None]]
    # Whether some of the records aren't finished yet, asked while the module is off: their customers are still told.
    unfinished: Callable[[AsyncSession], Awaitable[bool]] | None = None
    # (db, user, ids) -> those of them this person may open. Left out: all of them, for who may send them.
    open_to: Callable[[AsyncSession, object, list[uuid.UUID]], Awaitable[set[uuid.UUID]]] | None = None

    def get(self, message_id: str) -> Message | None:
        return next((m for m in self.messages if m.id == message_id), None)


@lru_cache(maxsize=1)
def _sources() -> tuple[tuple[str, Messages], ...]:
    """(module id, its MESSAGES), for every module that has them."""
    from app.framework.loader import code_in, module_dirs

    found = ((module_id, importlib.import_module(dotted))
             for module_id, path in sorted(module_dirs().items()) if (dotted := code_in(path, "messages")))
    return tuple((module_id, mod.MESSAGES) for module_id, mod in found if hasattr(mod, "MESSAGES"))


def senders() -> tuple[tuple[str, str], ...]:
    """(module id, who of the team may send its messages), for every module that has them."""
    return tuple((module_id, source.permission) for module_id, source in _sources())


async def finishing(db: AsyncSession) -> frozenset[str]:
    """The modules that are off in the bound workspace with records it hasn't finished: their messages go on till then."""
    from app.framework.activation import get_active_modules

    active = set(await get_active_modules(db))
    return frozenset([module_id for module_id, source in _sources()
                      if module_id not in active and source.unfinished and await source.unfinished(db)])


async def sources(db: AsyncSession) -> list[Messages]:
    """The messages of the bound workspace's active modules, and of those that are `finishing`."""
    from app.framework.activation import get_active_modules

    on = {*await get_active_modules(db), *await finishing(db)}
    return [source for module_id, source in _sources() if module_id in on]


async def source_of(db: AsyncSession, record: str) -> Messages | None:
    return next((s for s in await sources(db) if s.record == record), None)
