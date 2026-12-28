"""Every cookie the APIs set is marked Secure by one rule (app/core/cookies.py).

On production a shop visitor's cookies (`mizan_acct_…`, `mizan_code_…`) went out without Secure,
although every public host is https: TLS ends at Cloudflare, and the web server's storefront block
sent the API `X-Forwarded-Proto: http`, its own scheme behind the edge. uvicorn trusts that header
from the edge (FORWARDED_ALLOW_IPS), so the API saw http and the cookie rule followed it.

Now:
- the cloud's API slots run with COOKIE_SECURE=always (deploy/server/compose.yaml), so no hop
  behind Cloudflare can take Secure off a cookie again;
- elsewhere (local development, an on-site install on a plain-http network) the rule follows the
  visitor's scheme, as uvicorn's trusted proxy headers leave it;
- every set_cookie in the backends decides Secure through `secure_cookie(request)`. A `__Host-`
  cookie is always Secure (the prefix requires it) and is listed in ALWAYS_SECURE with its reason.
"""
import ast
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.core.config import settings

REPO = Path(__file__).resolve().parents[4]
BACKENDS = [REPO / p for p in ("system/core/backend/app", "system/erp/backend", "website/backend",
                               "owner/backend", "admin/backend")]
DOCKERFILE_API = REPO / "deploy/server/Dockerfile.api"

# Cookies that are Secure whatever the request says, each with its reason. Only `__Host-` cookies
# belong here: the browser refuses one without Secure.
ALWAYS_SECURE: dict[str, str] = {
    "admin/backend/admin_api/routers/session.py":
        "__Host-mizan_admin_step: the __Host- prefix requires Secure; the admin API runs only on the cloud, behind TLS",
    "system/core/backend/app/platform/auth/cookie_session.py":
        "__Host-mizan_admin and __Host-mizan_owner: the __Host- prefix requires Secure; the admin and owner "
        "APIs run only on the cloud, behind TLS (on-site installs have neither)",
}

EDGE = ("172.18.0.5", 40000)        # the edge on the compose network: a trusted proxy
STRANGER = ("203.0.113.9", 40000)   # anything else


def _trusted_proxies() -> list[str]:
    """The networks uvicorn trusts in production: Dockerfile.api's FORWARDED_ALLOW_IPS."""
    match = re.search(r"^ENV FORWARDED_ALLOW_IPS=(\S+)", DOCKERFILE_API.read_text(encoding="utf-8"), re.M)
    assert match, "Dockerfile.api sets FORWARDED_ALLOW_IPS"
    return match.group(1).split(",")


def _chain():
    """An API endpoint that sets a cookie by the rule, behind uvicorn's --proxy-headers as production
    runs it."""
    from app.core.cookies import secure_cookie

    async def endpoint(request: Request):
        res = PlainTextResponse(request.url.scheme)
        res.set_cookie("probe", "1", httponly=True, samesite="lax", path="/", secure=secure_cookie(request))
        return res

    return ProxyHeadersMiddleware(Starlette(routes=[Route("/probe", endpoint)]), trusted_hosts=_trusted_proxies())


async def _probe(client: tuple[str, int], headers: dict[str, str] | None = None) -> tuple[str, str]:
    transport = ASGITransport(app=_chain(), client=client)
    async with AsyncClient(transport=transport, base_url="http://shop-one-c.allmizan.live") as http:
        r = await http.get("/probe", headers=headers or {})
    return r.text, r.headers.get("set-cookie", "")


def _secure(set_cookie: str) -> bool:
    return any(part.strip().lower() == "secure" for part in set_cookie.split(";"))


class ProductionChainTest(unittest.IsolatedAsyncioTestCase):
    """Cloudflare (TLS) -> edge -> web server -> edge -> uvicorn --proxy-headers -> the API."""

    async def test_https_forwarded_by_a_trusted_proxy_gives_a_secure_cookie(self):
        with patch.object(settings, "COOKIE_SECURE", "auto"):
            scheme, cookie = await _probe(EDGE, {"X-Forwarded-Proto": "https"})
        self.assertEqual(scheme, "https", "uvicorn takes the scheme from the trusted edge")
        self.assertTrue(_secure(cookie), cookie)

    async def test_the_cloud_marks_the_cookie_secure_even_when_a_hop_says_http(self):
        # What the storefront block sent before this fix: its own scheme behind the edge.
        with patch.object(settings, "COOKIE_SECURE", "always"):
            scheme, cookie = await _probe(EDGE, {"X-Forwarded-Proto": "http"})
        self.assertEqual(scheme, "http")
        self.assertTrue(_secure(cookie), "COOKIE_SECURE=always: every cookie is Secure on the cloud")

    async def test_plain_http_stays_usable_where_there_is_no_tls(self):
        # Local development and on-site installs on a plain-http network.
        with patch.object(settings, "COOKIE_SECURE", "auto"):
            scheme, cookie = await _probe(STRANGER)
        self.assertEqual(scheme, "http")
        self.assertFalse(_secure(cookie), "a Secure cookie would never come back over plain http")

    async def test_a_stranger_cannot_turn_the_scheme_to_https_but_a_stricter_cookie_is_harmless(self):
        with patch.object(settings, "COOKIE_SECURE", "auto"):
            scheme, cookie = await _probe(STRANGER, {"X-Forwarded-Proto": "https"})
        self.assertEqual(scheme, "http", "uvicorn ignores the header from an untrusted peer")
        self.assertTrue(_secure(cookie), "a forwarded https only ever makes the cookie stricter")


class SettingTest(unittest.TestCase):
    def test_only_auto_and_always_are_accepted(self):
        from pydantic import ValidationError

        from app.core.config import Settings

        self.assertEqual(Settings().COOKIE_SECURE, "auto")
        self.assertEqual(Settings(COOKIE_SECURE="always").COOKIE_SECURE, "always")
        with self.assertRaises(ValidationError):
            Settings(COOKIE_SECURE="Always")


class CsrfCookieTest(unittest.IsolatedAsyncioTestCase):
    """The CSRF cookie the middleware hands out follows the same rule."""

    async def _csrf_cookie(self, mode: str, headers: dict[str, str]) -> str:
        from app.middleware import CSRF_COOKIE, CSRFMiddleware

        async def endpoint(request: Request):
            return PlainTextResponse("ok")

        app = ProxyHeadersMiddleware(CSRFMiddleware(Starlette(routes=[Route("/anything", endpoint)])),
                                     trusted_hosts=_trusted_proxies())
        with patch.object(settings, "COOKIE_SECURE", mode):
            async with AsyncClient(transport=ASGITransport(app=app, client=EDGE),
                                   base_url="http://shop-one-c.allmizan.live") as http:
                r = await http.get("/anything", headers=headers)
        return next((v for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith(f"{CSRF_COOKIE}=")), "")

    async def test_the_cloud_csrf_cookie_is_secure_whatever_the_hop_says(self):
        cookie = await self._csrf_cookie("always", {"X-Forwarded-Proto": "http"})
        self.assertTrue(cookie, "the middleware issued a CSRF cookie")
        self.assertTrue(_secure(cookie), cookie)

    async def test_the_csrf_cookie_follows_the_forwarded_https(self):
        cookie = await self._csrf_cookie("auto", {"X-Forwarded-Proto": "https"})
        self.assertTrue(_secure(cookie), cookie)


def _python_files():
    for root in BACKENDS:
        for path in root.rglob("*.py"):
            if "tests" not in path.parts and "node_modules" not in path.parts:
                yield path


class OneRuleTest(unittest.TestCase):
    """No set_cookie decides Secure on its own: a new cookie can't forget the proxy again."""

    def test_every_set_cookie_decides_secure_through_the_rule(self):
        found, calls = [], 0
        for path in _python_files():
            rel = str(path.relative_to(REPO))
            source = path.read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(source)):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "set_cookie"):
                    continue
                calls += 1
                secure = next((k.value for k in node.keywords if k.arg == "secure"), None)
                text = ast.get_source_segment(source, secure) if secure is not None else ""
                if "secure_cookie(" in (text or ""):
                    continue
                if text == "True" and rel in ALWAYS_SECURE:
                    continue
                found.append(f"{rel}:{node.lineno} secure={text or '(missing)'}")
        self.assertGreaterEqual(calls, 6, "the scan found the session, CSRF and visitor cookies")
        self.assertEqual(found, [], "decide Secure with app.core.cookies.secure_cookie(request)")

    def test_the_always_secure_list_names_only_host_prefixed_cookies(self):
        for rel, reason in ALWAYS_SECURE.items():
            self.assertIn("__Host-", (REPO / rel).read_text(encoding="utf-8"), rel)
            self.assertTrue(reason.strip(), rel)
