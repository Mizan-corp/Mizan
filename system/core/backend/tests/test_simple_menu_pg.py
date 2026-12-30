"""The menu and page bottom, and texts fixed in place, against a real migrated Postgres (Phase 3).

A workspace built by the kit and published once is live. Then:
- the kit joins the visitor pages nothing links to into the menu as a draft (Wirya's /track and
  /account), and a rebuild does not offer them again once the owner took one out;
- the menu screen's edits wait as a draft: the live settings and every public activation keep
  the old header until «انشر», which publishes the draft with the pages and refreshes them all;
- an edit in the advanced Studio under a draft is a conflict «انشر» refuses until the owner
  chooses; discarding returns to the live menu;
- a text written in Arabic only gets its English through /site/simple/translations into the page
  draft, a title and a menu label likewise, and the English page shows it after «انشر».

Skipped unless MIZAN_SIMPLE_DB names a migrated database (see test_simple_publish_pg.py).
"""
import json
import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '')
AUDIENCE = 'mizan.site-audience.connected-data.v1'


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class LiveMenuTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.activities.general.modules.inventory.models.product import Category, Product
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant

        install_tenancy_events()
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.slug = 'simple-menu-' + uuid.uuid4().hex[:8]
        self.tid = uuid.uuid4()
        cat = uuid.uuid4()
        async with self.sm() as s:
            s.add(Tenant(id=self.tid, name='Simple menu', slug=self.slug, active_modules=['inventory', 'website', 'repairs']))
            await s.flush()
            s.add(Category(id=cat, tenant_id=self.tid, name='مشروبات'))
            await s.flush()
            s.add(Product(id=uuid.uuid4(), tenant_id=self.tid, name='شاي', name_en='Tea', retail_price=10, category_id=cat))
            await s.commit()
        self.patches = [patch('app.core.config.settings.SIMPLE_STUDIO_WORKSPACES', self.slug),
                        patch('app.core.config.settings.PUBLIC_SITE_HOST', '{slug}-c.shop.test')]
        for p in self.patches:
            p.start()
        self.app = self._app()

    async def asyncTearDown(self):
        from sqlalchemy import text

        for p in reversed(self.patches):
            p.stop()
        async with self.engine.begin() as conn:
            await conn.execute(text('DELETE FROM site_activation WHERE tenant_id = :t'), {'t': self.tid})
            for table in ('site_page_revisions', 'site_page_draft_snapshots'):
                await conn.execute(text(f'DELETE FROM {table} WHERE page_id IN (SELECT id FROM site_pages WHERE tenant_id = :t)'),
                                   {'t': self.tid})
            for table in ('site_pages', 'site_settings', 'audit_log', 'store_settings', 'products', 'categories'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': self.tid})
        await self.engine.dispose()

    def _app(self):
        from fastapi import FastAPI

        from app.db.base import get_db
        from app.dependencies import get_current_user
        from app.platform.site.module_menu import module_menu_router
        from app.platform.site.router import pages_router, settings_router
        from app.platform.site.simple.preview import router as preview_router
        from app.platform.site.simple.router import router
        from app.platform.tenancy.context import current_tenant_id

        app = FastAPI()

        @app.middleware('http')
        async def bind(request, call_next):
            token = current_tenant_id.set(self.tid)
            try:
                return await call_next(request)
            finally:
                current_tenant_id.reset(token)

        async def user():
            return SimpleNamespace(id=None, full_name='Owner', tenant_id=self.tid,
                                   effective_permissions=frozenset({'site.design', 'site.messages', 'inventory'}))

        async def db():
            async with self.sm() as session:
                yield session

        app.dependency_overrides[get_current_user] = user
        app.dependency_overrides[get_db] = db
        for r in (router, preview_router, pages_router, settings_router, module_menu_router):
            app.include_router(r)
        return app

    async def call(self, method, path, body=None):
        import httpx

        transport = httpx.ASGITransport(app=self.app)
        async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
            return await client.request(method, path, json=body)

    async def ok(self, method, path, body=None):
        res = await self.call(method, path, body)
        self.assertLess(res.status_code, 300, f'{method} {path}: {res.status_code} {res.text[:400]}')
        return res.json()

    async def settings(self):
        return (await self.ok('GET', '/site/settings'))['value']

    async def themes(self):
        from sqlalchemy import text
        async with self.engine.connect() as conn:
            rows = (await conn.execute(text('SELECT page_path, theme FROM site_activation WHERE tenant_id = :t'),
                                       {'t': self.tid})).all()
        return {r.page_path: r.theme for r in rows}

    async def build(self, sells=None):
        from app.activities.general.modules.inventory.storefront import cards
        state = await self.ok('GET', '/site/simple/state')
        return await self.ok('POST', '/site/simple/build', {
            'state_token': state['state_token'], 'name': {'ar': 'شاي وقهوة', 'en': 'Tea and coffee'},
            'whatsapp': '01012345678', 'logo': {'kind': 'none'}, 'colors': {'primary': '#B3412A', 'dark': '#2B1712'},
            'languages': ['ar', 'en'], 'activity': 'retail',
            'sells': sells or {'products': True, 'services': False, 'track': False, 'accounts': False},
            'products': {'selection': 'all_active', 'show_prices': True, 'show_images': False, 'currency': 'EGP',
                         'consent_version': cards.SCHEMA_V5, 'wording': 'mizan.simple-studio.products.v2'}})

    async def press(self):
        view = await self.ok('GET', '/site/simple/publish')
        return await self.call('POST', '/site/simple/publish', {'audience_version': AUDIENCE, 'state_token': view['state_token']})

    async def test_menu_draft_join_conflict_and_translations(self):
        await self.build()
        self.assertEqual((await self.press()).status_code, 200)
        live = await self.settings()
        hrefs = [x['href'] for x in live['header']['links']]
        self.assertEqual(hrefs, ['/', '/shop', '/contact'])

        # Wirya's case: the header and footer are the owner's own (edited in the advanced
        # Studio), and the owner now offers repair tracking and accounts on the live site. The
        # kit keeps the owner's settings, and its new pages join the menu as a draft.
        current = await self.ok('GET', '/site/settings')
        await self.ok('PUT', '/site/settings', {'value': dict(current['value'], shape={'radius': 4}),
                                                'expected_token': current['edit_token']})
        live = await self.settings()
        out = await self.build({'products': True, 'services': False, 'track': True, 'accounts': True})
        self.assertEqual(out['chrome']['reason'], 'kept_live_site')
        self.assertEqual([a['slug'] for a in out['chrome'].get('menu_added', [])], ['track', 'account'])
        self.assertEqual(await self.settings(), live)
        menu = await self.ok('GET', '/site/simple/menu')
        self.assertTrue(menu['draft'])
        self.assertEqual([x['href'] for x in menu['header']['links']], ['/', '/shop', '/contact', '/track', '/account'])
        view = await self.ok('GET', '/site/simple/publish')
        self.assertTrue(view['chrome']['pending'])
        menu_item = next(i for i in view['checklist'] if i['id'] == 'menu')
        self.assertTrue(menu_item['ok'] and menu_item['draft'])

        # The screen: shop first, contact taken out (parked), WhatsApp added to the footer.
        body = {'token': menu['token'],
                'header': {'links': [menu['header']['links'][1], menu['header']['links'][0], menu['header']['links'][3],
                                     menu['header']['links'][4]],
                           'bar_links': menu['header']['bar_links']},
                'footer': {'lines': menu['footer']['lines'],
                           'links': menu['footer']['links'] + [{'href': 'https://wa.me/201012345678', 'labels': {'ar': 'واتساب', 'en': 'WhatsApp'}}],
                           'groups': []},
                'parked': {'header': [menu['header']['links'][2]], 'bar': [], 'footer': []}}
        saved = await self.ok('PUT', '/site/simple/menu', body)
        self.assertEqual(saved['outcome'], 'draft')
        self.assertEqual([x['href'] for x in saved['header']['links']], ['/shop', '/', '/track', '/account'])
        self.assertEqual([x['href'] for x in saved['parked']['header']], ['/contact'])
        stale = await self.call('PUT', '/site/simple/menu', body)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(await self.settings(), live)
        before_themes = await self.themes()
        self.assertTrue(all([x['href'] for x in th['header']['links']] == ['/', '/shop', '/contact'] for th in before_themes.values()))

        # A rebuild keeps the owner's draft and does not offer /track again.
        out = await self.build({'products': True, 'services': False, 'track': True, 'accounts': True})
        self.assertNotIn('menu_added', out['chrome'])
        menu = await self.ok('GET', '/site/simple/menu')
        self.assertEqual([x['href'] for x in menu['header']['links']], ['/shop', '/', '/track', '/account'])

        # Arabic-only text: a heading on the home page, then its English in place.
        pages = {p['slug']: p for p in (await self.ok('GET', '/site/pages'))['items']}
        home = await self.ok('GET', f"/site/pages/{pages['home']['id']}")
        tree = home['draft_tree']
        tree['children'].insert(1, {'id': 'n_a0a0a0a1', 'type': 'columns', 'settings': {'desktop': {'columns': 1}}, 'content': {},
                                    'children': [{'id': 'n_a0a0a0a2', 'type': 'column', 'settings': {}, 'content': {}, 'children': [
                                        {'id': 'n_a0a0a0a3', 'type': 'heading', 'settings': {'desktop': {'level': 2}},
                                         'content': {'ar': {'text': 'عرض الأسبوع'}}}]}]})
        await self.ok('PUT', f"/site/pages/{pages['home']['id']}/draft", {'tree': tree})
        tr = await self.ok('GET', '/site/simple/translations')
        heading = next(i for i in tr['items'] if i['kind'] == 'node' and i['source'] == 'عرض الأسبوع')
        self.assertEqual((heading['from'], heading['to'], heading['key']), ('ar', 'en', 'text'))
        done = await self.ok('PUT', '/site/simple/translations', {'token': tr['token'], 'changes': [{'id': heading['id'], 'value': 'Offer of the week'}]})
        self.assertEqual(done['saved'], 1)
        self.assertNotIn(heading['id'], {i['id'] for i in done['items']})
        home = await self.ok('GET', f"/site/pages/{pages['home']['id']}")
        self.assertIn('Offer of the week', json.dumps(home['draft_tree']))
        self.assertNotIn('Offer of the week', json.dumps(home['published_tree']))

        # The press publishes pages and the menu together and refreshes every activation.
        res = await self.press()
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()['menu'], 'published')
        live = await self.settings()
        self.assertEqual([x['href'] for x in live['header']['links']], ['/shop', '/', '/track', '/account'])
        self.assertTrue(all([x['href'] for x in th['header']['links']] == ['/shop', '/', '/track', '/account']
                            for th in (await self.themes()).values()))
        self.assertFalse((await self.ok('GET', '/site/simple/menu'))['draft'])
        self.assertEqual((await self.press()).json()['result'], 'nothing_to_publish')

        # A draft, then an edit in the advanced Studio under it: a conflict the press refuses.
        menu = await self.ok('GET', '/site/simple/menu')
        body = {'token': menu['token'], 'header': {'links': menu['header']['links'][:2], 'bar_links': menu['header']['bar_links']},
                'footer': {'lines': menu['footer']['lines'], 'links': menu['footer']['links'], 'groups': []},
                'parked': menu['parked']}
        await self.ok('PUT', '/site/simple/menu', body)
        current = await self.ok('GET', '/site/settings')
        changed = dict(current['value'], shape={'radius': 6})
        await self.ok('PUT', '/site/settings', {'value': changed, 'expected_token': current['edit_token']})
        view = await self.ok('GET', '/site/simple/publish')
        self.assertTrue(view['chrome']['conflict'])
        self.assertIn('menu', view['blocking'])
        refused = await self.press()
        self.assertEqual(refused.status_code, 409)
        menu = await self.ok('POST', '/site/simple/menu/discard')
        self.assertFalse(menu['draft'] or menu['conflict'])
        self.assertEqual(len(menu['header']['links']), 4)

    async def test_what_a_module_brings_is_offered_once_there_is_something_and_never_adds_itself(self):
        from app.framework import public_pages

        there = []

        async def nothing(*_):
            return None

        async def entries(db, ctx):
            return there

        async def dead():
            view = await self.ok('GET', '/site/simple/publish')
            return next(i for i in view['checklist'] if i['id'] == 'links').get('count') or 0

        await self.build()
        self.assertEqual((await self.press()).status_code, 200)
        notes = public_pages.PublicPages(prefix='notes', name=('ملاحظات', 'Notes'), read=nothing, entries=entries, module='repairs')
        with patch.object(public_pages, '_all', return_value=(notes,)):
            self.assertNotIn('notes', [x['slug'] for x in (await self.ok('GET', '/site/simple/menu'))['pages']])
            there.append(public_pages.Entry('', ('ar',)))
            menu = await self.ok('GET', '/site/simple/menu')
            self.assertEqual([x['titles'] for x in menu['pages'] if x['slug'] == 'notes'], [{'ar': 'ملاحظات', 'en': 'Notes'}])
            self.assertNotIn('/notes', [x['href'] for x in menu['header']['links']])
            await self.ok('PUT', '/site/simple/menu', {
                'token': menu['token'], 'header': {'links': [*menu['header']['links'], {'href': '/notes', 'labels': {'ar': 'ملاحظات'}}],
                                                   'bar_links': menu['header']['bar_links']},
                'footer': menu['footer'], 'parked': menu['parked']})
            self.assertEqual(await dead(), 0)
            there.clear()  # the last one was taken off the site
            self.assertGreater(await dead(), 0)

    async def test_a_modules_strip_is_a_section_the_shop_can_add(self):
        from app.framework import public_pages

        there = []

        async def nothing(*_):
            return None

        async def entries(db, ctx):
            return there

        async def newest(db, ctx, count):
            return [public_pages.Card('one', 'الأولى')][:count]

        async def kind():
            return next(k for k in (await self.ok('GET', '/site/simple/sections'))['kinds'] if k['kind'] == 'module:notes')

        await self.build()
        home = next(p for p in (await self.ok('GET', '/site/pages'))['items'] if p['slug'] == 'home')
        tree = (await self.ok('GET', f"/site/pages/{home['id']}"))['draft_tree']
        body = {'page_id': home['id'], 'tree': tree, 'at': 1, 'lang': 'ar', 'options': {}}
        notes = public_pages.PublicPages(
            prefix='notes', name=('ملاحظات', 'Notes'), read=nothing, entries=entries, module='repairs',
            strip=public_pages.Strip(title=('آخر الملاحظات', 'Latest notes'), line=('سطر', 'A line'), empty=('اكتب واحدة الأول.', 'Write one first.'), read=newest))
        with patch.object(public_pages, '_all', return_value=(notes,)):
            self.assertEqual((await kind())['reason'], 'اكتب واحدة الأول.')
            self.assertEqual((await self.call('POST', '/site/simple/sections/module:notes', body)).status_code, 422)
            there.append(public_pages.Entry('', ('ar',)))
            got = await kind()
            self.assertEqual((got['reason'], got['name'], got['line']), (None, {'ar': 'آخر الملاحظات', 'en': 'Latest notes'}, {'ar': 'سطر', 'en': 'A line'}))
            rows = (await self.ok('POST', '/site/simple/sections/module:notes', body))['rows']
            shown = await self.ok('POST', '/site/simple/preview', {'page_id': home['id'], 'language': 'ar', 'device': 'mobile',
                                                                  'tree': {**tree, 'children': [*tree['children'], *rows]}})
            self.assertIn('آخر الملاحظات</h2>', shown['html'])
            self.assertIn('الأولى</h3>', shown['html'])
        self.assertEqual((await self.call('POST', '/site/simple/sections/module:notes', body)).status_code, 404)  # nobody brings it

    async def test_a_module_that_looks_the_site_up_for_its_pages_is_asked_once(self):
        """The Studio asks a module for its pages, and the first one (the guides) answered from what the Studio loads."""
        from app.framework import public_pages
        from app.platform.site.simple.service import load_snapshot

        asked = []

        async def entries(db, ctx):
            asked.append(ctx.audience)
            if len(asked) > 5:
                raise AssertionError('asked without end')
            snap = await load_snapshot(db)
            return [public_pages.Entry('', tuple(snap.pages[0].titles))]

        async def nothing(*_):
            return None

        await self.build()
        with patch.object(public_pages, '_all', return_value=(public_pages.PublicPages(
                prefix='notes', name=('ملاحظات', 'Notes'), read=nothing, entries=entries, module='repairs'),)):
            for n in (1, 2):
                self.assertIn('notes', [x['slug'] for x in (await self.ok('GET', '/site/simple/menu'))['pages']])
                self.assertEqual(len(asked), n)

    async def test_a_modules_pages_join_the_menu_with_one_press_and_are_asked_for_once(self):
        from app.framework import public_pages

        there = []

        async def nothing(*_):
            return None

        async def entries(db, ctx):
            return there

        async def offered(address='notes'):
            return (await self.ok('GET', f'/site/module-menu/{address}'))['offered']

        async def say(add, address='notes'):
            return await self.call('POST', f'/site/module-menu/{address}', {'add': add})

        def paths(value, part='header'):
            return [x['href'] for x in value[part]['links']]

        def brings(*names):
            return patch.object(public_pages, '_all', return_value=tuple(
                public_pages.PublicPages(prefix=n, name=('ملاحظات', 'Notes'), read=nothing, entries=entries, module='repairs') for n in names))

        with brings('notes'):
            self.assertFalse(await offered())  # no site yet
        await self.build()
        with brings('notes', 'tips', 'shop'):
            self.assertFalse(await offered())  # nothing to show yet
            self.assertEqual((await say(True)).status_code, 409)
            there.append(public_pages.Entry('', ('ar',)))
            self.assertEqual((await self.press()).status_code, 200)
            self.assertTrue(await offered())
            self.assertFalse(await offered('shop'))  # the shop has a page of its own there
            self.assertFalse(await offered('nobody'))
            self.assertEqual((await say(True, 'nobody')).status_code, 404)

            # A menu being edited, with a link taken out, waits for «انشر»: the yes adds to both and publishes nothing of it.
            menu = await self.ok('GET', '/site/simple/menu')
            contact = menu['header']['links'][-1]
            put = {'token': menu['token'], 'header': {'links': menu['header']['links'][:-1], 'bar_links': menu['header']['bar_links']},
                   'footer': {k: menu['footer'][k] for k in ('lines', 'links', 'groups', 'follows')},
                   'parked': {**menu['parked'], 'header': [contact]}}
            self.assertEqual((await self.ok('PUT', '/site/simple/menu', put))['outcome'], 'draft')
            before = await self.themes()
            self.assertEqual((await say(True)).json(), {'where': 'header'})
            live = await self.settings()
            self.assertEqual(paths(live), ['/', '/shop', '/contact', '/notes'])
            self.assertEqual(live['header']['links'][-1]['labels'], {'ar': 'ملاحظات', 'en': 'Notes'})
            after = await self.themes()
            self.assertEqual({p: paths(t) for p, t in after.items()}, {p: [*paths(t), '/notes'] for p, t in before.items()})
            for path, theme in after.items():
                self.assertEqual({k: v for k, v in theme.items() if k not in ('header', 'footer')},
                                 {k: v for k, v in before[path].items() if k not in ('header', 'footer')})
            menu = await self.ok('GET', '/site/simple/menu')
            self.assertEqual((menu['draft'], menu['conflict'], [x['href'] for x in menu['header']['links']]),
                             (True, False, ['/', '/shop', '/notes']))
            self.assertFalse(await offered())
            self.assertEqual((await say(True)).status_code, 409)
            self.assertEqual((await self.press()).status_code, 200)
            self.assertEqual(paths(await self.settings()), ['/', '/shop', '/notes'])

            # Taken out in the advanced editor, or answered no: not asked again.
            now = await self.ok('GET', '/site/settings')
            now['value']['header']['links'].pop()
            now['value']['footer']['links'] = []
            await self.ok('PUT', '/site/settings', {'value': now['value'], 'expected_token': now['edit_token']})
            self.assertFalse(await offered())
            self.assertTrue(await offered('tips'))
            kept = await self.settings()
            self.assertEqual((await say(False, 'tips')).json(), {'where': None})
            self.assertEqual(await self.settings(), kept)
            self.assertFalse(await offered('tips'))

    async def test_a_full_menu_leaves_a_modules_pages_the_page_bottom(self):
        from types import SimpleNamespace

        from app.platform.site.module_menu import _join

        links = [{'label': str(n), 'labels': {'ar': str(n)}, 'href': f'/p{n}'} for n in range(8)]
        page = SimpleNamespace(slug='notes', titles={'ar': 'ملاحظات', 'en': 'Notes'})
        value, where = _join({'header': {'links': links}, 'footer': {'lines': [], 'links': []}}, page, ['ar'], None)
        self.assertEqual((where, len(value['header']['links']), value['footer']['links']),
                         ('footer', 8, [{'label': 'ملاحظات', 'labels': {'ar': 'ملاحظات'}, 'href': '/notes'}]))
        full = {'header': {'links': links}, 'footer': {'lines': [], 'links': links}}
        self.assertEqual(_join(full, page, ['ar'], None), (full, None))

    async def test_the_pages_of_every_module_there_is_open_with_the_studio_and_never_load_it(self):
        """The modules themselves, not a made-up one: their pages and the Studio's menu, together, for one shop."""
        from sqlalchemy import text

        from app.framework import public_pages
        from app.framework.storefront_runtime import SourceContext
        from app.platform.tenancy.context import bind_tenant

        await self.build()
        async with self.engine.begin() as conn:
            await conn.execute(text('UPDATE tenants SET active_modules = CAST(:m AS jsonb) WHERE id = :t'), {
                't': self.tid, 'm': json.dumps(['inventory', 'website', 'repairs', *(p.module for p in public_pages._all())])})
        await self.ok('GET', '/site/simple/menu')
        with patch('app.platform.site.simple.service.load_snapshot', side_effect=AssertionError('a visitor would load the Studio')):
            for pages in public_pages._all():
                with self.subTest(pages.module):
                    async with self.sm() as s:
                        await bind_tenant(s, self.tid)
                        ctx = SourceContext(self.tid, 'ar', frozenset([pages.module]), audience='public')
                        await pages.entries(s, ctx)
                        await pages.read(s, ctx, '')
                        self.assertIsNone(await pages.read(s, ctx, 'no-such-page'))
                        if pages.strip:
                            await pages.strip.read(s, ctx, 3)
                        if pages.photo_shown:
                            self.assertFalse(await pages.photo_shown(s, ctx, '/uploads/none.webp'))


if __name__ == '__main__':
    unittest.main()
