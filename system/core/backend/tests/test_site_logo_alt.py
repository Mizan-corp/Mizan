"""The logo's alt text: site settings first, the site name as the fallback.

An empty alt left every page with an unlabelled image in the header, so a visitor
using a screen reader heard nothing where the site's identity is.
"""
import unittest

from app.platform.site.render import _theme_chrome


class LogoAlt(unittest.TestCase):
    def test_falls_back_to_the_site_name(self):
        head, _ = _theme_chrome({"header": {"brand": "ويريا", "logo": "https://cdn.example.com/logo.svg"}})
        self.assertIn('alt="ويريا"', head)

    def test_site_settings_name_wins(self):
        head, _ = _theme_chrome({"header": {"brand": "ويريا", "logo": "https://cdn.example.com/logo.svg",
                                           "logo_alt": "Wirya"}})
        self.assertIn('alt="Wirya"', head)
        self.assertNotIn('alt="ويريا"', head)

    def test_no_name_no_alt_stays_empty(self):
        head, _ = _theme_chrome({"header": {"logo": "https://cdn.example.com/logo.svg"}})
        self.assertIn('alt=""', head)

    def test_alt_is_escaped(self):
        head, _ = _theme_chrome({"header": {"logo": "https://cdn.example.com/logo.svg",
                                           "logo_alt": 'x"><script>alert(1)</script>'}})
        self.assertNotIn("<script>", head)
        self.assertIn("&lt;script&gt;", head)


if __name__ == "__main__":
    unittest.main()
