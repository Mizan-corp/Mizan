"""Trusted outside links inside site pages (owner decision, 23 Dec 2026): WhatsApp, Google Maps,
Facebook and Instagram over https, and tel:/mailto:, pass the publish check, the make-public check
(the public site's request-time check is website/backend/tests/test_public_outside_links.py, on the
same table); every other address off the site is still refused. The
renderer opens them in a new tab with rel="noopener noreferrer".
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import outside_links  # noqa: E402
from app.platform.site import service  # noqa: E402
from app.platform.site.render import render_page, sanitize_html  # noqa: E402

HOST = 'wirya-c.allmizan.live'

ALLOWED = (
    'https://wa.me/201012345678',
    'https://wa.me/201012345678?text=%D8%A3%D9%87%D9%84%D8%A7%D9%8B',
    "https://wa.me/201558695202?text=I'd%20like",
    'https://api.whatsapp.com/send?phone=201012345678',
    'https://www.google.com/maps/place/Suez/@29.9,32.5,15z',
    'https://google.com/maps?q=30,31',
    'https://www.google.com/maps',
    'https://maps.google.com/?q=30.0,32.5',
    'https://maps.app.goo.gl/AbC123xyz',
    'https://goo.gl/maps/xyz',
    'https://www.facebook.com/wirya.store',
    'https://facebook.com/wirya.store',
    'https://m.facebook.com/wirya.store',
    'https://fb.com/wirya.store',
    'https://www.instagram.com/wirya.store/',
    'https://instagram.com/wirya.store',
    'https://WA.ME/2010',
    'tel:+201012345678',
    'tel:01012345678',
    'mailto:hello@wirya.example',
)
REFUSED = (
    'http://wa.me/201012345678',                 # https only
    'https://wa.me.evil.test/2010',              # look-alike host
    'https://evilwa.me/2010',
    'https://web.whatsapp.com/send?phone=2010',  # not on the list
    'https://www.google.com/search?q=wirya',     # google.com only under /maps
    'https://www.google.com/mapsevil',
    'https://goo.gl/abc',                        # goo.gl only under /maps
    'https://evil.test/maps',
    'https://l.facebook.com/l.php?u=https://evil.test',
    'https://facebook.com.evil.test/x',
    'https://www.instagram.com:8443/x',          # no other port
    'https://user:pw@wa.me/2010',                # no credentials
    'https://x.com/wirya',
    'https://www.tiktok.com/@wirya',
    'https://example.com/x',
    'tel:',
    'mailto:',
    'tel://2010',
)


def tree(*children):
    return {'id': 'n_root', 'type': 'section', 'settings': {}, 'content': {},
            'children': [{'id': 'n_cols', 'type': 'columns', 'settings': {}, 'content': {},
                          'children': [{'id': 'n_colm', 'type': 'column', 'settings': {}, 'content': {},
                                        'children': list(children)}]}]}


def button(href, nid='n_btn1'):
    return {'id': nid, 'type': 'button', 'settings': {}, 'content': {'ar': {'label': 'زرار', 'href': href}}}


class AllowDenyTableTests(unittest.TestCase):
    def test_the_table(self):
        for href in ALLOWED:
            with self.subTest(href=href):
                self.assertTrue(outside_links.allowed_outside(href))
        for href in REFUSED:
            with self.subTest(href=href):
                self.assertFalse(outside_links.allowed_outside(href))

    def test_publish_and_make_public_follow_the_table(self):
        for href in ALLOWED:
            with self.subTest(href=href):
                self.assertEqual(service.synthetic_scope_violations(tree(button(href)), HOST, include_bound=False), [])
        for href in REFUSED:
            if not service._ABS_URL_RE.match(href):
                continue
            with self.subTest(href=href):
                self.assertNotEqual(service.synthetic_scope_violations(tree(button(href)), HOST, include_bound=False), [])

    def test_only_links_not_pictures_or_embeds(self):
        image = {'id': 'n_img1', 'type': 'image', 'settings': {}, 'content': {'ar': {'src': 'https://www.facebook.com/a.png', 'alt': ''}}}
        self.assertNotEqual(service.synthetic_scope_violations(tree(image), HOST, include_bound=False), [])
        linked = {**image, 'content': {'ar': {'src': '/uploads/a.png', 'alt': '', 'href': 'https://www.instagram.com/wirya'}}}
        self.assertEqual(service.synthetic_scope_violations(tree(linked), HOST, include_bound=False), [])

    def test_the_own_host_and_relative_links_still_pass(self):
        for href in (f'https://{HOST}/site/wirya/shop', '/shop', '#top'):
            self.assertEqual(service.synthetic_scope_violations(tree(button(href)), HOST, include_bound=False), [])

    def test_the_maps_rule_for_the_section(self):
        self.assertTrue(outside_links.google_maps_link('https://maps.app.goo.gl/AbC'))
        self.assertTrue(outside_links.google_maps_link('https://www.google.com/maps/place/x'))
        for href in ('https://wa.me/2010', 'https://www.facebook.com/x', 'tel:2010', 'https://www.google.com/search'):
            self.assertFalse(outside_links.google_maps_link(href), href)


class RendererTests(unittest.TestCase):
    NEW_TAB = 'target="_blank" rel="noopener noreferrer"'

    def html(self, *children):
        return render_page(tree(*children), 'ar')

    def test_a_trusted_outside_button_opens_in_a_new_tab(self):
        html = self.html(button('https://wa.me/201012345678?text=hi'))
        self.assertIn('<a class="mz-button mz-button-primary" href="https://wa.me/201012345678?text=hi" '
                      + self.NEW_TAB + '>زرار</a>', html)

    def test_site_links_and_tel_stay_in_the_same_tab(self):
        for href in ('/shop', 'tel:+201012345678', 'mailto:a@b.example', '#top'):
            with self.subTest(href=href):
                self.assertNotIn('target="_blank"', self.html(button(href)))

    def test_cards_headings_and_pictures(self):
        heading = {'id': 'n_head1', 'type': 'heading', 'settings': {}, 'content': {'ar': {'text': 'إنستجرام', 'href': 'https://www.instagram.com/wirya'}}}
        image = {'id': 'n_img1', 'type': 'image', 'settings': {}, 'content': {'ar': {'src': '/uploads/a.png', 'alt': 'x', 'href': 'https://maps.app.goo.gl/AbC'}}}
        card = {'id': 'n_card1', 'type': 'card', 'settings': {}, 'content': {'ar': {'href': 'https://www.facebook.com/wirya'}}, 'children': []}
        html = self.html(heading, image, card)
        self.assertIn('href="https://www.instagram.com/wirya" ' + self.NEW_TAB, html)
        self.assertIn('href="https://maps.app.goo.gl/AbC" ' + self.NEW_TAB, html)
        self.assertIn('href="https://www.facebook.com/wirya" ' + self.NEW_TAB, html)

    def test_rich_text_links(self):
        html = sanitize_html('<p><a href="https://wa.me/2010?text=a&amp;b">wa</a> <a href="/shop">shop</a> '
                             '<a href="https://example.com/x">x</a></p>')
        self.assertIn('<a href="https://wa.me/2010?text=a&amp;b" rel="noopener noreferrer" target="_blank">wa</a>', html)
        self.assertIn('<a href="/shop" rel="noopener noreferrer">shop</a>', html)
        self.assertIn('<a href="https://example.com/x" rel="noopener noreferrer">x</a>', html)


if __name__ == '__main__':
    unittest.main()
