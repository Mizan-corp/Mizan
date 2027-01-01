"""The Simple Studio's one-button publish and its checklist (ADR-017 D5, Phase 2).

What a press would publish (survey), the order it publishes in, the plain checklist, and the
press itself over a mocked session: the connected-data approval happens as part of publishing
(approve first for a live page about to read new data, never a "refused, then approve" round
trip), archived and private pages are never made public, the home page is marked when there is
none, everything is one transaction with one commit, a refusal anywhere rolls every page back
and names the page, and a second press publishes nothing. The real-SQL version of the press
is test_simple_publish_pg.py.
"""
import json
import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models  # noqa: E402

load_all_models()
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db.base import get_db  # noqa: E402
from app.dependencies import get_current_user  # noqa: E402
from app.platform.site import service as site_service  # noqa: E402
from app.platform.site.simple import publish as pub  # noqa: E402
from app.platform.site.simple import sections  # noqa: E402
from app.platform.site.simple import service as simple  # noqa: E402
from app.platform.site.simple.schemas import PublishIn  # noqa: E402
from app.platform.tenancy.context import current_tenant_id  # noqa: E402

TENANT = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
USER = SimpleNamespace(id=uuid.UUID('0f0f0f0f-0000-4000-8000-000000000001'), full_name='Owner',
                       effective_permissions=frozenset({'site.design'}))
HOST, SLUG = 'wirya-c.shop.test', 'wirya'
AUDIENCE = site_service.AUDIENCE_POLICY_CONNECTED

STATIC = {'id': 'n_static1', 'type': 'section', 'children': [
    {'id': 'n_static2', 'type': 'heading', 'content': {'ar': {'text': 'تواصل'}, 'en': {'text': 'Contact'}}}]}


def bound(*hrefs):
    """A page with a card section (reads inventory.products) and links to `hrefs`."""
    kids = [{'id': f'n_link{i:04d}', 'type': 'button',
             'content': {'ar': {'label': 'اذهب', 'href': h}, 'en': {'label': 'Go', 'href': h}}}
            for i, h in enumerate(hrefs)]
    return {'id': 'n_shop0001', 'type': 'section', 'children': [
        {'id': 'n_cols0001', 'type': 'columns', 'children': [
            {'id': 'n_card0001', 'type': 'column',
             'card': {'content': {'ar': {'module': 'inventory', 'source': 'products', 'mode': 'list', 'per_page': 12}}},
             'children': []}]}, *kids]}


def starter(kind, **options):
    """A section as «ضيف قسم» builds it, with our example words."""
    return sections.build(kind, options, {'languages': ['ar', 'en']})


def page(slug, tree=None, *, status='draft', published=None, titles=None, is_home=False, ptitles=None):
    t = titles or {'ar': slug, 'en': slug}
    return SimpleNamespace(id=uuid.uuid4(), slug=slug, status=status, titles=t,
                           published_titles=ptitles if ptitles is not None else (dict(t) if published is not None else None),
                           draft_tree=tree if tree is not None else STATIC, published_tree=published,
                           is_home=is_home, updated_at=None)


def live(slug, tree=None, **kw):
    tree = tree if tree is not None else STATIC
    return page(slug, tree, status='published', published=tree, **kw)


def act(enabled=True, connected=False, sources=()):
    return SimpleNamespace(enabled=enabled, allow_connected_data=connected, approved_sources=list(sources))


def snapshot(pages, *, marks=None, answers=None, modules=('inventory',), settings=None, live=False):
    record = None
    if marks is not None:
        record = {'schema': simple.RECORD_SCHEMA, 'pages': {str(p.id): {'role': r, 'hash': 'x'} for p, r in marks},
                  'answers': answers}
    return simple.Snapshot(
        tenant_slug=SLUG, enabled=True, record_row=None, record=record, pages=list(pages), settings_row=None,
        settings_value=dict(settings or {}), live=live, modules=frozenset(modules), activity='retail',
        store_name='وريا', store_phone='01067790350', workspace_logo='', category_count=2)


ANSWERS = {'languages': ['ar', 'en'], 'whatsapp': '01067790350',
           'sells': {'products': True, 'services': False, 'track': False, 'accounts': False}}


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.token = current_tenant_id.set(TENANT)

    def tearDown(self):
        current_tenant_id.reset(self.token)


class Survey(Base):
    def test_what_a_press_would_publish(self):
        new = page('shop', bound())
        changed = live('contact')
        changed.draft_tree = {**STATIC, 'children': []}
        renamed = live('policies', titles={'ar': 'السياسات الجديدة', 'en': 'Policies'},
                       ptitles={'ar': 'السياسات', 'en': 'Policies'})
        quiet = live('about')
        unlisted = live('faq')
        archived = page('old', status='archived')
        private = live('secret')
        private.draft_tree = {**STATIC, 'children': []}
        hidden = live('hidden')
        snap = snapshot([new, changed, renamed, quiet, unlisted, archived, private, hidden])
        acts = {'contact': act(), 'policies': act(), 'about': act(), 'secret': act(enabled=False),
                'hidden': act(enabled=False)}
        sv = pub.survey(snap, HOST, SLUG, acts)
        reasons = {e.page.slug: (e.reason, e.private) for e in sv.pending}
        self.assertEqual(reasons, {'shop': ('new', False), 'contact': ('changed', False),
                                   'policies': ('changed', False), 'faq': ('not_public', False),
                                   'secret': ('changed', True)})
        self.assertEqual([s['reason'] for s in sv.skipped], ['archived'])
        self.assertNotIn('secret', {p.slug for p, _ in sv.live_pages})
        self.assertNotIn('hidden', {p.slug for p, _ in sv.live_pages})

    def test_without_a_public_host_only_changes_are_pending(self):
        sv = pub.survey(snapshot([live('about'), page('shop')]), '', None, {})
        self.assertEqual([e.page.slug for e in sv.pending], ['shop'])

    def test_a_live_page_on_a_synthetic_activation_that_reads_data_needs_approval(self):
        shop = live('shop', bound())
        sv = pub.survey(snapshot([shop]), HOST, SLUG, {'shop': act(connected=False)})
        self.assertEqual([(e.page.slug, e.reason) for e in sv.pending], [('shop', 'needs_approval')])
        sv = pub.survey(snapshot([shop]), HOST, SLUG, {'shop': act(connected=True, sources=['inventory.products'])})
        self.assertEqual(sv.pending, [])

    def test_a_kit_page_for_something_no_longer_sold_is_not_published(self):
        services = page('services')
        shop = page('shop', bound())
        snap = snapshot([services, shop], marks=[(services, 'services'), (shop, 'shop')], answers=ANSWERS)
        sv = pub.survey(snap, HOST, SLUG, {})
        self.assertEqual([e.page.slug for e in sv.pending], ['shop'])
        self.assertEqual([(s['page'].slug, s['reason']) for s in sv.skipped], [('services', 'not_wanted')])
        # Once it was published it is the owner's live page and is kept up to date.
        services.published_tree = STATIC
        services.status = 'published'
        services.draft_tree = {**STATIC, 'children': []}
        sv = pub.survey(snap, HOST, SLUG, {'services': act()})
        self.assertIn('services', [e.page.slug for e in sv.pending])

    def test_the_home_page_is_marked_only_when_there_is_none(self):
        home, other = page('home'), page('shop', bound())
        snap = snapshot([other, home], marks=[(home, 'home'), (other, 'shop')], answers=ANSWERS)
        self.assertIs(pub.survey(snap, HOST, SLUG, {}).home, home)
        current = live('start', is_home=True)
        snap = snapshot([other, home, current], marks=[(home, 'home'), (other, 'shop')], answers=ANSWERS)
        self.assertIsNone(pub.survey(snap, HOST, SLUG, {}).home)

    def test_an_owner_page_called_home_is_the_home_without_a_kit(self):
        home = page('home')
        self.assertIs(pub.survey(snapshot([page('shop'), home]), HOST, SLUG, {}).home, home)

    def test_an_archived_home_is_never_marked(self):
        home = page('home', status='archived')
        self.assertIsNone(pub.survey(snapshot([page('shop'), home]), HOST, SLUG, {}).home)


class Order(Base):
    def test_product_and_category_first_linked_pages_next_home_last(self):
        home, shop, product, category = page('home', bound('/shop', '/category/c/1')), page('shop', bound('/contact')), \
            page('product', bound()), page('category', bound())
        contact, policies = page('contact'), page('policies')
        snap = snapshot([home, policies, shop, contact, category, product],
                        marks=[(home, 'home'), (shop, 'shop'), (product, 'product'), (category, 'category'),
                               (contact, 'contact'), (policies, 'policies')], answers=ANSWERS)
        sv = pub.survey(snap, HOST, SLUG, {})
        order = [e.page.slug for e in pub.link_order(sv.pending)]
        self.assertEqual(order[:2], ['product', 'category'])
        self.assertEqual(order[-1], 'home')
        self.assertLess(order.index('shop'), order.index('policies'))
        self.assertLess(order.index('contact'), order.index('policies'))

    def test_owner_pages_by_slug_follow_the_same_rule(self):
        pages = [page('home'), page('about'), page('product', bound())]
        sv = pub.survey(snapshot(pages), HOST, SLUG, {})
        self.assertEqual([e.page.slug for e in pub.link_order(sv.pending)], ['product', 'about', 'home'])


class Links(unittest.TestCase):
    def test_route_addresses_are_served_by_their_page(self):
        targets = ['/product/hp-15', '/category/c/9', '/shop?lang=en', '/contact#form', '/', '/nowhere', '/shop/']
        self.assertEqual(pub.dead_links(targets, {'product', 'category', 'shop', 'contact'}, True), 1)
        self.assertEqual(pub.dead_links(targets, {'shop', 'contact'}, False), 4)

    def test_header_and_footer_links_count(self):
        settings = {'header': {'links': [{'href': '/shop'}, {'href': 'https://wa.me/1'}],
                               'bar_links': [{'href': '/category/c/1'}]},
                    'footer': {'links': [{'href': '/policies'}], 'groups': [{'links': [{'href': '/x'}]}]}}
        self.assertEqual(pub.internal_targets(None, settings), ['/shop', '/category/c/1', '/policies', '/x'])

    def test_one_element_with_a_link_in_two_languages_is_one_link(self):
        tree = {'id': 'n_1', 'type': 'button', 'content': {'ar': {'href': '/shop'}, 'en': {'href': '/shop'}}}
        self.assertEqual(pub.internal_targets(tree, None), ['/shop'])


class Translation(unittest.TestCase):
    def test_counts_mirror_the_studio(self):
        tree = {'id': 'n_r', 'type': 'section', 'children': [
            {'id': 'n_a', 'type': 'heading', 'content': {'ar': {'text': 'عروض'}}},
            {'id': 'n_b', 'type': 'heading', 'content': {'ar': {'text': 'عن المحل'}, 'en': {'text': 'About'}}},
            {'id': 'n_c', 'type': 'text', 'content': {'en': {'html': '<p>Only English</p>'}}},
            {'id': 'n_d', 'type': 'heading', 'content': {}},
            # Filled from data in both languages: not a gap.
            {'id': 'n_e', 'type': 'heading', 'content': {'ar': {'text': 'اسم'}},
             'bindings': {'content': {'ar': {}, 'en': {}}}},
            # An interactive block's untouched preset title: not a gap.
            {'id': 'n_f', 'type': 'services_catalog', 'content': {'ar': {'title': 'خدماتنا'}}},
            # The owner's own title in one language: a gap.
            {'id': 'n_g', 'type': 'services_catalog', 'content': {'ar': {'title': 'خدمات الصيانة'}}},
            # A card's targets are filled from each product in every language.
            {'id': 'n_h', 'type': 'column', 'card': {'content': {'ar': {'targets': {'name': 'n_i'}}}}, 'children': [
                {'id': 'n_i', 'type': 'heading', 'content': {'ar': {'text': 'منتج'}}}]},
        ]}
        self.assertEqual(pub.missing_copy_counts(tree, ['ar', 'en']), {'ar': 1, 'en': 2})


class Checklist(Base):
    async def items(self, pages, *, settings=None, answers=ANSWERS, marks=None, products=None, modules=('inventory',)):
        snap = snapshot(pages, marks=marks or [], answers=answers, settings=settings, modules=modules)
        sv = pub.survey(snap, HOST, SLUG, {})
        with patch.object(pub, '_products_item', AsyncMock(return_value=products or [
                {'id': 'products', 'level': 'must', 'ok': True, 'count': 6, 'fix': pub.ERP_PRODUCTS}])):
            return {i['id']: i for i in await pub.checklist(MagicMock(), snap, sv)}

    async def test_a_full_shop(self):
        pages = [page('home', bound('/shop', '/category/c/1')), page('shop', bound()), page('product', bound()),
                 page('category', bound()), page('contact')]
        items = await self.items(pages)
        self.assertEqual(list(items), ['products', 'translation', 'phone', 'pages', 'links', 'menu', 'google'])
        self.assertTrue(all(i['ok'] for i in items.values()), items)
        self.assertEqual(items['phone']['wa'], '201067790350')
        self.assertEqual(items['pages']['count'], 5)

    async def test_no_product_page_blocks_and_says_which(self):
        items = await self.items([page('home', bound('/shop')), page('shop', bound())])
        self.assertEqual((items['pages']['level'], items['pages']['ok'], items['pages']['missing']),
                         ('must', False, ['product']))
        self.assertEqual(items['pages']['fix'], pub.SIMPLE_REBUILD)

    async def test_a_category_link_needs_the_category_page(self):
        items = await self.items([page('home', bound('/category/c/1')), page('product', bound())])
        self.assertEqual(items['pages']['missing'], ['category'])
        self.assertEqual(items['links']['count'], 1)

    async def test_untranslated_text_never_blocks_and_points_at_the_page(self):
        home = page('home', {'id': 'n_r', 'type': 'section', 'children': [
            {'id': 'n_a', 'type': 'heading', 'content': {'ar': {'text': 'عروض'}}},
            {'id': 'n_b', 'type': 'heading', 'content': {'ar': {'text': 'جديد'}}}]}, titles={'ar': 'الرئيسية'})
        items = await self.items([home, page('product', bound())])
        tr = items['translation']
        self.assertEqual((tr['level'], tr['ok'], tr['count'], tr['count_ar']), ('can_wait', False, 3, 0))
        self.assertEqual(tr['fix'], {'kind': 'simple', 'screen': 'translate'})

    async def test_an_arabic_only_site_has_no_translation_item(self):
        items = await self.items([page('home', titles={'ar': 'x'})], answers={**ANSWERS, 'languages': ['ar']})
        self.assertNotIn('translation', items)

    async def test_no_number_is_a_warning(self):
        snap_answers = {**ANSWERS, 'whatsapp': None}
        with patch.object(pub, '_phone', lambda snap: ''):
            items = await self.items([page('home')], answers=snap_answers)
        self.assertEqual((items['phone']['ok'], items['phone']['level']), (False, 'can_wait'))

    async def test_a_section_with_our_example_words_is_named(self):
        home = page('home', {'id': 'n_root', 'type': 'root', 'children': starter('banner', background='dark', link='/shop')})
        about = page('about', {'id': 'n_root', 'type': 'root', 'children': [*starter('reviews', count=2), *starter('faq', count=4)]})
        items = await self.items([home, about, page('product', bound())])
        item = items['sample_text']
        self.assertEqual((item['level'], item['ok'], item['count']), ('can_wait', False, 2))
        self.assertEqual([t['ar'] for t in item['titles']], ['عروض الأسبوع', 'أسئلة بتتسأل كتير'])
        said = items['reviews']  # a customer's place holds a customer's words, or nothing goes out
        self.assertEqual((said['level'], said['ok'], [t['ar'] for t in said['titles']]), ('must', False, ['قالوا عننا']))
        self.assertEqual(said['fix'], {'kind': 'simple', 'screen': 'edit', 'page_id': str(about.id)})
        out = live('about', about.draft_tree)
        self.assertEqual((await self.items([home, out, page('product', bound())]))['reviews']['level'], 'can_wait')
        self.assertEqual(item['fix'], {'kind': 'simple', 'screen': 'edit', 'page_id': str(home.id)})

    async def test_a_section_in_the_shops_own_words_is_not(self):
        built = json.dumps(starter('faq', count=4), ensure_ascii=False)
        for i in range(1, 5):
            for words in sections.STARTER[f'faq_a{i}']:
                built = built.replace(words, 'كلام المحل')
        home = page('home', {'id': 'n_root', 'type': 'root', 'children': json.loads(built)})
        self.assertNotIn('sample_text', await self.items([home, page('product', bound())]))

    async def test_a_link_off_the_site_is_red_before_the_press(self):
        about = page('about', {'id': 'n_ab01', 'type': 'section', 'children': [
            {'id': 'n_ab02', 'type': 'button', 'content': {'ar': {'label': 'x', 'href': 'https://elsewhere.example/'},
                                                          'en': {'label': 'x', 'href': 'https://elsewhere.example/'}}}]},
                     titles={'ar': 'من إحنا', 'en': 'About'})
        items = await self.items([page('home'), about])
        self.assertEqual({k: items['offsite'][k] for k in ('level', 'ok', 'count', 'page')},
                         {'level': 'must', 'ok': False, 'count': 1, 'page': 'من إحنا'})
        self.assertEqual(items['offsite']['fix'], {'kind': 'advanced', 'page_id': str(about.id)})
        items = await self.items([page('home')])
        self.assertNotIn('offsite', items)

    async def test_services_need_offerings_and_the_catalogue(self):
        services = page('services', {'id': 'n_s', 'type': 'section', 'children': [
            {'id': 'n_t', 'type': 'services_catalog', 'content': {}}]})
        items = await self.items([page('home'), services], modules=('helpdesk',))
        self.assertEqual((items['services']['level'], items['services']['ok']), ('must', False))
        self.assertNotIn('products', items)

    def test_the_owner_can_leave_his_services_off_the_site_and_publish(self):
        owner = SimpleNamespace(effective_permissions=frozenset(('helpdesk:manage', 'settings')))
        for catalogue, services, fix in ((True, 2, 'services'), (True, 0, '/helpdesk'), (False, 2, '/settings/services')):
            snap = snapshot([page('home')], modules=('helpdesk',))
            snap.helpdesk_catalog_on, snap.offerings = catalogue, [uuid.uuid4() for _ in range(services)]
            item = pub._services_item(snap, owner)
            self.assertEqual((item['level'], item['ok'], item['may_hide']), ('must', False, True))
            snap.services_off = True
            item = pub._services_item(snap, owner)
            self.assertEqual((item['level'], item['ok'], item['off'], item['in_menu']), ('can_wait', True, True, False))
            self.assertIn(fix, item['fix'].values(), 'he can still change his mind')
            snap.settings_value = {'header': {'links': [{'label': 'الخدمات', 'href': '/services'}]}}
            self.assertTrue(pub._services_item(snap, owner)['in_menu'])
        # Once some show, what he said before no longer counts.
        snap.helpdesk_catalog_on, on = True, uuid.uuid4()
        snap.offerings = [on]
        snap.h_row = SimpleNamespace(value=json.dumps({'schema': 'mizan.helpdesk-website-services.experimental.v1', 'offerings': [str(on)],
                                                       'show_description': True, 'show_starting_price': True}))
        self.assertNotIn('off', pub._services_item(snap, owner))

    async def test_prices_and_photos_are_spoken_of_only_with_a_product_on_the_site(self):
        from app.activities.general.modules.inventory.storefront import cards, simple as switches
        gone = str(uuid.uuid4())
        records = SimpleNamespace(publication={'products': [gone]}, recorded_schema=next(iter(cards.LINKED)),
                                  policy={'products': [], 'show_price': True, 'show_image': True, 'currency': 'EGP'})
        with patch.object(switches, 'load_records', AsyncMock(return_value=records)), \
             patch.object(switches, 'active_filing', AsyncMock(return_value={})):
            items = await pub._products_item(AsyncMock(), snapshot([page('home')]))
        self.assertEqual([(i['id'], i['reason']) for i in items], [('products', 'none_on_site')])

    def test_services_stop_the_publish_only_where_this_user_can_answer(self):
        agreed = SimpleNamespace(value=json.dumps({'schema': 'mizan.helpdesk-website-services.experimental.v1', 'offerings': [],
                                                   'show_description': True, 'show_starting_price': True}))
        owner, designer = (SimpleNamespace(effective_permissions=frozenset(p)) for p in (('helpdesk:manage', 'settings'), ('site.design',)))

        def line(user, *, modules=('helpdesk',), catalogue=True, services=1, row=None):
            snap = snapshot([page('home')], modules=modules)
            snap.helpdesk_catalog_on, snap.offerings, snap.h_row = catalogue, [uuid.uuid4() for _ in range(services)], row
            item = pub._services_item(snap, user)
            return item['level'], (item['fix'] or {}).get('path') or (item['fix'] or {}).get('action'), item['agree']
        # Built without services: the same tap as for a site built before them, and it asks for his word first.
        self.assertEqual(line(owner), ('must', 'services', True))
        self.assertEqual(line(owner, row=agreed), ('must', 'services', False))
        self.assertEqual(line(owner, row=SimpleNamespace(value='{')), ('must', 'services', True))
        # Some show and some were added later: one line that stops nothing, and nothing goes there by itself.
        snap = snapshot([page('home')], modules=('helpdesk',))
        snap.helpdesk_catalog_on, snap.offerings = True, [uuid.uuid4() for _ in range(3)]
        snap.h_row = SimpleNamespace(value=json.dumps({**json.loads(agreed.value), 'offerings': [str(snap.offerings[0])]}))
        some = pub._services_item(snap, owner)
        self.assertEqual([some[k] for k in ('level', 'ok', 'count', 'left', 'agree')] + [some['fix']['action']], ['can_wait', False, 1, 2, False, 'services'])
        self.assertIsNone(pub._services_item(snap, designer)['fix'])
        self.assertEqual(line(owner, services=0)[:2], ('must', '/helpdesk'))
        self.assertEqual(line(owner, catalogue=False)[:2], ('must', '/settings/services'))
        # Someone who may not touch them, and a shop whose module is off, are told and not stopped.
        for ask in ({}, {'services': 0}, {'catalogue': False}):
            self.assertEqual(line(designer, **ask)[:2], ('can_wait', None))
        self.assertEqual(line(owner, modules=())[:2], ('can_wait', '/modules'))


class Press(Base):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.db = MagicMock()
        self.db.commit = AsyncMock(side_effect=lambda: self.calls.append(('commit',)))
        self.db.rollback = AsyncMock(side_effect=lambda: self.calls.append(('rollback',)))
        self.audit = AsyncMock(side_effect=lambda db, et, action, *a, **kw: self.calls.append(('audit', action, kw.get('changes'))))

        def rec(name):
            async def fn(db, page_id, *args, **kw):
                self.calls.append((name, self.slugs[page_id], kw.get('commit')))
                fail = self.fail.get((name, self.slugs[page_id]))
                if fail:
                    raise fail
            return fn
        self.fail = {}
        self.patches = [
            patch.object(site_service, 'publish', rec('publish')),
            patch.object(site_service, 'set_connected_data_access', rec('connected')),
            patch.object(site_service, 'set_public_access', rec('public')),
            patch.object(site_service, 'set_home_page', rec('home')),
            patch('app.platform.audit.service.log', self.audit),
            patch.object(pub, '_host_and_slug', AsyncMock(return_value=(HOST, SLUG))),
            patch.object(pub, 'publish_view', AsyncMock(return_value={'pending': [], 'checklist': []})),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        super().tearDown()

    def use(self, pages, acts=None, items=None, marks=None):
        self.slugs = {p.id: p.slug for p in pages}
        self.snap = snapshot(pages, marks=marks or [], answers=ANSWERS)
        self.more = [patch.object(pub, 'load_snapshot', AsyncMock(return_value=self.snap)),
                     patch.object(pub, '_activations', AsyncMock(return_value=acts or {})),
                     patch.object(pub, 'checklist', AsyncMock(return_value=items or []))]
        for p in self.more:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.more])
        return simple.state_token(self.snap)

    async def press(self, token, audience=AUDIENCE):
        return await pub.publish_all(self.db, PublishIn(audience_version=audience, state_token=token), USER)

    async def test_one_press_publishes_every_page_in_order_with_approval_inside(self):
        home = page('home', bound('/shop'))
        shop = live('shop', bound())
        shop.draft_tree = bound('/product/x')        # a live page that now reads more
        product = page('product', bound())
        contact = page('contact')
        about = live('about')                         # published, never made public
        old = page('old', status='archived')
        secret = live('secret')
        secret.draft_tree = {**STATIC, 'children': []}
        token = self.use([home, shop, product, contact, about, old, secret],
                         acts={'shop': act(connected=False), 'secret': act(enabled=False)},
                         marks=[(home, 'home'), (shop, 'shop'), (product, 'product'), (contact, 'contact')])
        out = await self.press(token)
        steps = [c for c in self.calls if c[0] not in ('audit', 'commit')]
        self.assertEqual(steps, [
            ('publish', 'product', False), ('connected', 'product', False),
            ('connected', 'shop', False), ('publish', 'shop', False), ('connected', 'shop', False),
            ('publish', 'contact', False), ('public', 'contact', False),
            ('public', 'about', False),
            ('publish', 'secret', False),
            ('publish', 'home', False), ('connected', 'home', False),
            ('home', 'home', False),
        ])
        self.assertNotIn('old', [c[1] for c in steps])
        self.assertEqual([c[0] for c in self.calls[-2:]], ['audit', 'commit'])
        self.assertEqual(self.calls.count(('commit',)), 1)
        self.assertEqual(out['result'], 'published')
        self.assertEqual(out['home'], {'id': str(home.id), 'slug': 'home'})
        by_slug = {r['slug']: r for r in out['pages']}
        self.assertEqual(by_slug['shop']['steps'], ['approved', 'published', 'connected'])
        self.assertEqual(by_slug['secret']['steps'], ['published', 'kept_private'])
        self.assertFalse(by_slug['secret']['public'])
        audit = next(c for c in self.calls if c[0] == 'audit')
        self.assertEqual(audit[1], 'publish')
        self.assertEqual(audit[2]['audience_version'], AUDIENCE)
        self.assertEqual(audit[2]['skipped'][0]['reason'], 'archived')

    async def test_a_refusal_rolls_every_page_back_and_names_the_page(self):
        product, shop = page('product', bound()), page('shop', bound(), titles={'ar': 'المتجر', 'en': 'Shop'})
        token = self.use([product, shop], marks=[(product, 'product'), (shop, 'shop')])
        self.fail[('connected', 'shop')] = HTTPException(
            422, 'A data source on this page is not currently exposable to the public: no consent.')
        with self.assertRaises(pub.PublishFailed) as caught:
            await self.press(token)
        err = caught.exception
        self.assertEqual(err.status, 422)
        self.assertIn('«المتجر»', err.detail)
        self.assertIn('ما نشرناش أي صفحة', err.detail)
        self.assertIn(pub.HINT_DATA, err.detail)
        self.assertEqual(err.body()['page'], {'id': str(shop.id), 'slug': 'shop'})
        names = [c[0] for c in self.calls]
        # Nothing was committed before the refusal; the rollback undid the product page too.
        self.assertLess(names.index('rollback'), names.index('commit'))
        self.assertEqual(names.count('commit'), 1)
        refused = [c for c in self.calls if c[0] == 'audit']
        self.assertEqual([c[1] for c in refused], ['publish_refused'])
        self.assertEqual(refused[0][2]['page'], {'id': str(shop.id), 'slug': 'shop'})

    async def test_an_unexpected_error_is_a_plain_500_with_nothing_published(self):
        product = page('product', bound())
        token = self.use([product])
        self.fail[('publish', 'product')] = RuntimeError('boom')
        with self.assertRaises(pub.PublishFailed) as caught:
            await self.press(token)
        self.assertEqual(caught.exception.status, 500)
        self.assertEqual(caught.exception.detail, pub.MSG_FAILED)
        self.assertEqual([c[0] for c in self.calls][:2], ['publish', 'rollback'])

    async def test_a_second_press_publishes_nothing(self):
        home = live('home', is_home=True)
        self.use([home], acts={'home': act()})
        out = await self.press('0' * 64)    # even with an old token: a double tap is not an error
        self.assertEqual(out['result'], 'nothing_to_publish')
        self.assertEqual([c for c in self.calls if c[0] != 'rollback'], [])

    async def test_a_stale_checklist_is_refused_before_anything(self):
        self.use([page('home')])
        with self.assertRaises(pub.PublishFailed) as caught:
            await self.press('0' * 64)
        self.assertEqual((caught.exception.status, caught.exception.detail), (409, simple.MSG_STALE))
        self.assertEqual([c[0] for c in self.calls], ['rollback'])

    async def test_an_old_audience_wording_is_refused(self):
        token = self.use([page('home')])
        with self.assertRaises(pub.PublishFailed) as caught:
            await self.press(token, audience='mizan.site-audience.connected-data.v0')
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(self.calls, [])

    async def test_a_must_item_blocks_with_its_name(self):
        token = self.use([page('home')], items=[
            {'id': 'products', 'level': 'must', 'ok': False}, {'id': 'translation', 'level': 'can_wait', 'ok': False}])
        with self.assertRaises(pub.PublishFailed) as caught:
            await self.press(token)
        self.assertIn('المنتجات', caught.exception.detail)
        self.assertNotIn('publish', [c[0] for c in self.calls])

    async def test_untranslated_text_never_blocks(self):
        home = page('home')
        token = self.use([home], items=[{'id': 'translation', 'level': 'can_wait', 'ok': False, 'count': 6}])
        out = await self.press(token)
        self.assertEqual(out['result'], 'published')


class Routes(unittest.TestCase):
    def setUp(self):
        from app.platform.site.simple import router as simple_router
        self.perms = {'site.design'}
        app = FastAPI()

        async def user():
            return SimpleNamespace(id=uuid.uuid4(), full_name='Owner', tenant_id=TENANT,
                                   effective_permissions=frozenset(self.perms))

        async def db():
            yield MagicMock()
        app.dependency_overrides[get_current_user] = user
        app.dependency_overrides[get_db] = db
        app.include_router(simple_router.router)
        self.client = TestClient(app)
        self.flag = patch('app.platform.site.simple_flag.simple_studio_enabled', AsyncMock(return_value=True))
        self.flag.start()

    def tearDown(self):
        self.flag.stop()

    def body(self):
        return {'audience_version': AUDIENCE, 'state_token': 'a' * 64}

    def test_publishing_needs_site_design(self):
        self.perms = {'inventory'}
        self.assertEqual(self.client.post('/site/simple/publish', json=self.body()).status_code, 403)
        self.assertEqual(self.client.get('/site/simple/publish').status_code, 403)

    def test_the_body_is_strict(self):
        r = self.client.post('/site/simple/publish', json={**self.body(), 'pages': ['x']})
        self.assertEqual(r.status_code, 422)

    def test_a_refusal_answers_with_the_owners_words_and_the_page(self):
        fail = pub.PublishFailed(422, 'مقدرناش', page={'id': 'p1', 'slug': 'shop', 'name': 'المتجر'}, reason='why')
        with patch.object(pub, 'publish_all', AsyncMock(side_effect=fail)):
            r = self.client.post('/site/simple/publish', json=self.body())
        self.assertEqual((r.status_code, r.json()), (422, {'detail': 'مقدرناش', 'page': {'id': 'p1', 'slug': 'shop'},
                                                           'reason': 'why'}))

    def test_off_while_the_flag_is_off(self):
        with patch('app.platform.site.simple_flag.simple_studio_enabled', AsyncMock(return_value=False)):
            self.assertEqual(self.client.get('/site/simple/publish').status_code, 404)


if __name__ == '__main__':
    unittest.main()
