"""Per-language site chrome labels: a plain label stays valid, labels{ar,en} wins per
language, the other language is the fallback, and the validator round-trips the value."""
import unittest

from app.platform.site import render, service

THEME = {
    "header": {
        "brand": "Wirya",
        "links": [
            {"label": "About", "labels": {"ar": "من نحن", "en": "About"}, "href": "/about"},
            {"label": "Contact", "href": "/contact"},
        ],
        "search_enabled": True,
        "search_target": "/search",
        "search_placeholder": "Search products",
        "search_placeholder_labels": {"ar": "دوّر على منتج", "en": "Search products"},
        "bar_links": [{"label": "All products", "labels": {"ar": "كل المنتجات"}, "href": "/products"}],
        "bar_cta_label": "Book a repair",
        "bar_cta_labels": {"ar": "احجز صيانة", "en": "Book a repair"},
        "bar_cta_href": "/contact",
    },
    "footer": {
        "lines": [{"ar": "وريا السويس", "en": "Wirya Suez"}],
        "groups": [
            {
                "title": "Shop",
                "title_labels": {"ar": "المتجر", "en": "Shop"},
                "links": [{"label": "All products", "labels": {"ar": "كل المنتجات"}, "href": "/products"}],
            },
            {
                "title": "Legal",
                "links": [{"label": "Privacy", "href": "/privacy"}],
            },
        ],
    },
}


class ChromeLabelRenderTests(unittest.TestCase):
    def test_arabic_page_uses_the_arabic_chrome(self):
        head, foot = render._theme_chrome(THEME, lang="ar")
        for text in ("من نحن", "كل المنتجات", "احجز صيانة", "دوّر على منتج", "المتجر", "وريا السويس"):
            self.assertIn(text, head + foot)
        self.assertNotIn(">About<", head)

    def test_english_page_uses_the_english_chrome(self):
        head, foot = render._theme_chrome(THEME, lang="en")
        for text in ("About", "Book a repair", "Search products", "Shop", "Wirya Suez"):
            self.assertIn(text, head + foot)
        self.assertNotIn("من نحن", head + foot)
        self.assertNotIn("المتجر", head + foot)

    def test_the_plain_label_beats_the_other_language_on_a_page_that_has_none(self):
        # The category link only ever got an Arabic label, so the English page keeps the
        # plain label it already had instead of turning Arabic.
        head, foot = render._theme_chrome(THEME, lang="en")
        self.assertIn("All products", head + foot)
        self.assertNotIn("كل المنتجات", head + foot)

    def test_a_plain_label_is_the_fallback_for_a_language_that_has_none(self):
        head, foot = render._theme_chrome(THEME, lang="ar")
        self.assertIn(">Contact<", head)
        self.assertIn("Legal", foot)
        self.assertIn(">Privacy<", foot)

    def test_a_plain_label_still_renders_on_the_english_page(self):
        _, foot = render._theme_chrome(THEME, lang="en")
        self.assertIn("Legal", foot)
        self.assertIn(">Privacy<", foot)

    def test_the_other_language_covers_a_row_with_no_plain_label(self):
        theme = {"header": {"links": [{"label": "", "labels": {"en": "Only English"}, "href": "/a"}]}}
        head, _ = render._theme_chrome(theme, lang="ar")
        self.assertIn("Only English", head)

    def test_a_row_with_no_label_at_all_is_dropped(self):
        theme = {"header": {"links": [{"label": "", "labels": {"ar": ""}, "href": "/a"}]}}
        head, _ = render._theme_chrome(theme, lang="ar")
        self.assertNotIn('href="/a"', head)

    def test_a_theme_with_no_labels_renders_as_before(self):
        plain = {"header": {"links": [{"label": "About", "href": "/about"}], "bar_cta_label": "Call us",
                            "bar_cta_href": "/contact", "search_enabled": True,
                            "search_target": "/search", "search_placeholder": "Search"},
                 "footer": {"lines": ["Suez, Egypt"], "groups": [{"title": "Shop",
                            "links": [{"label": "All", "href": "/products"}]}]}}
        for lang in ("ar", "en"):
            head, foot = render._theme_chrome(plain, lang=lang)
            for text in ("About", "Call us", "Search", "Suez, Egypt", "Shop", ">All<"):
                self.assertIn(text, head + foot)


class ChromeLabelSettingsTests(unittest.TestCase):
    def test_labels_round_trip(self):
        checked = service.check_settings(THEME)
        self.assertEqual(checked["header"]["links"][0]["labels"], {"ar": "من نحن", "en": "About"})
        self.assertEqual(checked["header"]["bar_cta_labels"]["ar"], "احجز صيانة")
        self.assertEqual(checked["header"]["search_placeholder_labels"]["en"], "Search products")
        self.assertEqual(checked["footer"]["lines"][0], {"ar": "وريا السويس", "en": "Wirya Suez"})
        self.assertEqual(checked["footer"]["groups"][0]["title_labels"], {"ar": "المتجر", "en": "Shop"})

    def test_a_plain_label_still_saves_unchanged(self):
        checked = service.check_settings({"header": {"links": [{"label": "About", "href": "/about"}]}})
        self.assertEqual(checked["header"]["links"][0], {"label": "About", "href": "/about"})

    def test_unknown_language_keys_are_refused(self):
        for bad in ({"fr": "x"}, {"ar": 1}, {"ar": "  "}, ["ar"]):
            with self.assertRaises(Exception):
                service.check_settings({"header": {"links": [{"label": "x", "labels": bad, "href": "/x"}]}})

    def test_a_footer_line_that_is_neither_shape_is_refused(self):
        for bad in (5, {"fr": "x"}, {"ar": ""}):
            with self.assertRaises(Exception):
                service.check_settings({"footer": {"lines": [bad]}})


if __name__ == "__main__":
    unittest.main()
