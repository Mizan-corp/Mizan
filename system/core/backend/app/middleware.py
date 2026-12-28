"""CSRF protection — double-submit cookie pattern.

A random token lives in a JS-readable cookie (not httpOnly) and must be echoed
in the X-CSRF-Token header on mutating requests. A cross-site attacker can
neither read the cookie (same-origin policy) nor set custom headers, so the
header/cookie pair can't be forged.

Requests authenticated by an Authorization header (Bearer) are exempt: they do
not rely on ambient cookie auth and are not CSRF-forgeable.

The admin and owner panels' session cookies (app/platform/auth/cookie_session.py)
are the exception: on the API that declares one (`app.state.cookie_session`), its
writes carry a token bound to that session instead, whatever other headers they
have.

The token is stateless — no server-side session store — so it works unchanged
behind multi-worker/multi-instance deployments.
"""
import re
import secrets
from collections.abc import Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.status import HTTP_403_FORBIDDEN

from app.core.cookies import secure_cookie

CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"

# Paths that never require (and never make sense for) CSRF validation.
# Login is the issuance point: it can't present a token it doesn't have yet.
CSRF_EXEMPT_SUFFIXES = (
    "/health",
    "/",
    "/docs",
    "/openapi.json",
    "/auth/login",
    # The admin panel's second sign-in step (E1-12): no session yet, like login. Its challenge
    # cookie is SameSite=Strict and the routes take only the panels' own origins.
    "/auth/login/code",
    "/auth/login/email-code",
    "/auth/login/email-code/send",
    "/auth/reauthenticate",
    "/auth/print-token",
    "/platform/signup",
    "/account/login",
    # An owner's sign-in, second half (owner API): the one-time code from the first is the authority,
    # and the route takes only the panels' own origins.
    "/account/session",
    # Forgot password (#71): signed-out, like login; they hold no session to forge.
    "/account/password/forgot",
    "/account/password/reset",
    # Undoing an owner's email change from the old address (owner API): signed-out too; its signed,
    # single-use token is the authority, and it holds no session to forge.
    "/account/email/undo",
    # The developer portal (ADR-007); its other routes take a bearer token only.
    "/developers/signup",
    "/developers/login",
    # Paymob's server calls this; it's authenticated by its HMAC instead.
    "/account/paymob/callback",
    # On-premise installs; authenticated by their signed licence key.
    "/installations/check-in",
    # The website's visit counter (ADR-016): signed-out, changes nothing but a count.
    "/analytics/event",
)

# Answers that must not set the CSRF cookie: the visit counter promises no cookies (ADR-016).
NO_COOKIE_PATHS = ("/analytics/event",)

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# The unauthenticated browser-form writes: POST /forms/{slug}/{page_path}/{node_id}
# (public_forms.py) and POST /cart/{slug}/{page_path}/(add|set|checkout)
# (public_cart.py). The visitor runtime ships no JavaScript, so a native <form>
# cannot echo the double-submit token; each route carries its own cross-site
# boundary instead (activation host match, Origin allowlist, rate limits, body
# caps, honeypot, uniform 303). Slugs are constrained by the routes' own
# validators; these shapes stay method-, segment- and path-exact so the
# exemption covers nothing else.
_ANON_PUBLIC_FORM_RE = re.compile(r"/forms/[^/]+/[^/]+/[^/]+")
_ANON_PUBLIC_CART_RE = re.compile(r"/cart/[^/]+/[^/]+/(?:add|set|checkout)")
# The visitor account writes (public_accounts.py): a code request, a code
# verification, a sign-out, deleting the account and the three address actions, all native HTML forms on
# the same zero-JavaScript runtime.
_ANON_PUBLIC_ACCOUNT_RE = re.compile(
    r"/account/[^/]+/[^/]+/(?:code|verify|signout|delete|address/(?:save|delete|default)"
    r"|wishlist/(?:add|remove))")
# The repair-tracking lookup and the answer to a repair's price (public_track.py), and the service-request form
# (public_requests.py): the same zero-JavaScript runtime, the same native-form
# problem, and the same cross-site boundary already on the route - activation
# host match, Origin allowlist, body cap, rate limit, uniform 303. Both were
# answering 403 "CSRF token missing or invalid" to real visitors on a published
# site while their router-level tests stayed green.
_ANON_PUBLIC_TRACK_RE = re.compile(r"/track/[^/]+/[^/]+(?:/answer)?")
_ANON_PUBLIC_REQUEST_RE = re.compile(r"/requests/[^/]+/[^/]+/[^/]+")


def _script_rel_path(path: str) -> str:
    """Strip a deployment base prefix (e.g. /api) so exemptions match any mount point."""
    if path.startswith("/api/") or path == "/api":
        path = path[len("/api"):]
    return path


def _is_exempt(path: str) -> bool:
    rel = _script_rel_path(path)
    if rel.startswith("/storefront/") or rel.startswith("/store/"):
        return True
    # The scheduler (no browser, no cookies); authenticated by CRON_SECRET in a header.
    if rel.startswith(("/modules/automation/cron/", "/account/cron/")):
        return True
    # Community modules' servers (ADR-007): no browser, no cookies; a scoped bearer token.
    if rel.startswith("/ext/v1/"):
        return True

    return rel in CSRF_EXEMPT_SUFFIXES


class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        path = request.url.path
        cookie_token = request.cookies.get(CSRF_COOKIE)

        # The ONE anonymous public route with a native browser form: visitors hold
        # no session and a native <form> cannot echo the double-submit cookie, so
        # CSRF validation could only ever reject legitimate submissions here. Its
        # cross-site boundary is the route's own Origin/activation-host check,
        # rate limit, honeypot and exact-key validation. Method- and shape-exact:
        # every other path, including the authenticated /site/forms admin inbox,
        # stays fully CSRF-protected.
        rel_path = _script_rel_path(path)
        anon_public_form = request.method == "POST" and (
            _ANON_PUBLIC_FORM_RE.fullmatch(rel_path)
            or _ANON_PUBLIC_CART_RE.fullmatch(rel_path)
            or _ANON_PUBLIC_ACCOUNT_RE.fullmatch(rel_path)
            or _ANON_PUBLIC_TRACK_RE.fullmatch(rel_path)
            or _ANON_PUBLIC_REQUEST_RE.fullmatch(rel_path))

        # The API's own cookie session (the admin's or the owner's), if it has one and this is it.
        # Never another API's: on localhost all four receive each other's cookies.
        panel = getattr(getattr(request.scope.get("app"), "state", None), "cookie_session", None)
        session = panel.read(request) if panel is not None else None
        needs_check = (
            request.method in MUTATING_METHODS
            and not _is_exempt(path)
            and not anon_public_form
            # header-auth is not CSRF-forgeable; a cookie session is checked whatever comes with it
            and (session is not None or not request.headers.get("Authorization"))
        )

        if needs_check and session is not None:
            if not panel.csrf_ok(session, request.headers.get(CSRF_HEADER)):
                return JSONResponse(status_code=HTTP_403_FORBIDDEN, content={"detail": "CSRF token missing or invalid"})
        elif needs_check:
            header_token = request.headers.get(CSRF_HEADER, "")
            if not cookie_token or not header_token or not secrets.compare_digest(header_token, cookie_token):
                return JSONResponse(
                    status_code=HTTP_403_FORBIDDEN,
                    content={"detail": "CSRF token missing or invalid"},
                )

        response = await call_next(request)

        # Issue a token to any client that doesn't have one yet (login included).
        if not cookie_token and _script_rel_path(path) not in NO_COOKIE_PATHS:
            response.set_cookie(
                key=CSRF_COOKIE,
                value=secrets.token_urlsafe(32),
                httponly=False,  # must be readable by the SPA to echo into the header
                secure=secure_cookie(request),
                samesite="lax",
                max_age=24 * 3600,
                path="/",
            )
        return response


def add_csrf_middleware(app: FastAPI):
    app.add_middleware(CSRFMiddleware)
