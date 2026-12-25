"""The product switches against a real, migrated Postgres (ADR-017 D3), with RLS on.

The same routes as test_simple_product_switches.py, but over real SQL: the photo check (a
workspace product_image file at the product's own image_url), the filters, the row lock, the
audit row, and then the site's own readers on what the switches wrote. A product switched on
is listed, is in its category's page and resolves at its own address; switched off, it is
gone from all three, with no republish.

Skipped unless MIZAN_SIMPLE_DB names a migrated database (`python manage.py db migrate`), for
example postgresql+asyncpg://postgres:postgres@127.0.0.1:5433/inventory_db. It creates one
workspace with a random slug and deletes it at the end.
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


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class LiveSwitchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.activities.general.modules.inventory.models.product import Category, Product, Subcategory
        from app.framework.files import WorkspaceFile
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant

        install_tenancy_events()
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.slug = 'simple-switches-' + uuid.uuid4().hex[:8]
        self.tid = uuid.uuid4()
        t = self.tid
        self.cat, self.sub, self.cat2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        self.a, self.b, self.c, self.d, self.e = (uuid.uuid4() for _ in range(5))
        async with self.sm() as s:
            s.add(Tenant(id=t, name='Simple switches', slug=self.slug, active_modules=['inventory', 'website']))
            await s.flush()
            s.add_all([Category(id=self.cat, tenant_id=t, name='مشروبات'), Category(id=self.cat2, tenant_id=t, name='حلويات')])
            await s.flush()
            s.add(Subcategory(id=self.sub, tenant_id=t, category_id=self.cat, name='ساخن'))
            await s.flush()
            url = f'/uploads/{t}/product_image/tea.png'
            s.add_all([
                Product(id=self.a, tenant_id=t, name='شاي', name_en='Tea', retail_price=10, image_url=url,
                        category_id=self.cat, subcategory_id=self.sub),
                # A picture link with no upload record: the site cannot show it, so it is "no photo".
                Product(id=self.b, tenant_id=t, name='قهوة', name_en='Coffee', retail_price=20,
                        image_url='https://elsewhere.example/coffee.png', category_id=self.cat),
                Product(id=self.c, tenant_id=t, name='كنافة', retail_price=30, category_id=self.cat2),
                Product(id=self.d, tenant_id=t, name='موقوف', retail_price=5, is_active=False),
                Product(id=self.e, tenant_id=t, name='مياه', retail_price=3),
            ])
            s.add(WorkspaceFile(tenant_id=t, kind='product_image', owner_id=str(self.a), url=url, size=10,
                                content_type='image/png'))
            await s.commit()
        self.app = self._app()

    async def asyncTearDown(self):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            for table in ('audit_log', 'store_settings', 'workspace_files', 'products', 'subcategories', 'categories'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': self.tid})
        await self.engine.dispose()

    def _app(self):
        from fastapi import FastAPI

        from app.activities.general.modules.inventory.storefront.router import router
        from app.db.base import get_db
        from app.dependencies import get_current_user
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
                                   effective_permissions=frozenset({'site.design', 'inventory'}))

        async def db():
            async with self.sm() as session:
                yield session

        app.dependency_overrides[get_current_user] = user
        app.dependency_overrides[get_db] = db
        app.include_router(router)
        return app

    async def call(self, method, path, body=None):
        import httpx

        transport = httpx.ASGITransport(app=self.app)
        async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
            res = await client.request(method, '/site/module-settings/inventory/simple' + path, json=body)
        return res

    async def stored(self):
        from sqlalchemy import select

        from app.platform.settings.models import StoreSetting
        from app.platform.tenancy.context import current_tenant_id

        token = current_tenant_id.set(self.tid)
        try:
            async with self.sm() as s:
                rows = (await s.execute(select(StoreSetting.key, StoreSetting.value))).all()
        finally:
            current_tenant_id.reset(token)
        return {k: json.loads(v) for k, v in rows}

    async def seed_settings(self, values):
        from app.platform.settings.models import StoreSetting
        from app.platform.tenancy.context import current_tenant_id

        token = current_tenant_id.set(self.tid)
        try:
            async with self.sm() as s:
                for key, value in values.items():
                    s.add(StoreSetting(tenant_id=self.tid, key=key, value=json.dumps(value, sort_keys=True)))
                await s.commit()
        finally:
            current_tenant_id.reset(token)

    async def readers(self, language='ar'):
        """What the visitor's readers see: the listing, the category page and each address."""
        from app.activities.general.modules.inventory.storefront import cards
        from app.framework.storefront_runtime import SourceContext
        from app.platform.tenancy.context import current_tenant_id

        ctx = SourceContext(self.tid, language, frozenset({'inventory'}), audience='public')
        token = current_tenant_id.set(self.tid)
        try:
            async with self.sm() as s:
                listing, _, _ = await cards.read_catalogue_page(s, ctx, 24, 1, link_page=True)
                category = await cards.read_category_products(s, ctx, str(self.cat), 24)
                slugs = {name: await cards.resolve_route_item_slug(s, ctx, name) for name in ('شاي', 'قهوة', 'كنافة')}
        finally:
            current_tenant_id.reset(token)
        return listing, category, slugs

    async def hidden_category(self, address):
        """The category the not-available notice offers for a product address, over real SQL."""
        from app.activities.general.modules.inventory.storefront import cards
        from app.framework.storefront_runtime import SourceContext
        from app.platform.tenancy.context import current_tenant_id

        ctx = SourceContext(self.tid, 'ar', frozenset({'inventory'}), audience='public')
        token = current_tenant_id.set(self.tid)
        try:
            async with self.sm() as s:
                return await cards.hidden_route_item_category(s, ctx, address)
        finally:
            current_tenant_id.reset(token)

    async def test_switches_end_to_end(self):
        from app.activities.general.modules.inventory.storefront import cards, provider
        from app.activities.general.modules.inventory.storefront import simple as s

        consent = {'consent_version': cards.SCHEMA_V5, 'wording': s.WORDING}
        with patch('app.core.config.settings.SIMPLE_STUDIO_WORKSPACES', 'other'):
            self.assertEqual((await self.call('GET', '')).status_code, 404)

        with patch('app.core.config.settings.SIMPLE_STUDIO_WORKSPACES', f'other,{self.slug}'):
            # A fresh workspace: nothing on the site, one real photo out of four active products.
            out = (await self.call('GET', '')).json()
            self.assertEqual(out['on_site'], [])
            self.assertEqual(out['counts'], {'active': 4, 'on_site': 0, 'no_photo': 3})
            self.assertIsNone(out['recorded_schema'])

            # Wirya's shape: P has tea and coffee, C (v3) only tea, with prices.
            await self.seed_settings({
                provider.SETTING_KEY: {'schema': provider.SCHEMA, 'products': [str(self.a), str(self.b), str(self.d)],
                                       'categories': [str(self.cat)]},
                cards.SETTING_KEY: {'schema': cards.SCHEMA_V3, 'products': [str(self.a)], 'show_price': True,
                                    'show_image': True, 'currency': 'EGP'},
            })
            out = (await self.call('GET', '')).json()
            self.assertEqual(out['on_site'], [str(self.a), str(self.b)])
            self.assertEqual(out['needs_align'], [str(self.b)])
            self.assertFalse(out['public_ready'])
            self.assertEqual(out['recorded_schema'], cards.SCHEMA_V3)

            # The filters, the photo check and the search.
            page = (await self.call('GET', '/products?filter=no_photo')).json()
            self.assertEqual({i['id'] for i in page['items']}, {str(self.b), str(self.c), str(self.e)})
            self.assertTrue(all(not i['has_image_record'] for i in page['items']))
            page = (await self.call('GET', '/products?filter=on')).json()
            self.assertEqual({i['id'] for i in page['items']}, {str(self.a), str(self.b)})
            tea = next(i for i in page['items'] if i['id'] == str(self.a))
            self.assertEqual((tea['name_en'], tea['price'], tea['has_image_record'], tea['on_site']), ('Tea', '10.00', True, True))
            self.assertEqual(tea['subcategory_id'], str(self.sub))
            page = (await self.call('GET', '/products?filter=off&per_page=1&page=2')).json()
            self.assertEqual((page['total'], page['pages'], page['page'], len(page['items'])), (2, 2, 2, 1))
            page = (await self.call('GET', '/products?q=coff')).json()
            self.assertEqual([i['id'] for i in page['items']], [str(self.b)])

            # Before the first Simple write, coffee is listed but has no address (the v3 consent).
            res = await self.call('PUT', '/products', {**consent, 'changes': [
                {'product_id': str(self.c), 'on_site': True}, {'product_id': str(self.d), 'on_site': True}]})
            self.assertEqual(res.status_code, 200, res.text)
            self.assertEqual(res.json(), {'on_site_count': 3, 'changed': [str(self.c)], 'unchanged': [],
                                          'dropped_inactive': [str(self.d)], 'categories_added': [str(self.cat2)]})
            rows = await self.stored()
            p, c = rows[provider.SETTING_KEY], rows[cards.SETTING_KEY]
            self.assertEqual(p['products'], [str(self.a), str(self.b), str(self.c)])
            self.assertEqual(p['categories'], [str(self.cat), str(self.cat2)])
            self.assertEqual(c, {'schema': cards.SCHEMA_V5, 'products': p['products'], 'show_price': True,
                                 'show_image': True, 'show_description': True, 'show_availability': True,
                                 'currency': 'EGP'})
            out = (await self.call('GET', '')).json()
            self.assertTrue(out['public_ready'])
            self.assertEqual(out['needs_align'], [])

            # The visitor's readers: listed, in the category, and every address resolves. With
            # photos on, coffee's foreign link would refuse the read, so photos go off first.
            res = await self.call('PUT', '/display', {**consent, 'show_prices': True, 'show_images': False})
            self.assertEqual(res.status_code, 200, res.text)
            listing, category, slugs = await self.readers()
            self.assertEqual({r['item_key'] for r in listing}, {str(self.a), str(self.b), str(self.c)})
            self.assertTrue(all(r['price'] is not None for r in listing))
            self.assertEqual({r['item_key'] for r in category}, {str(self.a), str(self.b)})
            self.assertEqual(slugs, {'شاي': str(self.a), 'قهوة': str(self.b), 'كنافة': str(self.c)})
            english, _, _ = await self.readers('en')
            self.assertIn('Tea', {r['name'] for r in english})

            # Off: gone from the list, the category and the address. No republish involved.
            res = await self.call('PUT', '/products', {**consent, 'changes': [{'product_id': str(self.b), 'on_site': False}]})
            self.assertEqual(res.json()['changed'], [str(self.b)])
            listing, category, slugs = await self.readers()
            self.assertNotIn(str(self.b), {r['item_key'] for r in listing})
            self.assertEqual({r['item_key'] for r in category}, {str(self.a)})
            self.assertIsNone(slugs['قهوة'])
            self.assertEqual((await self.stored())[provider.SETTING_KEY]['categories'], [str(self.cat), str(self.cat2)])
            # Its address now answers the not-available notice, which may lead on to the
            # category it is filed under (still on the site), and only for a single active match.
            self.assertEqual(await self.hidden_category('قهوة'), str(self.cat))
            self.assertIsNone(await self.hidden_category('موقوف'))
            self.assertIsNone(await self.hidden_category('مش-موجود'))

            # Prices off: no price is read, and no currency is recorded.
            out = (await self.call('PUT', '/display', {**consent, 'show_prices': False, 'show_images': False})).json()
            self.assertEqual((out['show_prices'], out['currency']), (False, None))
            listing, _, _ = await self.readers()
            self.assertTrue(all(r['price'] is None for r in listing))

            # A stale wording is refused and writes nothing.
            before = await self.stored()
            res = await self.call('PUT', '/products', {**consent, 'wording': 'old', 'changes': [
                {'product_id': str(self.e), 'on_site': True}]})
            self.assertEqual(res.status_code, 409)
            self.assertEqual(await self.stored(), before)

        # One audit row per write, naming the wording and the schema it replaced.
        from sqlalchemy import text

        async with self.engine.connect() as conn:
            rows = (await conn.execute(text(
                "SELECT entity_type, details FROM audit_log WHERE tenant_id = :t ORDER BY created_at, id"),
                {'t': self.tid})).all()
        kinds = sorted(r[0] for r in rows)
        self.assertEqual(kinds, ['site_product_display', 'site_product_display',
                                 'site_product_visibility', 'site_product_visibility'])
        first = next(json.loads(r[1]) for r in rows if json.loads(r[1])['previous_schema'] == cards.SCHEMA_V3)
        self.assertEqual(first['wording'], s.WORDING)
        self.assertEqual(first['aligned_into_c'], [str(self.b), str(self.c)])


if __name__ == '__main__':
    unittest.main()
