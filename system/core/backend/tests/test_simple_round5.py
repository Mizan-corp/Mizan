"""Owner trial round 5 in the Simple Studio.

- «المحل»: the shop's name per language, the logo and «show the name next to the logo» are one
  card. On a live site they wait in the menu draft for «انشر»; the view says what each language's
  visitors read, by render.py's rule (no name next to a logo unless asked).
- «زي القائمة»: the page bottom can follow the menu: the menu's links first, then its own. The kit
  turns it on for the header and footer it writes, never for an owner's footer; a page that joins
  the menu joins the page bottom with it.
- One main heading on the home page: the kit's pages have at most one level-1 heading, and the
  checklist offers to take an advanced-Studio title card off a home page that has two.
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
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.models.registry import load_all_models  # noqa: E402

load_all_models()
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db.base import get_db  # noqa: E402
from app.dependencies import get_current_user  # noqa: E402
from app.platform.site import render  # noqa: E402
from app.platform.site import service as site_service  # noqa: E402
from app.platform.site.simple import menu, titles  # noqa: E402
from app.platform.site.simple import publish as pub  # noqa: E402
from app.platform.site.simple import service as simple  # noqa: E402
from test_simple_menu import HOST, LIVE, SLUG, Base, link, page, snap  # noqa: E402
from test_simple_menu import body as menu_body  # noqa: E402

LOGO = '/uploads/site/logo-wirya.png'


def shop(**over):
    value = {'token': 'a' * 64, 'name': {'ar': 'وريا', 'en': 'Wirya'}, 'logo': LOGO, 'show_name': False}
    value.update(over)
    return menu.ShopIn.model_validate(value)


def hrefs(links):
    return [x['href'] for x in links]


class Shop(unittest.TestCase):
    def test_name_per_language_logo_and_the_name_next_to_it(self):
        out = menu.apply_shop(LIVE, shop(), ['ar', 'en'])
        header = out['header']
        self.assertEqual((header['brand'], header['brand_labels'], header['logo']), ('وريا', {'en': 'Wirya'}, LOGO))
        # No alt of its own: the logo reads as the name in the page's language.
        self.assertNotIn('logo_alt', header)
        custom = menu.apply_shop(dict(LIVE, header=dict(LIVE['header'], logo_alt='شعار وريا الأزرق')), shop(), ['ar', 'en'])
        self.assertEqual(custom['header']['logo_alt'], 'شعار وريا الأزرق')
        named = menu.apply_shop(dict(LIVE, header=dict(LIVE['header'], logo=LOGO, logo_alt='وريا')), shop(), ['ar', 'en'])
        self.assertNotIn('logo_alt', named['header'])
        self.assertNotIn('show_brand_with_logo', header)
        self.assertEqual(out['footer'], LIVE['footer'])
        self.assertEqual(hrefs(header['links']), hrefs(LIVE['header']['links']))
        self.assertEqual(menu.shop_view(header), {'name': {'ar': 'وريا', 'en': 'Wirya'}, 'logo': LOGO, 'show_name': False})
        shown = menu.apply_shop(LIVE, shop(show_name=True), ['ar', 'en'])['header']
        self.assertTrue(shown['show_brand_with_logo'])
        # No logo: the name is the header, and the switch has nothing to say.
        bare = menu.apply_shop(LIVE, shop(logo='', show_name=True), ['ar', 'en'])['header']
        self.assertEqual({k for k in ('logo', 'logo_alt', 'show_brand_with_logo') if k in bare}, set())
        # An English-only site's plain name is the English one.
        en = menu.apply_shop(LIVE, shop(name={'ar': 'وريا', 'en': 'Wirya'}), ['en'])['header']
        self.assertEqual((en['brand'], en['brand_labels']), ('Wirya', {'ar': 'وريا'}))
        same = menu.apply_shop(LIVE, shop(name={'ar': 'وريا', 'en': 'وريا'}), ['ar', 'en'])['header']
        self.assertNotIn('brand_labels', same)

    def test_the_header_draws_what_the_view_says(self):
        # The view is what the screen's preview draws: the public header must agree, per language.
        for show in (False, True):
            header = menu.apply_shop(LIVE, shop(show_name=show), ['ar', 'en'])['header']
            view = menu.shop_view(header)
            for lang in ('ar', 'en'):
                html = render._theme_chrome({'header': header}, lang=lang)[0]
                self.assertIn(LOGO, html)
                self.assertEqual('class="mz-site-brand"' in html, show, (lang, show))
                if show:
                    self.assertIn(f'>{view["name"][lang]}</span>', html)
                self.assertIn(f'alt="{view["name"][lang]}"', html)
        bare = menu.apply_shop(LIVE, shop(logo=''), ['ar', 'en'])['header']
        for lang in ('ar', 'en'):
            html = render._theme_chrome({'header': bare}, lang=lang)[0]
            self.assertIn(f'>{menu.shop_view(bare)["name"][lang]}</span>', html)

    def test_refusals(self):
        with self.assertRaises(HTTPException):
            menu.apply_shop(LIVE, shop(name={'ar': ' ', 'en': ''}), ['ar', 'en'])
        with self.assertRaises(HTTPException):
            menu.apply_shop(LIVE, shop(logo='javascript:alert(1)'), ['ar', 'en'])
        with self.assertRaises(Exception):
            shop(name={'ar': 'و' * 81})
        with self.assertRaises(Exception):
            shop(colors={})

    def test_the_wizard_starts_from_the_card(self):
        header = menu.apply_shop(LIVE, shop(name={'ar': 'وريا للصيانة', 'en': 'Wirya Repairs'}), ['ar', 'en'])['header']
        answers = {'name': {'ar': 'وريا'}, 'languages': ['ar', 'en'], 'logo': {'kind': 'name', 'style': 'cairo'}}
        out = menu._answers_with_shop(answers, header)
        self.assertEqual(out['name'], {'ar': 'وريا للصيانة', 'en': 'Wirya Repairs'})
        self.assertEqual(out['logo'], {'kind': 'upload', 'url': LOGO})
        bare = menu.apply_shop(LIVE, shop(logo=None), ['ar', 'en'])['header']
        self.assertEqual(menu._answers_with_shop(out, bare)['logo'], {'kind': 'none'})
        self.assertEqual(answers['name'], {'ar': 'وريا'})   # the input is not mutated


class ShopWrite(Base):
    async def test_a_live_site_gets_a_draft_and_the_view_reads_it(self):
        s = snap(record={'answers': {'languages': ['ar', 'en'], 'name': {'ar': 'وريا'}, 'logo': {'kind': 'none'}}})
        db = MagicMock()
        db.commit, db.rollback = AsyncMock(), AsyncMock()
        with patch.object(simple, 'load_snapshot', AsyncMock(return_value=s)), \
                patch('app.platform.audit.service.log', AsyncMock()) as audit:
            out = await menu.put_shop(db, shop(token=menu.token(s)), SimpleNamespace(id=None, full_name='Owner'))
        self.assertEqual(out['outcome'], 'draft')
        self.assertEqual(s.settings_row.value, LIVE)
        stored = json.loads(s.record_row.value)
        self.assertEqual(stored[menu.DRAFT]['header']['logo'], LOGO)
        self.assertEqual(stored['answers']['name'], {'ar': 'وريا', 'en': 'Wirya'})
        self.assertEqual(audit.await_args.args[1:3], ('site_simple_shop', 'draft'))

    async def test_saving_with_no_change_leaves_no_draft(self):
        """Round 6: «احفظ» on the card with nothing changed made a pending change, because the save
        rewrote the header (an alt that was the name dropped, a name moved into per-language
        labels) although visitors read the same. Now it writes nothing."""
        live = site_service.check_settings({**LIVE, 'header': {**LIVE['header'], 'brand': 'وريا', 'logo': LOGO, 'logo_alt': 'وريا'}})
        for record in ({}, {menu.DRAFT: None}):
            s = snap(settings=live, record={k: v for k, v in record.items() if v is not None})
            db = MagicMock()
            db.commit, db.rollback = AsyncMock(), AsyncMock()
            view = menu.shop_view(live['header'])
            same = shop(token=menu.token(s), name=view['name'], logo=view['logo'], show_name=view['show_name'])
            with patch.object(simple, 'load_snapshot', AsyncMock(return_value=s)), \
                    patch('app.platform.audit.service.log', AsyncMock()):
                out = await menu.put_shop(db, same, SimpleNamespace(id=None, full_name='Owner'))
            self.assertEqual(out['outcome'], 'unchanged')
            self.assertNotIn(menu.DRAFT, json.loads(s.record_row.value))
            self.assertFalse(menu.pending(s))

    def test_what_visitors_read_is_compared_not_how_it_is_written(self):
        plain = {**LIVE, 'header': {**LIVE['header'], 'links': [{'label': 'الرئيسية', 'href': '/'}]}}
        labelled = {**LIVE, 'header': {**LIVE['header'], 'links': [{'label': 'الرئيسية', 'labels': {'ar': 'الرئيسية', 'en': 'الرئيسية'}, 'href': '/'}]}}
        self.assertEqual(menu.visible(plain), menu.visible(labelled))
        self.assertIs(menu.unless_same(labelled, plain), plain)
        renamed = {**LIVE, 'header': {**LIVE['header'], 'links': [{'label': 'البيت', 'href': '/'}]}}
        self.assertIs(menu.unless_same(renamed, plain), renamed)
        no_bar = {**LIVE, 'header': {k: v for k, v in LIVE['header'].items() if k != 'bar_links'}}
        self.assertEqual(menu.visible({**no_bar, 'header': {**no_bar['header'], 'bar_links': []}}), menu.visible(no_bar))
        self.assertNotEqual(menu.visible({**LIVE, 'colors': {'light': {'primary': '#000000'}}}), menu.visible(LIVE))

    async def test_a_stale_token_is_refused(self):
        s = snap()
        db = MagicMock()
        db.rollback = AsyncMock()
        with patch.object(simple, 'load_snapshot', AsyncMock(return_value=s)):
            with self.assertRaises(HTTPException) as caught:
                await menu.put_shop(db, shop(), SimpleNamespace(id=None))
        self.assertEqual(caught.exception.status_code, 409)


class Follow(unittest.TestCase):
    def test_the_menu_then_the_page_bottom_own(self):
        out = menu.follow(LIVE)
        self.assertEqual(hrefs(out['footer']['links']), ['/', '/shop', '/contact', '/policies'])
        self.assertEqual(out['footer']['lines'], LIVE['footer']['lines'])
        self.assertEqual(hrefs(menu.footer_own(out)), ['/policies'])
        self.assertTrue(menu.following(out, True))
        self.assertFalse(menu.following(out, None))
        self.assertFalse(menu.following(LIVE, True))
        self.assertIsNone(menu.follow(LIVE, [link(f'/x{i}', 'x') for i in range(6)]))

    def test_the_screen_switches_it_and_sends_only_the_own_links(self):
        b = menu_body(footer={'lines': [], 'links': [{'href': '/policies', 'labels': {'ar': 'السياسات'}}],
                              'groups': [], 'follows': True})
        out = menu.apply(LIVE, b)
        self.assertEqual(hrefs(out['footer']['links']), ['/shop', '/', '/policies'])
        # Too many for the page bottom is said, not cut.
        b = menu_body(footer={'lines': [], 'groups': [], 'follows': True,
                              'links': [{'href': f'/x{i}', 'labels': {'ar': 'x'}} for i in range(7)]})
        with self.assertRaises(HTTPException):
            menu.apply(LIVE, b)
        # Left out, the footer is the list the screen sent, as before.
        plain = menu.apply(LIVE, menu_body())
        self.assertEqual(hrefs(plain['footer']['links']), ['https://wa.me/201067790350'])

    def test_the_view_shows_the_own_links_while_it_follows(self):
        followed = menu.follow(LIVE)
        v = menu.view(snap(settings=followed, record={menu.FOLLOWS: True}, live=False), ['ar', 'en'])
        self.assertTrue(v['footer']['follows'])
        self.assertEqual(hrefs(v['footer']['links']), ['/policies'])
        # An advanced-Studio edit that broke the order shows the switch off with the whole list.
        broken = dict(followed, footer=dict(followed['footer'], links=followed['footer']['links'][::-1]))
        v = menu.view(snap(settings=broken, record={menu.FOLLOWS: True}, live=False), ['ar', 'en'])
        self.assertFalse(v['footer']['follows'])
        self.assertEqual(len(v['footer']['links']), 4)

    def test_a_page_that_joins_the_menu_joins_the_page_bottom(self):
        followed = menu.follow(LIVE)
        value, added, _, _ = menu.join_pages(followed, [('track', page('track'))], ['ar', 'en'], [], follows=True)
        self.assertEqual(added, [{'role': 'track', 'slug': 'track', 'where': 'header'}])
        self.assertEqual(hrefs(value['footer']['links']), ['/', '/shop', '/contact', '/track', '/policies'])
        value, _, _, _ = menu.join_pages(LIVE, [('track', page('track'))], ['ar', 'en'], [])
        self.assertEqual(hrefs(value['footer']['links']), ['/policies'])


class KitFollows(Base):
    def build(self, s, **over):
        from test_simple_kit_idempotency import body as build_body
        return simple.plan_build(s, build_body(**over), can_products=True, can_services=True)

    def test_the_kit_turns_it_on_for_its_own_footer_and_stays_idempotent(self):
        from test_simple_kit_idempotency import snapshot as ksnap
        first = self.build(ksnap(settings={}))
        self.assertTrue(first.record[menu.FOLLOWS])
        header, footer = first.settings['header']['links'], first.settings['footer']['links']
        self.assertEqual(hrefs(footer[:len(header)]), hrefs(header))
        self.assertIn('/policies', hrefs(footer))
        from test_simple_kit_idempotency import applied
        again = self.build(applied(ksnap(settings={}), first))
        self.assertEqual(again.chrome['action'], 'unchanged')
        self.assertFalse(again.record_changed)

    def test_an_owner_who_turned_it_off_keeps_it_off(self):
        from test_simple_kit_idempotency import snapshot as ksnap
        first = self.build(ksnap(settings={}))
        record = dict(first.record, **{menu.FOLLOWS: False})
        again = self.build(ksnap(settings=first.settings, record=record), colors={'primary': '#112233', 'dark': '#000000'})
        self.assertEqual(again.chrome['action'], 'refresh')
        self.assertFalse(again.record[menu.FOLLOWS])
        self.assertEqual(hrefs(again.settings['footer']['links']), ['/policies', '/contact'])

    def test_an_owner_footer_is_offered_never_switched(self):
        from test_simple_kit_idempotency import snapshot as ksnap
        owner = site_service.check_settings({'header': {'brand': 'وريا', 'links': [link('/', 'الرئيسية')]},
                                             'footer': {'lines': [], 'links': [link('/about', 'عنّا')]}})
        built = self.build(ksnap(settings=owner, live=True), sells={'products': True, 'services': True, 'track': True,
                                                                    'accounts': False})
        self.assertEqual(built.chrome['action'], 'keep')
        self.assertNotIn(menu.FOLLOWS, built.record)
        draft = built.record[menu.DRAFT]
        self.assertEqual(hrefs(draft['footer']['links']), ['/about'])


def tree(*children):
    return {'id': 'n_root01', 'type': 'section', 'settings': {}, 'content': {}, 'children': list(children)}


def h(node_id, text, level):
    return {'id': node_id, 'type': 'heading', 'settings': {'desktop': {'level': level}}, 'content': {'ar': {'text': text}}}


def card(node_id, *children):
    return {'id': node_id + 'r', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
        {'id': node_id, 'type': 'column', 'settings': {'desktop': {'background': 'card'}}, 'content': {},
         'children': list(children)}]}


TITLE_CARD = card('n_card01', h('n_title1', 'الرئيسية', 1))
HERO = card('n_hero01', h('n_hero1h', 'صيانة اللابتوب في السويس', 1),
            {'id': 'n_text01', 'type': 'text', 'settings': {}, 'content': {'ar': {'html': '<p>x</p>'}}})


class HomeTitle(Base):
    def test_the_kit_pages_have_one_main_heading_at_most(self):
        from test_simple_kit_pages import build
        pages, _ = build()
        for role, p in pages.items():
            self.assertLessEqual(len(titles.main_headings(p['tree'])), 1, role)
        self.assertEqual(len(titles.main_headings(pages['home']['tree'])), 1)

    def test_a_title_card_above_a_hero_is_found_and_taken_out(self):
        t = tree(TITLE_CARD, HERO)
        found = titles.title_card(t, {'ar': 'الرئيسية', 'en': 'Home'})
        self.assertEqual(found, {'node_id': 'n_title1', 'title': {'ar': 'الرئيسية'},
                                 'hero': {'ar': 'صيانة اللابتوب في السويس'}, 'count': 2})
        out = titles.without_node(t, 'n_title1')
        self.assertEqual([c['id'] for c in out['children']], ['n_hero01r'])
        self.assertEqual(t['children'][0]['id'], 'n_card01r')   # the input is not mutated
        # A card with something else in it keeps it.
        mixed = tree(card('n_card01', h('n_title1', 'الرئيسية', 1), {'id': 'n_img001', 'type': 'image', 'settings': {},
                                                                      'content': {}}), HERO)
        kept = titles.without_node(mixed, 'n_title1')
        self.assertEqual([c['id'] for c in kept['children'][0]['children'][0]['children']], ['n_img001'])

    def test_only_a_title_card_and_only_with_another_main_heading(self):
        self.assertIsNone(titles.title_card(tree(HERO), {'ar': 'الرئيسية'}))
        self.assertIsNone(titles.title_card(tree(TITLE_CARD), {'ar': 'الرئيسية'}))
        self.assertIsNone(titles.title_card(tree(card('n_card01', h('n_title1', 'أهلًا', 1)), HERO), {'ar': 'الرئيسية'}))
        self.assertIsNone(titles.title_card(tree(card('n_card01', h('n_title1', 'الرئيسية', 2)), HERO), {'ar': 'الرئيسية'}))

    async def test_the_checklist_offers_it_for_the_home_page(self):
        home = page('home', {'ar': 'الرئيسية', 'en': 'Home'}, tree=tree(TITLE_CARD, HERO))
        s = snap([home])
        sv = pub.survey(s, HOST, SLUG, {})
        with patch.object(pub, '_products_item', AsyncMock(return_value=[])):
            items = {i['id']: i for i in await pub.checklist(MagicMock(), s, sv)}
        item = items['home_title']
        self.assertEqual((item['level'], item['ok'], item['count'], item['title'], item['page']),
                         ('can_wait', False, 2, {'ar': 'الرئيسية'}, 'home'))
        self.assertEqual(item['fix'], {'kind': 'action', 'action': 'home_title', 'node_id': 'n_title1'})
        other = page('about', {'ar': 'الرئيسية'}, tree=tree(TITLE_CARD, HERO))
        s = snap([page('home'), other])
        with patch.object(pub, '_products_item', AsyncMock(return_value=[])):
            items = {i['id'] for i in await pub.checklist(MagicMock(), s, pub.survey(s, HOST, SLUG, {}))}
        self.assertNotIn('home_title', items)

    async def test_the_fix_writes_the_draft_after_a_snapshot(self):
        home = page('home', {'ar': 'الرئيسية', 'en': 'Home'}, tree=tree(TITLE_CARD, HERO))
        s = snap([home])
        db = MagicMock()
        db.commit, db.rollback = AsyncMock(), AsyncMock()
        user = SimpleNamespace(id=uuid.uuid4(), full_name='Owner')
        body = titles.HomeTitleIn(state_token=simple.state_token(s), node_id='n_title1')
        with patch.object(simple, 'load_snapshot', AsyncMock(return_value=s)), \
                patch.object(pub, '_host_and_slug', AsyncMock(return_value=(HOST, SLUG))), \
                patch.object(pub, '_activations', AsyncMock(return_value={})), \
                patch.object(pub, 'publish_view', AsyncMock(return_value={'checklist': []})), \
                patch.object(site_service, 'check_bound_tree', AsyncMock()), \
                patch.object(site_service, '_snapshot_draft', AsyncMock()) as snapshot, \
                patch('app.platform.audit.service.log', AsyncMock()):
            out = await titles.drop_home_title(db, body, user)
            self.assertEqual(out, {'checklist': []})
            snapshot.assert_awaited_once()
            self.assertEqual([c['id'] for c in home.draft_tree['children']], ['n_hero01r'])
            self.assertEqual(home.published_tree['children'][0]['id'], 'n_card01r')
            # Again: nothing left to take out.
            with self.assertRaises(HTTPException) as caught:
                await titles.drop_home_title(db, body, user)
            self.assertEqual(caught.exception.status_code, 409)


class Routes(unittest.TestCase):
    def setUp(self):
        from app.platform.site.simple import router as simple_router
        self.perms = {'site.manage'}
        app = FastAPI()

        async def user():
            return SimpleNamespace(id=uuid.uuid4(), full_name='Owner', tenant_id=uuid.uuid4(),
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

    def test_site_manage_strict_bodies_and_off_with_the_flag(self):
        self.perms = {'inventory'}
        for path in ('/site/simple/shop', '/site/simple/home-title'):
            method = 'PUT' if path.endswith('shop') else 'POST'
            self.assertEqual(self.client.request(method, path, json={}).status_code, 403, path)
        self.perms = {'site.manage'}
        r = self.client.put('/site/simple/shop', json={**json.loads(shop().model_dump_json()), 'brand': 'x'})
        self.assertEqual(r.status_code, 422)
        r = self.client.post('/site/simple/home-title', json={'state_token': 'a' * 64, 'node_id': 'n', 'x': 1})
        self.assertEqual(r.status_code, 422)
        with patch('app.platform.site.simple_flag.simple_studio_enabled', AsyncMock(return_value=False)):
            self.assertEqual(self.client.put('/site/simple/shop', json=json.loads(shop().model_dump_json())).status_code, 404)


if __name__ == '__main__':
    unittest.main()
