"""A `form` section and the not-found page of a site built from sections (ADR-021, PLAN M1-23c): the whole app
over a real, migrated Postgres, on a shop's own host, posting as a browser does with script and without.

Runs on DATABASE_URL or MIZAN_SIMPLE_DB, and is skipped without a database.
"""
import copy
import json
import os
import re
import sys
import time
import types
import unittest
import uuid
from pathlib import Path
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
FORM = 's_formfixture'
GOOD = {'i_fname': 'منى', 'i_fphone': '010 1234 5678', 'i_femail': '', 'i_fsubject': '', 'i_ftopic': 'i_orepair', 'i_fdate': '',
        'i_fmessage': 'عندي لابتوب', 'website': ''}
HTML = {'accept': 'text/html,application/xhtml+xml,*/*;q=0.8'}
JSON = {'accept': 'application/json'}


def fixture(type_id):
    from app.platform.site.sections import registry

    s = copy.deepcopy(registry().types[type_id].fixtures[1])
    s['variant_phone'] = None
    return s


@unittest.skipUnless(DB_URL, 'needs a migrated Postgres (DATABASE_URL or MIZAN_SIMPLE_DB)')
class SectionFormTests(unittest.IsolatedAsyncioTestCase):
    drives_arrivals = True  # conftest: the shop's notices are part of this

    async def asyncSetUp(self):
        from httpx import ASGITransport, AsyncClient
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
        from sqlalchemy.pool import NullPool

        import main
        from app.core.config import settings
        from app.db import base
        from app.platform.tenancy.models import Tenant
        from website_api import limits, ratelimit
        from website_api.routers import public_forms, public_pages

        public_pages._rate_hits.clear()
        public_forms._form_hits.clear()
        self.engine = create_async_engine(DB_URL, poolclass=NullPool)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)

        # One moment for the whole test: no counting window ends between two posts.
        clock = types.SimpleNamespace(time=lambda at=time.time(): at, monotonic=time.monotonic)

        async def get_db():
            async with self.sm() as s:
                yield s
        main.app.dependency_overrides[base.get_db] = get_db
        self.addCleanup(main.app.dependency_overrides.clear)
        for p in (patch.object(settings, 'PUBLIC_SITE_HOST', '{slug}-c.forms-pg.example'), patch.object(base, 'AsyncSessionLocal', self.sm),
                  patch.object(ratelimit, '_open_session', self.sm), patch.object(ratelimit, '_degraded', False),
                  patch.object(ratelimit, 'time', clock), patch.object(limits, 'time', clock)):
            p.start()
            self.addCleanup(p.stop)

        self.tid, self.slug = uuid.uuid4(), 'forms-' + uuid.uuid4().hex[:8]
        self.host = f'{self.slug}-c.forms-pg.example'
        async with self.sm() as s:
            s.add(Tenant(id=self.tid, name='Forms', slug=self.slug, status='active', active_modules=['website']))
            await s.commit()
        home_form = {**fixture('form'), 'id': 's_homeform01'}
        page = lambda *sections: {'schema': 2, 'kind': 'page', 'template': None, 'sections': list(sections)}  # noqa: E731
        await self.page('site', None, SITE)
        await self.page('page', 'home', page(home_form), home=True)
        await self.page('page', 'contact', page(fixture('faq'), fixture('form')))
        await self.page('page', 'ask', page({**fixture('request-form'), 'id': 's_requestbox'}))
        self.client = AsyncClient(transport=ASGITransport(app=main.app, client=("198.51.100.30", 1)), base_url=f"https://{self.host}",
                                  headers={'origin': f'https://{self.host}'})

    async def asyncTearDown(self):
        await self.client.aclose()
        for table in ('notifications', 'site_form_submissions', 'site_activation', 'site_pages', 'users'):
            await self.sql(f'DELETE FROM {table} WHERE tenant_id = :t', t=self.tid)
        await self.sql('DELETE FROM tenants WHERE id = :t', t=self.tid)
        await self.sql('DELETE FROM site_rate_hits')
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            res = await conn.execute(text(statement), params)
            return res.all() if res.returns_rows else None

    async def page(self, kind, slug, tree, home=False, template=None):
        await self.sql(
            "INSERT INTO site_pages (id, tenant_id, kind, slug, template, titles, status, draft_tree, published_tree, is_home)"
            " VALUES (:id, :t, :k, :s, :tp, CAST(:ti AS jsonb), 'published', CAST(:tr AS jsonb), CAST(:tr AS jsonb), :h)",
            id=uuid.uuid4(), t=self.tid, k=kind, s=slug, tp=template, h=home, tr=json.dumps(tree),
            ti=json.dumps({'ar': 'تواصل معنا', 'en': 'Contact us'}))
        if kind == 'page':
            await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                           " VALUES (:t, :h, :s, :p, true, true, CAST('{}' AS jsonb))", t=self.tid, h=self.host, s=self.slug, p=slug)

    async def post(self, page='contact', section=FORM, lang='ar', headers=HTML, **form):
        return await self.client.post(f'/forms/{self.slug}/{page}/{section}?lang={lang}', data={**GOOD, **form}, headers=headers)

    async def kept(self):
        return [(r.block_id, r.payload) for r in await self.sql(
            'SELECT block_id, payload FROM site_form_submissions WHERE tenant_id = :t ORDER BY created_at', t=self.tid)]

    async def test_the_pages_own_form_is_sent_and_the_page_says_so(self):
        html = (await self.client.get('/en/contact')).text
        action = re.search(r'<form class="mz-form" method="post" action="([^"]+)"', html)[1]
        self.assertEqual(action, f'/forms/{self.slug}/contact/{FORM}?lang=en')
        res = await self.client.post(action, data=GOOD, headers=HTML)
        self.assertEqual((res.status_code, res.headers['location']), (303, f'/en/contact?form_sent={FORM}#{FORM}-sent'))
        [(block, payload)] = await self.kept()
        self.assertEqual((block, payload['name'], payload['phone'], payload['message']), (FORM, 'منى', '+201012345678', 'عندي لابتوب'))
        self.assertEqual(payload['fields'][0]['value'], {'ar': 'تصليح', 'en': 'A repair'})
        page = await self.client.get('/en/contact', params={'form_sent': FORM})
        self.assertRegex(page.text, rf'id="{FORM}-sent" role="status" tabindex="-1">')
        self.assertNotIn('<form class="mz-form"', page.text)

    async def test_the_default_languages_address_and_the_home_page(self):
        self.assertEqual((await self.post()).headers['location'], f'/contact?form_sent={FORM}#{FORM}-sent')
        home = await self.post('home', 's_homeform01')
        self.assertEqual(home.headers['location'], '/?form_sent=s_homeform01#s_homeform01-sent')
        self.assertIn('id="s_homeform01-sent"', (await self.client.get('/?form_sent=s_homeform01')).text)

    async def test_what_is_wrong_comes_back_in_place_with_every_word_kept(self):
        res = await self.post(lang='en', i_fname='', i_fphone='0123', i_fmessage='A long story')
        self.assertEqual(res.status_code, 422)
        self.assertIn('no-store', res.headers['cache-control'])
        self.assertIn("script-src 'self'", res.headers['content-security-policy'])
        self.assertIn('<html lang="en"', res.text)
        self.assertIn('Enter your name.', res.text)
        self.assertIn('Enter an Egyptian mobile number, like 01012345678.', res.text)
        self.assertIn('A long story</textarea>', res.text)
        self.assertIn('value="0123"', res.text)
        self.assertIn('hreflang="ar"', res.text)
        self.assertIn('href="/contact"', res.text)  # the other language's address is the page's, not the post's
        self.assertNotIn(f'/site/{self.slug}', res.text)
        self.assertEqual(await self.kept(), [])

    async def test_the_runtime_gets_the_same_answers_as_data(self):
        res = await self.post(headers=JSON, i_fphone='', i_femail='')
        self.assertEqual((res.status_code, res.json()), (422, {'errors': {'i_fphone': 'one_of'}}))
        res = await self.post(headers=JSON)
        self.assertEqual((res.status_code, res.json()), (200, {'sent': True}))
        self.assertEqual(len(await self.kept()), 1)

    async def test_a_request_for_something_not_on_the_shelf_lands_in_the_same_messages(self):
        from app.platform.site.form_posts import message_text
        from app.platform.site.sections import registry

        what, phone = (f['id'] for f in registry().types['request-form'].fixtures[1]['content']['fields'])
        ask = lambda **form: self.client.post(f'/forms/{self.slug}/ask/s_requestbox?lang=ar', data=form, headers=HTML)  # noqa: E731
        wrong = await ask(**{what: 'رام 8 جيجا', phone: '0123'})
        self.assertEqual(wrong.status_code, 422)
        self.assertIn('value="رام 8 جيجا"', wrong.text)
        self.assertEqual(await self.kept(), [])
        sent = await ask(**{what: 'رام 8 جيجا', phone: '010 1234 5678'})
        self.assertEqual((sent.status_code, sent.headers['location']), (303, '/ask?form_sent=s_requestbox#s_requestbox-sent'))
        [(block, payload)] = await self.kept()
        self.assertEqual((block, payload['phone'], message_text(payload, 'ar')), ('s_requestbox', '+201012345678', 'الجهاز أو القطعة: رام 8 جيجا'))

    async def test_what_is_not_this_forms_is_refused(self):
        self.assertEqual((await self.post(section='s_nosuchform')).status_code, 404)
        self.assertEqual((await self.post(section='s_faqfixture01')).status_code, 404)  # a section, not a form
        self.assertEqual((await self.post(i_other='x')).status_code, 400)
        evil = await self.post(headers={**HTML, 'origin': 'https://evil.example'})
        self.assertEqual(evil.status_code, 404)
        self.assertEqual(await self.kept(), [])

    async def test_a_bot_that_fills_the_hidden_field_is_thanked_and_nothing_is_kept(self):
        self.assertEqual((await self.post(website='https://spam.example')).status_code, 303)
        self.assertEqual((await self.post(headers=JSON, website='x')).json(), {'sent': True})
        self.assertEqual(await self.kept(), [])

    async def test_a_long_message_in_arabic_fits(self):
        self.assertEqual((await self.post(i_fmessage='س' * 2000, i_fsubject='ش' * 200)).status_code, 303)

    async def test_too_many_is_said_in_the_sites_design_with_the_way_back(self):
        for _ in range(12):
            res = await self.post(lang='en')
        self.assertEqual(res.status_code, 429)
        self.assertIn('retry-after', res.headers)
        self.assertRegex(res.text, r'<h1 class="mz-empty-title"[^>]*>Please wait a little</h1>')
        self.assertRegex(res.text, r'href="/en/contact"[^>]*>Go back</a>')
        self.assertEqual((await self.post(headers=JSON)).status_code, 429)

    async def test_an_unknown_address_shows_the_sites_own_page(self):
        for path, title in (('/nothing-here', 'الصفحة غير موجودة'), ('/en/a/b', 'Page not found')):
            res = await self.client.get(path)
            self.assertEqual(res.status_code, 404)
            self.assertRegex(res.text, rf'<h1 class="mz-empty-title"[^>]*>{title}</h1>')
            self.assertIn('متجر تجريبي' if title != 'Page not found' else 'Example shop', res.text)
            self.assertIn('<meta name="robots" content="noindex">', res.text)
            self.assertNotIn('rel="canonical"', res.text)
            self.assertNotIn('/shop"', res.text)  # this site has no shop page
        own = fixture('empty-state')
        own['content']['title'] = {'ar': 'تهت؟', 'en': 'Lost?'}
        await self.page('template', None, {'schema': 2, 'kind': 'template', 'template': 'not-found', 'sections': [own]}, template='not-found')
        self.assertIn('تهت؟</h1>', (await self.client.get('/nothing-here')).text)

    async def test_every_page_wears_the_same_header(self):
        """The shop's categories in the header, on a page that reads none of its records itself; the page's own
        records stay unread there, and a site where no page reads any reads none for the header either."""
        from app.platform.site import assemble
        nav = {"source": "inventory.shop_categories", "mode": "query", "limit": 12}
        await self.page('group', None, {'schema': 2, 'kind': 'group', 'template': 'header', 'sections': [
            {**fixture('category-bar'), 'id': 's_categories', 'data': {'nav': nav}}]}, template='header')
        await self.page('page', 'about', {'schema': 2, 'kind': 'page', 'template': None, 'sections': [
            {**fixture('faq'), 'id': 's_ownrecords', 'data': {'items': nav}}]})
        asked = []

        async def rows(runtime, context, sections, link_base=''):
            asked.append([s['id'] for s in sections if s.get('data')])
            return {'s_categories': {'nav': [{'key': 'c1', 'name': 'قهوة محمصة', 'href': '/category/c/c1'}]}}

        async def seen(path):
            asked.clear()
            return 'قهوة محمصة' in (await self.client.get(path)).text, [i for ids in asked for i in ids]
        with patch.object(assemble, 'resolve_data', rows):
            self.assertEqual(await seen('/about'), (True, ['s_ownrecords', 's_categories']))
            await self.sql("UPDATE site_activation SET allow_connected_data = false WHERE tenant_id = :t AND page_path = 'about'", t=self.tid)
            self.assertEqual(await seen('/about'), (True, ['s_categories']))
            await self.sql('UPDATE site_activation SET allow_connected_data = false WHERE tenant_id = :t', t=self.tid)
            self.assertEqual(await seen('/about'), (False, []))

    async def test_the_owner_hears_of_it_with_every_answer(self):
        from app.platform.site import arrivals
        users = [r.id for r in await self.sql(
            "INSERT INTO users (tenant_id, username, full_name, role, password_hash, is_active)"
            " VALUES (:t, :n, 'Owner', 'admin', 'x', true) RETURNING id", t=self.tid, n=self.slug)]

        async def everyone(db, tenant_id, permission):
            return users if permission == 'site.messages' else []
        with patch.object(arrivals, 'people', everyone):
            self.assertEqual((await self.post()).status_code, 303)
        [row] = await self.sql('SELECT * FROM notifications WHERE tenant_id = :t', t=self.tid)
        said = json.dumps({k: str(v) for k, v in row._mapping.items()}, ensure_ascii=False)
        self.assertIn('عندي لابتوب', said)
        self.assertIn('تصليح', said)


if __name__ == '__main__':
    unittest.main()
