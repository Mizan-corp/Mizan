"""The language switch keeps the address the visitor is on (sf10 trial).

On /shop?q=لوجيتك the «EN» link led to /shop?lang=en, the whole shop. It now keeps the path and
every query parameter in their order and changes only `lang` (app/platform/site/lang_switch.py),
in both renderers; the canonical and hreflang links stay the page's own address.
"""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.lang_switch import switch_href  # noqa: E402

Q = quote("لوجيتك", safe="")


class SwitchHrefTests(unittest.TestCase):
    def test_it_keeps_the_search_and_changes_only_the_language(self):
        self.assertEqual(switch_href(f"/site/w/shop?q={Q}", "en", "ar", "/site/w/shop"), f"/site/w/shop?q={Q}&lang=en")
        self.assertEqual(switch_href(f"/site/w/shop?q={Q}&lang=en", "ar", "ar", "/site/w/shop"), f"/site/w/shop?q={Q}")

    def test_every_parameter_in_its_order(self):
        # Category, filters and page; a confirmation's code and token; a repeated parameter.
        self.assertEqual(switch_href("/site/w/category/c/2?brand=hp&brand=dell&min=100&p=3", "en", "ar", "/x"),
                         "/site/w/category/c/2?brand=hp&brand=dell&min=100&p=3&lang=en")
        self.assertEqual(switch_href("/site/w/checkout?lang=en&ordered=ORD-2612-0001&t=abc", "ar", "ar", "/x"),
                         "/site/w/checkout?ordered=ORD-2612-0001&t=abc")
        self.assertEqual(switch_href("/site/w/product/hp-15?lang=fr", "en", "ar", "/x"), "/site/w/product/hp-15?lang=en")

    def test_no_query(self):
        self.assertEqual(switch_href("/site/w/cart", "en", "ar", "/x"), "/site/w/cart?lang=en")
        self.assertEqual(switch_href("/site/w/cart?lang=en", "ar", "ar", "/x"), "/site/w/cart")

    def test_only_a_path_of_this_site(self):
        for bad in (None, "", "//evil.example/x?q=1", "https://evil.example/", "javascript:alert(1)",
                    "/" + "a" * 2001):
            self.assertEqual(switch_href(bad, "en", "ar", "/site/w/shop"), "/site/w/shop?lang=en", bad)


class StudioRendererTests(unittest.TestCase):
    def doc(self, lang, here):
        from app.platform.site import render
        tree = {"type": "section", "id": "s1", "settings": {},
                "children": [{"type": "text", "id": "t1", "settings": {},
                              "content": {"ar": {"html": "<p>مرحبا</p>"}, "en": {"html": "<p>hi</p>"}}}]}
        meta = {"titles": {"ar": "المتجر", "en": "Shop"}, "languages": ["ar", "en"], "default_language": "ar",
                "canonical": "https://sites.example/site/w/shop", "here": here}
        with patch("app.platform.site.render.page_problems", return_value=[]):
            return render.render_document(tree, meta, {"header": {"brand": "وريا"}}, lang=lang)

    def test_the_switch_keeps_the_search_and_hreflang_stays_the_page(self):
        html = self.doc("ar", f"/site/w/shop?q={Q}&p=2")
        self.assertIn(f'class="mz-locale-switch" href="/site/w/shop?q={Q}&amp;p=2&amp;lang=en"', html)
        self.assertIn('<link rel="alternate" hreflang="en" href="https://sites.example/site/w/shop?lang=en">', html)
        self.assertIn('<link rel="canonical" href="https://sites.example/site/w/shop">', html)
        back = self.doc("en", f"/site/w/shop?q={Q}&lang=en")
        self.assertIn(f'class="mz-locale-switch" href="/site/w/shop?q={Q}"', back)

    def test_without_the_address_it_is_as_before(self):
        self.assertIn('class="mz-locale-switch" href="https://sites.example/site/w/shop?lang=en"', self.doc("ar", None))


class SectionRendererTests(unittest.TestCase):
    def test_the_fallback_headers_languages_keep_the_query(self):
        from tests.test_site_assemble import doc, draw, fixture, page
        html = draw(doc(fixture("faq")), "ar", page=page("ar", here="/site/acme/about?ref=x&lang=fr"))
        self.assertIn('<a href="/site/acme/about?ref=x&amp;lang=en" hreflang="en" lang="en" dir="ltr">English</a>', html)
