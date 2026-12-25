"""A public site host never reaches an ERP session (ADR-021 D10 "Origins", SYSTEM-REVIEW R6).

Shop sites ({slug}-c.allmizan.live) are same-site with the APIs, so a script on a shop page that
calls an API with credentials carries the visitor's API cookies. The APIs' CORS allowed every
*.allmizan.live origin with credentials, which let such a script read the answers. Now no site host
gets a CORS answer (app/core/origins.py), and no cookie any backend sets names a Domain.
"""
import ast
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.origins import cors_allows, is_site_host, is_site_origin
from app.factory import create_app

REPO = Path(__file__).resolve().parents[4]
BACKENDS = [REPO / p for p in ("system/core/backend/app", "system/erp/backend", "website/backend",
                               "owner/backend", "admin/backend")]
FRONTENDS = [REPO / p for p in ("system/core/frontend/src", "system/erp/frontend/src", "website/frontend/src",
                                "owner/frontend/src", "admin/frontend/src", "shared/frontend/src")]
PATTERN = "{slug}-c.allmizan.live"
SITE = "https://shop-one-c.allmizan.live"
ERP = "https://acme.allmizan.live"


def _app():
    router = APIRouter()

    @router.get("/ping")
    def ping():
        return {"ok": True}

    @router.get("/boom")
    def boom():
        raise RuntimeError("boom")

    return create_app(title="origins", routers=[router])


class SiteHostTest(unittest.TestCase):
    def test_pattern_hosts(self):
        with patch.object(settings, "PUBLIC_SITE_HOST", PATTERN):
            for host in ("shop-one-c.allmizan.live", "SHOP-ONE-C.allmizan.live", "a-c.allmizan.live",
                         "shop-one-c.allmizan.live."):
                self.assertTrue(is_site_host(host), host)
            for host in ("acme.allmizan.live", "allmizan.live", "api.allmizan.live", "-c.allmizan.live",
                         "a.b-c.allmizan.live", "shop-c.allmizan.live.evil.com", ""):
                self.assertFalse(is_site_host(host), host)

    def test_literal_and_shorthand_forms(self):
        with patch.object(settings, "PUBLIC_SITE_HOST", "c.allmizan.live"):
            self.assertTrue(is_site_host("c.allmizan.live"))
            self.assertFalse(is_site_host("x.c.allmizan.live"))
        for shorthand in (".c.allmizan.live", "*.c.allmizan.live"):
            with patch.object(settings, "PUBLIC_SITE_HOST", shorthand):
                self.assertTrue(is_site_host("shop.c.allmizan.live"), shorthand)
                self.assertFalse(is_site_host("c.allmizan.live"), shorthand)
        with patch.object(settings, "PUBLIC_SITE_HOST", ""):
            self.assertFalse(is_site_host("shop-one-c.allmizan.live"))

    def test_origins_any_scheme_or_port(self):
        with patch.object(settings, "PUBLIC_SITE_HOST", PATTERN):
            for origin in (SITE, "http://shop-one-c.allmizan.live", "https://shop-one-c.allmizan.live:8443"):
                self.assertTrue(is_site_origin(origin), origin)
            for origin in (ERP, "null", "", None, "https://[::1"):
                self.assertFalse(is_site_origin(origin), origin)

    def test_reads_the_setting_as_the_site_routes_do(self):
        """The Studio's address helper and this module agree on every pattern shape."""
        from app.platform.site.service import _public_host_pattern

        for value in (PATTERN, "site-{slug}.allmizan.live", "{slug}.allmizan.live", ".c.allmizan.live",
                      "*.c.allmizan.live", "c.allmizan.live", "", "{slug}-{slug}.x", "{slug}-c.allmizan.live/"):
            with patch.object(settings, "PUBLIC_SITE_HOST", value):
                pattern = _public_host_pattern()
                host = (pattern[0] + "shop" + pattern[1]) if pattern else None
                if host:
                    self.assertTrue(is_site_host(host), value)


class CorsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        patcher = patch.object(settings, "PUBLIC_SITE_HOST", PATTERN)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = AsyncClient(transport=ASGITransport(app=_app(), raise_app_exceptions=False),
                                  base_url="http://api.allmizan.live")
        self.addAsyncCleanup(self.client.aclose)

    async def get(self, origin, path="/ping"):
        return await self.client.get(path, headers={"Origin": origin, "Cookie": "access_token=x"})

    async def preflight(self, origin):
        return await self.client.options("/ping", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-csrf-token, content-type"})

    def assertNoCors(self, response):
        for name in ("access-control-allow-origin", "access-control-allow-credentials"):
            self.assertNotIn(name, response.headers, (name, dict(response.headers)))

    async def test_a_site_host_gets_no_cors_answer(self):
        response = await self.get(SITE)
        self.assertEqual(response.status_code, 200)
        self.assertNoCors(response)
        self.assertIn("Origin", response.headers.get("vary", ""))

    async def test_a_site_host_cannot_preflight(self):
        response = await self.preflight(SITE)
        self.assertEqual(response.status_code, 400)
        self.assertNoCors(response)

    async def test_listing_a_site_host_does_not_let_it_in(self):
        with patch.object(settings, "CORS_ORIGINS", [SITE]):
            async with AsyncClient(transport=ASGITransport(app=_app()), base_url="http://api.allmizan.live") as c:
                self.assertNoCors(await c.get("/ping", headers={"Origin": SITE}))
            self.assertFalse(cors_allows(SITE))

    async def test_an_error_answer_carries_no_cors_for_a_site_host(self):
        response = await self.get(SITE, "/boom")
        self.assertEqual(response.status_code, 500)
        self.assertNoCors(response)
        erp = await self.get(ERP, "/boom")
        self.assertEqual(erp.headers.get("access-control-allow-origin"), ERP)

    async def test_the_erp_panels_and_workspaces_keep_their_answer(self):
        for origin in (ERP, "https://allmizan.live", "https://dev.allmizan.live"):
            response = await self.get(origin)
            self.assertEqual(response.headers.get("access-control-allow-origin"), origin)
            self.assertEqual(response.headers.get("access-control-allow-credentials"), "true")
            pre = await self.preflight(origin)
            self.assertEqual(pre.status_code, 200, origin)
            self.assertEqual(pre.headers.get("access-control-allow-origin"), origin)

    async def test_a_literal_site_host_is_refused_too(self):
        with patch.object(settings, "PUBLIC_SITE_HOST", "c.allmizan.live"):
            self.assertNoCors(await self.get("https://c.allmizan.live"))
            self.assertEqual((await self.get(ERP)).headers.get("access-control-allow-origin"), ERP)


def _python_files():
    for root in BACKENDS:
        for path in root.rglob("*.py"):
            if "tests" not in path.parts and "node_modules" not in path.parts:
                yield path


class HostOnlyCookiesTest(unittest.TestCase):
    """No backend sets a cookie for a parent domain: each stays on the host that set it."""

    def test_no_set_cookie_names_a_domain(self):
        found, calls = [], 0
        for path in _python_files():
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                        and node.func.attr in ("set_cookie", "delete_cookie"):
                    calls += 1
                    if any(k.arg == "domain" for k in node.keywords) or len(node.args) > 5:
                        found.append(f"{path.relative_to(REPO)}:{node.lineno}")
        self.assertGreaterEqual(calls, 6, "the scan found the session, CSRF and visitor cookies")
        self.assertEqual(found, [])

    def test_no_raw_set_cookie_header_names_a_domain(self):
        found = []
        for path in _python_files():
            text = path.read_text(encoding="utf-8")
            if re.search(r"set-cookie", text, re.I) and re.search(r"domain\s*=", text, re.I):
                found.append(str(path.relative_to(REPO)))
        self.assertEqual(found, [])

    def test_no_frontend_writes_a_domain_cookie(self):
        """The only Domain cookie code expires Google Analytics' own cookies after consent is
        withdrawn on the marketing site (gtag sets them on the parent domain)."""
        found = []
        for root in FRONTENDS:
            for path in [*root.rglob("*.ts"), *root.rglob("*.tsx")]:
                for line in path.read_text(encoding="utf-8").splitlines():
                    if "document.cookie" in line and "=" in line.split("document.cookie", 1)[1][:3] \
                            and re.search(r"domain", line, re.I):
                        found.append(str(path.relative_to(REPO)))
        self.assertEqual(found, ["website/frontend/src/analytics/ga4.ts"])
