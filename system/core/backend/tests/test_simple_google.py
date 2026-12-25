"""«يظهر في جوجل»: the owner's switch for search engines (site/simple/search.py).

Owner decision (25 Dec 2026): every shop site gets the switch, off by default for every existing
and new site; on, the site's pages say index and its robots.txt allows crawling (the public side
is website/backend/tests/test_public_robots.py).

- It is a site setting (`seo.index`): check_settings keeps it on, and off is its absence.
- It travels like the header and footer: a draft on a live site that «انشر» publishes into every
  public activation, the settings themselves on a site nobody sees yet.
- The kit never sets it, keeps it when it writes the header and footer again, and does not take a
  switched site for one the owner redesigned.
- The publish list carries it as a row with a switch, never as a warning; «المحل» carries it too.
- The page head says index only when asked to, and a filtered listing stays noindex; a visitor's
  own page (cart, checkout, account, repair tracking) is never indexed.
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
from app.platform.site import render  # noqa: E402
from app.platform.site import service as site_service  # noqa: E402
from app.platform.site.simple import kit, menu, search  # noqa: E402
from app.platform.site.simple import publish as pub  # noqa: E402
from app.platform.site.simple import service as simple  # noqa: E402
from app.platform.tenancy.context import current_tenant_id  # noqa: E402

TENANT = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
HOST, SLUG = 'wirya-c.shop.test', 'wirya'
LIVE = site_service.check_settings({
    'header': {'brand': 'وريا', 'links': [{'label': 'المتجر', 'href': '/shop'}]},
    'footer': {'lines': ['وريا · السويس'], 'links': []}, 'colors': {'light': {'primary': '#B3412A'}}})
ON = {**LIVE, 'seo': {'index': True}}


def page(slug):
    tree = {'id': 'n_' + slug[:6].ljust(6, 'x'), 'type': 'section', 'children': []}
    t = {'ar': slug}
    return SimpleNamespace(id=uuid.uuid4(), slug=slug, status='published', titles=t, published_titles=dict(t),
                           draft_tree=tree, published_tree=tree, is_home=slug == 'home', updated_at=None)


def snap(record=None, settings=LIVE, live=True):
    rec = {'schema': simple.RECORD_SCHEMA, 'pages': {}, 'answers': {'languages': ['ar']}, **(record or {})}
    return simple.Snapshot(
        tenant_slug=SLUG, enabled=True, record_row=SimpleNamespace(value=json.dumps(rec)), record=rec,
        pages=[page('home')], settings_row=SimpleNamespace(value=settings), settings_value=dict(settings),
        live=live, modules=frozenset({'inventory'}), activity='retail', store_name='وريا',
        store_phone='01067790350', workspace_logo='', categories=[], category_count=0)


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.token = current_tenant_id.set(TENANT)

    def tearDown(self):
        current_tenant_id.reset(self.token)


class Setting(unittest.TestCase):
    def test_on_is_kept_and_off_is_the_keys_absence(self):
        self.assertEqual(site_service.check_settings({'seo': {'index': True}}), {'seo': {'index': True}})
        self.assertEqual(site_service.check_settings({'seo': {'index': False}}), {})
        self.assertEqual(site_service.check_settings({'seo': {}}), {})
        self.assertTrue(site_service.search_indexable(ON))
        for value in (LIVE, {}, None, {'seo': {'index': 'true'}}, {'seo': True}):
            self.assertFalse(site_service.search_indexable(value), value)

    def test_anything_else_is_refused(self):
        for seo in ({'index': 'yes'}, {'index': 1}, {'index': True, 'follow': False}, True, 'on', []):
            with self.assertRaises(HTTPException, msg=seo):
                site_service.check_settings({'seo': seo})

    def test_a_site_that_follows_the_workspace_keeps_it(self):
        merged = site_service._merge_site_settings({'colors': {'light': {}}}, {'follow_workspace': True, 'seo': {'index': True}})
        self.assertTrue(site_service.search_indexable(merged))

    def test_the_kit_does_not_count_it_as_design(self):
        self.assertEqual(kit.settings_hash(ON), kit.settings_hash(LIVE))
        self.assertNotEqual(kit.settings_hash({**LIVE, 'footer': {}}), kit.settings_hash(LIVE))
        self.assertTrue(simple._pristine({'seo': {'index': True}}))
        self.assertTrue(simple._pristine({'follow_workspace': True, 'seo': {'index': True}}))


class KitBuild(Base):
    def test_a_rebuild_keeps_the_owners_switch_and_still_refreshes_the_header(self):
        from test_simple_kit_idempotency import body as build_body
        from test_simple_kit_idempotency import snapshot as ksnap
        first = simple.plan_build(ksnap(settings={}), build_body(), can_products=True, can_services=True)
        self.assertNotIn('seo', first.settings)            # a new site starts hidden
        switched = {**first.settings, 'seo': {'index': True}}
        later = ksnap(settings=switched, record=first.record)
        again = simple.plan_build(later, build_body(colors={'primary': '#112233', 'dark': '#000000'}),
                                  can_products=True, can_services=True)
        self.assertEqual(again.chrome['action'], 'refresh')
        self.assertEqual(again.settings['seo'], {'index': True})
        self.assertEqual(again.settings['colors']['light']['primary'], '#112233')


class Switch(Base):
    async def press(self, s, on, token=None):
        db = MagicMock()
        db.commit, db.rollback = AsyncMock(), AsyncMock()
        with patch.object(simple, 'load_snapshot', AsyncMock(return_value=s)), \
                patch.object(pub, 'publish_view', AsyncMock(return_value={'view': True})), \
                patch('app.platform.audit.service.log', AsyncMock()) as audit:
            out = await search.put_google(db, search.GoogleIn(state_token=token or simple.state_token(s), on=on),
                                          SimpleNamespace(id=None, full_name='Owner'))
        return out, audit

    async def test_on_a_live_site_it_waits_for_publish(self):
        s = snap()
        out, audit = await self.press(s, True)
        self.assertEqual(out, {'view': True})
        self.assertEqual(s.settings_row.value, LIVE)               # visitors: unchanged
        stored = json.loads(s.record_row.value)
        self.assertEqual(stored[menu.DRAFT], ON)
        self.assertEqual(audit.await_args.args[2], 'draft')
        self.assertEqual(audit.await_args.kwargs['changes'], {'on': True, 'live': True})

    async def test_switching_back_leaves_no_change_to_publish(self):
        s = snap(record={menu.DRAFT: ON, menu.BASE: site_service.settings_token(LIVE)})
        await self.press(s, False)
        self.assertNotIn(menu.DRAFT, json.loads(s.record_row.value))

    async def test_a_menu_draft_keeps_its_changes(self):
        edited = {**LIVE, 'footer': {'lines': [], 'links': []}}
        s = snap(record={menu.DRAFT: edited, menu.BASE: site_service.settings_token(LIVE)})
        await self.press(s, True)
        self.assertEqual(json.loads(s.record_row.value)[menu.DRAFT], {**edited, 'seo': {'index': True}})

    async def test_on_a_site_nobody_sees_it_is_the_setting(self):
        s = snap(live=False)
        await self.press(s, True)
        self.assertEqual(s.settings_row.value, ON)

    async def test_a_stale_list_is_refused(self):
        with self.assertRaises(HTTPException) as cm:
            await self.press(snap(), True, token='0' * 64)
        self.assertEqual(cm.exception.status_code, 409)

    async def test_the_shop_card_switches_it_too(self):
        s = snap()
        body = menu.ShopIn(token=menu.token(s), name={'ar': 'وريا'}, google=True)
        db = MagicMock()
        db.commit, db.rollback = AsyncMock(), AsyncMock()
        loads = []

        async def load(db, lock=False):
            # The first read is the one the save locks; the second is the screen read back.
            loads.append(lock)
            return s if len(loads) == 1 else snap(record=json.loads(s.record_row.value))
        with patch.object(simple, 'load_snapshot', load), patch('app.platform.audit.service.log', AsyncMock()):
            out = await menu.put_shop(db, body, SimpleNamespace(id=None, full_name='Owner'))
        self.assertEqual(out['outcome'], 'draft')
        self.assertTrue(out['shop']['google'])
        self.assertTrue(site_service.search_indexable(json.loads(s.record_row.value)[menu.DRAFT]))
        self.assertFalse(menu.view(snap(), ['ar'])['shop']['google'])


class Checklist(Base):
    async def items(self, s):
        sv = pub.survey(s, HOST, SLUG, {})
        with patch.object(pub, '_products_item', AsyncMock(return_value=[])):
            return {i['id']: i for i in await pub.checklist(MagicMock(), s, sv)}

    async def test_off_is_a_choice_never_a_warning(self):
        item = (await self.items(snap()))['google']
        self.assertEqual({k: item[k] for k in ('level', 'ok', 'on', 'draft', 'fix')},
                         {'level': 'can_wait', 'ok': True, 'on': False, 'draft': False,
                          'fix': {'kind': 'action', 'action': 'google'}})

    async def test_a_switch_waiting_for_publish_is_not_a_menu_change(self):
        s = snap(record={menu.DRAFT: ON, menu.BASE: site_service.settings_token(LIVE)})
        items = await self.items(s)
        self.assertEqual((items['google']['on'], items['google']['draft']), (True, True))
        self.assertFalse(items['menu']['draft'])
        self.assertEqual(pub.survey(s, HOST, SLUG, {}).chrome, 'pending')   # «انشر» has it to publish

    async def test_live_on(self):
        item = (await self.items(snap(settings=ON)))['google']
        self.assertEqual((item['on'], item['draft']), (True, False))


class Press(Base):
    async def test_publish_puts_it_into_every_public_activation(self):
        s = snap(record={menu.DRAFT: ON, menu.BASE: site_service.settings_token(LIVE)})
        db = MagicMock()
        db.flush, db.commit, db.rollback, db.execute = AsyncMock(), AsyncMock(), AsyncMock(), AsyncMock()
        acts = {'home': SimpleNamespace(enabled=True, allow_connected_data=False, approved_sources=[])}
        with patch.object(pub, 'load_snapshot', AsyncMock(return_value=s)), \
                patch.object(pub, '_host_and_slug', AsyncMock(return_value=(HOST, SLUG))), \
                patch.object(pub, '_activations', AsyncMock(return_value=acts)), \
                patch.object(pub, 'checklist', AsyncMock(return_value=[])), \
                patch.object(pub, 'publish_view', AsyncMock(return_value={})), \
                patch.object(site_service, 'resolved_settings', AsyncMock(side_effect=lambda db: s.settings_row.value)), \
                patch('app.platform.audit.service.log', AsyncMock()):
            out = await pub.publish_all(db, SimpleNamespace(audience_version=site_service.AUDIENCE_POLICY_CONNECTED,
                                                            state_token=simple.state_token(s)), SimpleNamespace(id=None))
        self.assertEqual(out['menu'], 'published')
        self.assertEqual(s.settings_row.value, ON)
        update = db.execute.await_args_list[-1]
        self.assertIn('UPDATE site_activation SET theme', str(update.args[0]))
        self.assertEqual(json.loads(update.args[1]['theme'])['seo'], {'index': True})


class Head(unittest.TestCase):
    PAGE = {'id': 'n_r00000', 'type': 'section', 'children': []}

    def test_index_only_when_asked(self):
        on = render.render_document(self.PAGE, {'titles': {'ar': 'x'}, 'index': True})
        self.assertIn('<meta name="robots" content="index, follow, max-image-preview:large">', on)
        off = render.render_document(self.PAGE, {'titles': {'ar': 'x'}, 'noindex': True})
        self.assertIn('<meta name="robots" content="noindex">', off)
        self.assertNotIn('name="robots"', render.render_document(self.PAGE, {'titles': {'ar': 'x'}}))

    def test_a_filtered_listing_stays_noindex_on_a_site_that_asks_to_be_indexed(self):
        head = ['<title>x</title>', f'<meta name="robots" content="{render.INDEX_ROBOTS}">']
        out = render._shop_head(head, {'noindex': True})
        self.assertEqual([h for h in out if 'robots' in h], ['<meta name="robots" content="noindex,follow">'])
        kept = render._shop_head(['<meta name="robots" content="noindex">'], {'noindex': True})
        self.assertEqual([h for h in kept if 'robots' in h], ['<meta name="robots" content="noindex">'])


class VisitorOnly(unittest.TestCase):
    def test_a_page_holding_a_visitors_own_block_is_found_at_any_depth(self):
        def tree(t):
            return {'id': 'n_r00000', 'type': 'section', 'children': [
                {'id': 'n_c00000', 'type': 'columns', 'children': [{'id': 'n_c10000', 'type': 'column', 'children': [
                    {'id': 'n_x00000', 'type': t}]}]}]}
        for t in ('cart', 'checkout', 'account', 'account_orders', 'account_wishlist', 'account_addresses',
                  'maintenance_track'):
            self.assertTrue(render.visitor_only_page(tree(t)), t)
        for t in ('heading', 'product_listing', 'product_detail', 'form', 'service_request', 'wishlist_toggle'):
            self.assertFalse(render.visitor_only_page(tree(t)), t)
        self.assertFalse(render.visitor_only_page(None))


class Routes(unittest.TestCase):
    def setUp(self):
        from app.platform.site.simple import router as simple_router
        self.perms = {'site.manage'}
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

    def test_it_needs_site_manage_and_a_strict_body(self):
        self.perms = {'inventory'}
        self.assertEqual(self.client.put('/site/simple/google', json={'state_token': 'a' * 64, 'on': True}).status_code, 403)
        self.perms = {'site.manage'}
        for body in ({'state_token': 'a' * 64}, {'state_token': 'a' * 64, 'on': 'yes'}, {'state_token': 'a' * 64, 'on': 1},
                     {'state_token': 'a' * 64, 'on': True, 'seo': {}}, {'on': True}):
            self.assertEqual(self.client.put('/site/simple/google', json=body).status_code, 422, body)


if __name__ == '__main__':
    unittest.main()
