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
        from app.platform.site.router import pages_router, settings_router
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
        for r in (router, pages_router, settings_router):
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


if __name__ == '__main__':
    unittest.main()
