"""Header icons: a per-language label wins on each page language while the plain label
stays the fallback, and the badge draws only when the caller supplies a count for an
icon that is flagged for one."""
import unittest

from app.platform.site import render


def _head(header, **kwargs):
    head, _ = render._theme_chrome({"header": header}, **kwargs)
    return head


ICON = {"icon": "cart", "label": "Cart", "href": "/cart"}


class HeaderIconLabelTests(unittest.TestCase):
    def test_per_language_label_wins_on_each_page_language(self):
        header = {"icons": [dict(ICON, labels={"ar": "السلة", "en": "Cart"})]}
        self.assertIn('aria-label="السلة"', _head(header, lang="ar"))
        self.assertIn('aria-label="Cart"', _head(header, lang="en"))

    def test_plain_label_is_the_fallback_for_both_languages(self):
        header = {"icons": [ICON]}
        for lang in ("ar", "en"):
            self.assertIn('aria-label="Cart"', _head(header, lang=lang))

    def test_the_plain_label_wins_over_the_other_language(self):
        # Same order the nav links and the search text use: active language, then the
        # plain label, then the other language.
        header = {"icons": [dict(ICON, labels={"en": "Basket"})]}
        self.assertIn('aria-label="Cart"', _head(header, lang="ar"))

    def test_without_a_plain_label_the_other_language_stands_in(self):
        header = {"icons": [{"icon": "cart", "label": "", "labels": {"en": "Basket"}, "href": "/cart"}]}
        self.assertIn('aria-label="Basket"', _head(header, lang="ar"))

    def test_a_blank_per_language_label_falls_back_to_the_plain_one(self):
        header = {"icons": [dict(ICON, labels={"ar": "   "})]}
        self.assertIn('aria-label="Cart"', _head(header, lang="ar"))

    def test_the_label_still_caps_at_forty_characters(self):
        header = {"icons": [dict(ICON, labels={"ar": "س" * 60})]}
        head = _head(header, lang="ar")
        self.assertIn("س" * 40, head)
        self.assertNotIn("س" * 41, head)


class HeaderIconBadgeTests(unittest.TestCase):
    def test_no_count_means_no_badge(self):
        header = {"icons": [dict(ICON, badge=True)]}
        self.assertNotIn("mz-header-icon-count", _head(header, lang="ar"))

    def test_a_supplied_count_draws_the_badge(self):
        header = {"icons": [dict(ICON, badge=True)]}
        head = _head(header, lang="ar", icon_counts={"cart": 3})
        self.assertIn('<span class="mz-header-icon-count">3</span>', head)

    def test_an_icon_without_the_flag_never_draws_a_badge(self):
        header = {"icons": [ICON]}
        self.assertNotIn("mz-header-icon-count", _head(header, lang="ar", icon_counts={"cart": 3}))

    def test_a_zero_count_draws_nothing(self):
        header = {"icons": [dict(ICON, badge=True)]}
        self.assertNotIn("mz-header-icon-count", _head(header, lang="ar", icon_counts={"cart": 0}))

    def test_the_count_is_keyed_by_the_icon_name(self):
        header = {"icons": [dict(ICON, badge=True)]}
        self.assertNotIn("mz-header-icon-count", _head(header, lang="ar", icon_counts={"heart": 2}))

    def test_a_long_count_is_capped_for_display(self):
        header = {"icons": [dict(ICON, badge=True)]}
        self.assertIn(">99+<", _head(header, lang="ar", icon_counts={"cart": 120}))


if __name__ == "__main__":
    unittest.main()
