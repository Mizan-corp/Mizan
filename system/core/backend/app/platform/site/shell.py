"""The phone shell of a page (ADR-021 D6): which app bar it has and what sits in it, where "back" goes when
there is nothing to go back to, which bar is at the bottom, and which tab is lit. It is data: the site
document's `shell` holds what the owner changed for a kind of page (`site_document.SHELL`), over the
defaults here, which are allwirya.live's rules.

A kind of page ("place") is `home`, `page`, or a system template's name.
"""
from __future__ import annotations

from collections.abc import Mapping

from .sections.kinds import TEMPLATE_ROUTES

_EVERY = {"app_bar": "inner", "title": "page", "actions": ("search",), "back": "history", "bottom_bar": "tabs",
          "tab": None, "whatsapp": True}
_RECORD = {"title": "record", "actions": ("search", "share"), "bottom_bar": "buy", "whatsapp": False}
_LISTING = {"actions": ("search", "filter")}
DEFAULTS: dict[str, dict] = {
    "home": {"app_bar": "home", "actions": ()},
    "shop": _LISTING, "category": _LISTING, "brand": _LISTING,
    # The product's own bar replaces the tabs, and has its own WhatsApp button.
    "product": _RECORD, "digital-product": _RECORD,
    "cart": {"whatsapp": False},
    "checkout": {"actions": (), "bottom_bar": "submit", "whatsapp": False},
    "order": {"actions": (), "whatsapp": False},
}
# Where "back" leads from a page opened straight from a link: the first of these the site has, else home.
PARENTS: dict[str, tuple[str, ...]] = {
    "category": ("shop",), "brand": ("shop",), "product": ("shop",), "digital-product": ("shop",), "search": ("shop",),
    "checkout": ("cart",), "order": ("account",), "wishlist": ("account",), "compare": ("account",),
    "service": ("service-list",), "booking": ("service-list",), "track": ("service-list",),
    "ticket": ("track", "service-list"), "article": ("article-list",),
}
# The tab that stays lit on a page the tab bar does not lead to itself.
TABS: dict[str, str] = {
    "category": "shop", "brand": "shop", "search": "shop",
    "service": "service-list", "booking": "service-list", "track": "service-list", "ticket": "service-list",
    "order": "account", "wishlist": "account", "compare": "account", "article": "article-list",
}


def place_of(slug: str | None, is_home: bool = False) -> str:
    """The kind of page at an address: a page that sits where a system page does follows its rules."""
    if is_home:
        return "home"
    return next((name for name, route in TEMPLATE_ROUTES.items() if slug and route == "/" + slug), "page")


def shell_for(place: str, stored: Mapping | None = None) -> dict:
    """The shell of a kind of page: the defaults, with what the site document sets for it."""
    own = (stored or {}).get(place)
    return {**_EVERY, **DEFAULTS.get(place, {}), **{k: v for k, v in (own or {}).items() if v is not None}}
