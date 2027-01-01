"""«جرّب الشكل الجديد» as browsers meet it (website_api/tryout.py): the shop's owner sees the new look, visitors see today's
site, and nothing of the shop's is written. Real requests on a migrated Postgres."""
import json
import os
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
DB_URL = os.environ.get('MIZAN_SIMPLE_DB') or os.environ.get('DATABASE_URL', '')


def block(kind, n, **content):
    return {'id': f'n_block{n:04d}', 'type': kind, 'settings': {'desktop': {'field_name': True, 'field_phone': True} if kind == 'form' else {}},
            'content': {'ar': content, 'en': content}}


def tree(*rows):
    out = []
    for n, blocks in enumerate(rows):
        column = {'id': f'n_colm{n:04d}', 'type': 'column', 'settings': {}, 'content': {}, 'children': list(blocks)}
        out.append({'id': f'n_cols{n:04d}', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [column]})
    return {'id': 'n_root0001', 'type': 'section', 'settings': {}, 'content': {}, 'children': out}


@unittest.skipUnless(DB_URL.startswith('postgresql') and 'unused' not in DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class TryOutTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        import httpx
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.core.config import settings
        from app.db.base import get_db
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant
        from main import app

        install_tenancy_events()
        self.t, self.slug = uuid.uuid4(), f'try-{uuid.uuid4().hex[:8]}'
        self.host = f'{self.slug}-c.example'
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        p = patch.object(settings, 'PUBLIC_SITE_HOST', '{slug}-c.example')
        p.start()
        self.addCleanup(p.stop)

        async def db():
            async with self.sm() as s:
                yield s
        app.dependency_overrides[get_db] = db
        self.addCleanup(app.dependency_overrides.pop, get_db, None)
        async with self.sm() as s:
            s.add(Tenant(id=self.t, name='ورشة', slug=self.slug, active_modules=['website', 'inventory']))
            await s.commit()
        await self.page('home', tree([block('shop_hero', 1, title='ورشة السويس', primary_label='كلمنا', primary_href='/contact')],
                                     [block('heading', 2, text='صور المحل'), block('gallery', 3, images=[])]), home=True)
        await self.page('contact', tree([block('page_band', 4, lead='ابعت لنا')], [block('heading', 5, text='سؤالك'), block('form', 6, submit_label='ابعت')]))
        await self.page('about', tree([block('heading', 7, text='احنا مين'), block('gallery', 8, images=[])]))
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f'https://{self.host}')
        self.visitor = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f'https://{self.host}')

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.visitor.aclose()
        for table in ('notifications', 'site_form_submissions', 'site_activation', 'site_pages', 'store_settings'):
            await self.sql(f'DELETE FROM {table} WHERE tenant_id = :t')
        await self.sql('DELETE FROM tenants WHERE id = :t')
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            res = await conn.execute(text(statement), {'t': self.t, **params})
            return res.all() if res.returns_rows else None

    async def page(self, slug, content, *, home=False):
        await self.sql("INSERT INTO site_pages (id, tenant_id, slug, titles, status, published_tree, is_home)"
                       " VALUES (gen_random_uuid(), :t, :s, CAST(:ti AS jsonb), 'published', CAST(:tr AS jsonb), :h)",
                       s=slug, ti=json.dumps({'ar': f'صفحة {slug}', 'en': slug}), tr=json.dumps(content), h=home)
        await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                       " VALUES (:t, :h, :s, :p, true, false, CAST(:th AS jsonb))",
                       h=self.host, s=self.slug, p=slug, th=json.dumps({'seo': {'index': True}, 'header': {'brand': 'ورشة'}}))

    async def open(self, tenant=None):
        from app.platform.site import passes, tryout

        return await self.client.get('/_try/' + passes.issue(tryout.LINK, tenant or self.t, 600))

    async def test_our_example_reviews_are_on_neither_look(self):
        from app.platform.site.simple import sections

        said = json.dumps(sections.build('reviews', {'count': 2}, {'languages': ('ar', 'en'), 'activity': 'retail'}), ensure_ascii=False)
        his = json.loads(said.replace(sections.STARTER['review_quote'][0], 'رجع زي الجديد', 1).replace(sections.STARTER['review_name'][0], 'منى', 1))
        for slug, rows in (('said', json.loads(said)), ('one', his)):
            await self.page(slug, {**tree([block('heading', 1, text='احنا مين')]), 'children': [*tree([block('heading', 1, text='احنا مين')])['children'], *rows]})
        await self.open()
        for browser in (self.visitor, self.client):
            html = (await browser.get('/said')).text
            self.assertIn('احنا مين', html)
            for ours in ('اكتب هنا كلام العميل', 'اسم العميل الأول', 'قالوا عننا'):
                self.assertNotIn(ours, html)
            html = (await browser.get('/one')).text
            for his_own in ('قالوا عننا', 'رجع زي الجديد', 'منى'):
                self.assertIn(his_own, html)
            self.assertNotIn('اكتب هنا كلام العميل', html)

    async def test_only_the_browser_with_the_link_sees_it_until_it_leaves(self):
        before = await self.sql('SELECT id, published_tree, draft_tree, updated_at FROM site_pages WHERE tenant_id = :t ORDER BY id')
        res = await self.open()
        self.assertEqual((res.status_code, res.headers['location'], res.headers['cache-control']), (303, '/', 'no-store'))
        home = await self.client.get('/')
        self.assertEqual((home.status_code, home.headers['cache-control'], home.headers['x-robots-tag']), (200, 'no-store', 'noindex, nofollow'))
        for part in ('class="mz-try"', 'إنت بس اللي شايفها', 'صور المحل', 'صفحة about', 'theme-tech', 'ورشة السويس'):
            self.assertIn(part, home.text)
        about = await self.client.get('/about')
        self.assertIn('الصفحة دي لسه بشكلها الحالي', about.text)
        self.assertNotIn('theme-tech', about.text)
        self.assertIn('A try-out only you see', (await self.client.get('/en')).text)

        for path in ('/', '/contact'):
            seen = await self.visitor.get(path)
            self.assertEqual(200, seen.status_code)
            self.assertNotIn('mz-try', seen.text)
            self.assertNotIn('theme-tech', seen.text)
        self.assertNotIn('x-robots-tag', (await self.visitor.get('/')).headers)

        left = await self.client.get('/_try/off')
        self.assertEqual((left.status_code, left.headers['location']), (303, '/'))
        self.assertNotIn('mz-try', (await self.client.get('/')).text)
        self.assertEqual(before, await self.sql('SELECT id, published_tree, draft_tree, updated_at FROM site_pages WHERE tenant_id = :t ORDER BY id'))

    async def test_another_shops_pass_and_one_that_ran_out_open_nothing(self):
        from app.platform.site import passes, tryout

        await self.open(uuid.uuid4())
        self.assertNotIn(tryout.COOKIE, self.client.cookies)
        await self.client.get('/_try/' + passes.issue(tryout.LINK, self.t, -1))
        self.assertNotIn(tryout.COOKIE, self.client.cookies)
        for value in (passes.issue(tryout.KEPT, uuid.uuid4(), 600), passes.issue(tryout.KEPT, self.t, -1), passes.issue(tryout.LINK, self.t, 600), 'x'):
            seen = await self.visitor.get('/', headers={'cookie': f'{tryout.COOKIE}={value}'})
            self.assertEqual(200, seen.status_code)
            self.assertNotIn('mz-try', seen.text)

    async def test_a_message_from_the_new_contact_page_reaches_the_shop(self):
        import re

        await self.open()
        page = (await self.client.get('/contact')).text
        action = re.search(r'<form[^>]+action="([^"]+)"', page[page.index('<main'):]).group(1)
        names = dict.fromkeys(re.findall(r'name="(i_[a-z0-9]+)"', page))
        answers = {name: value for name, value in zip(names, ('منى', 'mona@example.com', '01012345678', 'عندكم رامات؟'))}
        res = await self.client.post(action, data={**answers, 'website': ''}, headers={'origin': f'https://{self.host}'})
        self.assertEqual(res.status_code, 303, res.text[:300])
        self.assertIn('form_sent=', res.headers['location'])
        rows = await self.sql('SELECT payload FROM site_form_submissions WHERE tenant_id = :t')
        self.assertEqual(1, len(rows))
        self.assertIn('عندكم رامات؟', json.dumps(rows[0][0], ensure_ascii=False))


if __name__ == '__main__':
    unittest.main()
