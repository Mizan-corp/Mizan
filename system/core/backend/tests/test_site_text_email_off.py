"""A published address survives Cloudflare's email obfuscation.

Cloudflare's Scrape Shield rewrites every address it finds in the HTML into
/cdn-cgi/l/email-protection with a "[email protected]" placeholder, and the visitor sees that
placeholder whenever the decode script does not run - a contact page whose whole point is the
address then shows none. A text block that publishes a mailto link is wrapped in Cloudflare's
own opt-out markers, so the merchant's address reaches the page as written.
"""
import unittest

from app.platform.site.render import render_page


def text_tree(html, lang="en"):
    return {"id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
            "children": [{"id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
                          "children": [{"id": "n_col001", "type": "column", "settings": {}, "content": {},
                                        "children": [{"id": "n_txt01", "type": "text",
                                                      "settings": {"desktop": {}},
                                                      "content": {lang: {"html": html}}}]}]}]}


class EmailOff(unittest.TestCase):
    def test_a_text_block_with_a_mailto_is_marked_for_cloudflare(self):
        html = render_page(text_tree(
            '<ul><li>Email: <a href="mailto:info@allwirya.live">info@allwirya.live</a></li></ul>'),
            lang="en")
        self.assertIn("<!--email_off-->", html)
        self.assertIn("<!--/email_off-->", html)
        self.assertIn('href="mailto:info@allwirya.live"', html)
        self.assertIn("info@allwirya.live", html)

    def test_a_plain_text_address_is_marked_too(self):
        # The rebuilt shop's contact page publishes the address as text, not as a mailto link,
        # and Cloudflare replaced it exactly the same way. Both shapes get the markers.
        html = render_page(text_tree("<ul><li>Email: info@allwirya.live</li></ul>"), lang="en")
        self.assertIn("<!--email_off-->", html)
        self.assertIn("info@allwirya.live", html)

    def test_a_block_without_an_address_is_left_alone(self):
        html = render_page(text_tree("<p>Plain text.</p>"), lang="en")
        self.assertNotIn("email_off", html)


if __name__ == "__main__":
    unittest.main()
