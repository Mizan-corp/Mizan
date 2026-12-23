"""The public site's request-time check follows the same trusted outside links as publish
(system/core/backend/tests/test_outside_links.py holds the allow/deny table): WhatsApp, Google
Maps, Facebook and Instagram over https, and tel:/mailto:, in links only."""
import importlib.util
import unittest
from pathlib import Path

from website_api.routers import public_pages as pp

_spec = importlib.util.spec_from_file_location(
    "core_outside_links_table", Path(__file__).resolve().parents[3] / "system/core/backend/tests/test_outside_links.py")
table = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(table)


class RequestTimeTests(unittest.TestCase):
    def test_the_table(self):
        for href in table.ALLOWED:
            with self.subTest(href=href):
                self.assertTrue(pp._urls_stay_on_host(table.tree(table.button(href)), table.HOST))
        for href in table.REFUSED:
            if not pp._ABS_URL_RE.match(href):
                continue
            with self.subTest(href=href):
                self.assertFalse(pp._urls_stay_on_host(table.tree(table.button(href)), table.HOST))

    def test_only_links_not_pictures(self):
        image = {"id": "n_img1", "type": "image", "settings": {}, "content": {"ar": {"src": "https://www.facebook.com/a.png", "alt": ""}}}
        self.assertFalse(pp._urls_stay_on_host(table.tree(image), table.HOST))

    def test_the_own_host_still_passes_and_others_do_not(self):
        self.assertTrue(pp._urls_stay_on_host(table.tree(table.button(f"https://{table.HOST}/site/x/shop")), table.HOST))
        self.assertFalse(pp._urls_stay_on_host(table.tree(table.button("https://example.com/x")), table.HOST))


if __name__ == "__main__":
    unittest.main()
