"""The public routes count each visitor under the address client_ip() gives (SYSTEM-REVIEW R12).

Pins: the page routes count in site_rate_hits like the other public routes, with the in-memory
store only as the fallback; behind Cloudflare a request from a Cloudflare edge counts under its
CF-Connecting-IP, and anyone else under their own address whatever forwarding headers they send;
every in-memory fallback holds a bounded number of keys however many addresses call. The proxy
chain that produces `request.client.host` is pinned in
system/core/backend/tests/test_rate_limit_client_address.py.
"""
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from fastapi import HTTPException

from app.core.config import settings
from website_api import ratelimit
from website_api.routers import public_accounts as pa
from website_api.routers import public_cart as pc
from website_api.routers import public_forms as pf
from website_api.routers import public_pages as pp
from website_api.routers import public_requests as pr
from website_api.routers import public_track as pt

HOST = "sites.example"
CLOUDFLARE_EDGE = "162.158.90.12"
VISITOR = "203.0.113.50"
FORGED = "6.6.6.6"
BEHIND = {"MIZAN_BEHIND_CLOUDFLARE": "1"}


def make_request(ip, **headers):
    async def _form():
        return {}

    all_headers = {"host": HOST, "origin": f"https://{HOST}",
                   **{k.replace("_", "-"): v for k, v in headers.items()}}
    return types.SimpleNamespace(headers=all_headers, client=types.SimpleNamespace(host=ip), query_params={},
                                 cookies={}, url=None, form=_form)


class PublicClientAddressTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pp._rate_hits.clear()
        self._saved_host = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        settings.PUBLIC_SITE_HOST = self._saved_host

    async def denied(self, call, request, status=429):
        """The (key, window, limit) a refused request was counted under; nothing else was read.
        Every route over its limit is asked to slow down (429)."""
        db = AsyncMock()
        shared = AsyncMock(return_value=False)
        with patch.object(ratelimit, "allow", shared):
            with self.assertRaises(HTTPException) as cm:
                await call(request, db)
        self.assertEqual(cm.exception.status_code, status)
        db.execute.assert_not_called()
        return shared.await_args.args[:3]

    async def test_page_views_count_in_the_shared_counter(self):
        for call in (lambda r, db: pp.public_page("site", "home", r, db),
                     lambda r, db: pp.public_unknown("site", "a/b", r, db)):
            key = await self.denied(call, make_request("198.51.100.7", x_forwarded_for=FORGED))
            self.assertEqual(key, (f"page:198.51.100.7:{HOST}", pp._RATE_WINDOW_SECONDS, pp._RATE_MAX_REQUESTS))

    async def test_through_cloudflare_the_page_counts_under_the_visitor(self):
        with patch.dict(os.environ, BEHIND):
            key = await self.denied(lambda r, db: pp.public_page("site", "home", r, db),
                                    make_request(CLOUDFLARE_EDGE, cf_connecting_ip=VISITOR, x_forwarded_for=FORGED))
        self.assertEqual(key[0], f"page:{VISITOR}:{HOST}")

    async def test_a_forged_cf_connecting_ip_does_not_change_the_page_key(self):
        with patch.dict(os.environ, BEHIND):
            key = await self.denied(lambda r, db: pp.public_page("site", "home", r, db),
                                    make_request("198.51.100.7", cf_connecting_ip=FORGED))
        self.assertEqual(key[0], f"page:198.51.100.7:{HOST}")

    async def test_through_cloudflare_the_cart_counts_under_the_visitor(self):
        with patch.dict(os.environ, BEHIND):
            key = await self.denied(lambda r, db: pc.cart_add("site", "shop", r, db),
                                    make_request(CLOUDFLARE_EDGE, cf_connecting_ip=VISITOR))
        self.assertEqual(key[0], f"cart:{VISITOR}:{HOST}:site")

    async def test_the_page_fallback_still_limits_while_the_database_is_down(self):
        request = make_request("198.51.100.7")
        for _ in range(pp._RATE_MAX_REQUESTS):
            self.assertTrue(await pp._page_rate_ok(request, HOST))
        self.assertFalse(await pp._page_rate_ok(request, HOST))
        self.assertTrue(await pp._page_rate_ok(make_request("198.51.100.8"), HOST))


class LimitTests(unittest.TestCase):
    def test_the_numbers(self):
        # Page views: 300 a minute per visitor address and site, since mobile carriers put many
        # visitors behind one address and Cloudflare absorbs floods.
        self.assertEqual((pp._RATE_MAX_REQUESTS, pp._RATE_WINDOW_SECONDS), (300, 60))
        # Forms, sign-in, cart and checkout keep their stricter limits.
        self.assertEqual(pf._FORM_RATE_MAX_REQUESTS, 10)
        self.assertEqual((pc._CART_RATE_MAX_REQUESTS, pc._CHECKOUT_RATE_MAX_REQUESTS), (20, 5))
        # Sign-in: loose per address, which many people share, and strict per phone number.
        self.assertEqual((pa._ACTION_WINDOW_SECONDS, pa._ACTION_LIMITS["code"], pa._ACTION_LIMITS["verify"]), (300, 20, 40))
        self.assertEqual((pa._RESEND_COOLDOWN_SECONDS, pa._PHONE_DAILY_MAX, pa._VERIFY_MAX_REQUESTS, pa._CODE_ATTEMPTS),
                         (60, 10, 30, 5))
        self.assertEqual((pr._RATE_MAX_REQUESTS, pt._TRACK_RATE_MAX_REQUESTS), (5, 5))

    def test_the_page_fallback_counts_in_the_database_s_fixed_windows(self):
        pp._rate_hits.clear()
        key = f"198.51.100.7:{HOST}"
        try:
            with patch.object(pp.time, "time", return_value=600.0):
                self.assertTrue(all(pp._rate_ok(key) for _ in range(pp._RATE_MAX_REQUESTS)))
                self.assertFalse(pp._rate_ok(key))
                self.assertEqual(pp._slow_down().headers["Retry-After"], "60")
            with patch.object(pp.time, "time", return_value=659.5):
                self.assertFalse(pp._rate_ok(key))
                self.assertEqual(pp._slow_down().headers["Retry-After"], "1")
            with patch.object(pp.time, "time", return_value=660.0):
                self.assertTrue(pp._rate_ok(key), "a new window")
            self.assertEqual(pp._rate_hits[key], (11, 1), "one (window, count) pair per address")
        finally:
            pp._rate_hits.clear()


class FallbackMemoryTests(unittest.TestCase):
    """Every in-memory fallback, flooded with distinct addresses, keeps a fixed number of keys."""

    FLOOD = 5000

    def test_no_fallback_store_grows_with_the_number_of_addresses(self):
        checks = (
            (pp._rate_hits, pp._rate_ok),
            (pc._cart_hits, pc._cart_rate_ok),
            (pc._checkout_hits, pc._checkout_rate_ok),
            (pf._form_hits, pf._form_rate_ok),
            (pr._hits, lambda key: pr._rate_ok(key, pr._RATE_WINDOW_SECONDS, pr._RATE_MAX_REQUESTS)),
            (pa._code_hits, lambda key: pa._action_ok(key, 20)),
            (pa._verify_hits, pa._verify_ok),
            (pt._track_hits, pt._track_rate_ok),
        )
        for store, rate_ok in checks:
            store.clear()
            try:
                for i in range(self.FLOOD):
                    rate_ok(f"10.{i // 65536}.{i // 256 % 256}.{i % 256}:{HOST}:site")
                self.assertLess(len(store), self.FLOOD, rate_ok)
                from app.core.ratelimit import MEMORY_KEYS

                self.assertEqual(len(store), MEMORY_KEYS)
            finally:
                store.clear()


if __name__ == "__main__":
    unittest.main()
