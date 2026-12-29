"""What a Simple Studio build does to what is already there (ADR-017 D2.4-D2.6, D4).

Every row of the D2.4 table: a missing page is created; an untouched kit page is refreshed (or
left unchanged); a kit page the owner edited, a page the owner made and an archived page are
kept; `replace` swaps an owner page for the kit's after snapshotting it; a role no longer wanted
keeps its page. Header, footer and colours follow the same rule through chrome_hash and are never
written while the site is live. The product and service records, the consent guards and the
one-transaction write are pinned too. Plain unittest over the pure plan and a mocked session.
"""
import json
import os
import sys
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models  # noqa: E402

load_all_models()
from fastapi import HTTPException  # noqa: E402
from app.activities.general.modules.inventory.storefront import cards, provider  # noqa: E402
from app.activities.general.modules.helpdesk.storefront import provider as hd  # noqa: E402
from app.platform.settings.countries import phone  # noqa: E402
from app.platform.site.simple import kit, service as simple  # noqa: E402
from app.platform.site.simple.schemas import BuildIn  # noqa: E402
from app.platform.tenancy.context import current_tenant_id  # noqa: E402

TENANT = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
USER = SimpleNamespace(id=uuid.UUID('0f0f0f0f-0000-4000-8000-000000000001'), full_name='Owner',
                       effective_permissions=frozenset({'site.design', 'inventory', 'helpdesk:manage'}))
CAT_A = uuid.UUID('d4e297df-65df-7b46-c867-f75291939f82')
CAT_B = uuid.UUID('e5f3a8e0-76e0-4c57-9978-a86302a4a093')
SUB_A = uuid.UUID('f6a4b9f1-87f1-4d68-8a89-b97413b5b1a4')
P1 = uuid.UUID('10000000-0000-4000-8000-000000000001')
P2 = uuid.UUID('10000000-0000-4000-8000-000000000002')
P3 = uuid.UUID('10000000-0000-4000-8000-000000000003')
GONE = uuid.UUID('10000000-0000-4000-8000-0000000000ff')
S1 = uuid.UUID('20000000-0000-4000-8000-000000000001')


def body(**over):
    value = {'state_token': '0' * 64, 'name': {'ar': 'وريا', 'en': 'Wirya'}, 'whatsapp': '01067790350',
             'logo': {'kind': 'name', 'style': 'cairo'},
             'colors': {'primary': '#B3412A', 'dark': '#2B1712', 'background': '#FBEDE8', 'card': '#FFFFFF',
                        'foreground': '#1A1A1A'},
             'languages': ['ar', 'en'], 'activity': 'retail',
             'sells': {'products': True, 'services': True, 'track': False, 'accounts': False},
             'products': {'selection': 'all_active', 'show_prices': True, 'show_images': True, 'currency': 'EGP',
                          'consent_version': cards.SCHEMA_V5, 'wording': simple.PRODUCTS_WORDING},
             'services': {'selection': 'all_active', 'show_description': True, 'show_starting_price': True,
                          'consent_version': hd.SCHEMA_V1},
             'existing': 'keep', 'replace': []}
    value.update(over)
    return BuildIn.model_validate(value)


def page(slug, tree=None, titles=None, status='draft', published=None):
    return SimpleNamespace(id=uuid.uuid4(), slug=slug, status=status, titles=titles or {'ar': slug},
                           draft_tree=tree if tree is not None else {'id': 'n_owner1', 'type': 'section', 'children': []},
                           published_tree=published, is_home=False, updated_at=None)


def row(value):
    return SimpleNamespace(value=value if isinstance(value, str) else json.dumps(value))


def snapshot(pages=(), record=None, settings=None, live=False, modules=('inventory', 'helpdesk'),
             products=((P1, CAT_A, SUB_A), (P2, CAT_A, None), (P3, CAT_B, None)), p=None, c=None, h=None,
             offerings=(S1,)):
    return simple.Snapshot(
        tenant_slug='wirya', enabled=True, record_row=row(record) if record is not None else None, record=record,
        pages=list(pages), settings_row=SimpleNamespace(value=settings) if settings is not None else None,
        settings_value=dict(settings or {}), live=live, modules=frozenset(modules), has_tracking=True, activity='retail',
        store_name='وريا', store_phone='01067790350', workspace_logo='',
        p_row=row(p) if p is not None else None, c_row=row(c) if c is not None else None,
        products=list(products), product_count=len(products),
        categories=[(CAT_B, 'شاشات'), (CAT_A, 'لابتوبات')], category_count=2,
        h_row=row(h) if h is not None else None, offerings=list(offerings), service_count=len(offerings),
        helpdesk_catalog_on=True)


def plan(snap, **over):
    return simple.plan_build(snap, body(**over), can_products=True, can_services=True, user_id=USER.id)


def actions(p):
    return {e['role']: (e['action'], e.get('reason')) for e in p.entries}


def applied(snap, p):
    """The workspace as it stands after a build applied plan `p` to `snap`."""
    pages = {str(x.id): x for x in snap.pages}
    for entry in p.entries:
        if entry['action'] == 'create':
            pages[entry['new_id']] = SimpleNamespace(id=uuid.UUID(entry['new_id']), slug=entry['slug'], status='draft',
                                                     titles=dict(entry['built']['titles']),
                                                     draft_tree=json.loads(json.dumps(entry['built']['tree'])),
                                                     published_tree=None, is_home=False, updated_at=None)
        elif entry['action'] in ('refresh', 'replace'):
            target = pages[str(entry['page'].id)]
            target.draft_tree = json.loads(json.dumps(entry['built']['tree']))
            target.titles = dict(entry['built']['titles'])
    return snapshot(pages=pages.values(), record=p.record,
                    settings=p.settings if p.settings is not None else (snap.settings_value or None),
                    live=snap.live, p=p.p_value or (json.loads(snap.p_row.value) if snap.p_row else None),
                    c=p.c_value or (json.loads(snap.c_row.value) if snap.c_row else None),
                    h=p.h_value or (json.loads(snap.h_row.value) if snap.h_row else None))


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.token = current_tenant_id.set(TENANT)

    def tearDown(self):
        current_tenant_id.reset(self.token)


class PageRules(Base):
    def test_a_fresh_workspace_gets_every_page_as_a_draft(self):
        p = plan(snapshot(settings={'follow_workspace': True}))
        self.assertEqual(actions(p), {r: ('create', None) for r in
                                      ('home', 'shop', 'product', 'category', 'cart', 'checkout', 'contact',
                                       'services', 'policies')})
        self.assertEqual(p.chrome, {'action': 'create'})
        self.assertEqual(set(p.record['pages']), {e['new_id'] for e in p.entries})
        self.assertEqual({m['role'] for m in p.record['pages'].values()}, set(actions(p)))
        self.assertTrue(p.record_changed)

    def test_a_second_build_is_all_unchanged(self):
        first = plan(snapshot(settings={'follow_workspace': True}))
        again = plan(applied(snapshot(settings={'follow_workspace': True}), first))
        self.assertEqual({a for a, _ in actions(again).values()}, {'unchanged'})
        self.assertEqual(again.chrome, {'action': 'unchanged'})
        self.assertIsNone(again.settings)
        self.assertEqual(again.products['action'], 'unchanged')
        self.assertEqual(again.services['action'], 'unchanged')
        self.assertIsNone(again.p_value)
        self.assertIsNone(again.c_value)
        self.assertIsNone(again.h_value)
        self.assertFalse(again.record_changed)

    def test_an_untouched_kit_page_is_refreshed_when_the_answers_change(self):
        snap = applied(snapshot(settings={}), plan(snapshot(settings={})))
        p = plan(snap, name={'ar': 'وريا للكمبيوتر', 'en': 'Wirya Computers'})
        self.assertEqual(actions(p)['home'], ('refresh', None))
        self.assertEqual(actions(p)['shop'], ('unchanged', None))
        self.assertEqual(p.chrome, {'action': 'refresh'})
        self.assertEqual(p.settings['header']['brand'], 'وريا للكمبيوتر')

    def test_a_kit_page_the_owner_edited_is_kept(self):
        snap = applied(snapshot(settings={}), plan(snapshot(settings={})))
        home = next(x for x in snap.pages if x.slug == 'home')
        home.draft_tree = dict(home.draft_tree, settings={'desktop': {'max_width': 'narrow'}})
        p = plan(snap, name={'ar': 'اسم جديد'})
        self.assertEqual(actions(p)['home'], ('keep', 'owner_edited'))
        # The mark stays as it was, so the page keeps reading as edited.
        mark = snap.record['pages'][str(home.id)]
        self.assertEqual(p.record['pages'][str(home.id)], mark)
        self.assertEqual(simple.kit_state(home, p.record['pages']), 'edited')
        # Asked for by name, the kit's page takes the edited one's place (ADR-020 P2-D6).
        self.assertEqual(actions(plan(snap, name={'ar': 'اسم جديد'}, replace=['home']))['home'], ('replace', None))

    def test_an_owner_page_is_kept_unless_it_is_listed_in_replace(self):
        mine = page('shop', published={'id': 'n_owner1', 'type': 'section', 'children': []}, status='published')
        p = plan(snapshot(pages=[mine], settings={}))
        self.assertEqual(actions(p)['shop'], ('keep', 'owner_page'))
        self.assertNotIn(str(mine.id), p.record['pages'])
        p = plan(snapshot(pages=[mine], settings={}), replace=['shop'])
        self.assertEqual(actions(p)['shop'], ('replace', None))
        self.assertEqual(p.record['pages'][str(mine.id)]['role'], 'shop')

    def test_a_kept_page_says_whether_the_kit_has_a_newer_one_to_offer(self):
        # The refresh offers the replace choice from `newer` (sf2 trial: «حدّث من بياناتي» kept
        # every hand-built page and never asked).
        snap = applied(snapshot(settings={}), plan(snapshot(settings={})))
        home = next(x for x in snap.pages if x.slug == 'home')
        home.draft_tree = dict(home.draft_tree, settings={'desktop': {'max_width': 'narrow'}})
        view = {i['role']: i for i in simple.plan_view(plan(snap), with_ids=False)}
        self.assertEqual((view['home']['reason'], view['home']['newer']), ('owner_edited', False))
        view = {i['role']: i for i in simple.plan_view(plan(snap, name={'ar': 'اسم جديد'}), with_ids=False)}
        self.assertEqual((view['home']['reason'], view['home']['newer']), ('owner_edited', True))
        self.assertNotIn('newer', view['shop'])
        mine = page('shop', published={'id': 'n_owner1', 'type': 'section', 'children': []}, status='published')
        view = {i['role']: i for i in simple.plan_view(plan(snapshot(pages=[mine], settings={})), with_ids=False)}
        self.assertEqual((view['shop']['reason'], view['shop']['newer']), ('owner_page', True))
        built = next(e['built'] for e in plan(snapshot(settings={})).entries if e['role'] == 'cart')
        same = page('cart', tree=json.loads(json.dumps(built['tree'])), titles=dict(built['titles']))
        view = {i['role']: i for i in simple.plan_view(plan(snapshot(pages=[same], settings={})), with_ids=False)}
        self.assertEqual((view['cart']['reason'], view['cart']['newer']), ('owner_page', False))

    def test_archived_pages_are_kept(self):
        snap = applied(snapshot(settings={}), plan(snapshot(settings={})))
        next(x for x in snap.pages if x.slug == 'contact').status = 'archived'
        self.assertEqual(actions(plan(snap, name={'ar': 'اسم جديد'}))['contact'], ('keep', 'archived'))
        archived_owner = page('policies', status='archived')
        p = plan(snapshot(pages=[archived_owner], settings={}), replace=['policies'])
        self.assertEqual(actions(p)['policies'], ('keep', 'archived'))

    def test_a_role_no_longer_wanted_keeps_its_page_and_leaves_the_menu(self):
        snap = applied(snapshot(settings={}), plan(snapshot(settings={})))
        p = plan(snap, sells={'products': True, 'services': False, 'track': False, 'accounts': False},
                 services=None)
        self.assertEqual(actions(p)['services'], ('keep', 'not_wanted'))
        self.assertNotIn('/services', [link['href'] for link in p.settings['header']['links']])
        self.assertIn(next(str(x.id) for x in snap.pages if x.slug == 'services'), p.record['pages'])

    def test_slugs_alone_never_make_a_page_kit_made(self):
        # A page whose draft happens to equal the kit's, with no mark, is still the owner's.
        first = plan(snapshot(settings={}))
        built = next(e['built'] for e in first.entries if e['role'] == 'cart')
        lookalike = page('cart', tree=json.loads(json.dumps(built['tree'])), titles=dict(built['titles']))
        self.assertEqual(actions(plan(snapshot(pages=[lookalike], settings={})))['cart'], ('keep', 'owner_page'))
        self.assertEqual(simple.kit_state(lookalike, {}), 'owner')


class ChromeRules(Base):
    def test_a_live_site_keeps_its_header_and_footer(self):
        p = plan(snapshot(settings={}, live=True))
        self.assertEqual((p.chrome['action'], p.chrome['reason']), ('keep', 'kept_live_site'))
        self.assertIsNone(p.settings)
        self.assertIsNone(p.record['chrome_hash'])
        # Phase 3: the pages a visitor must reach still join the menu, in the Simple Studio's
        # draft, so they go out with «انشر» and the live settings are untouched.
        self.assertEqual([a['slug'] for a in p.chrome['menu_added']], ['services', 'policies'])
        self.assertIn('chrome_draft', p.record)

    def test_settings_the_owner_designed_are_kept_unless_replaced(self):
        designed = {'colors': {'light': {'primary': '#000000'}}}
        kept = plan(snapshot(settings=designed))
        self.assertEqual((kept.chrome['action'], kept.chrome['reason']), ('keep', 'owner_settings'))
        # Only the pages a visitor must reach are added to the owner's own settings; the kit
        # does not claim them (no chrome_hash), so they stay the owner's.
        self.assertEqual([link['href'] for link in kept.settings['header']['links']], ['/services', '/policies'])
        self.assertEqual(kept.settings['colors'], designed['colors'])
        self.assertIsNone(kept.record['chrome_hash'])
        p = plan(snapshot(settings=designed), replace=['chrome'])
        self.assertEqual(p.chrome, {'action': 'replace'})
        self.assertEqual(p.record['chrome_hash'], kit.settings_hash(p.settings))

    def test_kit_settings_the_owner_changed_are_kept(self):
        snap = applied(snapshot(settings={}), plan(snapshot(settings={})))
        snap.settings_value = dict(snap.settings_value, shape={'radius': 4})
        self.assertEqual(plan(snap).chrome, {'action': 'keep', 'reason': 'owner_settings'})

    def test_the_new_workspace_default_counts_as_not_designed(self):
        self.assertEqual(plan(snapshot(settings={'follow_workspace': True})).chrome, {'action': 'create'})
        self.assertFalse(plan(snapshot(settings={'follow_workspace': True})).settings['follow_workspace'])


class ProductRecords(Base):
    def test_all_active_puts_every_active_product_in_both_lists_with_their_categories(self):
        p = plan(snapshot(settings={}))
        self.assertEqual(p.p_value['products'], sorted(str(x) for x in (P1, P2, P3)))
        self.assertEqual(set(p.p_value['categories']), {str(CAT_A), str(SUB_A), str(CAT_B)})
        self.assertEqual(p.c_value['products'], p.p_value['products'])
        self.assertEqual(p.c_value, {'schema': cards.SCHEMA_V5, 'products': p.p_value['products'],
                                     'show_price': True, 'show_image': True, 'show_description': True,
                                     'show_availability': True, 'currency': 'EGP'})
        provider.publication_ids(json.dumps(p.p_value))
        cards.card_policy(json.dumps(p.c_value), schema=cards.SCHEMA_V5)
        self.assertEqual(p.products, {'action': 'write', 'on_site': 3, 'categories': 3, 'dropped_inactive': [],
                                      'previous_schema': None})

    def test_none_keeps_the_selection_drops_inactive_and_aligns_the_display_list(self):
        old_c = {'schema': cards.SCHEMA_V3, 'products': [str(P2)], 'show_price': True, 'show_image': False,
                 'currency': 'EGP'}
        snap = snapshot(settings={}, p={'schema': provider.SCHEMA, 'products': [str(P1), str(GONE)],
                                        'categories': [str(CAT_A)]}, c=old_c)
        p = plan(snap, products={'selection': 'none', 'show_prices': False, 'show_images': True,
                                 'consent_version': cards.SCHEMA_V5, 'wording': simple.PRODUCTS_WORDING})
        self.assertEqual(p.p_value['products'], [str(P1)])
        self.assertEqual(p.c_value['products'], [str(P1)])
        self.assertIsNone(p.c_value['currency'])
        self.assertEqual(p.products['dropped_inactive'], [str(GONE)])
        self.assertEqual(p.products['previous_schema'], cards.SCHEMA_V3)

    def test_more_than_two_hundred_active_products_is_refused(self):
        many = [(uuid.uuid4(), None, None) for _ in range(201)]
        with self.assertRaises(HTTPException) as caught:
            plan(snapshot(settings={}, products=many))
        self.assertEqual(caught.exception.status_code, 422)

    def test_a_stale_consent_or_wording_is_refused(self):
        for over in ({'consent_version': cards.SCHEMA_V3}, {'wording': 'mizan.simple-studio.products.v0'}):
            products = {'selection': 'all_active', 'show_prices': True, 'show_images': True,
                        'consent_version': cards.SCHEMA_V5, 'wording': simple.PRODUCTS_WORDING, **over}
            with self.assertRaises(HTTPException) as caught:
                plan(snapshot(settings={}), products=products)
            self.assertEqual(caught.exception.status_code, 409)
        with self.assertRaises(HTTPException) as caught:
            plan(snapshot(settings={}), services={'selection': 'all_active', 'show_description': True,
                                                  'show_starting_price': True, 'consent_version': hd.SCHEMA})
        self.assertEqual(caught.exception.status_code, 409)

    def test_currency_rules(self):
        default = plan(snapshot(settings={}), products={'selection': 'all_active', 'show_prices': True, 'show_images': False,
                                                        'consent_version': cards.SCHEMA_V5, 'wording': simple.PRODUCTS_WORDING})
        self.assertEqual(default.c_value['currency'], 'EGP')
        with self.assertRaises(HTTPException) as caught:
            plan(snapshot(settings={}), products={'selection': 'all_active', 'show_prices': True, 'show_images': False,
                                                  'currency': 'XYZ', 'consent_version': cards.SCHEMA_V5,
                                                  'wording': simple.PRODUCTS_WORDING})
        self.assertEqual(caught.exception.status_code, 422)

    def test_a_step_the_user_may_not_take_is_skipped_and_the_pages_still_build(self):
        p = simple.plan_build(snapshot(settings={}), body(), can_products=False, can_services=False, user_id=USER.id)
        self.assertEqual(p.products['action'], 'skipped')
        self.assertEqual(p.products['reason'], 'no_permission')
        self.assertEqual(p.services['reason'], 'no_permission')
        self.assertIsNone(p.p_value)
        self.assertIsNone(p.h_value)
        self.assertEqual(actions(p)['shop'], ('create', None))
        # No consent check either: a refused step cannot fail the build on its wording.
        stale = body(products={'selection': 'all_active', 'show_prices': True, 'show_images': True,
                               'consent_version': 'old', 'wording': 'old'})
        simple.plan_build(snapshot(settings={}), stale, can_products=False, can_services=False)

    def test_category_tiles_and_bar_links_show_categories_with_products_on_the_site(self):
        snap = snapshot(settings={}, products=((P1, CAT_A, None),))
        p = plan(snap)
        self.assertEqual([link['href'] for link in p.settings['header']['bar_links']], ['/category/c/' + str(CAT_A)])
        self.assertEqual(actions(p)['category'], ('create', None))
        no_products = snapshot(settings={}, products=())
        self.assertNotIn('category', actions(plan(no_products)))

    def test_services_record(self):
        p = plan(snapshot(settings={}))
        self.assertEqual(p.h_value, {'schema': hd.SCHEMA_V1, 'offerings': [str(S1)], 'show_description': True,
                                     'show_starting_price': True})
        self.assertEqual(p.services, {'action': 'write', 'offerings': 1})
        inactive = plan(snapshot(settings={}, modules=('inventory',)))
        self.assertEqual(inactive.services['reason'], 'helpdesk_inactive')
        self.assertIn('helpdesk_inactive', inactive.warnings)


class OneTransaction(Base):
    def db(self):
        db = MagicMock()
        db.commit = AsyncMock()
        db.rollback = AsyncMock()
        return db

    async def run_build(self, snap, data, fresh=None):
        db = self.db()
        token = simple.state_token(snap)
        data = data.model_copy(update={'state_token': token})
        with patch.object(simple, 'load_snapshot', AsyncMock(side_effect=[snap, fresh or snap])), \
                patch.object(simple, 'validate_pages', AsyncMock()), \
                patch.object(simple.site_service, '_snapshot_draft', AsyncMock()) as snapshot_draft, \
                patch('app.platform.audit.service.log', AsyncMock()) as audit:
            out = await simple.build(db, data, USER)
        return db, out, snapshot_draft, audit

    async def test_a_fresh_build_writes_everything_and_commits_once(self):
        snap = snapshot(settings={'follow_workspace': True})
        snap.settings_row = SimpleNamespace(value={'follow_workspace': True})
        db, out, snapshot_draft, audit = await self.run_build(snap, body())
        added = [call.args[0] for call in db.add.call_args_list]
        pages = [a for a in added if type(a).__name__ == 'SitePage']
        self.assertEqual(sorted(p.slug for p in pages), sorted(e['role'] for e in out['plan']))
        self.assertTrue(all(p.status == 'draft' for p in pages))
        keys = sorted(a.key for a in added if type(a).__name__ == 'StoreSetting')
        self.assertEqual(keys, sorted([provider.SETTING_KEY, cards.SETTING_KEY, hd.SETTING_KEY, simple.RECORD_KEY]))
        self.assertFalse(snap.settings_row.value['follow_workspace'])
        db.commit.assert_awaited_once()
        snapshot_draft.assert_not_awaited()
        self.assertEqual(sorted(call.args[1] for call in audit.await_args_list),
                         ['site_product_display', 'site_product_visibility', 'site_simple_build'])
        display = next(c for c in audit.await_args_list if c.args[1] == 'site_product_display').kwargs['changes']
        self.assertEqual(display['wording'], simple.PRODUCTS_WORDING)
        self.assertEqual(display['consent_version'], cards.SCHEMA_V5)
        self.assertTrue(all(e['page_id'] for e in out['plan']))
        self.assertEqual(out['settings']['edit_token'], simple.site_service.settings_token(snap.settings_row.value))
        record = json.loads(next(a for a in added if getattr(a, 'key', None) == simple.RECORD_KEY).value)
        self.assertEqual(record['built_by'], str(USER.id))
        self.assertEqual(record['kit'], 'mizan.store-from-data')

    async def test_refresh_and_replace_snapshot_the_old_draft_first(self):
        first = plan(snapshot(settings={}))
        snap = applied(snapshot(settings={}), first)
        mine = page('track')
        snap.pages.append(mine)
        data = body(name={'ar': 'اسم جديد'}, sells={'products': True, 'services': True, 'track': True, 'accounts': False},
                    replace=['track'])
        db, out, snapshot_draft, _ = await self.run_build(snap, data)
        refreshed = {e['role'] for e in out['plan'] if e['action'] in ('refresh', 'replace')}
        self.assertIn('home', refreshed)
        self.assertIn('track', refreshed)
        self.assertEqual(snapshot_draft.await_count, len(refreshed))
        self.assertIn(mine, [c.args[1] for c in snapshot_draft.await_args_list])
        self.assertEqual(mine.draft_tree['id'], kit.node_id('track', 'root'))

    async def test_a_stale_state_token_writes_nothing(self):
        db = self.db()
        snap = snapshot(settings={})
        with patch.object(simple, 'load_snapshot', AsyncMock(return_value=snap)):
            with self.assertRaises(HTTPException) as caught:
                await simple.build(db, body(state_token='f' * 64), USER)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.detail, simple.MSG_STALE)
        db.add.assert_not_called()
        db.commit.assert_not_awaited()

    async def test_a_refusal_after_the_lock_writes_nothing(self):
        db = self.db()
        snap = snapshot(settings={}, products=[(uuid.uuid4(), None, None) for _ in range(201)])
        data = body().model_copy(update={'state_token': simple.state_token(snap)})
        with patch.object(simple, 'load_snapshot', AsyncMock(return_value=snap)):
            with self.assertRaises(HTTPException):
                await simple.build(db, data, USER)
        db.add.assert_not_called()
        db.commit.assert_not_awaited()
        db.rollback.assert_awaited()


class StateView(Base):
    def test_state_lists_pages_with_their_kit_state(self):
        first = plan(snapshot(settings={}))
        snap = applied(snapshot(settings={}), first)
        mine = page('about')
        snap.pages.append(mine)
        home = next(x for x in snap.pages if x.slug == 'home')
        home.draft_tree = dict(home.draft_tree, settings={})
        view = simple.state_view(snap, USER)
        by_slug = {p['slug']: p for p in view['pages']}
        self.assertEqual(by_slug['about']['kit_state'], 'owner')
        self.assertIsNone(by_slug['about']['role'])
        self.assertEqual(by_slug['home']['kit_state'], 'edited')
        self.assertEqual(by_slug['shop']['kit_state'], 'untouched')
        self.assertEqual(by_slug['shop']['role'], 'shop')
        self.assertTrue(by_slug['shop']['has_draft'])
        self.assertTrue(view['built'])
        self.assertEqual(view['kit_version'], 3)
        self.assertEqual(view['answers']['name'], {'ar': 'وريا', 'en': 'Wirya'})
        self.assertEqual(view['can'], {'products': True, 'services': True})
        self.assertRegex(view['state_token'], r'^[0-9a-f]{64}$')
        self.assertEqual(view['prefill']['sells'], {'products': True, 'services': False, 'track': False, 'accounts': False})

    def test_the_token_moves_with_any_page_settings_or_record_change(self):
        snap = snapshot(pages=[page('home')], settings={})
        before = simple.state_token(snap)
        snap.pages[0].titles = {'ar': 'x'}
        self.assertNotEqual(simple.state_token(snap), before)
        moved = simple.state_token(snap)
        snap.settings_value = {'shape': {'radius': 2}}
        self.assertNotEqual(simple.state_token(snap), moved)

    def test_the_flag(self):
        from app.core.config import settings
        for value, slug, expected in (('', 'wirya', False), ('*', 'anyone', True), ('a, Wirya ,b', 'wirya', True),
                                      ('a,b', 'wirya', False), ('wirya', None, False)):
            with patch.object(settings, 'SIMPLE_STUDIO_WORKSPACES', value):
                self.assertEqual(simple.is_enabled_for(slug), expected, (value, slug))


class Bodies(unittest.TestCase):
    def test_logo_shapes(self):
        for logo in ({'kind': 'upload'}, {'kind': 'upload', 'url': 'javascript:x'}, {'kind': 'name'},
                     {'kind': 'name', 'style': 'comic'}, {'kind': 'none', 'url': '/uploads/x.png'}):
            with self.assertRaises(Exception):
                body(logo=logo)

    def test_unknown_fields_and_bad_values_are_refused(self):
        for over in ({'extra': 1}, {'languages': []}, {'languages': ['ar', 'ar']}, {'languages': ['fr']},
                     {'replace': ['about']}, {'existing': 'replace'}, {'colors': {'primary': 'red', 'dark': '#000000'}},
                     {'whatsapp': 'call me'}, {'state_token': 'x'}):
            with self.assertRaises(Exception, msg=over):
                body(**over)

    def test_the_answers_are_normalized(self):
        answers = simple.normalize_answers(body(languages=['en', 'ar'], name={'ar': ' وريا ', 'en': ''},
                                                colors={'primary': '#b3412a', 'dark': '#2b1712'}))
        self.assertEqual(answers['languages'], ['ar', 'en'])
        self.assertEqual(answers['name'], {'ar': 'وريا'})
        self.assertEqual(answers['colors'], {'primary': '#B3412A', 'dark': '#2B1712', 'background': '#FFFFFF',
                                             'card': '#FFFFFF', 'foreground': '#1A1A1A'})
        with self.assertRaises(HTTPException):
            simple.normalize_answers(body(name={'ar': ' '}))
        for typed in ('01067790350', '+20 106 779 0350', '+966501234567'):
            self.assertEqual(simple.normalize_answers(body(whatsapp=typed))['whatsapp'], typed)
        for typed in ('+20 100 000 0009312', '0106779035'):  # two digits too many, one missing
            with self.assertRaises(HTTPException) as refused:
                simple.normalize_answers(body(whatsapp=typed))
            self.assertEqual((refused.exception.status_code, refused.exception.detail), (422, phone.uncallable()['ar']))


if __name__ == '__main__':
    unittest.main()
