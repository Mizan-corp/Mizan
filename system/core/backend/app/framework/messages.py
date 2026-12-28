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
from pathlib import Path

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

    def get(self, message_id: str) -> Message | None:
        return next((m for m in self.messages if m.id == message_id), None)


@lru_cache(maxsize=1)
def _sources() -> tuple[tuple[str, Messages], ...]:
    """(module id, its MESSAGES), for every module that has them."""
    from app.framework.loader import module_dirs

    app_root = Path(__file__).resolve().parents[1]
    found = ((module_id, importlib.import_module(".".join(("app", *path.relative_to(app_root).parts, "messages"))))
             for module_id, path in sorted(module_dirs().items()) if (path / "messages.py").is_file())
    return tuple((module_id, mod.MESSAGES) for module_id, mod in found if hasattr(mod, "MESSAGES"))


def senders() -> tuple[tuple[str, str], ...]:
    """(module id, who of the team may send its messages), for every module that has them."""
    return tuple((module_id, source.permission) for module_id, source in _sources())


async def sources(db: AsyncSession) -> list[Messages]:
    """The messages of the bound workspace's active modules."""
    from app.framework.activation import get_active_modules

    active = set(await get_active_modules(db))
    return [source for module_id, source in _sources() if module_id in active]


async def source_of(db: AsyncSession, record: str) -> Messages | None:
    return next((s for s in await sources(db) if s.record == record), None)
