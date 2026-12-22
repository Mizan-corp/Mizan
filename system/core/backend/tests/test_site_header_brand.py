"""A logo and a site name must not both print.

The name is what feeds the logo's alt text, so it has to stay settable even when a
logo is set. Rendering it as visible text next to the logo made a site whose logo is
a wordmark read its own name twice, so it prints only when there is no logo, or when
the author asks for both.
"""
import unittest

from app.platform.site.render import _theme_chrome

LOGO = "https://cdn.example.com/logo.svg"


class HeaderBrand(unittest.TestCase):
    def test_name_is_not_printed_next_to_a_logo(self):
        head, _ = _theme_chrome({"header": {"brand": "Wirya", "logo": LOGO}})
        self.assertIn('alt="Wirya"', head)
        self.assertNotIn("mz-site-brand", head)

    def test_name_prints_when_there_is_no_logo(self):
        head, _ = _theme_chrome({"header": {"brand": "Wirya"}})
        self.assertIn("mz-site-brand", head)
        self.assertIn("Wirya", head)

    def test_the_switch_prints_both(self):
        head, _ = _theme_chrome({"header": {"brand": "Wirya", "logo": LOGO,
                                           "show_brand_with_logo": True}})
        self.assertIn("mz-site-brand", head)
        self.assertIn('alt="Wirya"', head)

    def test_alt_still_falls_back_to_the_name(self):
        head, _ = _theme_chrome({"header": {"brand": "Wirya", "logo": LOGO,
                                           "logo_alt": "Store logo"}})
        self.assertIn('alt="Store logo"', head)
        self.assertNotIn("mz-site-brand", head)


if __name__ == "__main__":
    unittest.main()
