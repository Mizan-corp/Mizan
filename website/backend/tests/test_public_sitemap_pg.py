"""/sitemap.xml on a shop's own host (website_api/routers/public_sitemap.py, PLAN M1-09b), over a real,
migrated Postgres with RLS on.

Pins: it exists only while every public page of the site carries «يظهر في جوجل», and robots.txt names
it then; it lists each page the site serves and each product a visitor can open, once per language
with the others as alternates, and each address answers 200 under that canonical; it leaves out the
visitor's own pages, the record templates, drafts, pages not served, products off the site or
inactive, one the catalogue selection does not name, products whose address two of them share, and
another workspace's.

Runs against MIZAN_SIMPLE_DB, or DATABASE_URL when it names a database (CI's migrated one); it
creates two workspaces with random slugs and deletes them at the end.
"""
import json
import os
import re
import sys
import unittest
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import unquote, urlsplit

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

import httpx

_DEFAULT = os.environ.get('DATABASE_URL', '')
DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '') or ('' if 'unused' in _DEFAULT else _DEFAULT)
NS = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9', 'x': 'http://www.w3.org/1999/xhtml'}


def tree(*blocks):
    return {'id': 'n_r000', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
        {'id': 'n_cols01', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
            {'id': 'n_col001', 'type': 'column', 'settings': {}, 'content': {}, 'children': list(blocks)}]}]}


HEADING = {'id': 'n_h001', 'type': 'heading', 'settings': {'desktop': {'level': 1}},
           'content': {'ar': {'text': 'صفحة'}, 'en': {'text': 'Page'}}, 'children': []}
PRODUCT = {'id': 'n_prod01', 'type': 'product_detail', 'settings': {}, 'content': {}, 'children': []}
LISTING = {'id': 'n_list01', 'type': 'product_listing', 'settings': {'desktop': {'scope': 'route'}},
           'content': {}, 'children': []}
CART = {'id': 'n_cart01', 'type': 'cart', 'settings': {}, 'content': {}, 'children': []}


@unittest.skipUnless(DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class SitemapTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.activities.general.modules.inventory.models.product import Category, Product
        from app.activities.general.modules.inventory.storefront import cards, provider
        from app.core.config import settings
        from app.db.base import get_db
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant
        from main import app
        from website_api.routers import public_pages

        install_tenancy_events()
        tag = uuid.uuid4().hex[:8]
        self.slug, self.other = f'map-{tag}', f'other-{tag}'
        self.host = f'{self.slug}-c.example'
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.patches = [patch.object(settings, 'PUBLIC_SITE_HOST', '{slug}-c.example'),
                        patch.object(public_pages, '_page_rate_ok', new=AsyncMock(return_value=True))]
        for p in self.patches:
            p.start()

        async def session():
            async with self.sm() as s:
                yield s

        self.app = app
        app.dependency_overrides[get_db] = session
        self.tids = {self.slug: uuid.uuid4(), self.other: uuid.uuid4()}
        async with self.sm() as s:
            for slug, t in self.tids.items():
                s.add(Tenant(id=t, name=slug, slug=slug, active_modules=['inventory', 'website']))
                await s.flush()
                products = {  # name, address, active, on the site
                    'm90': ('Logitech M90', 'logitech-m90', True, True), 'arabic': (f'سماعة {slug[:3]}', None, True, True),
                    'hidden': ('Hidden', 'hidden', True, False), 'inactive': ('Old', 'old-one', False, True),
                    'twin1': ('Twin', None, True, True), 'twin2': ('Twin', None, True, True),
                    # In the card policy, not in the catalogue selection: its address resolves, its page is a 404.
                    'unselected': ('Unselected', 'unselected', True, True)}
                ids = {k: uuid.uuid4() for k in products}
                filled, empty = uuid.uuid4(), uuid.uuid4()
                s.add_all([Category(id=filled, tenant_id=t, name='ماوسات'), Category(id=empty, tenant_id=t, name='Empty')])
                await s.flush()
                for key, (name, address, active, _on) in products.items():
                    s.add(Product(id=ids[key], tenant_id=t, name=name, slug=address, retail_price=100, is_active=active,
                                  category_id=filled if key == 'm90' else None))
                await s.flush()
                await s.execute(text("INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :pk, :pv), (:t, :k, :v)"), {
                    't': t, 'pk': provider.SETTING_KEY, 'pv': json.dumps({
                        'schema': provider.SCHEMA, 'categories': [str(filled), str(empty)],
                        'products': [str(ids[k]) for k, p in products.items() if p[3] and k != 'unselected']}),
                    'k': cards.SETTING_KEY, 'v': json.dumps({
                        'schema': cards.SCHEMA_V4, 'products': [str(ids[k]) for k, p in products.items() if p[3]],
                        'show_price': False, 'show_image': False, 'currency': None, 'show_description': False})})
                both, theme = {'ar': 'صفحة', 'en': 'Page'}, {'header': {'brand': slug}, 'seo': {'index': True}}
                for page, body, titles, status, home, enabled in (
                        ('home', tree(HEADING), both, 'published', True, True),
                        ('about', tree(HEADING), {'ar': 'عن المتجر'}, 'published', False, True),
                        ('cart', tree(CART), both, 'published', False, True),
                        ('product', tree(PRODUCT), both, 'published', False, True),
                        ('category', tree(LISTING), both, 'published', False, True),
                        ('draft', tree(HEADING), both, 'draft', False, True),
                        ('unserved', tree(HEADING), both, 'published', False, False)):
                    pid = uuid.uuid4()
                    await s.execute(text(
                        "INSERT INTO site_pages (id, tenant_id, slug, titles, status, published_tree, is_home)"
                        " VALUES (:id, :t, :s, CAST(:ti AS jsonb), :st, CAST(:tr AS jsonb), :h)"), {
                        'id': pid, 't': t, 's': page, 'ti': json.dumps(titles), 'st': status,
                        'tr': json.dumps(body) if status == 'published' else None, 'h': home})
                    if page == 'about':
                        await s.execute(text(
                            "INSERT INTO site_page_revisions (id, tenant_id, page_id, number, tree, titles, created_at)"
                            " VALUES (:id, :t, :p, 1, CAST(:tr AS jsonb), '{}'::jsonb, '2026-12-01T10:00:00+02')"),
                            {'id': uuid.uuid4(), 't': t, 'p': pid, 'tr': json.dumps(body)})
                    await s.execute(text(
                        "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                        " VALUES (:t, :h, :s, :p, :e, true, CAST(:th AS jsonb))"),
                        {'t': t, 'h': f'{slug}-c.example', 's': slug, 'p': page, 'e': enabled, 'th': json.dumps(theme)})
            await s.commit()

    async def asyncTearDown(self):
        from sqlalchemy import text

        self.app.dependency_overrides.clear()
        for p in self.patches:
            p.stop()
        async with self.engine.begin() as conn:
            for t in self.tids.values():
                for table in ('site_activation', 'site_page_revisions', 'site_pages', 'store_settings', 'products', 'categories'):
                    await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': t})
                await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': t})
        await self.engine.dispose()

    def client(self, host=None):
        host = host or self.host
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url=f'https://{host}')

    async def switch(self, sql):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            await conn.execute(text(f"UPDATE site_activation SET {sql}"), {'t': self.tids[self.slug]})

    async def test_it_lists_what_a_visitor_can_open_in_each_language(self):
        async with self.client() as c:
            res = await c.get('/sitemap.xml')
            self.assertEqual((res.status_code, res.headers['content-type']), (200, 'application/xml'))
            self.assertEqual(res.headers['x-robots-tag'], 'noindex, nofollow', 'the file itself is not a result')
            urls = ET.fromstring(res.content).findall('s:url', NS)
            locs = {unquote(urlsplit(u.find('s:loc', NS).text).path): u for u in urls}
            sound = 'سماعة-map'
            self.assertEqual(sorted(locs), sorted([
                '/', '/en', '/about', '/product/logitech-m90', '/en/product/logitech-m90',
                f'/product/{sound}', f'/en/product/{sound}', '/category/ماوسات', '/en/category/ماوسات']),
                'the category with no product on the site is left out')
            self.assertEqual(len(urls), len(locs))
            self.assertEqual((await c.get('/product/unselected')).status_code, 404)
            for path, u in locs.items():
                with self.subTest(path=path):
                    loc = u.find('s:loc', NS).text
                    page = await c.get(loc)
                    self.assertEqual(page.status_code, 200)
                    self.assertNotIn('x-robots-tag', page.headers)
                    canonical = re.search(r'<link rel="canonical" href="([^"]+)"', page.text).group(1)
                    self.assertEqual(unquote(canonical), unquote(loc))
            alternates = {a.get('hreflang'): a.get('href') for a in locs['/en'].findall('x:link', NS)}
            self.assertEqual(alternates, {'ar': f'https://{self.host}/', 'en': f'https://{self.host}/en'})
            self.assertEqual(locs['/about'].findall('x:link', NS), [], 'a page in one language has no alternates')
            self.assertEqual(locs['/about'].find('s:lastmod', NS).text, '2026-12-01T08:00:00Z')
            self.assertTrue(res.content.isascii(), 'addresses are percent-encoded')
            self.assertEqual((await c.get('/robots.txt')).text,
                             f'User-agent: *\nAllow: /\nSitemap: https://{self.host}/sitemap.xml\n')
            self.assertEqual((await c.head('/sitemap.xml')).status_code, 200)

    async def test_no_sitemap_unless_the_whole_site_may_be_indexed(self):
        async with self.client() as c:
            await self.switch("theme = theme - 'seo' WHERE tenant_id = :t AND page_path = 'about'")
            self.assertEqual((await c.get('/sitemap.xml')).status_code, 404)
            self.assertNotIn('Sitemap', (await c.get('/robots.txt')).text)
        async with self.client(f'{self.other}-c.example') as c:
            self.assertEqual((await c.get('/sitemap.xml')).status_code, 200, 'another site keeps its own switch')
        for host in ('nobody-c.example', 'web-api.example'):
            async with self.client(host) as c:
                self.assertEqual((await c.get('/sitemap.xml')).status_code, 404, host)

    async def test_products_are_left_out_while_the_product_page_is_not_served(self):
        await self.switch("enabled = false WHERE tenant_id = :t AND page_path = 'product'")
        async with self.client() as c:
            self.assertNotIn('/product/', (await c.get('/sitemap.xml')).text)


class DocumentTests(unittest.TestCase):
    def test_a_file_never_passes_the_protocols_limit(self):
        from website_api.routers import public_sitemap
        entries = [(f'/p{n}', ('ar', 'en'), None) for n in range(4)]
        with patch.object(public_sitemap, 'MAX_URLS', 5), self.assertLogs(public_sitemap.log, 'WARNING'):
            self.assertEqual(public_sitemap.sitemap('shop-c.example', 'shop', entries).count('<url>'), 4)


if __name__ == '__main__':
    unittest.main()
