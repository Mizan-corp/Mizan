"""The site's own not-found answers over a real, migrated Postgres, with RLS on.

Same behaviour as test_public_site_not_found.py, but every read is real SQL: the live-site
lookup under the request-local bypass, the published-pages read, the shop and category page
lookups (jsonpath over published trees), the product resolvers and the hidden product's
category. Skipped unless MIZAN_SIMPLE_DB names a migrated database, for example
postgresql+asyncpg://postgres:postgres@127.0.0.1:5433/inventory_db. It creates one workspace
with a random slug and deletes it at the end.
"""
import json
import os
import sys
import types
import unittest
import uuid
from pathlib import Path
from urllib.parse import unquote

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '')
HOST = 'sites-pg.example'

PLAIN = {"id": "n_r000", "type": "section", "settings": {}, "content": {}, "children": []}
PRODUCT_TEMPLATE = {"id": "n_r000", "type": "section", "children": [
    {"id": "n_card00", "type": "card", "card": {"content": {"ar": {
        "mode": "route", "module": "inventory", "source": "products"}}}}]}
CATEGORY_TEMPLATE = {"id": "n_r000", "type": "section", "settings": {}, "content": {}, "children": [
    {"id": "n_cols01", "type": "columns", "settings": {}, "content": {}, "children": [
        {"id": "n_col001", "type": "column", "settings": {}, "content": {}, "children": [
            {"id": "n_list01", "type": "product_listing", "settings": {"desktop": {"scope": "route"}},
             "content": {}, "children": []}]}]}]}
THEME = {"header": {"brand": "Wirya PG", "links": [], "actions": []}, "footer": {"lines": ["footer pg"]}}


def request(query=None):
    return types.SimpleNamespace(headers={"host": HOST}, client=types.SimpleNamespace(host="198.51.100.4"),
                                 query_params=query or {}, cookies={}, method="GET",
                                 url=types.SimpleNamespace(query=""))


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class LiveNotFoundTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.activities.general.modules.inventory.models.product import Category, Product
        from app.activities.general.modules.inventory.storefront import cards, provider
        from app.core.config import settings
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant

        install_tenancy_events()
        self._saved_host = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = HOST
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.slug = 'not-found-' + uuid.uuid4().hex[:8]
        self.tid = t = uuid.uuid4()
        self.cat, self.mouse = uuid.uuid4(), uuid.uuid4()
        async with self.sm() as s:
            s.add(Tenant(id=t, name='Not found', slug=self.slug, active_modules=['inventory', 'website']))
            await s.flush()
            s.add(Category(id=self.cat, tenant_id=t, name='ماوسات'))
            await s.flush()
            # Switched off the site: in neither selection, still an active product.
            s.add(Product(id=self.mouse, tenant_id=t, name='ماوس لوجيتك M90', slug='logitech-m90',
                          retail_price=295, category_id=self.cat))
            await s.flush()
            await s.execute(text(
                "INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :pk, :pv), (:t, :ck, :cv)"), {
                "t": t, "pk": provider.SETTING_KEY,
                "pv": json.dumps({"schema": provider.SCHEMA, "products": [], "categories": [str(self.cat)]}),
                "ck": cards.SETTING_KEY,
                "cv": json.dumps({"schema": cards.SCHEMA_V4, "products": [], "show_price": False,
                                  "show_image": False, "currency": None, "show_description": False})})
            pages = [("home", PLAIN, "published", True), ("shop", PLAIN, "published", False),
                     ("product", PRODUCT_TEMPLATE, "published", False),
                     ("category", CATEGORY_TEMPLATE, "published", False), ("about", PLAIN, "draft", False)]
            for slug, tree, status, home in pages:
                await s.execute(text(
                    "INSERT INTO site_pages (id, tenant_id, slug, titles, status, published_tree, is_home)"
                    " VALUES (:id, :t, :s, CAST(:ti AS jsonb), :st, CAST(:tr AS jsonb), :h)"), {
                    "id": uuid.uuid4(), "t": t, "s": slug, "ti": json.dumps({"ar": slug, "en": slug}),
                    "st": status, "tr": json.dumps(tree) if status == "published" else None, "h": home})
                await s.execute(text(
                    "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                    " VALUES (:t, :h, :s, :p, true, true, CAST(:th AS jsonb))"),
                    {"t": t, "h": HOST, "s": self.slug, "p": slug, "th": json.dumps(THEME)})
            await s.commit()

    async def asyncTearDown(self):
        from sqlalchemy import text

        from app.core.config import settings

        settings.PUBLIC_SITE_HOST = self._saved_host
        async with self.engine.begin() as conn:
            for table in ('site_activation', 'site_pages', 'store_settings', 'products', 'categories'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': self.tid})
        await self.engine.dispose()

    async def visit(self, call, *args, query=None):
        from website_api.routers import public_pages as pp

        pp._rate_hits.clear()
        async with self.sm() as s:
            return await getattr(pp, call)(self.slug, *args, request(query), s)

    async def test_an_unknown_and_a_draft_page_get_the_sites_not_found_page(self):
        unknown = await self.visit('public_page', 'nothing-here')
        draft = await self.visit('public_page', 'about', query={'lang': 'en'})
        for res in (unknown, draft):
            self.assertEqual(res.status_code, 404)
            self.assertIn('Wirya PG', res.body.decode())
            self.assertIn('footer pg', res.body.decode())
        self.assertIn('الصفحة دي مش موجودة', unknown.body.decode())
        self.assertIn(f'href="/site/{self.slug}/"', unknown.body.decode())
        self.assertIn(f'href="/site/{self.slug}/?lang=en"', draft.body.decode())
        deeper = await self.visit('public_unknown', 'en/about')
        self.assertEqual(deeper.status_code, 404)

    async def test_another_workspace_slug_on_this_host_stays_generic(self):
        from fastapi import HTTPException

        from website_api.routers import public_pages as pp

        pp._rate_hits.clear()
        async with self.sm() as s:
            with self.assertRaises(HTTPException):
                await pp.public_page('no-such-site', 'about', request(), s)

    async def test_the_bare_product_page_goes_to_the_shop(self):
        res = await self.visit('public_page', 'product', query={'lang': 'en'})
        self.assertEqual((res.status_code, res.headers['location']), (302, f'/site/{self.slug}/shop?lang=en'))
        res = await self.visit('public_page', 'category')
        self.assertEqual((res.status_code, res.headers['location']), (302, f'/site/{self.slug}/shop'))

    async def test_a_hidden_products_address_leads_to_the_shop_and_its_category(self):
        res = await self.visit('public_product', 'logitech-m90')
        body = res.body.decode()
        self.assertEqual(res.status_code, 404)
        self.assertIn('المنتج ده مش متاح دلوقتي', body)
        self.assertIn(f'href="/site/{self.slug}/shop"', body)
        # The category's readable address (#559), and it opens: the notice never leads to a dead end.
        self.assertIn(f'href="/site/{self.slug}/category/ماوسات"', unquote(body))
        self.assertNotIn('M90', body)
        category = await self.visit('public_category', 'ماوسات')
        self.assertEqual(category.status_code, 200)
        self.assertIn('ماوسات', category.body.decode())
        res = await self.visit('public_product', 'never-was')
        self.assertIn(f'href="/site/{self.slug}/shop"', res.body.decode())
        self.assertNotIn('/category/', res.body.decode())


if __name__ == '__main__':
    unittest.main()
