"""What a visitor sees when a public form is over its limit (docs/anonymous-rate-limits.md), and when a
shop stopped taking orders while they filled in its checkout (`ShopClosed`).

A route raises `TooMany`; `too_many_page` (registered in main.py) answers 429 with Retry-After as an
ordinary page of the site: its header, footer and language, when to try again and the way back to the
page the visitor was on. The words are the same whichever limit it was, by address or by phone
number, so the answer says nothing about the number.
"""
import logging
import math
import time
from html import escape

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

logger = logging.getLogger(__name__)

_BACK = {"en": "Go back", "ar": "ارجع"}


class TooMany(HTTPException):
    """Over a limit: try again in `wait` seconds. `slug` and `page_path` are the site and the page
    the form was on; without them (a page view) the answer is the fixed page."""

    def __init__(self, slug: str | None, page_path: str | None, wait: float, then=None):
        self.slug, self.page_path, self.wait = slug, page_path, max(1, math.ceil(wait))
        self.then = then  # what to add to the answer, whichever page it is (the checkout's cookie)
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


_STYLE = (
    "*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;"
    "background:#f1f5f8;color:#1a1a1a;font:17px/1.7 system-ui,sans-serif;text-align:center}"
    "main{max-width:26rem;padding:40px 24px;border:1px dashed #8a949c;border-radius:14px;background:#fff}"
    "span{display:inline-grid;place-items:center;width:56px;height:56px;border-radius:50%;background:#e3eef4;color:#1f5673}"
    "h1{margin:12px 0 4px;font-size:24px;line-height:1.4}p{margin:0;color:#5b6670}"
    "a{display:inline-block;margin-top:20px;padding:9px 22px;border-radius:999px;background:#1f5673;color:#fff;"
    "font-weight:700;text-decoration:none}")
_CLOCK = ('<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"'
          ' stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>')
_AGAIN = {"en": "Try again", "ar": "جرّب تاني"}


def _language(request: Request) -> str:
    """The page's language without reading the site: the address's own (?lang=en, /en/...), else the
    browser's first; Arabic otherwise."""
    asked = request.query_params.get("lang") or request.url.path.strip("/").split("/")[0]
    if asked in ("en", "ar"):
        return asked
    return "en" if request.headers.get("accept-language", "").lower().startswith("en") else "ar"


def _plain(request: Request, words: dict) -> str:
    """The same words and shape as a fixed page, nothing read: a page view over its limit, which is
    counted before any lookup, and any refusal when the site's own page can't be drawn. It has no
    logo or colours of the shop, which only the database knows."""
    lang = _language(request)
    heading, line = words[lang]
    again = f'<a href="">{_AGAIN[lang]}</a>' if request.method == "GET" else ""
    return (f'<!doctype html><html lang="{lang}" dir="{"ltr" if lang == "en" else "rtl"}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">'
            f"<title>{escape(heading)}</title><style>{_STYLE}</style></head>"
            f"<body><main><span>{_CLOCK}</span><h1>{escape(heading)}</h1><p>{escape(line)}</p>{again}</main></body></html>")


async def _page(request: Request, exc, words: dict, status: int, *, when_no_site) -> HTMLResponse | JSONResponse:
    """`words` as a page of the site `exc` names, else as the fixed page. `when_no_site` answers when
    the site serves no page here at all."""
    accept = request.headers.get("accept", "")
    if "application/json" in accept and "text/html" not in accept:
        return JSONResponse({"detail": exc.detail}, status, headers=exc.headers)  # a script, not a visitor
    from app.db.base import AsyncSessionLocal

    from app.platform.site import addresses

    from .routers import public_pages as pp

    host = pp._public_host(request)
    fixed = HTMLResponse(_plain(request, words), status, headers={**pp._HEADERS, **(exc.headers or {})})
    try:
        if exc.slug and await pp._page_rate_ok(request, host):
            if pp._workspace_label(host) == exc.slug:
                # A form posts to its route's own address; the page's links are the shop's clean ones.
                request.scope[addresses.CLEAN] = f"/{exc.page_path}"
            async with AsyncSessionLocal() as db:
                return await pp._site_not_found(db, host, exc.slug, request, wording=words, status=status,
                                                headers=exc.headers, icon="Clock", back_to=(_BACK, exc.page_path))
    except HTTPException as err:
        return when_no_site(err) or fixed
    except Exception:
        logger.warning("could not draw a refusal's page in the site's design", exc_info=True)
    return fixed


def _then(exc, response):
    return exc.then(response) if exc.then is not None else response


async def too_many_page(request: Request, exc: TooMany):
    # No such site here: the answer any address of it gets.
    return _then(exc, await _page(request, exc, wording(exc.wait), 429, when_no_site=lambda err: JSONResponse(
        {"detail": err.detail}, err.status_code, headers=err.headers)))


class ShopClosed(HTTPException):
    """A checkout the shop stopped taking (its site or its checkout page is off) for a visitor who holds
    a cart there. Anyone else gets the 404 every unknown address gets."""

    def __init__(self, slug: str, page_path: str, then=None):
        self.slug, self.page_path, self.then = slug, page_path, then
        super().__init__(503, "The shop is not taking orders now")


_CLOSED = {"en": ("The shop isn't taking orders right now",
                  "Your order wasn't sent. Your cart is saved, and what you wrote stays on this device for half an hour. Try again in a while."),
           "ar": ("المحل مش بياخد طلبات دلوقتي",
                  "طلبك ما اتبعتش. سلتك محفوظة، واللي كتبته هيفضل على جهازك نص ساعة. جرّب تاني بعد شوية.")}


async def shop_closed_page(request: Request, exc: ShopClosed):
    return _then(exc, await _page(request, exc, _CLOSED, 503, when_no_site=lambda err: None))
