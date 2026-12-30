"""«جرّب الشكل الجديد» on a shop's own address (app/platform/site/tryout.py): the link the ERP hands out, the cookie it
leaves, and the bar over every page while it is there. Nothing here answers a visitor without that cookie."""
from __future__ import annotations

import re
from types import SimpleNamespace

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cookies import secure_cookie
from app.db.base import get_db
from app.platform.site import passes, tryout
from app.platform.site.addresses import is_clean

from .routers import public_pages as pp
from .site_closed import carrying, closed_for, opens

router = APIRouter()
_LANG = re.compile(rb'<html[^>]* lang="([a-z]{2})')
_BODY = re.compile(rb"<body[^>]*>")
_NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


@router.get("/site/{slug}/_try/{value}", include_in_schema=False)
async def open_or_leave(slug: str, value: str, request: Request, db: AsyncSession = Depends(get_db)):
    """`value`: the ERP's pass, or "off" to go back to the site as visitors see it."""
    host = pp._public_host(request)
    pp._workspace_gate(host, slug)
    if not pp._SLUG_RE.fullmatch(slug) or not await pp._page_rate_ok(request, host):
        raise pp._not_found()
    back = RedirectResponse(f"/site/{slug}", status_code=303, headers=_NO_STORE)
    if value == "off":
        back.delete_cookie(tryout.COOKIE, path="/", httponly=True, secure=secure_cookie(request), samesite="lax")
        return back
    with carrying(value, tryout.LINK):  # a site its owner closed opens for him
        home = await pp._home_page_path(db, host, slug)
        row = await pp._activation(db, host, slug, home) if home else None
    if row is None or row.tstatus != "active" or not opens(value, tryout.LINK, row.tid):
        # A link that ran out leads to the site itself, as every visitor sees it.
        return back
    back.set_cookie(tryout.COOKIE, passes.issue(tryout.KEPT, row.tid, tryout.COOKIE_SECONDS), max_age=tryout.COOKIE_SECONDS,
                    path="/", httponly=True, secure=secure_cookie(request), samesite="lax")
    return back


async def tried_site(db: AsyncSession, request: Request, row, host: str, slug: str) -> tryout.Tried | None:
    """The site this browser tries out, or None: a visitor, or a cookie of another shop. The workspace is bound."""
    cookies = getattr(request, "cookies", None) or {}
    if tryout.COOKIE not in cookies or not opens(cookies[tryout.COOKIE], tryout.KEPT, row.tid):
        return None
    from app.platform.site.render import _whatsapp_href
    from app.platform.site.shop_details import contacts

    details = pp._shown_details(row)
    theme = row.activation_theme if isinstance(row.activation_theme, dict) else {}
    tried = await tryout.site_for(db, row.tid, served=await pp._served_paths(db, host, slug, row.tid), theme=theme,
                                  whatsapp=bool(contacts(details, _whatsapp_href(theme)).get("whatsapp")), details=details)
    if tried is not None:
        request.state.tryout = {"tried": tried, "slug": None, "closed": closed_for(row) is not None, "leave": "/_try/off" if is_clean(request) else f"/site/{slug}/_try/off"}
    return tried


def in_new_look(tried: tryout.Tried | None, request: Request, page, slug: str):
    """The page as the try-out has it, or the page itself."""
    if tried is None:
        return page
    request.state.tryout["slug"] = slug
    if slug not in tried.pages:
        return page
    return SimpleNamespace(**{**page._mapping, "published_tree": tried.pages[slug]})


class TryOutBar:
    """ASGI middleware: the bar on every page drawn for a try-out, which no cache and no search engine keeps."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or tryout.COOKIE.encode() not in b"".join(v for k, v in scope.get("headers", []) if k == b"cookie"):
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        start, body = None, bytearray()

        async def held(message):
            nonlocal start
            if message["type"] == "http.response.start":
                headers = {k.lower(): v for k, v in message.get("headers", [])}
                if state.get("tryout") and headers.get(b"content-type", b"").startswith(b"text/html"):
                    start = message
                    return
            elif start is not None:
                body.extend(message.get("body", b""))
                if message.get("more_body"):
                    return
                page = _with_bar(bytes(body), state["tryout"])
                kept = [(k, v) for k, v in start["headers"] if k.lower() not in (b"content-length", b"cache-control", b"etag", b"x-robots-tag")]
                await send({**start, "headers": [*kept, (b"content-length", str(len(page)).encode()), (b"cache-control", b"no-store"),
                                                 (b"x-robots-tag", b"noindex, nofollow")]})
                await send({"type": "http.response.body", "body": page})
                return
            await send(message)

        with carrying(Request(scope).cookies.get(tryout.COOKIE), tryout.KEPT, sending=scope["method"] not in ("GET", "HEAD")):
            await self.app(scope, receive, held)


def _with_bar(page: bytes, shown: dict) -> bytes:
    lang = _LANG.search(page)
    bar = tryout.bar(shown["tried"], lang.group(1).decode() if lang else "ar", shown["slug"], shown["leave"], shown["closed"]).encode()
    return _BODY.sub(lambda m: m.group(0) + bar, page, count=1)
