"""Every photo a shop's pages name opens for a visitor: the card, the product's page with its extra photos, the picture a
shared link shows and the basket, in both languages. The whole app over a real, migrated Postgres, on the shop's own host,
with files uploaded as the ERP uploads them. What the shop doesn't show doesn't open.

Runs on DATABASE_URL or MIZAN_SIMPLE_DB, and is skipped without a database.
"""
import html
import json
import os
import re
import sys
import tempfile
import unittest
import uuid
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

DB_URL = os.environ.get('MIZAN_SIMPLE_DB') or os.environ.get('DATABASE_URL', '')
if '/unused' in DB_URL:
    DB_URL = ''
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

SITE = {"schema": 2, "theme": {"id": "tech", "overrides": {}}, "languages": {"list": ["ar", "en"], "default": "ar"},
        "identity": {"name": {"ar": "متجر تجريبي", "en": "Example shop"}}}
HOME = {"schema": 2, "kind": "page", "template": None, "sections": []}


def tree(block, **settings):
    """An older page: the shop's own pages are still made of these."""
    return {'id': 'n_r000', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
        {'id': 'n_cols01', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
            {'id': 'n_col001', 'type': 'column', 'settings': {}, 'content': {}, 'children': [
                {'id': 'n_block1', 'type': block, 'settings': settings, 'content': {}, 'children': []}]}]}]}


SHOP = {'shop': tree('product_listing'), 'product': tree('product_detail'), 'cart': tree('cart')}
UPLOAD = re.compile(r'/uploads/t/[^"\'\s,)<&\\]+')


def picture(colour):
    from PIL import Image

    out = BytesIO()
    Image.new('RGB', (900, 900), colour).save(out, 'JPEG')
    return out.getvalue()


@unittest.skipUnless(DB_URL, 'needs a migrated Postgres (DATABASE_URL or MIZAN_SIMPLE_DB)')
class ProductPhotoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from httpx import ASGITransport, AsyncClient
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
        from sqlalchemy.pool import NullPool

        import main
        from app.activities.general.modules.inventory.models.product import Product
        from app.activities.general.modules.inventory.services import catalog, products
        from app.core.config import settings
        from app.db import base
        from app.platform.tenancy.context import bind_tenant, current_tenant_id, install_tenancy_events
        from app.platform.tenancy.models import Tenant
        from website_api import ratelimit

        install_tenancy_events()
        self.engine = create_async_engine(DB_URL, poolclass=NullPool)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        async def get_db():
            async with self.sm() as s:
                yield s
        main.app.dependency_overrides[base.get_db] = get_db
        self.addCleanup(main.app.dependency_overrides.clear)
        for p in (patch.object(settings, 'PUBLIC_SITE_HOST', '{slug}-c.photos-pg.example'), patch.object(settings, 'UPLOAD_DIR', folder.name),
                  patch.object(base, 'AsyncSessionLocal', self.sm), patch.object(ratelimit, '_open_session', self.sm)):
            p.start()
            self.addCleanup(p.stop)

        self.tid, self.slug, self.pid = uuid.uuid4(), 'photos-' + uuid.uuid4().hex[:8], uuid.uuid4()
        self.host = f'{self.slug}-c.photos-pg.example'
        owner = SimpleNamespace(id=None, full_name='Owner')
        async with self.sm() as s:
            s.add(Tenant(id=self.tid, name='Photos', slug=self.slug, status='active', active_modules=['inventory', 'website']))
            await s.commit()
        async with self.sm() as s:
            await bind_tenant(s, self.tid)
            s.add(Product(id=self.pid, tenant_id=self.tid, name='لابتوب', name_en='Laptop', slug='laptop', retail_price=100, stock_status='untracked'))
            await s.commit()
            await bind_tenant(s, self.tid)
            self.main = await products.upload_product_image(s, self.pid, picture('red'), 'front.jpg', 'image/jpeg')
            await bind_tenant(s, self.tid)
            self.extra = [(await catalog.add_product_image(s, self.pid, picture(c), f'{c}.jpg', 'image/jpeg', owner)).image_url for c in ('green', 'blue')]
            await s.commit()
        current_tenant_id.set(None)
        await self.show()
        for kind, slug, tree in (('site', None, SITE), ('page', 'home', HOME), *(('page', k, v) for k, v in SHOP.items())):
            await self.sql("INSERT INTO site_pages (id, tenant_id, kind, slug, titles, status, draft_tree, published_tree, is_home) VALUES"
                           " (gen_random_uuid(), :t, :k, :s, '{\"ar\": \"الرئيسية\", \"en\": \"Home\"}', 'published', CAST(:d AS jsonb),"
                           " CAST(:d AS jsonb), :h)", k=kind, s=slug, d=json.dumps(tree), h=slug == 'home')
            if slug:
                await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                               " VALUES (:t, :h, :s, :p, true, true, '{\"storefront\": {\"version\": 1}}')", h=self.host, s=self.slug, p=slug)
        self.client = AsyncClient(transport=ASGITransport(app=main.app, client=('198.51.100.44', 1)), base_url=f'https://{self.host}',
                                  headers={'origin': f'https://{self.host}'}, follow_redirects=True)

    async def asyncTearDown(self):
        from app.platform.tenancy.context import current_tenant_id

        current_tenant_id.set(None)
        await self.client.aclose()
        for table in ('site_activation', 'site_pages', 'store_settings', 'audit_log', 'workspace_files', 'product_images', 'products'):
            await self.sql(f'DELETE FROM {table} WHERE tenant_id = :t')
        await self.sql('DELETE FROM tenants WHERE id = :t')
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await conn.execute(text(statement), {'t': self.tid, **params})

    async def show(self, on_site=True, photos=True, schema=None):
        """What the shop lets its site show."""
        from app.activities.general.modules.inventory.storefront import cards, provider

        shown = [str(self.pid)] if on_site else []
        await self.sql('DELETE FROM store_settings WHERE tenant_id = :t')
        for key, value in ((provider.SETTING_KEY, {'schema': provider.SCHEMA, 'products': shown, 'categories': []}),
                           (cards.SETTING_KEY, {'schema': schema or cards.SCHEMA_V5, 'products': shown, 'show_price': True, 'show_image': photos,
                                                'show_description': True, 'show_availability': True, 'currency': 'EGP'})):
            await self.sql('INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :k, :v)', k=key, v=json.dumps(value))

    async def opens(self, address):
        return (await self.client.get(address)).status_code

    async def test_every_photo_the_shops_pages_name_opens(self):
        found = {}
        for path in ('/shop', '/en/shop', '/product/laptop', '/en/product/laptop'):
            page = await self.client.get(path)
            self.assertEqual(page.status_code, 200, path)
            found[path] = set(UPLOAD.findall(html.unescape(page.text)))
            self.assertIn(self.main, found[path], path)
        for path in ('/product/laptop', '/en/product/laptop'):
            self.assertLessEqual(set(self.extra), found[path], path)
        shared = re.search(r'property="og:image" content="([^"]+)"', (await self.client.get('/product/laptop')).text)[1]
        self.assertEqual(shared, f'https://{self.host}{self.main}')
        await self.client.post(f'/cart/{self.slug}/cart/add', data={'product': str(self.pid), 'qty': '1'})
        for path in ('/cart', '/en/cart'):
            found[path] = set(UPLOAD.findall(html.unescape((await self.client.get(path)).text)))
            self.assertIn(self.main, found[path], path)
        addresses = sorted(set().union(*found.values()))
        self.assertTrue(any('/product_image_width/' in a for a in addresses))
        self.assertEqual({a: s for a in addresses if (s := await self.opens(a)) != 200}, {})

    async def test_an_extra_photo_the_site_does_not_show_does_not_open(self):
        from app.activities.general.modules.inventory.storefront import cards

        async def both():
            return [await self.opens(a) for a in (self.main, self.extra[0])]
        self.assertEqual(await both(), [200, 200])
        await self.show(photos=False)
        self.assertEqual(await both(), [404, 404])
        await self.show(on_site=False)
        self.assertEqual(await both(), [404, 404])
        await self.show(schema=cards.SCHEMA_V4)  # agreed to before a product had more than one photo
        self.assertEqual(await both(), [200, 404])
        await self.show()
        await self.sql('UPDATE products SET is_active = false WHERE tenant_id = :t')
        self.assertEqual(await both(), [404, 404])

    async def test_a_removed_photo_or_another_products_address_does_not_open(self):
        await self.sql('DELETE FROM product_images WHERE tenant_id = :t AND image_url = :u', u=self.extra[0])
        self.assertEqual(await self.opens(self.extra[0]), 404)
        self.assertEqual(await self.opens(self.extra[1]), 200)
        self.assertEqual(await self.opens(self.extra[1].replace(str(self.pid), str(uuid.uuid4()))), 404)


if __name__ == '__main__':
    unittest.main()
