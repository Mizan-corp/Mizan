"""A shop's site while it is closed: «الموقع الإلكتروني» is off in its «الوحدات» (QA, 29 December 2026: a site switched
off that way still took an order, and its owner couldn't open it).

Every address of the site then answers with one plain page: that it is closed, never why, and the shop's phone when the
owner shows one on the site. Nothing is read, put in a cart, ordered, booked or sent. Published pages keep their state,
so switching the module on brings the site back as it was. The orders already in are finished from the shop's own screens.

`closed_for` is the one place that says whether a site is closed, and OPEN_SQL the same rule inside a query. It is asked
where a site's row is read (public_pages), which every public address does before anything else.
"""
from html import escape

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from .plain import CLOCK, language, plain_page

MODULE = "website"
_WORDS = {"en": ("The site is closed right now", "You can call the shop.", "Try again later."),
          "ar": ("الموقع مقفول دلوقتي", "تقدر تكلّم المحل.", "جرّب تاني بعدين.")}
# For a query over `tenants t`: the site is open. A workspace with no list of modules has the default ones (activation.py).
OPEN_SQL = f"(t.active_modules = '[]'::jsonb OR t.active_modules @> '[\"{MODULE}\"]'::jsonb)"


class SiteClosed(HTTPException):
    def __init__(self, phone: str | None = None):
        super().__init__(503, "The site is closed right now")
        self.phone = phone


def closed_for(row) -> str | None:
    """Why the site is closed, or None: it is open. `row`: a site's activation, with its workspace's `modules`."""
    modules = getattr(row, "modules", None)
    return "module" if isinstance(modules, list) and modules and MODULE not in modules else None


def refuse_if_closed(row) -> None:
    """The `row` of `closed_for`, with the workspace's `country` and `profile` for the phone on the page."""
    if closed_for(row) is None:
        return
    from app.platform.settings.business_profile import published

    details = published(getattr(row, "profile", None), getattr(row, "country", None))
    raise SiteClosed(next(iter(details.get("phones") or []), None) or (details.get("whatsapp") or {}).get("number"))


async def site_closed_page(request: Request, exc: SiteClosed):
    from .routers.public_pages import _HEADERS

    if "text/html" not in request.headers.get("accept", ""):
        return JSONResponse({"detail": exc.detail}, exc.status_code)  # a script or a file, not a visitor
    lang = language(request)
    heading, call, later = _WORDS[lang]
    button = f'<a href="tel:{escape(exc.phone.replace(" ", ""))}" dir="ltr">{escape(exc.phone)}</a>' if exc.phone else ""
    return HTMLResponse(plain_page(lang, CLOCK, heading, call if button else later, button=button), exc.status_code, headers=_HEADERS)
