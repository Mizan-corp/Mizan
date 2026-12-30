"""Pages a module brings to the shop's website: a list of them at /<prefix>, one at /<prefix>/<rest>, their
lines in the sitemap, a row in the menu and a strip for the home page. The website draws them all.

A module describes its own in `<module>/site/public.py`:

    PAGES = PublicPages(prefix="guides", name=("الأدلة", "Guides"), read=…, entries=…, strip=…)

The website asks here and names no module. A module that is off, has none, or has nothing to show yet adds
nothing: its addresses answer the site's own 404.
"""
from __future__ import annotations

import importlib
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.storefront_runtime import SourceContext


@dataclass(frozen=True)
class Card:
    """One page as the others show it: in the list, in the strip, under another one. In the asked language."""

    rest: str  # its address after the prefix
    title: str
    line: str = ""
    photo: str | None = None


@dataclass(frozen=True)
class PublicPage:
    """One page in the language it was asked for (`ctx.language`)."""

    title: str
    # All it is written in. The site keeps those it has, its main one first, and no other has an address for it: a
    # module never asks what languages the site is in. Asked in one it isn't written in, any it has will do.
    languages: tuple[str, ...]
    description: str = ""
    photo: str | None = None
    # Today's `heading` (level 2 or 3) and `text` blocks, in order, held to the limits of a saved page. Contents
    # and reading time are counted from them.
    nodes: tuple[dict, ...] = ()
    published: datetime | None = None  # shown under the title, with the reading time
    # (RecordSource.id, record id), framework/site_records.py: drawn as the site shows that record now, with its
    # button. Nothing is drawn for one the site doesn't show.
    record: tuple[str, str] | None = None
    cards: tuple[Card, ...] = ()
    cards_title: str = ""


@dataclass(frozen=True)
class Entry:
    rest: str  # "" is the list
    languages: tuple[str, ...]  # as PublicPage.languages
    changed: datetime | None = None


@dataclass(frozen=True)
class Strip:
    """A band a shop can add to a page of its site: the newest few, and a link to them all."""

    title: tuple[str, str]
    line: tuple[str, str]  # what it is, where the shop picks it
    empty: tuple[str, str]  # why it can't be picked yet
    read: Callable[[AsyncSession, SourceContext, int], Awaitable[list[Card]]]


@dataclass(frozen=True)
class PublicPages:
    prefix: str  # in shared links: never renamed
    name: tuple[str, str]
    # (db, context, what follows the prefix, "" for the list) -> the page, or None: the site's own 404.
    read: Callable[[AsyncSession, SourceContext, str], Awaitable[PublicPage | None]]
    # Every address a visitor can open, the list among them. None of them: nothing in the menu or the sitemap. Asked
    # each time the shop opens its site's screens, so it reads the module's own tables and nothing of the site's.
    entries: Callable[[AsyncSession, SourceContext], Awaitable[list[Entry]]]
    strip: Strip | None = None
    # (db, context, url) -> whether this photo (kind `record_photo`) is on a page a visitor can open now. Without
    # it, no photo of the module's is given out.
    photo_shown: Callable[[AsyncSession, SourceContext, str], Awaitable[bool]] | None = None
    module: str = ""  # filled in here


@lru_cache(maxsize=1)
def _all() -> tuple[PublicPages, ...]:
    from app.framework.loader import code_in, module_dirs

    found = []
    for module, path in sorted(module_dirs().items()):
        if dotted := code_in(path, "site.public"):
            found.append(replace(importlib.import_module(dotted).PAGES, module=module))
    return tuple(found)


def prefixes() -> frozenset[str]:
    """The first part of every address a module may have a page at, whichever workspace asks."""
    return frozenset(p.prefix for p in _all())


def pages(active_modules: Iterable[str]) -> list[PublicPages]:
    """The pages a workspace with these modules has."""
    on = set(active_modules)
    return [p for p in _all() if p.module in on]


def at(prefix: str, active_modules: Iterable[str]) -> PublicPages | None:
    return next((p for p in pages(active_modules) if p.prefix == prefix), None)
