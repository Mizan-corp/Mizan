"""What search engines get on a public site host: robots.txt and X-Robots-Tag.

The APIs are not for search engines (ADR-016): deploy/server/asgi.py answers every API host with
`X-Robots-Tag: noindex, nofollow` and a robots.txt that disallows everything. Shop sites live on
their own hosts (`{slug}-c.allmizan.live`, docs/public-site-per-workspace-host.md) and are asked
per site, by the owner's «يظهر في جوجل» switch (app/platform/site/simple/search.py). It is off
unless the owner turned it on, so a trial site stays out of search.

On a site host, then:

- every answer carries `X-Robots-Tag: noindex, nofollow` (`SiteRobots`) unless its route says
  the site may be indexed (`allow_indexing`). Only the site's own pages, and its robots.txt, ever
  say so, and only when the switch is on in the page's activation snapshot (what «انشر» put out).
  The website API's other routes that answer on any host (signup, docs, …) stay noindex;
- `/robots.txt` allows crawling when every public page of the site has the switch on, and
  disallows everything otherwise (the switch off, a site that is not live, an unknown slug).
  Allowing it, it names the site's sitemap (public_sitemap.py).

A literal PUBLIC_SITE_HOST (one host for the synthetic `studio` slug) is not one site, so it stays
noindex whatever the switch says.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db

from ..site_closed import OPEN_SQL
from . import public_pages as pp

router = APIRouter(tags=["Public site pages"])

NOINDEX = b"noindex, nofollow"
ALLOW = "User-agent: *\nAllow: /\n"
DISALLOW = "User-agent: *\nDisallow: /\n"
_INDEXABLE = "mizan_site_indexable"


def allow_indexing(request) -> None:
    """This answer belongs to a site whose owner turned «يظهر في جوجل» on: no noindex header."""
    state = getattr(request, "state", None)
    if state is not None:
        setattr(state, _INDEXABLE, True)


def _site_host(scope) -> str | None:
    """"workspace" for a per-workspace site host, "literal" for the one literal host, else None."""
    raw = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"host"), "")
    host = pp._normalized_host(raw)
    if host is None:
        return None
    if pp._workspace_label(host) is not None:
        return "workspace"
    return "literal" if host == pp._configured_host() else None


class SiteRobots:
    """ASGI middleware: on a public site host, every answer says noindex unless its route said
    otherwise (`allow_indexing`), which only a per-workspace host may. Other hosts pass through
    untouched."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        kind = _site_host(scope) if scope["type"] == "http" else None
        if kind is None:
            await self.app(scope, receive, send)
            return
        # The route's Request.state is this dict (starlette keeps it in the scope).
        state = scope.setdefault("state", {})

        async def send_with_robots(message):
            if message["type"] == "http.response.start" and not (kind == "workspace" and state.get(_INDEXABLE)):
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-robots-tag"]
                message = {**message, "headers": [*headers, (b"x-robots-tag", NOINDEX)]}
            await send(message)

        await self.app(scope, receive, send_with_robots)


async def site_indexable(db: AsyncSession, host: str, slug: str) -> bool:
    """True when the site on this per-workspace host is live and every public page of it carries
    «يظهر في جوجل» on. Runs under the request-local bypass, as the page lookup does: no tenant is
    bound yet, and the bypass is cleared before anything else reads."""
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    try:
        row = (await db.execute(text(
            "SELECT count(*) AS pages,"
            " bool_and(COALESCE(a.theme -> 'seo' -> 'index' = 'true'::jsonb, false)) AS indexable"
            " FROM site_activation a JOIN tenants t ON t.id = a.tenant_id"
            " WHERE a.host = :h AND a.slug = :s AND a.enabled IS TRUE AND t.slug = :s AND t.status = 'active'"
            f" AND {OPEN_SQL}"
        ), {"h": host, "s": slug})).first()
    finally:
        await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))
    return bool(row is not None and row.pages and row.indexable)


@router.api_route("/robots.txt", methods=["GET", "HEAD"], response_class=PlainTextResponse,
                  include_in_schema=False)
async def robots_txt(request: Request, db: AsyncSession = Depends(get_db)):
    host = pp._public_host(request)
    label = pp._workspace_label(host)
    body = DISALLOW
    if label is not None:
        # The page routes' own count (client_ip, site_rate_hits): robots.txt is one more page view.
        if not await pp._page_rate_ok(request, host):
            # A crawler treats 429 as "come back later", never as "everything is allowed".
            return PlainTextResponse(DISALLOW, status_code=429)
        if await site_indexable(db, host, label):
            allow_indexing(request)
            body = ALLOW + f"Sitemap: https://{host}/sitemap.xml\n"
    return PlainTextResponse(body, headers={"Cache-Control": "public, max-age=300",
                                            "X-Content-Type-Options": "nosniff"})
