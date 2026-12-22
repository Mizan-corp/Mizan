"""The header's band shape carries the site navigation in the second row.

Defect (owner, 2026-12-09): the reference storefront keeps its brand, search and
account icons in the first row and its navigation in a second band next to the
call to action, which lets the search take most of the row's width. The renderer
had no shape for that: `layout` only offered inline and centered, both of which
leave the links in the first row, so a site could not reach the reference header
from the Studio at all.

Pins: `layout: "band"` moves the links and the actions into the bar, leaves the
main row without a nav, keeps the call to action after them on the far side, and
still lists every link in the mobile menu. Sites that never set the layout keep
their current header exactly.
"""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import render, service

LABELS = [f"Link {n}" for n in range(1, 9)]


def header_links():
    return [{"href": f"/p{n}", "label": label} for n, label in enumerate(LABELS, start=1)]


def theme(layout=None, **extra):
    header = {"brand": "Shop", "links": header_links(),
              "actions": [{"href": "/account", "label": "Account"}],
              "search_enabled": True, "search_target": "/products",
              "search_placeholder": "Search the shop",
              "bar_links": [{"href": "/offers", "label": "Offers"}],
              "bar_cta_label": "Book", "bar_cta_href": "/contact"}
    if layout:
        header["layout"] = layout
    header.update(extra)
    return {"header": header}


def meta():
    return {"canonical": "https://shop.example/site/shop/services",
            "titles": {"ar": "الخدمات", "en": "Services"},
            "languages": ["ar", "en"]}


def page():
    return {"id": "n_root01", "type": "section", "settings": {"desktop": {"padding": "l"}},
            "content": {}, "children": []}


def header_classes(document):
    found = re.search(r'<header class="([^"]*)"', document)
    return found.group(1) if found else ""


def main_row(document):
    """The first header row, without the mobile menu it also carries."""
    found = re.search(r'<div class="mz-header-main">(.*?)</div>(?:<div class="mz-header-bar"|</header>)', document, re.S)
    if not found:
        return ""
    return found.group(1).split('<details class="mz-header-menu"')[0]


def bar(document):
    found = re.search(r'<div class="mz-header-bar">.*?</header>', document, re.S)
    return found.group(0) if found else ""


class BandShapeMarkupTests(unittest.TestCase):
    def setUp(self):
        self.document = render.render_document(page(), meta(), theme("band"), lang="en")

    def test_the_header_carries_the_band_class(self):
        self.assertIn("mz-header-band", header_classes(self.document).split())

    def test_the_main_row_holds_no_navigation(self):
        row = main_row(self.document)
        self.assertTrue(row, "the band header keeps its main row")
        self.assertNotIn("<nav>", row)
        self.assertNotIn('class="mz-site-actions"', row)

    def test_the_band_carries_the_links_the_actions_and_the_bar_links(self):
        band = bar(self.document)
        self.assertTrue(band, "the band header renders a bar")
        for label in LABELS:
            self.assertIn(label, band)
        self.assertIn("Account", band)
        self.assertIn("Offers", band)

    def test_the_call_to_action_comes_last_in_the_band(self):
        band = bar(self.document)
        self.assertIn("Book", band)
        self.assertGreater(band.index("Book"), band.index("Link 1"))
        self.assertGreater(band.index("Book"), band.index("Offers"))

    def test_the_mobile_menu_still_lists_every_link(self):
        menu = re.search(r'<details class="mz-header-menu".*?</details>', self.document, re.S)
        self.assertTrue(menu, "the hamburger menu must survive the band shape")
        for label in LABELS:
            self.assertIn(label, menu.group(0))

    def test_the_search_stays_in_the_main_row(self):
        self.assertIn('class="mz-header-search"', main_row(self.document))


class OtherShapesKeepTheirMarkupTests(unittest.TestCase):
    def test_the_default_shape_keeps_the_navigation_in_the_main_row(self):
        document = render.render_document(page(), meta(), theme(), lang="en")
        self.assertNotIn("mz-header-band", header_classes(document))
        self.assertIn("<nav>", main_row(document))

    def test_the_centered_shape_is_unchanged(self):
        document = render.render_document(page(), meta(), theme("centered"), lang="en")
        self.assertIn("mz-header-centered", header_classes(document))
        self.assertNotIn("mz-header-band", header_classes(document))


class BandShapeCssTests(unittest.TestCase):
    def test_the_band_hides_any_inline_nav_and_widens_the_search(self):
        css = render._BASE_CSS
        self.assertIn(".mz-header-band .mz-header-main>nav", css)
        self.assertIn(".mz-header-band .mz-header-search{flex:1 1 auto;max-width:672px", css)

    def test_the_band_pushes_the_call_to_action_to_the_far_side(self):
        self.assertIn(".mz-header-band .mz-header-cta{margin-inline-start:auto", render._BASE_CSS)


class SettingsAcceptTheBandShapeTests(unittest.TestCase):
    def test_check_settings_accepts_band(self):
        checked = service.check_settings({"header": {"layout": "band"}})
        self.assertEqual(checked["header"]["layout"], "band")

    def test_check_settings_still_rejects_an_unknown_shape(self):
        with self.assertRaises(Exception):
            service.check_settings({"header": {"layout": "wide"}})


if __name__ == "__main__":
    unittest.main()
