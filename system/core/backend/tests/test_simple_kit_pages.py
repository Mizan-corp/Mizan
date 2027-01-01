"""The "store from data" kit's pages (ADR-017 D2.1-D2.3).

Every page the kit writes is built from shapes the backend already validates, in exactly the
site's languages, with deterministic node ids. These tests run each role in each language set
through the same validators a page save uses (check_tree, check_bound_tree with Inventory and
Help Desk active), check the plans have exactly the keys the card and repeat validators accept,
and pin that two builds are byte-identical.
"""
import copy
import json
import os
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models  # noqa: E402

load_all_models()
from app.framework import manifest  # noqa: E402
from app.platform.site import service  # noqa: E402
from app.platform.site.simple import kit  # noqa: E402
from app.platform.site.simple.site_kit import site_kit  # noqa: E402
from app.platform.site.storefront.card_runtime import len_nodes  # noqa: E402
from app.platform.tenancy.context import current_tenant_id  # noqa: E402

CAT_A = 'd4e297df-65df-7b46-c867-f75291939f82'
CAT_B = 'e5f3a8e0-76e0-4c57-9978-a86302a4a093'
LANGUAGE_SETS = (['ar'], ['en'], ['ar', 'en'])


def answers(languages=('ar', 'en'), **over):
    value = {'name': {'ar': 'وريا', 'en': 'Wirya'}, 'whatsapp': '01067790350',
             'logo': {'kind': 'name', 'style': 'cairo'},
             'colors': {'primary': '#B3412A', 'dark': '#2B1712', 'background': '#FBEDE8', 'card': '#FFFFFF',
                        'foreground': '#1A1A1A'},
             'languages': list(languages), 'activity': 'retail',
             'sells': {'products': True, 'services': True, 'track': True, 'accounts': True}}
    value.update(over)
    return value


FACTS = {'has_inventory': True, 'has_helpdesk': True, 'has_tracking': True,
         'categories': [{'id': CAT_A, 'name': 'لابتوبات'}, {'id': CAT_B, 'name': 'شاشات'}]}


def nodes(tree):
    yield tree
    for child in tree.get('children', []):
        yield from nodes(child)


def build(languages=('ar', 'en'), facts=FACTS, **over):
    pages, warnings = kit.build_pages(answers(languages, **over), site_kit('retail'), facts)
    return {p['role']: p for p in pages}, warnings


class EveryRoleValidates(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.token = current_tenant_id.set(uuid.uuid4())

    def tearDown(self):
        current_tenant_id.reset(self.token)

    async def test_each_role_in_each_language_set_passes_the_page_validators(self):
        for languages in LANGUAGE_SETS:
            pages, warnings = build(languages)
            self.assertEqual(list(pages), list(kit.ROLES))
            self.assertEqual(warnings, [])
            with patch('app.framework.activation.get_active_modules', AsyncMock(return_value=['inventory', 'helpdesk'])):
                for role, page in pages.items():
                    with self.subTest(languages=languages, role=role):
                        service.check_slug(page['slug'])
                        self.assertEqual(service.check_titles(page['titles']), page['titles'])
                        self.assertEqual(set(page['titles']), set(languages))
                        self.assertEqual(manifest.page_problems(page['tree'], tuple(languages)), [])
                        await service.check_bound_tree(AsyncMock(), page['tree'])

    def test_every_string_is_written_in_exactly_the_site_languages(self):
        for languages in LANGUAGE_SETS:
            pages, _ = build(languages)
            for role, page in pages.items():
                for node in nodes(page['tree']):
                    if node['content']:
                        with self.subTest(languages=languages, role=role, node=node['id']):
                            self.assertEqual(set(node['content']), set(languages))
                    for key in ('card', 'repeat', 'bindings'):
                        if key in node:
                            self.assertEqual(set(node[key]['content']), set(languages))

    def test_the_english_page_shows_the_arabic_name_when_no_english_one_was_given(self):
        pages, _ = build(name={'ar': 'وريا'})
        hero = pages['home']['tree']['children'][0]['children'][0]['children'][0]
        self.assertEqual(hero['type'], 'shop_hero')
        self.assertEqual((hero['content']['ar']['title'], hero['content']['en']['title']), ('وريا', 'وريا'))

    def test_nothing_points_off_the_site(self):
        for role, page in build()[0].items():
            with self.subTest(role=role):
                self.assertEqual(service.synthetic_scope_violations(page['tree'], 'shop.example.com', include_bound=False), [])
                self.assertNotIn('tel:', json.dumps(page['tree']))


class DataShapes(unittest.TestCase):
    def test_the_shop_blocks_carry_the_settings_the_manifest_accepts(self):
        # Kit v3 (ADR-020 P2-D6): the shop's pages are drawn by the shop blocks, not card plans.
        pages, _ = build()
        blocks = {role: {n['type']: n for n in nodes(page['tree'])} for role, page in pages.items()}
        self.assertFalse(any('card' in n or 'repeat' in n for page in pages.values() for n in nodes(page['tree'])))
        shop = blocks['shop']['product_listing']
        self.assertEqual(shop['settings']['desktop'], {'per_page': '12', 'filters': True})
        self.assertEqual({v['empty_message'] for v in shop['content'].values()},
                         {'مفيش منتجات معروضة دلوقتي.', 'No products are listed right now.'})
        self.assertEqual(blocks['category']['product_listing']['settings']['desktop'],
                         {'per_page': '12', 'filters': True, 'scope': 'route'})
        self.assertEqual(blocks['product']['product_detail']['settings']['desktop'], {'related': True, 'whatsapp': True})
        self.assertEqual(blocks['home']['product_rail']['settings']['desktop'], {'source': 'new', 'limit': 8})
        self.assertEqual(blocks['home']['category_tiles']['settings']['desktop'], {'limit': kit.HOME_CATEGORY_TILES})
        hero = blocks['home']['shop_hero']['content']['ar']
        self.assertEqual((hero['primary_href'], hero['secondary_href'], hero['secondary_label']), ('/shop', '/track', 'تتبع جهازك'))

    def test_a_shop_nobody_follows_a_device_at_offers_whatsapp_beside_the_shop(self):
        home = build(sells={'products': True, 'services': True, 'track': False, 'accounts': False})[0]['home']
        hero = next(n for n in nodes(home['tree']) if n['type'] == 'shop_hero')['content']['ar']
        self.assertEqual((hero['primary_href'], hero['secondary_href']), ('/shop', 'https://wa.me/201067790350'))

    def test_the_product_page_reads_the_route_record(self):
        refs = service.route_references(build()[0]['product']['tree'])
        self.assertEqual(refs, {'p': {('inventory', 'products')}, 'c': set()})
        refs = service.route_references(build()[0]['category']['tree'])
        self.assertEqual(refs, {'p': set(), 'c': {('inventory', 'category_products')}})
        # The shop page is no template: opened at its own address it lists the catalogue.
        self.assertEqual(service.route_references(build()[0]['shop']['tree']), {'p': set(), 'c': set()})
        self.assertNotIn('add_to_cart', [n['type'] for n in nodes(build()[0]['product']['tree'])])

    def test_card_bounds_and_node_count_after_expansion_hold(self):
        for role, page in build()[0].items():
            fixed = sum(plan['limit'] for n in nodes(page['tree']) if 'card' in n
                        for plan in [n['card']['content']['ar']] if 'limit' in plan)
            sections = sum(1 for n in nodes(page['tree']) if 'card' in n)
            self.assertLessEqual(sections, 4)
            self.assertLessEqual(fixed, 12)
            # Each card expands to its column, three fields and the two entries projection adds.
            self.assertLess(len_nodes(page['tree']) + 24 * 6, manifest.PAGE_MAX_NODES, role)
            self.assertFalse(any('card' in n for n in nodes(page['tree'])) and any('repeat' in n for n in nodes(page['tree'])))

    def test_the_home_page_leads_to_the_shop_and_contact(self):
        home = build()[0]['home']['tree']
        tiles = [n for n in nodes(home) if n['type'] == 'category_tiles']
        self.assertEqual(len(tiles), 1)
        self.assertEqual(tiles[0]['content']['ar']['more_href'], '/shop')
        hrefs = [n['content']['ar']['href'] for n in nodes(home) if n['type'] == 'button']
        self.assertIn('/contact', hrefs)
        # No categories: no tiles.
        home = build(facts={**FACTS, 'categories': []})[0]['home']['tree']
        self.assertEqual([n for n in nodes(home) if n['type'] == 'category_tiles'], [])


class WhatIsBuilt(unittest.TestCase):
    def test_roles_follow_what_the_shop_sells_and_which_modules_are_on(self):
        roles = list(build(sells={'products': False, 'services': False, 'track': False, 'accounts': False})[0])
        self.assertEqual(roles, ['home', 'contact', 'policies'])
        pages, warnings = build(facts={'has_inventory': False, 'has_helpdesk': False, 'has_tracking': False, 'categories': []})
        self.assertEqual(list(pages), ['home', 'contact', 'account', 'policies'])  # nothing to track: no page
        self.assertEqual(warnings, ['inventory_inactive', 'helpdesk_inactive', 'tracking_inactive'])
        pages, warnings = build(facts={**FACTS, 'categories': []})
        self.assertNotIn('category', pages)
        self.assertEqual(warnings, ['no_categories'])

    def test_a_shop_without_products_sends_the_banner_to_its_services(self):
        pages, _ = build(sells={'products': False, 'services': True, 'track': False, 'accounts': False})
        hero = pages['home']['tree']['children'][0]['children'][0]['children'][0]
        self.assertEqual(hero['content']['ar']['primary_href'], '/services')
        self.assertFalse(any(n['type'] in ('product_rail', 'category_tiles') for n in nodes(pages['home']['tree'])))

    def test_healthcare_names_its_services_page_for_appointments(self):
        pages, _ = kit.build_pages(answers(activity='healthcare',
                                           sells={'products': False, 'services': True, 'track': False, 'accounts': False}),
                                   site_kit('healthcare'), FACTS)
        services = {p['role']: p for p in pages}['services']
        self.assertEqual(services['titles'], {'ar': 'الخدمات وطلب ميعاد', 'en': 'Services and appointments'})

    def test_an_unknown_activity_falls_back_to_general(self):
        self.assertEqual(site_kit('restaurant')['activity'], 'general')
        self.assertEqual(site_kit('../etc')['activity'], 'general')
        self.assertEqual(site_kit(None)['activity'], 'general')


    def test_a_site_with_a_cart_says_how_long_a_cart_is_kept(self):
        # #521: the privacy text the site shows states the carts' retention, once, in each language.
        def privacy(pages, lang):  # the last of the four policies' texts
            return [n for n in nodes(pages['policies']['tree']) if n['type'] == 'text'][-1]['content'][lang]['html']
        pages, _ = build()
        ar, en = privacy(pages, 'ar'), privacy(pages, 'en')
        self.assertIn('السلة اللي ما كمّلتش بيها طلب بنمسحها بعد 30 يوم من آخر تعديل عليها، '
                      'أو بعد 90 يوم لو مسجّل دخولك.', ar)
        self.assertIn('A cart you leave without ordering is deleted 30 days after its last change, '
                      'or 90 days if you are signed in.', en)
        self.assertEqual(ar.count('السلة'), 1)
        # No accounts: the guest's days alone.
        pages, _ = build(sells={'products': True, 'services': False, 'track': False, 'accounts': False})
        self.assertIn('deleted 30 days after its last change.', privacy(pages, 'en'))
        self.assertNotIn('90', privacy(pages, 'en'))
        # No cart: no line about carts.
        pages, _ = build(sells={'products': False, 'services': True, 'track': False, 'accounts': True})
        self.assertNotIn('cart', privacy(pages, 'en').lower())
        self.assertNotIn('السلة', privacy(pages, 'ar'))


class Determinism(unittest.TestCase):
    def test_two_builds_are_byte_identical(self):
        first = json.dumps(kit.build_pages(answers(), site_kit('retail'), FACTS), ensure_ascii=False)
        second = json.dumps(kit.build_pages(answers(), site_kit('retail'), copy.deepcopy(FACTS)), ensure_ascii=False)
        self.assertEqual(first, second)
        settings = [json.dumps(kit.build_settings(answers(), site_kit('retail'), list(kit.ROLES), FACTS)) for _ in range(2)]
        self.assertEqual(settings[0], settings[1])

    def test_node_ids_follow_the_contract(self):
        import hashlib
        self.assertEqual(kit.node_id('shop', 'list/card'),
                         'n_' + hashlib.sha256(b'simple-v1|shop|list/card').hexdigest()[:16])
        for page in build()[0].values():
            for node in nodes(page['tree']):
                self.assertRegex(node['id'], r'^n_[0-9a-f]{16}$')

    def test_ids_of_a_section_do_not_move_when_another_section_is_added(self):
        without = build(sells={'products': True, 'services': False, 'track': False, 'accounts': False})[0]['home']['tree']
        with_services = build()[0]['home']['tree']
        ids = {n['id'] for n in nodes(without)}
        self.assertTrue(ids <= {n['id'] for n in nodes(with_services)})


class Settings(unittest.TestCase):
    def setUp(self):
        self.token = current_tenant_id.set(uuid.uuid4())

    def tearDown(self):
        current_tenant_id.reset(self.token)

    def value(self, **over):
        roles = [p['role'] for p in kit.build_pages(answers(**over), site_kit('retail'), FACTS)[0]]
        return kit.build_settings(answers(**over), site_kit('retail'), roles, FACTS)

    def test_settings_pass_check_settings_unchanged(self):
        for languages in LANGUAGE_SETS:
            for logo in ({'kind': 'name', 'style': 'exo'}, {'kind': 'none'},
                         {'kind': 'upload', 'url': '/uploads/t/x/logo.png'}):
                value = self.value(languages=languages, logo=logo)
                with self.subTest(languages=languages, logo=logo['kind']):
                    self.assertEqual(service.check_settings(value), value)

    def test_colours_fill_all_eight_tokens_with_readable_foregrounds(self):
        light = self.value()['colors']['light']
        self.assertEqual(set(light), service.COLOR_TOKENS)
        self.assertEqual(light['primary-foreground'], '#FFFFFF')
        yellow = self.value(colors={'primary': '#F2C200', 'dark': '#111111', 'background': '#FFF6CC',
                                    'card': '#FFFFFF', 'foreground': '#111111'})['colors']['light']
        self.assertEqual(yellow['primary-foreground'], '#111111')
        self.assertEqual(yellow['dark-foreground'], '#FFFFFF')

    def test_header_and_footer(self):
        value = self.value()
        header, footer = value['header'], value['footer']
        self.assertEqual(header['brand'], 'وريا')
        self.assertEqual([link['href'] for link in header['links']], ['/', '/shop', '/services', '/contact'])
        self.assertEqual(header['links'][1]['labels'], {'ar': 'المتجر', 'en': 'Shop'})
        # ADR-020: WhatsApp first (the icon the storefront header keeps on a phone).
        self.assertEqual([i['icon'] for i in header['icons']], ['whatsapp', 'user', 'cart'])
        self.assertEqual(header['icons'][0]['href'], 'https://wa.me/201067790350')
        self.assertEqual(header['bar_links'], [{'label': 'لابتوبات', 'href': '/category/c/' + CAT_A},
                                               {'label': 'شاشات', 'href': '/category/c/' + CAT_B}])
        self.assertEqual((header['layout'], header['sticky']), ('inline', True))
        self.assertEqual(value['typography'], {'family': 'plex-arabic', 'display': 'cairo'})
        self.assertEqual([link['href'] for link in footer['links']], ['/policies', '/contact', '/track'])
        self.assertEqual(footer['socials'][0]['href'], 'https://wa.me/201067790350')
        self.assertFalse(value['follow_workspace'])
        # The storefront chrome (ADR-020): opted in, search on /shop, dark header and footer.
        self.assertEqual(value['storefront']['version'], 1)
        self.assertEqual((header['search_enabled'], header['search_target']), (True, '/shop'))
        self.assertEqual(header['search_placeholder_labels'], {'ar': 'ابحث في المتجر', 'en': 'Search the shop'})
        self.assertEqual((header['surface'], footer['surface']), ('dark', 'dark'))
        self.assertTrue(all(len(text) <= 120 for line in footer['lines'] for text in line.values()))

    def test_an_english_only_site_and_no_whatsapp(self):
        value = self.value(languages=['en'], whatsapp=None, logo={'kind': 'upload', 'url': '/uploads/t/x/logo.png'})
        self.assertEqual(value['typography'], {'family': 'sans-serif'})
        self.assertEqual(value['header']['brand'], 'Wirya')
        self.assertEqual(value['header']['logo'], '/uploads/t/x/logo.png')
        self.assertNotIn('whatsapp', [i['icon'] for i in value['header']['icons']])
        self.assertNotIn('socials', value['footer'])
        self.assertEqual(value['header']['links'][0]['labels'], {'en': 'Home'})

    def test_whatsapp_digits(self):
        self.assertEqual(kit.whatsapp_digits('01067790350'), '201067790350')
        self.assertEqual(kit.whatsapp_digits('+20 106 779 0350'), '201067790350')
        self.assertEqual(kit.whatsapp_digits('00201067790350'), '201067790350')
        self.assertIsNone(kit.whatsapp_digits(None))


if __name__ == '__main__':
    unittest.main()
