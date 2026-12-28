"""Clean addresses end to end (PLAN M1-09a): the website app with its middleware on a shop's own
host, over a real, migrated Postgres with RLS on.

Pins: a page drawn by either renderer answers at its clean address in each language, with its own
canonical, hreflang for each language and no old-shape link; the language switch keeps the path and
the query; every old address moves there with a 301; a prefix the site does not need (/ar on an
Arabic site, /fr on one without French) leads to the unprefixed page; an unknown address gets the
site's not-found page with clean links; a page named like a product in Arabic is found.

Runs against MIZAN_SIMPLE_DB, or DATABASE_URL when it names a database (CI's migrated one); it
creates one workspace with a random slug and deletes it at the end.
"""
import copy
import json
import os
import re
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

import httpx

_DEFAULT = os.environ.get('DATABASE_URL', '')
DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '') or ('' if 'unused' in _DEFAULT else _DEFAULT)
PLAIN = {'id': 'n_r000', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
    {'id': 'n_cols01', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
        {'id': 'n_col001', 'type': 'column', 'settings': {}, 'content': {}, 'children': [
            {'id': 'n_btn01', 'type': 'button', 'settings': {},
             'content': {'ar': {'label': 'عن المتجر', 'href': '/about'}, 'en': {'label': 'About us', 'href': '/about'}},
             'children': []}]}]}]}
THEME = {'header': {'brand': 'Example shop', 'links': [{'label': 'About', 'href': '/about'}]}}
SITE = {'schema': 2, 'theme': {'id': 'classic', 'overrides': {}},
        'identity': {'name': {'ar': 'متجر تجريبي', 'en': 'Example shop'}},
        'languages': {'list': ['ar', 'en'], 'default': 'ar'}}


@unittest.skipUnless(DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class CleanAddressTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.core.config import settings
        from app.db.base import get_db
        from app.platform.site.sections import registry
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant
        from main import app
        from website_api.routers import public_pages

        install_tenancy_events()
        self.slug = 'clean-' + uuid.uuid4().hex[:8]
        self.host = f'{self.slug}-c.example'
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.patches = [patch.object(settings, 'PUBLIC_SITE_HOST', '{slug}-c.example'),
                        patch('app.db.base.AsyncSessionLocal', self.sm),
                        patch.object(public_pages, '_page_rate_ok', new=AsyncMock(return_value=True))]
        for p in self.patches:
            p.start()

        async def session():
            async with self.sm() as s:
                yield s

        self.app = app
        app.dependency_overrides[get_db] = session
        self.tid, home = uuid.uuid4(), uuid.uuid4()
        text_section = copy.deepcopy(registry().types['rich-text'].fixtures[registry().types['rich-text'].version])
        text_section['content']['links'] = [{'id': 'i_lnkhome', 'link': {
            'label': {'ar': 'الرئيسية', 'en': 'Home'}, 'to': {'kind': 'page', 'page': str(home)}, 'style': 'primary'}}]
        about = {'schema': 2, 'kind': 'page', 'template': None, 'sections': [text_section]}
        both = {'ar': 'صفحة', 'en': 'Page'}
        async with self.sm() as s:
            s.add(Tenant(id=self.tid, name='Clean', slug=self.slug, active_modules=['website']))
            await s.flush()
            for pid, kind, slug, tree, titles, is_home in (
                    (home, 'page', 'home', PLAIN, both, True), (uuid.uuid4(), 'page', 'about', about, both, False),
                    (uuid.uuid4(), 'page', 'plain', PLAIN, both, False), (uuid.uuid4(), 'site', None, SITE, {}, False)):
                await s.execute(text(
                    "INSERT INTO site_pages (id, tenant_id, kind, slug, titles, status, draft_tree, published_tree, is_home)"
                    " VALUES (:id, :t, :k, :s, CAST(:ti AS jsonb), 'published', CAST(:tr AS jsonb), CAST(:tr AS jsonb), :h)"),
                    {'id': pid, 't': self.tid, 'k': kind, 's': slug, 'h': is_home, 'tr': json.dumps(tree),
                     'ti': json.dumps(titles)})
                if slug:
                    await s.execute(text(
                        "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                        " VALUES (:t, :h, :s, :p, true, false, CAST(:th AS jsonb))"),
                        {'t': self.tid, 'h': self.host, 's': self.slug, 'p': slug, 'th': json.dumps(THEME)})
            await s.commit()

    async def asyncTearDown(self):
        from sqlalchemy import text

        self.app.dependency_overrides.clear()
        for p in self.patches:
            p.stop()
        async with self.engine.begin() as conn:
            for table in ('site_activation', 'site_pages'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': self.tid})
        await self.engine.dispose()

    def client(self):
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url=f'https://{self.host}')

    async def move(self, new, follow=True):
        """The shop's URL name becomes `new`; `follow=False` as it was before its site went along."""
        from app.platform.tenancy.models import Tenant
        from app.platform.tenancy.service import change_slug

        async with self.sm() as s:
            shop = await s.get(Tenant, self.tid)
            if follow:
                await change_slug(s, shop, new)
            else:
                shop.slug = new
            await s.commit()

    async def answers(self, *slugs):
        out = []
        for slug in slugs:
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(transport=transport, base_url=f'https://{slug}-c.example') as c:
                out.append((await c.get('/about')).status_code)
        return out

    async def test_the_site_follows_the_shops_new_address(self):
        new = self.slug + 'x'
        await self.move(new)
        self.assertEqual(await self.answers(new, self.slug), [200, 302])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url=f'https://{new}-c.example') as c:
            html = (await c.get('/en/about')).text
        self.assertIn(f'<link rel="canonical" href="https://{new}-c.example/en/about">', html)
        self.assertNotIn(f'{self.host}', html)
        await self.move(self.slug)
        self.assertEqual(await self.answers(self.slug, new), [200, 302], 'and back')

    async def test_an_old_address_leads_to_the_same_page_on_the_shops_own(self):
        new = self.slug + 'x'
        await self.move(self.slug + 'w')
        await self.move(new)
        async with self.client() as c:
            for path in ('/', '/en/about?ref=qr&utm=%D8%A7', '/product/%D8%B4%D8%A7%D9%8A', '/nothing-here', '/robots.txt',
                         '/sitemap.xml', '//elsewhere.example/x', '/%0d%0aSet-Cookie:a=b'):
                with self.subTest(path=path):
                    res = await c.get(httpx.URL(f'https://{self.host}{path}'), headers={'X-Forwarded-Host': 'elsewhere.example'})
                    self.assertEqual(res.status_code, 302)
                    self.assertTrue(res.headers['location'].startswith(f'https://{new}-c.example/'), res.headers['location'])
                    self.assertEqual(res.headers['cache-control'], 'no-store')
                    self.assertNotIn('set-cookie', res.headers)
            self.assertEqual((await c.get('/en/about?ref=qr')).headers['location'], f'https://{new}-c.example/en/about?ref=qr')
        self.assertEqual(await self.answers('never-' + self.slug), [404])
        async with self.sm() as s:
            from app.platform.tenancy.models import Tenant
            (await s.get(Tenant, self.tid)).status = 'suspended'
            await s.commit()
        self.assertEqual(await self.answers(self.slug), [404], 'a closed shop has no address to lead to')

    async def test_pages_left_on_an_address_do_not_stop_the_shop_that_has_it_now(self):
        from sqlalchemy import text

        from app.platform.tenancy.models import Tenant

        new, other = self.slug + 'x', uuid.uuid4()
        async with self.sm() as s:
            s.add(Tenant(id=other, name='Left', slug=self.slug + 'y', active_modules=['website']))
            await s.flush()
            await s.execute(text("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled)"
                                 " VALUES (:t, :h, :s, 'about', true)"), {'t': other, 'h': f'{new}-c.example', 's': new})
            await s.commit()
        try:
            await self.move(new)
            self.assertEqual(await self.answers(new), [200])
        finally:
            async with self.engine.begin() as conn:
                await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': other})

    async def test_v198_brings_back_a_site_whose_address_had_changed(self):
        from app.db.migrate import _execute_script
        from app.db.migrations import MIGRATIONS

        new = self.slug + 'x'
        await self.move(new, follow=False)
        self.assertEqual(await self.answers(new, self.slug), [404, 302])
        for _ in range(2):  # and running it again changes nothing
            async with self.engine.begin() as conn:
                await _execute_script(conn, dict(MIGRATIONS)['v198_sites_follow_address'])
            self.assertEqual(await self.answers(new, self.slug), [200, 302])

    async def test_each_page_has_one_clean_address_per_language(self):
        origin = f'https://{self.host}'
        async with self.client() as c:
            for ar, en in (('/', '/en'), ('/about', '/en/about'), ('/plain', '/en/plain')):
                for path, lang in ((ar, 'ar'), (en, 'en')):
                    with self.subTest(path=path):
                        res = await c.get(path)
                        self.assertEqual(res.status_code, 200)
                        html = res.text
                        self.assertIn(f'<html lang="{lang}"', html)
                        self.assertIn(f'<link rel="canonical" href="{origin}{path}">', html)
                        alternates = dict(re.findall(r'<link rel="alternate" hreflang="(\w+)" href="([^"]+)"', html))
                        self.assertEqual((alternates['ar'], alternates['en']), (origin + ar, origin + en))
                        self.assertNotIn(f'/site/{self.slug}', html)
                        self.assertNotIn('lang=en', html)
                        self.assertNotIn('lang=ar', html)
            self.assertIn('href="/en/about"', (await c.get('/en/plain')).text)
            self.assertIn('href="/en"', (await c.get('/en/about')).text, 'a section link to the home page')

    async def test_the_language_switch_keeps_the_path_and_the_query(self):
        async with self.client() as c:
            for asked, switch in (('/plain?q=mouse&brand=a&brand=b', '/en/plain?q=mouse&amp;brand=a&amp;brand=b'),
                                  ('/en/plain?q=mouse', '/plain?q=mouse'), ('/about?ref=x', '/en/about?ref=x'),
                                  ('/en/about?ref=x', '/about?ref=x'), ('/en', '/')):
                with self.subTest(asked=asked):
                    self.assertRegex((await c.get(asked)).text, r'<a [^>]*href="' + re.escape(switch) + r'"[^>]*hreflang=')

    async def test_old_addresses_move_and_unneeded_prefixes_lead_to_the_page(self):
        s = f'/site/{self.slug}'
        async with self.client() as c:
            for asked, code, target in ((s, 301, '/'), (f'{s}/about', 301, '/about'), (f'{s}/plain?lang=en&q=x', 301, '/en/plain?q=x'),
                                        ('/about?lang=en', 301, '/en/about'), ('/ar/about?a=1', 302, '/about?a=1'),
                                        ('/ar/plain', 302, '/plain'), ('/fr/about', 302, '/about'), ('/fr/plain', 302, '/plain'),
                                        ('/ar', 302, '/'), ('/plain/', 307, '/plain')):
                with self.subTest(asked=asked):
                    res = await c.get(asked)
                    self.assertEqual((res.status_code, res.headers.get('location')), (code, target))
                    self.assertEqual((await c.get(target)).status_code, 200)

    async def test_an_unknown_address_gets_the_sites_own_notice_with_clean_links(self):
        async with self.client() as c:
            for asked, home in (('/nothing', '/'), ('/en/nothing', '/en'), ('/product/سماعة', '/'), ('/a b', '/')):
                with self.subTest(asked=asked):
                    res = await c.get(asked)
                    self.assertEqual(res.status_code, 404)
                    self.assertIn(f'href="{home}"', res.text)
                    self.assertNotIn(f'/site/{self.slug}', res.text)
            self.assertIn('Disallow: /', (await c.get('/robots.txt')).text)


if __name__ == '__main__':
    unittest.main()
