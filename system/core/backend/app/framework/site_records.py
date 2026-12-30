"""The records a website can lead to: a product, a service, whatever a module puts there.

A module describes its own in `<module>/site/records.py`:

    RECORDS = (RecordSource(id="inventory.products", kind="product", many=("منتجات", "Products"), search=…, read=…),)

Another part of the system that lets a shop choose "a service or a product" asks here and names no module. A
module that is off, or has none, adds nothing.
"""
import importlib
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from functools import lru_cache
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class SiteRecord:
    """A record as the shop's website shows it today. Pairs are (Arabic, English)."""

    id: str
    name: tuple[str, str]
    price: tuple[str, str] | None = None  # as a visitor reads it: "350 EGP", "From 350 EGP"
    photo: str | None = None
    path: str | None = None  # its own page, from the site's root; a service has none and is asked for (service_ask.py)
    on_site: bool = True     # False: it is still the shop's, and the website doesn't show it now


@dataclass(frozen=True)
class RecordSource:
    id: str    # "<module>.<records>", kept in other records: never renamed
    kind: str  # "product" or "service": what the shop calls one
    many: tuple[str, str]
    # (db, what was typed, how many) -> those on the website now, by name.
    search: Callable[[AsyncSession, str, int], Awaitable[list[SiteRecord]]]
    # (db, ids) -> the ones that exist, also those the website doesn't show.
    read: Callable[[AsyncSession, list[str]], Awaitable[dict[str, SiteRecord]]]

    @property
    def module(self) -> str:
        return self.id.split(".", 1)[0]


@lru_cache(maxsize=1)
def _all() -> tuple[RecordSource, ...]:
    from app.framework.loader import code_in, module_dirs

    return tuple(source for _, path in sorted(module_dirs().items()) if (dotted := code_in(path, "site.records"))
                 for source in importlib.import_module(dotted).RECORDS)


def kind_of(source_id: str) -> str:
    """What the shop calls a record of this source, also while its module is off."""
    return next((s.kind for s in _all() if s.id == source_id), "product")


def uuids(ids: Iterable[str]) -> list[UUID]:
    """The ids as a `read` looks them up. One that isn't an id is nobody's record."""
    out = []
    for i in ids:
        try:
            out.append(UUID(i))
        except ValueError:
            continue
    return out


def sources(active_modules: Iterable[str]) -> list[RecordSource]:
    """What a workspace with these modules can choose from, services first."""
    on = set(active_modules)
    return sorted((s for s in _all() if s.module in on), key=lambda s: (s.kind != "service", s.id))
