"""Clean addresses on a shop's own host (ADR-021 D11, PLAN M1-09a; app/platform/site/addresses.py).

ASGI middleware for the website API. On a per-workspace host (PUBLIC_SITE_HOST's pattern) only:
- a page asked for in an old shape (`/site/<slug>/…`, `?lang=en`) gets a 301 to its clean address,
  which keeps the rest of the query;
- a clean address (`/`, `/about`, `/en/about`, `/product/x`) is handed to the routes in their own
  shape, with the clean path in the scope (`mizan_clean`) so they draw this site's links clean;
- a redirect a route answers with, whatever the method (a form's POST included), points at the
  clean address.

The literal host (one host for many workspaces, development) and every other host pass through
untouched. Only GET and HEAD are moved or rewritten: forms post to their own routes.
"""
from __future__ import annotations

from app.platform.site import addresses

from .routers import public_pages as pp


def _label(scope) -> str | None:
    raw = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"host"), "")
    host = pp._normalized_host(raw)
    return pp._workspace_label(host) if host else None


async def _moved(send, location: str) -> None:
    await send({"type": "http.response.start", "status": 301, "headers": [
        (b"location", location.encode("ascii")), (b"content-length", b"0"), (b"cache-control", b"public, max-age=3600"),
        (b"x-robots-tag", b"noindex, nofollow")]})
    await send({"type": "http.response.body", "body": b""})


class SiteAddresses:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        slug = _label(scope) if scope["type"] == "http" else None
        if slug is None:
            await self.app(scope, receive, send)
            return
        if scope["method"] in ("GET", "HEAD"):
            path, query = scope["path"], scope.get("query_string", b"").decode("latin-1")
            moved = addresses.clean(addresses.encoded(path), query, slug)
            if moved is not None:
                await _moved(send, moved)
                return
            inner = addresses.internal(path, query, slug)
            if inner is not None:
                scope = {**scope, "path": inner[0], "raw_path": addresses.encoded(inner[0]).encode("ascii"),
                         "query_string": inner[1].encode("latin-1"), addresses.CLEAN: addresses.encoded(path)}

        async def send_clean(message):
            if message["type"] == "http.response.start":
                headers = [(k, addresses.clean_location(v.decode("latin-1"), slug).encode("latin-1"))
                           if k.lower() == b"location" else (k, v) for k, v in message.get("headers", [])]
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_clean)
