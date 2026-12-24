"""The public site's request-time check follows the same trusted outside links as publish
(system/core/backend/tests/test_outside_links.py holds the allow/deny table): WhatsApp, Google
Maps, Facebook and Instagram over https, and tel:/mailto:, in links only; YouTube / Google Maps
embeds in a video_embed; and only the site's own pictures inside written markup."""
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

    def test_a_youtube_or_maps_embed_is_served(self):
        for url in table.EMBEDS_ALLOWED:
            with self.subTest(url=url):
                self.assertTrue(pp._urls_stay_on_host(table.tree(table.video(url)), table.HOST))
        for url in table.EMBEDS_REFUSED:
            with self.subTest(url=url):
                self.assertFalse(pp._urls_stay_on_host(table.tree(table.video(url)), table.HOST))

    def test_pictures_written_into_markup_must_be_the_sites_own(self):
        for markup in table.MARKUP_IMAGES_ALLOWED:
            with self.subTest(markup=markup):
                self.assertTrue(pp._urls_stay_on_host(table.tree(table.html_block(markup)), table.HOST))
        for markup in table.MARKUP_IMAGES_REFUSED:
            with self.subTest(markup=markup):
                self.assertFalse(pp._urls_stay_on_host(table.tree(table.html_block(markup)), table.HOST))

    def test_the_own_host_still_passes_and_others_do_not(self):
        self.assertTrue(pp._urls_stay_on_host(table.tree(table.button(f"https://{table.HOST}/site/x/shop")), table.HOST))
        self.assertFalse(pp._urls_stay_on_host(table.tree(table.button("https://example.com/x")), table.HOST))


if __name__ == "__main__":
    unittest.main()
