"""Anonymous visitor writes through the REAL middleware stack.

The visitor runtime ships zero JavaScript, so every visitor write is a native
HTML form and cannot echo a double-submit CSRF token. Three such surfaces exist:
the contact form (POST /forms/{slug}/{page}/{node}), the cart
(POST /cart/{slug}/{page}/(add|set|checkout)) and the account code pair
(POST /account/{slug}/{page}/(code|verify|signout|delete)). Each route carries its own
cross-site boundary - activation host match, Origin allowlist, rate limits,
body caps, honeypot, uniform 303 - so the middleware exemption is limited to
exactly those shapes and to POST, and nothing else widens.

Regressions pinned here: the cart exemption was missing, so every add-to-cart,
quantity change and checkout on a published site answered 403 "CSRF token
missing or invalid" while the router-level cart tests stayed green; and the same
was true of the repair-tracking lookup (POST /track/{slug}/{page}) and the
service-request form (POST /requests/{slug}/{page}/{node}), which left both
blocks showing raw JSON to a visitor on a published page.
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

HOST = "sites.example"


def build_app():
    """A catch-all POST/GET route behind the real CSRF middleware.

    A path that reaches the route answers 200, so a 403 can only come from the
    middleware: that is exactly what this file measures.
    """
    from fastapi import FastAPI
    from fastapi.responses import PlainTextResponse
    from app.middleware import add_csrf_middleware

    app = FastAPI()

    @app.post("/{full_path:path}")
    async def any_post(full_path: str):
        return PlainTextResponse("reached")

    @app.get("/{full_path:path}")
    async def any_get(full_path: str):
        return PlainTextResponse("reached")

    add_csrf_middleware(app)
    return app


class AnonymousWriteCsrfExemptionTests(unittest.IsolatedAsyncioTestCase):
    async def _call(self, method, path, headers=None):
        import httpx
        hdrs = {"host": HOST}
        if headers:
            hdrs.update(headers)
        transport = httpx.ASGITransport(app=build_app())
        async with httpx.AsyncClient(transport=transport, base_url=f"https://{HOST}") as c:
            return await c.request(method, path, headers=hdrs)

    async def test_cart_writes_pass_without_a_csrf_token(self):
        for mode in ("add", "set", "checkout"):
            res = await self._call("POST", f"/cart/site/cart/{mode}")
            self.assertEqual(res.status_code, 200, f"{mode}: {res.text}")

    async def test_contact_form_still_passes(self):
        res = await self._call("POST", "/forms/site/contact/n_form01")
        self.assertEqual(res.status_code, 200, res.text)

    async def test_unknown_cart_mode_stays_protected(self):
        res = await self._call("POST", "/cart/site/cart/delete")
        self.assertEqual(res.status_code, 403)
        self.assertIn("CSRF", res.json()["detail"])

    async def test_cart_path_with_an_extra_segment_stays_protected(self):
        res = await self._call("POST", "/cart/site/cart/add/extra")
        self.assertEqual(res.status_code, 403)

    async def test_admin_form_inbox_stays_protected(self):
        res = await self._call("POST", "/site/forms/site/contact/n_form01")
        self.assertEqual(res.status_code, 403)

    async def test_only_post_is_exempt(self):
        res = await self._call("GET", "/cart/site/cart/add")
        self.assertEqual(res.status_code, 200)
        # A mutation-shaped path reached with a non-mutating method is not the
        # exemption's business; the route decides. Pin that the middleware does
        # not answer for it either way.
        res = await self._call("PUT", "/cart/site/cart/add")
        self.assertEqual(res.status_code, 403)

    async def test_header_auth_still_bypasses_the_check(self):
        res = await self._call("POST", "/modules/inventory/products", headers={"Authorization": "Bearer t"})
        self.assertEqual(res.status_code, 200)

    async def test_account_writes_pass_without_a_csrf_token(self):
        # Deleting one's own account is the same native form (the confirmation step's POST).
        for mode in ("code", "verify", "signout", "delete"):
            res = await self._call("POST", f"/account/site/account/{mode}")
            self.assertEqual(res.status_code, 200, f"{mode}: {res.text}")

    async def test_unknown_account_mode_stays_protected(self):
        res = await self._call("POST", "/account/site/account/reset")
        self.assertEqual(res.status_code, 403)
        self.assertIn("CSRF", res.json()["detail"])

    async def test_account_path_with_an_extra_segment_stays_protected(self):
        res = await self._call("POST", "/account/site/account/code/extra")
        self.assertEqual(res.status_code, 403)

    async def test_track_lookup_passes_without_a_csrf_token(self):
        res = await self._call("POST", "/track/site/home")
        self.assertEqual(res.status_code, 200, res.text)

    async def test_service_request_passes_without_a_csrf_token(self):
        res = await self._call("POST", "/requests/site/home/n_form01")
        self.assertEqual(res.status_code, 200, res.text)

    async def test_track_path_with_an_extra_segment_stays_protected(self):
        self.assertEqual((await self._call("POST", "/track/site/home/answer")).status_code, 200)
        res = await self._call("POST", "/track/site/home/extra")
        self.assertEqual(res.status_code, 403)

    async def test_requests_path_with_an_extra_segment_stays_protected(self):
        res = await self._call("POST", "/requests/site/home/n_form01/extra")
        self.assertEqual(res.status_code, 403)

    async def test_track_and_requests_are_exempt_only_for_post(self):
        for path in ("/track/site/home", "/requests/site/home/n_form01"):
            res = await self._call("PUT", path)
            self.assertEqual(res.status_code, 403, path)

    async def test_unknown_account_write_mode_stays_protected(self):
        for mode in ("signout/extra", "delete/extra", "session", "signin"):
            res = await self._call("POST", f"/account/site/account/{mode}")
            self.assertEqual(res.status_code, 403, mode)


class RealRouterSmokeTests(unittest.IsolatedAsyncioTestCase):
    """One visitor write per anonymous surface, through the real middleware AND
    the real routers.

    The cart broke in production while every router-level test stayed green,
    because those tests call the router directly and never meet the middleware.
    These posts therefore go through the mounted router. Two outcomes count as
    "reached the route": the route's own answer (a 404 on an unknown activation,
    for example) and an exception from the route's database read, which is what
    happens here because this file mocks no database. A 403 carrying the CSRF
    detail is the failure this test exists to catch. The protected-path post at
    the end proves the middleware is actually installed in this app, so the
    other two cannot pass by having no middleware at all.
    """

    def _app(self):
        from fastapi import FastAPI
        from app.middleware import add_csrf_middleware
        from website_api.routers import (public_accounts, public_cart, public_forms,
                                 public_requests, public_track)

        app = FastAPI()
        app.include_router(public_accounts.router)
        app.include_router(public_cart.router)
        app.include_router(public_forms.router)
        app.include_router(public_track.router)
        app.include_router(public_requests.router)
        add_csrf_middleware(app)
        return app

    async def _post(self, path, data):
        import httpx
        transport = httpx.ASGITransport(app=self._app())
        async with httpx.AsyncClient(transport=transport, base_url=f"https://{HOST}") as c:
            return await c.post(path, headers={"host": HOST, "origin": f"https://{HOST}"},
                                data=data, follow_redirects=False)

    async def _reaches_route(self, path, data):
        """True when the CSRF layer let the post through to the route."""
        try:
            res = await self._post(path, data)
        except Exception:
            return True  # the route ran and failed on its own (no database here)
        if res.status_code == 403 and "CSRF" in res.text:
            self.fail(f"{path} was rejected by the CSRF layer: {res.text[:200]}")
        return True

    async def test_cart_add_reaches_the_route(self):
        self.assertTrue(await self._reaches_route(
            "/cart/site/cart/add", {"product": "b2c975ac-32ac-4813-9b35-e43069616c5f", "qty": "1"}))

    async def test_contact_form_reaches_the_route(self):
        self.assertTrue(await self._reaches_route(
            "/forms/site/contact/n_form01",
            {"name": "Ammar", "email": "ammar@example.com", "message": "hello", "website": ""}))

    async def test_account_code_reaches_the_route(self):
        self.assertTrue(await self._reaches_route(
            "/account/site/account/code", {"phone": "01012345678", "website": ""}))

    async def test_track_lookup_reaches_the_route(self):
        self.assertTrue(await self._reaches_route(
            "/track/site/home", {"code": "MZ-1234", "phone": "01012345678"}))

    async def test_service_request_reaches_the_route(self):
        self.assertTrue(await self._reaches_route(
            "/requests/site/home/n_form01",
            {"name": "Ammar", "phone": "01012345678", "details": "screen cracked"}))

    async def test_middleware_is_installed_in_this_app(self):
        res = await self._post("/site/forms/site/contact/n_form01", {"name": "x"})
        self.assertEqual(res.status_code, 403)
        self.assertIn("CSRF", res.json()["detail"])

if __name__ == '__main__':
    unittest.main()
