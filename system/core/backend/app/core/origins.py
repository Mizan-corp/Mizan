"""The session boundary between the ERP and public sites (ADR-021 D10 "Origins", SYSTEM-REVIEW R6).

Public sites live on their own hosts (PUBLIC_SITE_HOST: "{slug}-c.allmizan.live" in production) and
will run scripts: the site runtime and, after consent, the owner's analytics. Those hosts are
same-site with the APIs (one registrable domain), so the browser sends the APIs' SameSite=Lax
session cookie along with their cross-origin requests. What keeps an ERP session out of their reach:

- no ERP or API cookie names a Domain: each stays on the host that set it
  (system/core/backend/tests/test_site_origins.py checks every set_cookie in the backends);
- the APIs' CORS never answers a site host's origin, so a site page can neither read an API
  response sent with the visitor's cookies nor get a preflighted request through
  (SessionCORSMiddleware, used by app/factory.py for all four APIs).

Which hosts are site hosts is PUBLIC_SITE_HOST's rule, read as app/platform/site/service.py,
website_api/routers/public_pages.py and deploy/server/asgi.py read it: one literal host, or a
pattern with "{slug}" in it (".example.com" and "*.example.com" are shorthand for "{slug}.example.com").
"""
import re
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import PlainTextResponse
from starlette.types import Message, Send

from app.core.config import settings

_SLOT = "{slug}"
_HOST_RE = re.compile(r"[a-z0-9][a-z0-9.-]{0,252}")
_LABEL_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")


def _site_host_shape(value: str) -> str | tuple[str, str] | None:
    """The literal site host, (before, after) around the slug for a pattern, or None (sites off)."""
    value = (value or "").strip().lower()
    if not value:
        return None
    if _SLOT not in value:
        if value.startswith("*."):
            value = value[1:]
        if not value.startswith("."):
            return value if _HOST_RE.fullmatch(value) else None
        value = _SLOT + value
    before, _, after = value.partition(_SLOT)
    if _SLOT in after or not _HOST_RE.fullmatch((before + "a" + after).replace("..", ".")):
        return None
    return before, after


def is_site_host(host: str | None) -> bool:
    """Whether `host` (no port) serves public site pages on this deployment."""
    shape = _site_host_shape(settings.PUBLIC_SITE_HOST)
    host = (host or "").strip().lower().rstrip(".")
    if shape is None or not host:
        return False
    if isinstance(shape, str):
        return host == shape
    before, after = shape
    if len(host) <= len(before) + len(after) or not host.startswith(before) or not host.endswith(after):
        return False
    return bool(_LABEL_RE.fullmatch(host[len(before): len(host) - len(after)]))


def is_site_origin(origin: str | None) -> bool:
    """Whether an Origin header comes from a public site page (any scheme or port)."""
    try:
        return is_site_host(urlsplit(origin or "").hostname)
    except ValueError:
        return False


def cors_allows(origin: str | None) -> bool:
    """Whether the APIs answer this origin's credentialed requests (the error handler's rule, the
    same as SessionCORSMiddleware's)."""
    if not origin or is_site_origin(origin):
        return False
    return origin in settings.CORS_ORIGINS or bool(re.fullmatch(settings.CORS_ORIGIN_REGEX, origin))


class SessionCORSMiddleware(CORSMiddleware):
    """Starlette's CORS, except that a site host's origin gets no CORS answer at all, whatever
    CORS_ORIGINS and CORS_ORIGIN_REGEX say: no Access-Control-Allow-Origin, no
    Access-Control-Allow-Credentials, and a refused preflight."""

    def is_allowed_origin(self, origin: str) -> bool:
        return not is_site_origin(origin) and super().is_allowed_origin(origin)

    def preflight_response(self, request_headers: Headers):
        if is_site_origin(request_headers["origin"]):
            return PlainTextResponse("Disallowed CORS origin", status_code=400, headers={"Vary": "Origin"})
        return super().preflight_response(request_headers)

    async def send(self, message: Message, send: Send, request_headers: Headers) -> None:
        if message["type"] == "http.response.start" and is_site_origin(request_headers["Origin"]):
            MutableHeaders(scope=message).add_vary_header("Origin")
            await send(message)
            return
        await super().send(message, send, request_headers)
