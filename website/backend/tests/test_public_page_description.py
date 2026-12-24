"""Ordinary public pages carry a meta description in their own language.

Pages have no written description field, so the visitor route describes a page with an excerpt
of its own words in the served language: its visible paragraphs, or its headings when it has
none, cut near 160 characters. Before this, every ordinary page went out with no description
at all (meta "descriptions" was always {}). The product page keeps its own description
(render._shop_head replaces this one).

Pages whose content comes from data (the services catalogue, the shop and category listings, a
product rail, the category tiles) are described by what those blocks show, and pages that only
hold an interactive block (track, cart, checkout, account) by what the block is for; both in the
served language, records with no translation left out of the other language.
"""
import os
import re
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.platform.tenancy.context import current_tenant_id  # noqa: E402
from website_api.routers import public_pages as pp  # noqa: E402

TID = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')


def node(i, t, children=None, content=None, settings=None):
    d = {'id': i, 'type': t, 'settings': {'desktop': settings or {}}, 'content': content or {}}
    if children is not None:
        d['children'] = children
    return d


def page_tree(*kids):
    return node('n_root01', 'section', [node('n_cols01', 'columns', [node('n_col001', 'column', list(kids))],
                                             settings={'columns': 1})])


H1 = node('n_head01', 'heading', content={'ar': {'text': 'صيانة <mark>اللابتوب</mark>'},
                                          'en': {'text': 'Laptop <mark>repair</mark>'}}, settings={'level': 1})
TEXT = node('n_text01', 'text', content={
    'ar': {'html': '<p>نصلح اللابتوب في نفس اليوم &amp; بضمان.</p>'},
    'en': {'html': '<p>We fix laptops the same day &amp; with a warranty.</p>'}})


class TheExcerpt(unittest.TestCase):
    def test_the_paragraphs_in_the_served_language_without_markup(self):
        tree = page_tree(H1, TEXT)
        self.assertEqual(pp._page_description(tree, 'ar'), 'نصلح اللابتوب في نفس اليوم & بضمان.')
        self.assertEqual(pp._page_description(tree, 'en'), 'We fix laptops the same day & with a warranty.')

    def test_list_items_and_paragraphs_stay_apart(self):
        items = node('n_list01', 'text', content={'en': {'html': '<ul><li>Free check-up</li><li>3-month warranty</li></ul>'}},
                     settings={'variant': 'check_list'})
        self.assertEqual(pp._page_description(page_tree(TEXT, items), 'en'),
                         'We fix laptops the same day & with a warranty. Free check-up · 3-month warranty')

    def test_never_the_other_language(self):
        arabic_only = page_tree(node('n_text02', 'text', content={'ar': {'html': '<p>بالعربي بس</p>'}}))
        self.assertEqual(pp._page_description(arabic_only, 'en'), '')

    def test_headings_when_the_page_has_no_paragraph(self):
        sub = node('n_head02', 'heading', content={'en': {'text': 'Same-day service'}}, settings={'level': 2})
        self.assertEqual(pp._page_description(page_tree(H1, sub), 'en'), 'Laptop repair · Same-day service')

    def test_hidden_blocks_are_not_read(self):
        hidden = node('n_text03', 'text', content={'en': {'html': '<p>Secret draft line.</p>'}},
                      settings={'visible': False})
        self.assertEqual(pp._page_description(page_tree(hidden, TEXT), 'en'),
                         'We fix laptops the same day & with a warranty.')

    def test_a_long_page_is_cut_at_a_word(self):
        words = ' '.join(['repair'] * 60)
        long = node('n_text04', 'text', content={'en': {'html': f'<p>{words}</p>'}})
        out = pp._page_description(page_tree(long), 'en')
        self.assertLessEqual(len(out), 160)
        self.assertTrue(out.endswith('repair…'), out)

    def test_an_empty_page_has_none(self):
        self.assertEqual(pp._page_description(page_tree(), 'ar'), '')


SERVICES = {'items': [
    {'name': 'Device password unlock', 'description': 'نسيت كلمة مرور اللابتوب؟ نفتح الجهاز بدون مسح الويندوز.'},
    {'name': 'Computer and laptop repair', 'description': 'Free check-up first; you get the price before any repair'},
    {'name': 'صيانة الطابعات', 'description': None},
]}
SERVICES_AR = {'items': [
    {'name': 'فك كلمة مرور الجهاز', 'description': 'نسيت كلمة مرور اللابتوب؟ نفتح الجهاز بدون مسح الويندوز.'},
    {'name': 'صيانة الكمبيوتر واللابتوب', 'description': 'Free check-up first.'},
]}
CATALOG = node('n_svc001', 'services_catalog', content={'ar': {'title': 'خدماتنا'}, 'en': {'title': 'Our services'}})
BAND = node('n_band01', 'page_band', content={'ar': {'title': 'الخدمات'}, 'en': {'title': 'Services'}})
LISTING = node('n_list02', 'product_listing', settings={'scope': 'route'})
TILES = node('n_tile01', 'category_tiles')
RAIL = node('n_rail01', 'product_rail')
DETAIL = node('n_det001', 'product_detail')


def products(*names, **extra):
    return {'items': [{'id': str(uuid.uuid4()), 'name': n} for n in names], 'total': len(names), **extra}


class DataPages(unittest.TestCase):
    def test_the_services_catalogue_names_its_services_then_their_descriptions(self):
        tree = page_tree(BAND, CATALOG)
        self.assertEqual(pp._page_description(tree, 'ar', pp._data_description('ar', SERVICES_AR, None, tree), True),
                         'خدماتنا: فك كلمة مرور الجهاز وصيانة الكمبيوتر واللابتوب.'
                         ' نسيت كلمة مرور اللابتوب؟ نفتح الجهاز بدون مسح الويندوز.')
        # The English page keeps no Arabic: an untranslated name or description is left out.
        self.assertEqual(pp._data_description('en', SERVICES, None, tree),
                         'Our services: Device password unlock and Computer and laptop repair.'
                         ' Free check-up first; you get the price before any repair.')

    def test_services_only_describe_a_page_that_shows_the_catalogue(self):
        self.assertEqual(pp._data_description('en', SERVICES, None, page_tree(BAND)), '')
        hidden = node('n_svc002', 'services_catalog', settings={'visible': False})
        self.assertEqual(pp._data_description('en', SERVICES, None, page_tree(hidden)), '')

    def test_a_category_listing_names_the_category_and_its_first_products(self):
        tree = page_tree(LISTING)
        shop = {'blocks': {'n_list02': products('HP 15-fd0015ne', 'MSI Modern 15', scope_name='Laptops')}}
        self.assertEqual(pp._data_description('en', None, shop, tree), 'Laptops: HP 15-fd0015ne and MSI Modern 15.')
        shop = {'blocks': {'n_list02': products('HP 15', 'MSI Modern 15', 'Lenovo IdeaPad', 'Dell Vostro',
                                                 scope_name='لابتوبات')}}
        self.assertEqual(pp._data_description('ar', None, shop, tree), 'لابتوبات: HP 15، MSI Modern 15، Lenovo IdeaPad وغيرها.')
        # A category named only in Arabic is not the English page's words.
        self.assertEqual(pp._data_description('en', None, shop, tree), 'Our products: HP 15, MSI Modern 15, Lenovo IdeaPad and more.')

    def test_more_products_than_the_page_shows_reads_as_more(self):
        shop = {'blocks': {'n_list02': {**products('A1', 'B2'), 'total': 30}}}
        self.assertEqual(pp._data_description('en', None, shop, page_tree(LISTING)), 'Our products: A1, B2 and more.')

    def test_rails_and_tiles(self):
        tree = page_tree(TILES, RAIL)
        shop = {'blocks': {'n_tile01': {'items': [{'name': 'لابتوبات'}, {'name': 'شاشات'}]},
                           'n_rail01': {'items': [{'name': 'BenQ 24'}]}}}
        self.assertEqual(pp._data_description('ar', None, shop, tree), 'أقسامنا: لابتوبات وشاشات. منتجاتنا: BenQ 24.')

    def test_the_product_detail_block_is_left_to_the_product_page(self):
        shop = {'blocks': {'n_det001': {'name': 'BenQ 24', 'items': [{'name': 'Related'}]}}}
        self.assertEqual(pp._data_description('en', None, shop, page_tree(DETAIL)), '')

    def test_a_shop_lead_comes_first_then_the_products(self):
        band = node('n_band02', 'page_band', content={'en': {'title': 'Shop', 'lead': 'All our products in one place.'}})
        tree = page_tree(band, LISTING)
        data = pp._data_description('en', None, {'blocks': {'n_list02': products('BenQ 24')}}, tree)
        self.assertEqual(pp._page_description(tree, 'en', data, functional=True),
                         'All our products in one place. Our products: BenQ 24.')

    def test_a_lead_never_replaces_the_pages_own_paragraphs(self):
        band = node('n_band02', 'page_band', content={'en': {'title': 'Repair', 'lead': 'A lead.'}})
        self.assertEqual(pp._page_description(page_tree(band, TEXT), 'en', functional=True),
                         'We fix laptops the same day & with a warranty.')

    def test_interactive_pages_say_what_they_are_for(self):
        for block in ('maintenance_track', 'cart', 'checkout', 'account'):
            tree = page_tree(node('n_band03', 'page_band', content={'ar': {'title': 'عنوان'}, 'en': {'title': 'Title'}}),
                             node('n_blk001', block))
            for lang in ('ar', 'en'):
                with self.subTest(block=block, lang=lang):
                    out = pp._page_description(tree, lang, functional=True)
                    self.assertEqual(out, pp._FUNCTION_LINES[block][0 if lang == 'ar' else 1])
                    self.assertEqual(bool(pp._ARABIC_RE.search(out)), lang == 'ar')

    def test_the_account_blocks_share_one_line(self):
        tree = page_tree(node('n_ord001', 'account_orders'), node('n_adr001', 'account_addresses'),
                         node('n_wsh001', 'account_wishlist'))
        self.assertEqual(pp._page_description(tree, 'en', functional=True), pp._FUNCTION_LINES['account'][1])


class TheServedPage(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.token = current_tenant_id.set(TID)

    def tearDown(self):
        current_tenant_id.reset(self.token)

    async def render(self, lang):
        page = types.SimpleNamespace(slug='repair', titles={'ar': 'الصيانة', 'en': 'Repair'},
                                     published_tree=page_tree(H1, TEXT))
        with patch.object(pp, 'get_active_modules', AsyncMock(return_value=[])):
            return await pp._render_public(AsyncMock(), page, {}, TID, 'https://sites.example/site/wirya/repair',
                                           link_base='/site/wirya', lang_override=lang, site_root='/site/wirya')

    async def test_each_language_gets_its_own_description(self):
        for lang, text in (('ar', 'نصلح اللابتوب في نفس اليوم &amp; بضمان.'),
                           ('en', 'We fix laptops the same day &amp; with a warranty.')):
            with self.subTest(lang=lang):
                html = await self.render(lang)
                self.assertEqual(re.findall(r'<meta name="description" content="([^"]*)">', html), [text])
                self.assertIn(f'<meta property="og:description" content="{text}">', html)


    async def render_tree(self, tree, lang, **kw):
        page = types.SimpleNamespace(slug='x', titles={'ar': 'صفحة', 'en': 'Page'}, published_tree=tree)
        with patch.object(pp, 'get_active_modules', AsyncMock(return_value=['inventory', 'helpdesk'])):
            return await pp._render_public(AsyncMock(), page, {}, TID, 'https://sites.example/site/wirya/x',
                                           link_base='/site/wirya', lang_override=lang, site_root='/site/wirya', **kw)

    async def test_the_services_page(self):
        html = await self.render_tree(page_tree(BAND, CATALOG), 'en', services=SERVICES)
        self.assertEqual(re.findall(r'<meta name="description" content="([^"]*)">', html),
                         ['Our services: Device password unlock and Computer and laptop repair.'
                          ' Free check-up first; you get the price before any repair.'])

    async def test_the_category_page(self):
        record = products('HP 15', 'MSI Modern 15', scope_name='لابتوبات')
        with patch('app.platform.site.storefront.shop.resolve_shop',
                   AsyncMock(return_value={'blocks': {'n_list02': record}})), \
                patch('app.platform.site.storefront.registry.route_availability', lambda db: AsyncMock(return_value=True)):
            html = await self.render_tree(page_tree(LISTING), 'ar', cart_allow_data=True,
                                          route_kind='c', route_item=str(uuid.uuid4()))
        self.assertEqual(re.findall(r'<meta name="description" content="([^"]*)">', html),
                         ['لابتوبات: HP 15 وMSI Modern 15.'])

    async def test_the_track_page(self):
        html = await self.render_tree(page_tree(node('n_trk001', 'maintenance_track')), 'ar')
        self.assertEqual(re.findall(r'<meta name="description" content="([^"]*)">', html),
                         [pp._FUNCTION_LINES['maintenance_track'][0]])


if __name__ == '__main__':
    unittest.main()
