"""The storefront header collapses behind the hamburger at mobile width.

Defect (owner, 2026-12-09): at 390px the header printed the whole desktop nav
wrapped over two or three rows flush to the edges, with the hamburger unused and
links past the edge in English. The markup already carried a `details.mz-header-menu`
with the same links, but nothing hid the inline nav, so both showed at once.

Pins: the <=768px rules hide the inline nav and actions (so the menu is the only
navigation there), the menu carries every header link, and the search box and the
language switch stay visible. The menu is display:none above the breakpoint.
"""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import render

LABELS = [f"Link {n}" for n in range(1, 9)]
MOBILE_HIDES_INLINE_NAV = (
    ".mz-header-main>nav,.mz-header-main>.mz-site-actions,"
    ".mz-site-header>nav,.mz-site-header>.mz-site-actions{display:none}"
)


def header_links():
    return [{"href": f"/p{n}", "label": label} for n, label in enumerate(LABELS, start=1)]


def rich_theme():
    return {"header": {"brand": "Shop", "links": header_links(), "search_enabled": True,
                       "search_target": "/products", "search_placeholder": "Search the shop",
                       "actions": [{"href": "/account", "label": "Account"}],
                       "bar_links": [{"href": "/offers", "label": "Offers"}],
                       "bar_cta_label": "Book", "bar_cta_href": "/contact"}}


def plain_theme():
    return {"header": {"brand": "Shop", "links": header_links()}}


def meta():
    return {"canonical": "https://shop.example/site/shop/services",
            "titles": {"ar": "الخدمات", "en": "Services"},
            "languages": ["ar", "en"]}


def page():
    return {
        "id": "n_root01", "type": "section", "settings": {"desktop": {"padding": "l"}}, "content": {},
        "children": [{
            "id": "n_row0001", "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {},
            "children": [{
                "id": "n_col0001", "type": "column", "settings": {"desktop": {}}, "content": {},
                "children": [{"id": "n_head001", "type": "heading", "settings": {},
                              "content": {"en": {"text": "Hello"}, "ar": {"text": "مرحبا"}}}],
            }],
        }],
    }


def menu_html(document):
    found = re.search(r'<details class="mz-header-menu".*?</details>', document, re.S)
    return found.group(0) if found else ""


class MobileHeaderRuleTests(unittest.TestCase):
    def test_the_mobile_rules_hide_the_inline_nav(self):
        css = render._BASE_CSS
        self.assertIn(MOBILE_HIDES_INLINE_NAV, css)
        # The rule lives inside a max-width:768px block, so it only applies on mobile.
        segments = css.split("@media(max-width:768px)")
        self.assertTrue(any(MOBILE_HIDES_INLINE_NAV in segment for segment in segments[1:]),
                        "the inline nav must only be hidden at mobile width")

    def test_the_menu_is_hidden_above_the_breakpoint(self):
        css = render._BASE_CSS
        hidden = css.find(".mz-header-menu{display:none}")
        shown = css.find(".mz-header-menu{display:block")
        self.assertNotEqual(hidden, -1, "the menu must default to hidden")
        self.assertNotEqual(shown, -1, "the menu must show at mobile width")
        self.assertLess(hidden, shown)

    def test_the_menu_shows_at_mobile_width(self):
        css = render._BASE_CSS
        self.assertTrue(any(".mz-header-menu{display:block" in segment
                            for segment in css.split("@media(max-width:768px)")[1:]))


class HeaderMarkupTests(unittest.TestCase):
    def test_a_rich_header_keeps_the_menu_the_search_and_the_language_switch(self):
        document = render.render_document(page(), meta(), rich_theme(), lang="en")
        menu = menu_html(document)
        self.assertTrue(menu, "the hamburger menu must be in the header")
        for label in LABELS:
            self.assertIn(label, menu)
        self.assertIn("Account", menu)         # actions ride in the menu too
        self.assertIn("Offers", menu)          # and so do bar links
        self.assertIn("Book", menu)            # and the call to action
        # The search box and the language switch stay visible at mobile width.
        self.assertIn('class="mz-header-search"', document)
        self.assertIn('class="mz-locale-switch"', document)

    def test_a_plain_header_also_carries_the_menu(self):
        # No search, icons or bar: the plain header still needs a mobile menu, or
        # hiding its inline nav would leave the visitor with no navigation at all.
        document = render.render_document(page(), meta(), plain_theme(), lang="en")
        self.assertIn('class="mz-site-header"', document)
        menu = menu_html(document)
        self.assertTrue(menu, "the plain header must carry the hamburger menu")
        for label in LABELS:
            self.assertIn(label, menu)

    def test_a_header_with_actions_only_still_gets_a_menu(self):
        # Hiding the inline actions at mobile must never strand a link.
        theme = {"header": {"brand": "Shop", "actions": [{"href": "/account", "label": "Account"}]}}
        document = render.render_document(page(), meta(), theme, lang="en")
        menu = menu_html(document)
        self.assertTrue(menu)
        self.assertIn("Account", menu)

    def test_the_menu_holds_every_header_link_exactly_once(self):
        document = render.render_document(page(), meta(), rich_theme(), lang="ar")
        menu = menu_html(document)
        for label in LABELS:
            self.assertEqual(menu.count(label), 1, label)
