"""The header group's sections (announcement-bar, header, category-bar; ADR-021 D6, PLAN M1-20), and what
the assembler gives them: the site's logo, menus, shortcuts, search and languages. No database: the
categories and the cart count on a real shop are in website/backend/tests/test_public_category_address_pg.py.
"""
import copy
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.assemble import PageRender, render_page
from app.platform.site.documents import document_problems, new_document
from app.platform.site.gallery import CONTACTS, MENUS
from app.platform.site.sections import registry
from app.platform.site.sections.kinds import Check, Menu, Options

TYPES = registry().types
LOGO, LOGO_DARK = '/uploads/t/logo.png', '/uploads/t/logo-dark.png'


def section(type_id, variant=None, settings=None, **content):
    s = copy.deepcopy(TYPES[type_id].fixtures[1])
    s['variant'] = variant or s['variant']
    s['settings'].update(settings or {})
    s['content'].update(content)
    return s


def draw(*sections, lang='ar', served=None, menus=MENUS, identity=None, home='/', **page):
    page = PageRender(lang=lang, languages=('ar', 'en'), served=served, contacts=CONTACTS, **{'path': '/shop', **page})
    site = {'identity': identity or {'name': {'ar': 'متجر', 'en': 'Shop'}}, 'menus': menus}
    html = render_page({'schema': 2, 'kind': 'page', 'sections': []}, page, types=TYPES, title={'ar': 'ص'}, site=site,
                       groups={'header': {'sections': list(sections)}}, home=home)
    return html.split('<header')[1].split('</header>')[0]


class GroupTests(unittest.TestCase):
    def test_the_header_group_takes_these_and_a_page_does_not(self):
        parts = [section(t) for t in ('announcement-bar', 'header', 'category-bar')]
        group = {**new_document('group', 'header'), 'sections': parts}
        self.assertEqual(document_problems(group, kind='group', template='header', types=TYPES, publish=True), [])
        for part in parts:
            page = {**new_document('page'), 'sections': [part]}
            self.assertIn("can't sit in a page", document_problems(page, kind='page', template=None, types=TYPES)[0].message)

    def test_without_a_header_group_the_plain_header_stays(self):
        self.assertIn('mz-g--plain', draw())


class HeaderTests(unittest.TestCase):
    def test_a_menus_links_open_their_own_links_below_them(self):
        html = draw(section('header', 'inline'))
        self.assertEqual(re.findall(r'<a class="mz-menu-link"[^>]*>([^<]+)', html), ['المتجر', 'الخدمات', 'المقالات', 'المقارنة'])
        self.assertIn('href="/shop" aria-current="page">المتجر', html)
        opener = re.search(r'<a class="mz-menu-link" href="/services" data-mz-open="([^"]+)">الخدمات', html)
        below = html.split(f'<ul class="mz-drop" id="{opener.group(1)}" data-mz-overlay="dropdown" hidden>')[1].split('</ul>')[0]
        self.assertEqual(re.findall(r'href="([^"]+)"', below), ['/services', '/book', '/track'])  # its own page first

    def test_a_link_without_a_page_here_is_left_out_but_keeps_what_is_below_it(self):
        html = draw(section('header', 'inline'), served=frozenset({'shop', 'track'}))
        self.assertEqual(re.findall(r'<a class="mz-menu-link"[^>]*>([^<]+)', html), ['المتجر', 'الخدمات'])
        opener = re.search(r'<a class="mz-menu-link" href="#([^"]+)" data-mz-open="([^"]+)">الخدمات', html)
        self.assertEqual(opener.group(1), opener.group(2))  # without script its address shows them
        self.assertEqual(draw(section('header', 'inline', nav='gone')).count('<nav'), 0)

    def test_shortcuts_only_where_the_site_can_answer(self):
        def tools(**kw):
            return re.findall(r'mz-tool--([a-z]+)', draw(section('header'), **kw))

        self.assertEqual(tools(), ['phone', 'language', 'account', 'saved', 'cart', 'whatsapp'])
        self.assertEqual(tools(served=frozenset({'cart'})), ['phone', 'language', 'cart', 'whatsapp'])
        self.assertIn('data-mz-count="cart">2</span>', draw(section('header'), counts={'cart': 2}))
        self.assertIn('data-mz-count="cart" hidden></span>', draw(section('header'), counts={'cart': None}))

    def test_the_search_field_sends_to_the_search_page_else_the_shop(self):
        self.assertIn('role="search" action="/search" method="get"', draw(section('header')))
        html = draw(section('header'), served=frozenset({'shop'}), lang='en', link_base='/site/acme')
        self.assertIn('action="/site/acme/shop" method="get"><input type="hidden" name="lang" value="en">', html)
        self.assertIn('placeholder="Search for a product…"', html)
        self.assertNotIn('<form', draw(section('header'), served=frozenset()))
        self.assertIn('class="mz-tool mz-tool--search" href="/search"', draw(section('header', 'centered')))

    def test_the_other_language_and_the_way_home(self):
        html = draw(section('header'))
        self.assertIn('hreflang="en" lang="en" dir="ltr" aria-label="English"', html)
        self.assertIn('<a class="mz-brand" href="/">متجر</a>', html)
        self.assertIn('<span class="mz-brand">متجر</span>', draw(section('header'), home=None))

    def test_a_dark_header_takes_the_logo_made_for_it(self):
        both = {'name': {'ar': 'متجر'}, 'logo': {'kind': 'image', 'file': LOGO}, 'logo_on_dark': {'kind': 'image', 'file': LOGO_DARK}}
        for surface, logo in (('ink', LOGO_DARK), ('brand', LOGO_DARK), ('default', LOGO)):
            self.assertIn(f'<img src="{logo}" alt="متجر"', draw(section('header', settings={'surface': surface}), identity=both))
        self.assertIn(LOGO, draw(section('header'), identity={k: v for k, v in both.items() if k != 'logo_on_dark'}))


class CategoryBarTests(unittest.TestCase):
    ROWS = [{'key': 'a', 'name': 'لابتوبات', 'href': '/category/1'}, {'key': 'b', 'name': 'بلا عنوان', 'href': None}]

    def test_the_shops_categories_then_links_then_the_button_at_the_end(self):
        s = section('category-bar')
        html = draw(s, data={s['id']: {'nav': self.ROWS}})
        self.assertIn('class="mz-cats-all" href="/shop" aria-current="page"', html)
        self.assertEqual(re.findall(r'<a class="mz-menu-link" href="([^"]+)"', html), ['/category/1', '/track', '/services'])
        self.assertRegex(html, r'<div class="mz-cats-end"><a class="mz-link mz-link--primary" href="/book"><svg')

    def test_a_menu_instead_and_nothing_at_all(self):
        s = section('category-bar', nav='main')
        self.assertIn('href="/blog"', draw(s))
        empty = section('category-bar')
        empty['content'] = {}
        self.assertNotIn('<nav', draw(empty))


class AnnouncementTests(unittest.TestCase):
    def test_the_first_announcement_a_link_only_when_it_leads_somewhere(self):
        self.assertRegex(draw(section('announcement-bar')), r'<a class="mz-wrap mz-ann" href="/shop"><span>الاستلام')
        self.assertRegex(draw(section('announcement-bar'), served=frozenset()), r'<p class="mz-wrap mz-ann"><span>الاستلام')


class KindTests(unittest.TestCase):
    def test_a_menu_is_a_name(self):
        check = Check(languages=('ar',), publish=True)
        self.assertEqual(Menu().problems('main', 'nav', check), [])
        self.assertEqual(Menu(optional=True).problems(None, 'nav', check), [])
        for bad in ('Main', 'a b', '', 7, {'items': []}):
            self.assertTrue(Menu().problems(bad, 'nav', check), bad)
        self.assertTrue(Options('a', 'b', max=1).problems(['a', 'b'], 'x', check))


if __name__ == '__main__':
    unittest.main()
