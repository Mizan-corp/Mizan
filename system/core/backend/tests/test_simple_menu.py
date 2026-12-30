"""The Simple Studio's menu and page bottom, and texts fixed in place (ADR-017 Phase 3).

- The menu draft: on a live site the screen's edits wait in the Simple record and go out with
  «انشر»; on a site nobody sees yet they are the settings. The draft is pending only when it
  differs from what is live, and in conflict when the live settings moved under it.
- The kit joins the pages a visitor must reach (services, repair tracking, the account, policies)
  to the menu: at its end, never moving or removing what is there, each role offered once.
- The screen's body becomes settings through check_settings; everything else stays.
- The press publishes the menu draft with the pages and counts it as a change.
- Texts written in one language are listed with their other-language box and written into the
  page draft, the title or the menu.
The real-SQL version is test_simple_menu_pg.py.
"""
import copy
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
from app.platform.site.simple import kit, menu, translate  # noqa: E402
from app.platform.site.simple import publish as pub  # noqa: E402
from app.platform.site.simple import service as simple  # noqa: E402
from app.platform.tenancy.context import current_tenant_id  # noqa: E402

TENANT = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
HOST, SLUG = 'wirya-c.shop.test', 'wirya'


def link(href, ar, en=None):
    labels = {'ar': ar, **({'en': en} if en else {})}
    return {'label': ar, 'labels': labels, 'href': href}


LIVE = site_service.check_settings({
    'header': {'brand': 'وريا', 'links': [link('/', 'الرئيسية', 'Home'), link('/shop', 'المتجر', 'Shop'),
                                          link('/contact', 'تواصل معنا', 'Contact')],
               'icons': [{'icon': 'user', **link('/account', 'حسابي', 'My account')}],
               'bar_links': [link('/category/c/1', 'لابتوبات')]},
    'footer': {'lines': [{'ar': 'وريا · السويس', 'en': 'Wirya · Suez'}], 'links': [link('/policies', 'السياسات', 'Policies')]},
    'colors': {'light': {'primary': '#B3412A'}}})


def page(slug, titles=None, status='published', tree=None):
    t = titles or {'ar': slug, 'en': slug}
    tree = tree or {'id': 'n_' + slug[:6].ljust(6, 'x'), 'type': 'section', 'children': []}
    return SimpleNamespace(id=uuid.uuid4(), slug=slug, status=status, titles=t, published_titles=dict(t),
                           draft_tree=tree, published_tree=tree, is_home=slug == 'home', updated_at=None)


def snap(pages=(), record=None, settings=LIVE, live=True):
    rec = {'schema': simple.RECORD_SCHEMA, 'pages': {}, 'answers': {'languages': ['ar', 'en']}, **(record or {})}
    return simple.Snapshot(
        tenant_slug=SLUG, enabled=True, record_row=SimpleNamespace(value=json.dumps(rec)), record=rec,
        pages=list(pages), settings_row=SimpleNamespace(value=settings), settings_value=dict(settings),
        live=live, modules=frozenset({'inventory'}), activity='retail', store_name='وريا',
        store_phone='01067790350', workspace_logo='', categories=[(1, 'لابتوبات'), (2, 'شاشات')], category_count=2)


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.token = current_tenant_id.set(TENANT)

    def tearDown(self):
        current_tenant_id.reset(self.token)


class Draft(Base):
    def test_pending_only_when_it_differs_and_conflict_when_live_moved(self):
        self.assertFalse(menu.pending(snap()))
        same = snap(record={menu.DRAFT: LIVE, menu.BASE: site_service.settings_token(LIVE)})
        self.assertFalse(menu.pending(same))
        changed = dict(LIVE, footer={'lines': [], 'links': []})
        drafted = snap(record={menu.DRAFT: changed, menu.BASE: site_service.settings_token(LIVE)})
        self.assertTrue(menu.pending(drafted))
        self.assertFalse(menu.conflict(drafted))
        self.assertEqual(menu.effective(drafted), changed)
        moved = snap(record={menu.DRAFT: changed, menu.BASE: '0' * 64})
        self.assertTrue(menu.conflict(moved))

    def test_with_draft_keeps_the_first_base_and_drops_a_draft_equal_to_live(self):
        changed = dict(LIVE, footer={'lines': [], 'links': []})
        rec = menu.with_draft({}, changed, LIVE)
        self.assertEqual(rec[menu.BASE], site_service.settings_token(LIVE))
        again = menu.with_draft(dict(rec, **{menu.BASE: 'kept'}), dict(changed, shape={'radius': 2}), LIVE)
        self.assertEqual(again[menu.BASE], 'kept')
        self.assertEqual(menu.with_draft(again, LIVE, LIVE), {})


class Join(unittest.TestCase):
    def test_adds_at_the_end_never_moves_and_skips_what_is_linked(self):
        track, account, policies = page('track'), page('account'), page('policies', {'ar': 'السياسات'})
        value, added, full, offered = menu.join_pages(
            LIVE, [('track', track), ('account', account), ('policies', policies)], ['ar', 'en'], [])
        hrefs = [x['href'] for x in value['header']['links']]
        self.assertEqual(hrefs, ['/', '/shop', '/contact', '/track'])
        self.assertEqual(added, [{'role': 'track', 'slug': 'track', 'where': 'header'}])
        self.assertEqual(full, [])
        self.assertEqual(offered, ['track', 'account', 'policies'])
        self.assertEqual(value['header']['links'][-1]['labels'], {'ar': 'track', 'en': 'track'})
        self.assertEqual(LIVE['header']['links'][-1]['href'], '/contact')   # the input is not mutated

    def test_each_role_is_offered_once(self):
        value, added, _, _ = menu.join_pages(LIVE, [('track', page('track'))], ['ar', 'en'], ['track'])
        self.assertEqual(added, [])
        self.assertEqual(value, LIVE)

    def test_a_full_menu_spills_into_the_footer_then_says_so(self):
        full_header = dict(LIVE, header=dict(LIVE['header'], links=[link(f'/p{i}', f'ص{i}') for i in range(8)]))
        value, added, full, offered = menu.join_pages(full_header, [('track', page('track'))], ['ar'], [])
        self.assertEqual(added[0]['where'], 'footer')
        self.assertEqual(value['footer']['links'][-1]['href'], '/track')
        stuffed = dict(full_header, footer={'lines': [], 'links': [link(f'/f{i}', f'ف{i}') for i in range(8)]})
        _, added, full, offered = menu.join_pages(stuffed, [('track', page('track'))], ['ar'], [])
        self.assertEqual((added, full, offered), ([], ['track'], []))


def body(**over):
    value = {'token': 'a' * 64,
             'header': {'links': [{'href': '/shop', 'labels': {'ar': 'المتجر', 'en': 'Shop'}},
                                  {'href': '/', 'labels': {'ar': 'الرئيسية', 'en': 'Home'}}],
                        'bar_links': []},
             'footer': {'lines': [{'ar': 'وريا', 'en': ''}],
                        'links': [{'href': 'https://wa.me/201067790350', 'labels': {'ar': 'واتساب', 'en': 'WhatsApp'}}],
                        'groups': [{'title': {'ar': 'روابط', 'en': 'Links'},
                                    'links': [{'href': '/policies', 'labels': {'ar': 'السياسات'}}]}]},
             'parked': {'header': [{'href': '/contact', 'labels': {'ar': 'تواصل معنا'}}]}}
    value.update(over)
    return menu.MenuIn.model_validate(value)


class TakeOut(unittest.TestCase):
    """«شيلها من القائمة» and «رجّعها» for the services page."""

    def setUp(self):
        def links(*paths):
            return [{'label': p, 'href': p} for p in paths]
        self.links = links
        self.value = {'header': {'brand': 'وريا', 'links': links('/', '/services', '/contact'), 'bar_links': links('/c/1')},
                      'footer': {'lines': [], 'links': links('/', '/services/', '/contact', '/track'),
                                 'groups': [{'title': 'روابط', 'links': links('/services#a', '/shop')}]}}

    def test_every_link_leaves_and_comes_back_where_it_stood(self):
        before = copy.deepcopy(self.value)
        self.assertTrue(menu.in_menu(self.value, '/services'))
        out, places = menu.take_out(self.value, '/services')
        self.assertEqual(self.value, before, 'the value given is not changed')
        self.assertFalse(menu.in_menu(out, '/services'))
        self.assertEqual([x['href'] for x in out['header']['links']], ['/', '/contact'])
        self.assertEqual(menu.put_back(out, json.loads(json.dumps(places))), before)

    def test_a_menu_that_changed_since_keeps_its_changes(self):
        out, places = menu.take_out(self.value, '/services')
        out['header']['links'] = self.links(*(f'/p{n}' for n in range(menu.HEADER_LIMIT)))  # full by now
        out['footer'].pop('groups')
        out['footer']['links'] = self.links('/')
        back = menu.put_back(out, places)
        self.assertEqual(len(back['header']['links']), menu.HEADER_LIMIT)
        self.assertEqual([x['href'] for x in back['footer']['links']], ['/', '/services/'])

    def test_a_site_without_a_menu_or_a_page_bottom(self):
        for value in ({}, {'header': None, 'footer': None}, {'header': {'brand': 'x'}, 'footer': {'groups': [None]}}):
            self.assertFalse(menu.in_menu(value, '/services'))
            self.assertEqual(menu.take_out(value, '/services'), (value, []))


class Apply(unittest.TestCase):
    def test_the_screen_becomes_settings_and_nothing_else_moves(self):
        out = menu.apply(LIVE, body())
        self.assertEqual([x['href'] for x in out['header']['links']], ['/shop', '/'])
        self.assertEqual(out['header']['bar_links'], [])
        self.assertEqual(out['header']['icons'], LIVE['header']['icons'])
        self.assertEqual(out['colors'], LIVE['colors'])
        self.assertEqual(out['footer']['lines'], [{'ar': 'وريا'}])
        self.assertEqual(out['footer']['groups'], [{'title': '', 'title_labels': {'ar': 'روابط', 'en': 'Links'},
                                                    'links': [{'label': 'السياسات', 'labels': {'ar': 'السياسات'},
                                                               'href': '/policies'}]}])
        self.assertEqual(out, site_service.check_settings(out))

    def test_the_shop_name_per_language_stays(self):
        # #426: the header's brand per language must survive a menu save.
        branded = site_service.check_settings(dict(LIVE, header=dict(LIVE['header'], brand_labels={'en': 'Wirya'})))
        out = menu.apply(branded, body())
        self.assertEqual((out['header']['brand'], out['header']['brand_labels']), ('وريا', {'en': 'Wirya'}))

    def test_refusals(self):
        with self.assertRaises(HTTPException):
            menu.apply(LIVE, body(header={'links': [{'href': '/x', 'labels': {'ar': '', 'en': ' '}}]}))
        with self.assertRaises(HTTPException):
            menu.apply(LIVE, body(header={'links': [{'href': 'javascript:alert(1)', 'labels': {'ar': 'x'}}]}))
        with self.assertRaises(HTTPException):
            menu.apply(LIVE, body(header={'links': [{'href': '/x', 'labels': {'ar': 'ط' * 41}}]}))
        with self.assertRaises(Exception):
            body(header={'links': [{'href': f'/p{i}', 'labels': {'ar': 'x'}} for i in range(9)]})

    def test_the_view_reads_plain_labels_in_their_language(self):
        settings = site_service.check_settings({'header': {'links': [{'label': 'Shop', 'href': '/shop'},
                                                                     {'label': 'Shop', 'labels': {'ar': 'المتجر'}, 'href': '/shop'}]},
                                                'footer': {'lines': ['وريا · السويس'], 'links': []}})
        v = menu.view(snap(settings=settings, live=False), ['ar', 'en'])
        # A plain label is what every language reads: both boxes, so a save changes nothing.
        self.assertEqual([x['labels'] for x in v['header']['links']], [{'ar': 'Shop', 'en': 'Shop'}, {'ar': 'المتجر', 'en': 'Shop'}])
        self.assertEqual(v['footer']['lines'], [{'ar': 'وريا · السويس', 'en': 'وريا · السويس'}])
        self.assertEqual(v['whatsapp'], '201067790350')
        self.assertFalse(v['draft'])


class Write(Base):
    async def test_live_writes_the_draft_and_not_the_settings(self):
        s = snap()
        db = MagicMock()
        changed = menu.apply(LIVE, body())
        outcome = await menu.write_chrome(db, s, dict(s.record), changed)
        self.assertEqual(outcome, 'draft')
        self.assertEqual(s.settings_row.value, LIVE)
        stored = json.loads(s.record_row.value)
        self.assertEqual(stored[menu.DRAFT], changed)
        self.assertEqual(stored[menu.BASE], site_service.settings_token(LIVE))

    async def test_not_live_writes_the_settings(self):
        s = snap(live=False)
        changed = menu.apply(LIVE, body())
        outcome = await menu.write_chrome(MagicMock(), s, dict(s.record), changed)
        self.assertEqual(outcome, 'saved')
        self.assertEqual(s.settings_row.value, changed)
        self.assertNotIn(menu.DRAFT, json.loads(s.record_row.value))


class PreviewSettings(Base):
    async def test_the_preview_draws_the_menu_draft(self):
        changed = dict(LIVE, footer={'lines': [], 'links': []})
        db = MagicMock()
        result = MagicMock()
        result.scalars.return_value.first.return_value = SimpleNamespace(value=json.dumps({menu.DRAFT: changed}))
        db.execute = AsyncMock(return_value=result)
        self.assertEqual(await menu.preview_settings(db), changed)
        result.scalars.return_value.first.return_value = None
        with patch.object(site_service, 'resolved_settings', AsyncMock(return_value=LIVE)):
            self.assertEqual(await menu.preview_settings(db), LIVE)


class KitBuild(Base):
    def build(self, s, **over):
        from test_simple_kit_idempotency import body as build_body
        return simple.plan_build(s, build_body(**over), can_products=True, can_services=True)

    def test_a_live_site_gets_the_kit_header_as_a_draft_when_untouched(self):
        from test_simple_kit_idempotency import snapshot as ksnap
        first = self.build(ksnap(settings={}))
        kit_settings = first.settings
        later = ksnap(settings=kit_settings, record=first.record, live=True)
        again = self.build(later, colors={'primary': '#112233', 'dark': '#000000'})
        self.assertIsNone(again.settings)
        self.assertEqual(again.chrome['action'], 'refresh')
        self.assertTrue(again.chrome['draft'])
        self.assertEqual(again.record[menu.DRAFT]['colors']['light']['primary'], '#112233')
        # #426's brand per language rides in the kit's draft like everything else.
        self.assertEqual(again.record[menu.DRAFT]['header'].get('brand_labels'), kit_settings['header'].get('brand_labels'))
        self.assertEqual(again.record[menu.DRAFT]['header']['brand_labels'], {'en': 'Wirya'})
        self.assertEqual(again.record['chrome_hash'], kit.settings_hash(again.record[menu.DRAFT]))

    def test_an_owner_draft_survives_a_build_and_a_removed_page_stays_removed(self):
        from test_simple_kit_idempotency import snapshot as ksnap
        first = self.build(ksnap(settings={}))
        owner = dict(first.settings, header=dict(first.settings['header'], links=first.settings['header']['links'][:1]))
        record = menu.with_draft(dict(first.record), owner, first.settings)
        later = ksnap(settings=first.settings, record=record, live=True)
        again = self.build(later)
        self.assertEqual(again.record[menu.DRAFT], owner)
        self.assertEqual(again.chrome['action'], 'keep')
        self.assertNotIn('menu_added', again.chrome)


class Translations(Base):
    def test_html_both_ways(self):
        self.assertEqual(translate.html_to_text('<p>شحن &amp; توصيل</p><p>لكل <b>المحافظات</b></p>'),
                         'شحن & توصيل\nلكل المحافظات')
        self.assertEqual(translate.text_to_html('Shipping & delivery\n\nTo <every> city'),
                         '<p>Shipping &amp; delivery</p><p>To &lt;every&gt; city</p>')

    def test_lists_node_title_and_menu_gaps(self):
        tree = {'id': 'n_root01', 'type': 'section', 'children': [
            {'id': 'n_head01', 'type': 'heading', 'content': {'ar': {'text': 'عروض'}}},
            {'id': 'n_text01', 'type': 'text', 'content': {'ar': {'html': '<p>شحن مجاني</p>'}}},
            {'id': 'n_btn001', 'type': 'button', 'content': {'ar': {'label': 'اطلب', 'href': '/shop'}}},
            # A list with no plain text is not a gap by the Studio's count, so it is not listed.
            {'id': 'n_list01', 'type': 'icon_list', 'content': {'ar': {'items': [{'icon': 'Truck', 'text': 'توصيل'}]}}},
            {'id': 'n_done01', 'type': 'heading', 'content': {'ar': {'text': 'تم'}, 'en': {'text': 'Done'}}}]}
        home = page('home', {'ar': 'الرئيسية'}, tree=tree)
        s = snap([home])
        items = translate.node_items(s, ['ar', 'en'])
        got = {(i['kind'], i.get('key'), i['source'], i['to']) for i in items}
        self.assertEqual(got, {('title', 'title', 'الرئيسية', 'en'), ('node', 'text', 'عروض', 'en'),
                               ('node', 'html', 'شحن مجاني', 'en'), ('node', 'label', 'اطلب', 'en')})
        chrome = translate.chrome_items(s, ['ar', 'en'])
        self.assertEqual([(i['path'], i['source']) for i in chrome], [('header.bar_links.0', 'لابتوبات')])

    def test_writes_into_the_tree(self):
        tree = {'id': 'n_root01', 'type': 'section', 'children': [
            {'id': 'n_text01', 'type': 'text', 'content': {'ar': {'html': '<p>شحن</p>'}}},
            {'id': 'n_list01', 'type': 'icon_list', 'content': {'ar': {'items': [{'icon': 'Truck', 'text': 'توصيل'},
                                                                                {'icon': 'Check', 'text': 'ضمان'}]}}}]}
        translate._set_node(tree, {'node_id': 'n_text01', 'from': 'ar', 'to': 'en', 'key': 'html', 'html': True}, 'Free shipping')
        translate._set_node(tree, {'node_id': 'n_list01', 'from': 'ar', 'to': 'en', 'key': 'items.1.text', 'html': False}, 'Warranty')
        self.assertEqual(tree['children'][0]['content']['en'], {'html': '<p>Free shipping</p>'})
        self.assertEqual(tree['children'][1]['content']['en']['items'],
                         [{'icon': 'Truck', 'text': ''}, {'icon': 'Check', 'text': 'Warranty'}])
        with self.assertRaises(HTTPException):
            translate._set_node(tree, {'node_id': 'n_gone01', 'from': 'ar', 'to': 'en', 'key': 'text', 'html': False}, 'x')

    def test_writes_into_the_menu(self):
        value = json.loads(json.dumps(LIVE))
        translate._set_chrome(value, {'path': 'header.bar_links.0', 'type': 'link', 'from': 'ar', 'to': 'en'}, 'Laptops')
        translate._set_chrome(value, {'path': 'footer.lines.0', 'type': 'line', 'from': 'ar', 'to': 'en'}, 'Wirya, Suez')
        self.assertEqual(value['header']['bar_links'][0]['labels'], {'ar': 'لابتوبات', 'en': 'Laptops'})
        self.assertEqual(value['footer']['lines'][0], {'ar': 'وريا · السويس', 'en': 'Wirya, Suez'})
        with self.assertRaises(HTTPException):
            translate._set_chrome(value, {'path': 'header.links.0', 'type': 'link', 'from': 'ar', 'to': 'en'}, 'x' * 41)


class Checklist(Base):
    async def test_the_menu_item_counts_links_flags_unlinked_pages_and_blocks_a_conflict(self):
        track = page('track')
        s = snap([page('home'), track], record={'pages': {str(track.id): {'role': 'track', 'hash': 'x'}}})
        sv = pub.survey(s, HOST, SLUG, {})
        with patch.object(pub, '_products_item', AsyncMock(return_value=[])):
            items = {i['id']: i for i in await pub.checklist(MagicMock(), s, sv)}
        self.assertEqual({k: items['menu'][k] for k in ('level', 'ok', 'count', 'unlinked', 'draft')},
                         {'level': 'can_wait', 'ok': False, 'count': 3, 'unlinked': ['track'], 'draft': False})
        self.assertEqual(items['menu']['fix'], {'kind': 'simple', 'screen': 'menu'})
        changed = dict(LIVE, footer={'lines': [], 'links': []})
        s = snap([page('home')], record={menu.DRAFT: changed, menu.BASE: '0' * 64})
        sv = pub.survey(s, HOST, SLUG, {})
        self.assertEqual(sv.chrome, 'conflict')
        with patch.object(pub, '_products_item', AsyncMock(return_value=[])):
            items = {i['id']: i for i in await pub.checklist(MagicMock(), s, sv)}
        self.assertEqual((items['menu']['level'], items['menu']['ok'], items['menu']['conflict']), ('must', False, True))

    async def test_the_view_counts_the_menu_draft(self):
        changed = dict(LIVE, footer={'lines': [], 'links': []})
        s = snap([page('home')], record={menu.DRAFT: changed, menu.BASE: site_service.settings_token(LIVE)})
        sv = pub.survey(s, HOST, SLUG, {'home': SimpleNamespace(enabled=True, allow_connected_data=False, approved_sources=[])})
        self.assertEqual(sv.pending, [])
        self.assertEqual(pub._view(s, sv, [])['chrome'], {'pending': True, 'conflict': False})


class Press(Base):
    async def test_a_menu_draft_alone_is_published_and_refreshes_every_activation(self):
        changed = dict(LIVE, footer={'lines': [], 'links': []})
        s = snap([page('home')], record={menu.DRAFT: changed, menu.BASE: site_service.settings_token(LIVE)})
        db = MagicMock()
        db.flush, db.commit, db.rollback, db.execute = AsyncMock(), AsyncMock(), AsyncMock(), AsyncMock()
        acts = {'home': SimpleNamespace(enabled=True, allow_connected_data=False, approved_sources=[])}
        with patch.object(pub, 'load_snapshot', AsyncMock(return_value=s)), \
                patch.object(pub, '_host_and_slug', AsyncMock(return_value=(HOST, SLUG))), \
                patch.object(pub, '_activations', AsyncMock(return_value=acts)), \
                patch.object(pub, 'checklist', AsyncMock(return_value=[])), \
                patch.object(pub, 'publish_view', AsyncMock(return_value={})), \
                patch.object(site_service, 'resolved_settings', AsyncMock(return_value=changed)), \
                patch('app.platform.audit.service.log', AsyncMock()) as audit:
            out = await pub.publish_all(db, SimpleNamespace(audience_version=site_service.AUDIENCE_POLICY_CONNECTED,
                                                            state_token=simple.state_token(s)), SimpleNamespace(id=None))
        self.assertEqual(out['result'], 'published')
        self.assertEqual(out['menu'], 'published')
        self.assertEqual(s.settings_row.value, changed)
        self.assertNotIn(menu.DRAFT, json.loads(s.record_row.value))
        sql = str(db.execute.await_args_list[-1].args[0])
        self.assertIn('UPDATE site_activation SET theme', sql)
        self.assertEqual(audit.await_args.kwargs['changes']['chrome'], 'published')
        db.commit.assert_awaited_once()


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

    def test_every_route_needs_site_design(self):
        self.perms = {'inventory'}
        for method, path in (('GET', '/site/simple/menu'), ('PUT', '/site/simple/menu'), ('POST', '/site/simple/menu/discard'),
                             ('GET', '/site/simple/translations'), ('PUT', '/site/simple/translations')):
            self.assertEqual(self.client.request(method, path, json={}).status_code, 403, path)

    def test_the_bodies_are_strict(self):
        r = self.client.put('/site/simple/menu', json={**json.loads(body().model_dump_json()), 'colors': {}})
        self.assertEqual(r.status_code, 422)
        r = self.client.put('/site/simple/translations', json={'token': 'a' * 64, 'changes': []})
        self.assertEqual(r.status_code, 422)

    def test_off_while_the_flag_is_off(self):
        with patch('app.platform.site.simple_flag.simple_studio_enabled', AsyncMock(return_value=False)):
            self.assertEqual(self.client.get('/site/simple/menu').status_code, 404)
            self.assertEqual(self.client.get('/site/simple/translations').status_code, 404)


if __name__ == '__main__':
    unittest.main()
