"""A shop's addresses on its own host (app/platform/site/addresses.py, PLAN M1-09a). No database.

Pins: a clean address maps to the route's own shape (the language prefix to ?lang=, the rest of
the query kept) and paths that are not pages are left alone; every old shape maps to one clean
address and a clean one maps to none (no redirect loop); no address built here leaves the site or
carries a raw Arabic letter, `?` or line break; a redirect target is cleaned and its fragment kept;
links come out in either shape, with the language where it belongs; the language switch keeps the
path and every query parameter; and a page can't be named like a language.
"""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import addresses as a
from app.platform.site.assemble import LANGUAGE_NAMES
from app.platform.site.lang_switch import switch_href


class InternalTests(unittest.TestCase):
    def test_clean_addresses_reach_the_routes_in_their_own_shape(self):
        for path, query, expected in (
            ('/', '', ('/site/shop', '')),
            ('/about', '', ('/site/shop/about', '')),
            ('/en', '', ('/site/shop', 'lang=en')),
            ('/en/', '', ('/site/shop', 'lang=en')),
            ('/en/about', 'q=mouse&p=2', ('/site/shop/about', 'q=mouse&p=2&lang=en')),
            ('/product/m90', '', ('/site/shop/product/m90', '')),
            ('/fr/product/m90', '', ('/site/shop/product/m90', 'lang=fr')),
            ('/shop/', '', ('/site/shop/shop/', '')),  # the route's trailing-slash redirect handles it
            ('/english', '', ('/site/shop/english', '')),  # only a whole segment is a language
            ('/en/product/سماعة', '', ('/site/shop/product/سماعة', 'lang=en')),  # ASGI's path is decoded
        ):
            with self.subTest(path=path, query=query):
                self.assertEqual(a.internal(path, query, 'shop'), expected)

    def test_what_is_not_a_page_is_left_alone(self):
        for path in ('/robots.txt', '/sitemap.xml', '/favicon.ico', '/_m/0123abcd/core.js', '/uploads/t/x.jpg',
                     '/site/shop/about', '/site/assets/fonts/cairo.woff2', '/_dev/sections'):
            with self.subTest(path=path):
                self.assertIsNone(a.internal(path, '', 'shop'))

    def test_every_platform_language_is_a_prefix(self):
        self.assertEqual(set(a.LANGUAGES), set(LANGUAGE_NAMES))


class CleanTests(unittest.TestCase):
    def test_old_shapes_move_to_one_clean_address(self):
        for path, query, expected in (
            ('/site/shop', '', '/'),
            ('/site/shop/', '', '/'),
            ('/site/shop/about', '', '/about'),
            ('/site/shop/about', 'lang=en', '/en/about'),
            ('/site/shop', 'lang=en', '/en'),
            ('/site/shop/shop', 'q=mouse&lang=en&p=2', '/en/shop?q=mouse&p=2'),
            ('/site/shop/product/m90', 'lang=en', '/en/product/m90'),
            ('/about', 'lang=en', '/en/about'),
            ('/about', 'lang=zz', '/about'),  # not a language: dropped
            ('/en/about', 'lang=en', '/en/about'),
            ('/en/about', 'lang=ar', '/ar/about'),  # the language asked for wins
        ):
            with self.subTest(path=path, query=query):
                self.assertEqual(a.clean(path, query, 'shop'), expected)

    def test_a_clean_address_and_other_paths_move_nowhere(self):
        for path, query in (('/', ''), ('/about', 'q=1'), ('/en/about', ''), ('/site/other/about', ''),
                            ('/robots.txt', 'lang=en'), ('/_m/x/core.js', ''), ('/sitex/shop', '')):
            with self.subTest(path=path, query=query):
                self.assertIsNone(a.clean(path, query, 'shop'))

    def test_no_address_leaves_the_site_or_carries_a_raw_character(self):
        # A browser reads //host and /\\host as another site's address.
        for path, query, expected in (
            ('/site/shop//evil.example/x', '', '/evil.example/x'),
            ('/site/shop/en//evil.example', '', '/en/evil.example'),
            ('//evil.example/x', 'lang=zz', '/evil.example/x'),
            ('/site/shop/\\evil.example', '', '/%5Cevil.example'),
            ('/site/shop/a\r\nX-Header: 1', '', '/a%0D%0AX-Header:%201'),
            ('/site/shop/what?', '', '/what%3F'),
            ('/site/shop/product/سماعة', 'lang=en', '/en/product/%D8%B3%D9%85%D8%A7%D8%B9%D8%A9'),
        ):
            with self.subTest(path=path):
                self.assertEqual(a.clean(a.encoded(path), query, 'shop'), expected)
        self.assertEqual(a.clean_location('/site/shop//evil.example/x', 'shop'), '/evil.example/x')

    def test_every_other_parameter_stays_as_it_was_sent(self):
        self.assertEqual(a.clean('/site/shop/shop', 'q=%D9%84%D9%88+x&brand=a&lang=en&brand=b&min=', 'shop'),
                         '/en/shop?q=%D9%84%D9%88+x&brand=a&brand=b&min=')
        self.assertEqual(a.internal('/en/shop', 'q=%D9%84%D9%88&brand=a&brand=b', 'shop'),
                         ('/site/shop/shop', 'q=%D9%84%D9%88&brand=a&brand=b&lang=en'))

    def test_the_fonts_stay_where_they_are_for_a_workspace_named_assets(self):
        self.assertIsNone(a.clean('/site/assets/fonts/cairo.woff2', '', 'assets'))
        self.assertEqual(a.clean('/site/assets/about', '', 'assets'), '/about')

    def test_the_editors_preview_keeps_its_language_in_the_query(self):
        self.assertIsNone(a.clean('/_preview/pass/id', 'lang=en', 'shop'))
        self.assertEqual(('/site/shop/_preview/pass/id/section', 'lang=en&variant=x'), a.internal('/_preview/pass/id/section', 'lang=en&variant=x', 'shop'))

    def test_a_cleaned_address_is_clean(self):
        for path, query in (('/site/shop/about', 'lang=en&x=1'), ('/site/shop', ''), ('/shop', 'lang=fr')):
            moved = a.clean(path, query, 'shop')
            new_path, _, new_query = moved.partition('?')
            self.assertIsNone(a.clean(new_path, new_query, 'shop'), moved)
            self.assertIsNotNone(a.internal(new_path, new_query, 'shop'), moved)

    def test_redirect_targets(self):
        self.assertEqual(a.clean_location('/site/shop/cart?lang=en&cart_added=x#top', 'shop'), '/en/cart?cart_added=x#top')
        self.assertEqual(a.clean_location('/site/shop/about?account=sent', 'shop'), '/about?account=sent')
        for kept in ('?account=ok', 'https://wa.me/201000000000', '//evil.example/x', '/about', '/site/other/x'):
            self.assertEqual(a.clean_location(kept, 'shop'), kept)


class AddressesTests(unittest.TestCase):
    def test_links_on_a_shops_own_host(self):
        site = a.Addresses('shop', 'ar', prefixed=True)
        self.assertEqual((site.page('/'), site.page('/about'), site.page('/', 'ar')), ('/', '/about', '/'))
        self.assertEqual((site.page('/', 'en'), site.page('about', 'en'), site.page('/shop?q=1', 'en')),
                         ('/en', '/en/about', '/en/shop?q=1'))
        self.assertEqual((site.root, site.link_base('ar'), site.link_base('en')), ('', '', '/en'))

    def test_links_in_the_routes_own_shape(self):
        site = a.Addresses('shop', 'ar')
        self.assertEqual((site.page('/'), site.page('/about'), site.page('/', 'en'), site.page('/shop?q=1', 'en')),
                         ('/site/shop', '/site/shop/about', '/site/shop?lang=en', '/site/shop/shop?q=1&lang=en'))
        self.assertEqual((site.root, site.link_base('en')), ('/site/shop', '/site/shop'))

    def test_the_clean_path_comes_from_the_scope(self):
        asked = SimpleNamespace(scope={a.CLEAN: '/en/about'})
        self.assertEqual((a.is_clean(asked), a.clean_path(asked)), (True, '/en/about'))
        self.assertFalse(a.is_clean(SimpleNamespace(scope={})))
        self.assertFalse(a.is_clean(SimpleNamespace(headers={})))


class LanguageSwitchTests(unittest.TestCase):
    def test_the_switch_keeps_the_path_and_every_parameter(self):
        def switch(here, code):
            return switch_href(here, code, 'ar', '/fallback', prefixed=True)

        self.assertEqual(switch('/shop?q=mouse&brand=a&brand=b&p=2', 'en'), '/en/shop?q=mouse&brand=a&brand=b&p=2')
        self.assertEqual(switch('/en/shop?q=mouse&lang=en', 'ar'), '/shop?q=mouse')
        self.assertEqual(switch('/en/shop', 'fr'), '/fr/shop')
        self.assertEqual((switch('/', 'en'), switch('/en', 'ar'), switch('/?a=1', 'en')), ('/en', '/', '/en?a=1'))
        self.assertEqual(switch('//evil.example', 'en'), '/en/fallback')


class ReservedTests(unittest.TestCase):
    def test_a_page_cant_take_a_language_or_the_servers_own_segment(self):
        from fastapi import HTTPException

        from app.platform.site.service import check_slug
        for slug in (*a.LANGUAGES, 'api', 'site', 'healthz'):
            with self.subTest(slug=slug), self.assertRaises(HTTPException) as err:
                check_slug(slug)
            self.assertEqual(err.exception.status_code, 422)
        self.assertEqual(check_slug('english'), 'english')


if __name__ == '__main__':
    unittest.main()
