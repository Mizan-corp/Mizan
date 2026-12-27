"""Storefront not-found pages and the cart badge count (ADR-020 D4, D7)."""
import asyncio
import os
import sys
import types
import unittest
import uuid
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from website_api.routers import public_pages as pp  # noqa: E402

THEME = {"header": {"brand": "وريا", "links": [{"label": "المتجر", "labels": {"en": "Shop"}, "href": "/shop"}],
                    "actions": [], "search_enabled": True, "search_target": "/shop",
                    "search_placeholder": "ابحث في المتجر"},
         "footer": {"lines": ["وريا · السويس"]}}
SF_THEME = {**THEME, "storefront": {"version": 1}}
TITLES = {"ar": "الرئيسية", "en": "Home"}


def notice(theme, lang=None):
    return pp._route_notice_document(TITLES, lang, theme, "/site/s", back=True, wording=pp._PAGE_NOTICE,
                                     links=[(pp._PAGE_NOTICE_HOME, "/")], own_title=True)


class StorefrontNoticeTests(unittest.TestCase):
    def test_storefront_site_gets_an_empty_state_with_search_as_the_main_heading(self):
        html = notice(SF_THEME)
        body = html.split("<body>")[1]
        self.assertIn('<div class="mz-sf">', body)
        self.assertIn('<h1 dir="auto">الصفحة دي مش موجودة</h1>', body)
        self.assertIn('<form class="mz-empty-search" role="search" action="/site/s/shop"', body)
        self.assertIn('<a class="mz-empty-primary" href="/site/s/">الرجوع للصفحة الرئيسية</a>', body)
        self.assertIn('<meta name="robots" content="noindex', html)
        self.assertEqual(body.count("<h1"), 1)

    def test_english_notice_keeps_the_language_on_its_links(self):
        body = notice(SF_THEME, "en").split("<body>")[1]
        self.assertIn("This page doesn&#x27;t exist", body.replace("'", "&#x27;"))
        self.assertIn('<input type="hidden" name="lang" value="en">', body)

    def test_site_without_the_opt_in_keeps_its_notice(self):
        body = notice(THEME).split("<body>")[1]
        self.assertNotIn("mz-empty", body)
        self.assertIn('n_notice000head', body)


class CartQuantityTests(unittest.TestCase):
    def test_counts_stored_quantities_and_ignores_bad_tokens(self):
        class Result:
            def first(self):
                return types.SimpleNamespace(items=[{"p": "a", "q": 2}, {"p": "b", "q": 1}, {"p": 3, "q": 9}, "x"])

        class DB:
            async def execute(self, *_):
                return Result()
        token = "a" * 43
        from website_api.routers.public_cart import _CART_TOKEN_RE
        if not _CART_TOKEN_RE.fullmatch(token):
            self.skipTest("cart token shape changed")
        from app.platform.tenancy.context import current_tenant_id

        bound = current_tenant_id.set(uuid.uuid4())  # the page binds the site's workspace first
        self.addCleanup(current_tenant_id.reset, bound)
        self.assertEqual(asyncio.run(pp._cart_quantity(DB(), token)), 3)
        self.assertIsNone(asyncio.run(pp._cart_quantity(DB(), "short")))


if __name__ == "__main__":
    unittest.main()
