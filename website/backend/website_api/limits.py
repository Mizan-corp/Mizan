"""What a visitor sees when a public form is over its limit (docs/anonymous-rate-limits.md).

A route raises `TooMany`; `too_many_page` (registered in main.py) answers 429 with Retry-After as an
ordinary page of the site: its header, footer and language, when to try again and the way back to the
page the visitor was on. The words are the same whichever limit it was, by address or by phone
number, so the answer says nothing about the number.
"""
import logging
import math
import time

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from website_api.plain import CLOCK, language, plain_page

logger = logging.getLogger(__name__)

_BACK = {"en": "Go back", "ar": "ارجع"}


class TooMany(HTTPException):
    """Over a limit: try again in `wait` seconds. `slug` and `page_path` are the site and the page
    the form was on; without them (a page view) the answer is the fixed page."""

    def __init__(self, slug: str | None, page_path: str | None, wait: float):
        self.slug, self.page_path, self.wait = slug, page_path, max(1, math.ceil(wait))
        super().__init__(429, "Too many requests", headers={"Retry-After": str(self.wait)})


def until_next(window: int) -> int:
    """Seconds until a counting window of `window` seconds ends (ratelimit.py counts fixed windows)."""
    return window - int(time.time()) % window


def _in_words(wait: int) -> dict[str, str]:
    """`wait` rounded up to minutes, or to hours from an hour on: "2 minutes", «دقيقتين»."""
    minutes = math.ceil(wait / 60)
    if minutes < 60:
        n, en, one, two, few, many = minutes, "minute", "دقيقة", "دقيقتين", "دقايق", "دقيقة"
    else:
        n, en, one, two, few, many = math.ceil(wait / 3600), "hour", "ساعة", "ساعتين", "ساعات", "ساعة"
    ar = one if n == 1 else two if n == 2 else f"{n} {few if n <= 10 else many}"
    return {"en": f"{n} {en}{'' if n == 1 else 's'}", "ar": ar}


def wording(wait: int) -> dict[str, tuple[str, str]]:
    words = _in_words(wait)
    return {"en": ("Please wait a little", f"There were too many tries in a short time. Try again in {words['en']}."),
            "ar": ("استنى شوية", f"فيه محاولات كتير في وقت قصير. جرّب تاني بعد {words['ar']}.")}


_AGAIN = {"en": "Try again", "ar": "جرّب تاني"}


def _plain(request: Request, wait: int) -> str:
    """The same words and shape as a fixed page, nothing read: a page view over its limit, which is
    counted before any lookup, and any refusal when the site's own page can't be drawn. It has no
    logo or colours of the shop, which only the database knows."""
    lang = language(request)
    again = f'<a href="">{_AGAIN[lang]}</a>' if request.method == "GET" else ""
    return plain_page(lang, CLOCK, *wording(wait)[lang], button=again)


async def too_many_page(request: Request, exc: TooMany):
    accept = request.headers.get("accept", "")
    if "application/json" in accept and "text/html" not in accept:
        return JSONResponse({"detail": exc.detail}, 429, headers=exc.headers)  # a script, not a visitor
    from app.db.base import AsyncSessionLocal

    from app.platform.site import addresses

    from .routers import public_pages as pp

    host = pp._public_host(request)
    try:
        if exc.slug and await pp._page_rate_ok(request, host):
            if pp._workspace_label(host) == exc.slug:
                # A form posts to its route's own address; the page's links are the shop's clean ones.
                request.scope[addresses.CLEAN] = f"/{exc.page_path}"
            async with AsyncSessionLocal() as db:
                return await pp._site_not_found(db, host, exc.slug, request, wording=wording(exc.wait), status=429,
                                                headers=exc.headers, icon="Clock", back_to=(_BACK, exc.page_path))
    except HTTPException as err:  # no such site here: the answer any address of it gets
        return JSONResponse({"detail": err.detail}, err.status_code, headers=err.headers)
    except Exception:
        logger.warning("could not draw the over-the-limit page in the site's design", exc_info=True)
    return HTMLResponse(_plain(request, exc.wait), 429, headers={**pp._HEADERS, **exc.headers})
