"""What a module brings to the shop's website (framework/public_pages.py), on a real database: its photos are given
out only while a page of its shows them, and a service is asked for the same way everywhere."""
import json
import os
import sys
import unittest
import uuid
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB_URL = os.getenv('MIZAN_SIMPLE_DB')

PHONE = '01001234567'


@unittest.skipUnless(DB_URL, 'needs MIZAN_SIMPLE_DB')
class ModulePagesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.core.config import settings
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant

        install_tenancy_events()
        self.t, self.slug = uuid.uuid4(), f'mod-{uuid.uuid4().hex[:8]}'
        self.host = f'{self.slug}-c.example'
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        p = patch.object(settings, 'PUBLIC_SITE_HOST', '{slug}-c.example')
        p.start()
        self.addCleanup(p.stop)
        async with self.sm() as s:
            s.add(Tenant(id=self.t, name='ورشة', slug=self.slug, active_modules=['helpdesk', 'website']))
            await s.commit()
        await self.page('home', 'heading', home=True)

    async def asyncTearDown(self):
        for table in ('workspace_files', 'site_activation', 'site_pages', 'site_settings', 'store_settings'):
            await self.sql(f'DELETE FROM {table} WHERE tenant_id = :t')
        await self.sql('DELETE FROM tenants WHERE id = :t')
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            res = await conn.execute(text(statement), {'t': self.t, **params})
            return res.all() if res.returns_rows else None

    async def page(self, slug, block, *, home=False, connected=True, theme=None):
        tree = {'id': 'n_block001', 'type': block, 'settings': {}, 'content': {}}
        for kind in ('column', 'columns', 'section'):
            tree = {'id': f'n_{kind}001', 'type': kind, 'settings': {}, 'content': {}, 'children': [tree]}
        await self.sql("INSERT INTO site_pages (id, tenant_id, slug, titles, status, published_tree, is_home)"
                       " VALUES (gen_random_uuid(), :t, :s, CAST(:ti AS jsonb), 'published', CAST(:tr AS jsonb), :h)",
                       s=slug, ti=json.dumps({'ar': slug}), tr=json.dumps(tree), h=home)
        await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                       " VALUES (:t, :h, :s, :p, true, :c, CAST(:th AS jsonb))",
                       h=self.host, s=self.slug, p=slug, c=connected, th=json.dumps(theme or {}))

    # ── «اطلب الخدمة» ────────────────────────────────────────────────────────────────

    async def way(self, lang='ar', name=''):
        from app.platform.site.service_ask import way
        from app.platform.tenancy.context import bind_tenant, unbind_tenant

        async with self.sm() as s:
            await bind_tenant(s, self.t)
            try:
                return await way(s, self.service, lang, name)
            finally:
                await unbind_tenant(s)

    service = '5f4a1a53-8bb8-4be1-a0a5-3b6a3c1f0d11'

    async def test_a_service_is_asked_for_in_the_sites_form_then_on_whatsapp_then_by_phone(self):
        self.assertIsNone(await self.way())
        await self.sql("UPDATE site_activation SET theme = CAST(:th AS jsonb) WHERE tenant_id = :t", th=json.dumps(
            {'header': {'icons': [{'icon': 'phone', 'href': f'tel:{PHONE}'}]}}))
        found = await self.way()
        self.assertEqual((found.by, found.href), ('phone', f'tel:{PHONE}'))
        await self.sql("UPDATE site_activation SET theme = CAST(:th AS jsonb) WHERE tenant_id = :t", th=json.dumps(
            {'header': {'icons': [{'icon': 'phone', 'href': f'tel:{PHONE}'}, {'icon': 'whatsapp', 'href': 'https://wa.me/201001234567'}]}}))
        self.assertEqual((await self.way()).href, 'https://wa.me/201001234567')
        from urllib.parse import unquote
        self.assertEqual(unquote((await self.way(name='تغيير شاشة')).href),
                         'https://wa.me/201001234567?text=السلام عليكم، عايز أطلب: تغيير شاشة')
        # A form that can't read the shop's services has nothing to choose from.
        await self.page('ask', 'service_request', connected=False)
        self.assertEqual((await self.way()).by, 'whatsapp')
        await self.page('services', 'service_request')
        found = await self.way()
        self.assertEqual((found.by, found.href), ('form', f'/services?service={self.service}'))
        # Taken off the site: the shop's number again.
        await self.sql("UPDATE site_activation SET enabled = false WHERE tenant_id = :t AND page_path = 'services'")
        self.assertEqual((await self.way()).by, 'whatsapp')

    # ── Photos ───────────────────────────────────────────────────────────────────────

    async def ask(self, url):
        from fastapi import HTTPException

        from website_api.routers import uploads

        async with self.sm() as s:
            with patch.object(uploads.files, 'serve_file', new=AsyncMock(return_value='the photo')):
                try:
                    return await uploads.public_upload(url.removeprefix('/uploads/'), s)
                except HTTPException as err:
                    return err.status_code

    async def test_a_modules_photo_is_given_out_only_while_its_page_shows_it(self):
        from sqlalchemy import text

        from app.framework import public_pages

        url = f'/uploads/t/{self.t}/record_photo/a.webp'
        await self.sql("INSERT INTO workspace_files (id, tenant_id, url, kind, owner_id, name, content_type, size)"
                       " VALUES (gen_random_uuid(), :t, :u, 'record_photo', 'note-1', 'a.webp', 'image/webp', 1)", u=url)
        seen = {}

        async def photo_shown(db, ctx, asked):
            # What it reads is its own workspace's, whatever it asks for.
            seen['tenants'] = (await db.execute(text('SELECT DISTINCT tenant_id FROM site_pages'))).scalars().all()
            seen['ctx'] = (ctx.tenant_id, ctx.audience)
            return asked == seen['shown']

        async def nothing(*_):
            return None

        def on(**more):
            return patch.object(public_pages, '_all', return_value=(
                public_pages.PublicPages(prefix='notes', name=('ملاحظات', 'Notes'), read=nothing, entries=nothing,
                                         module='helpdesk', **more),))

        self.assertEqual(await self.ask(url), 404)  # nobody says it is on a page
        with on():
            self.assertEqual(await self.ask(url), 404)
        with on(photo_shown=photo_shown):
            seen['shown'] = url
            self.assertEqual(await self.ask(url), 'the photo')
            self.assertEqual((seen['tenants'], seen['ctx']), ([self.t], (self.t, 'public')))
            seen['shown'] = None  # a draft again
            self.assertEqual(await self.ask(url), 404)
            seen['shown'] = url
            await self.sql("UPDATE tenants SET active_modules = '[\"website\"]' WHERE id = :t")
            self.assertEqual(await self.ask(url), 404)  # the module is off
            await self.sql("UPDATE tenants SET active_modules = '[\"helpdesk\", \"website\"]' WHERE id = :t")
            await self.sql("UPDATE site_activation SET enabled = false WHERE tenant_id = :t")
            self.assertEqual(await self.ask(url), 404)  # the site is off

    # ── A module's pages at their addresses ──────────────────────────────────────────

    async def visit(self, path):
        """What a browser gets on the shop's own host: (status, body or where it is sent)."""
        import httpx

        from app.db.base import get_db
        from main import app

        async def session():
            async with self.sm() as s:
                yield s

        app.dependency_overrides[get_db] = session
        self.addCleanup(app.dependency_overrides.clear)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f'https://{self.host}') as client:
            res = await client.get(path)
        return res.status_code, res.headers.get('location') or res.text

    def notes(self, written):
        """A module's pages from {rest: (languages, page fields)}; the module is one the shop has on."""
        from app.framework import public_pages as fp

        asked = self.asked = []

        async def read(db, ctx, rest):
            asked.append((ctx.tenant_id, ctx.language, ctx.audience, rest))
            if rest not in written:
                return None
            languages, more = written[rest]
            lang = ctx.language if ctx.language in languages else languages[0]
            return fp.PublicPage(languages=languages, **{k: v(lang) if callable(v) else v for k, v in more.items()})

        async def entries(db, ctx):
            return [fp.Entry(rest, languages) for rest, (languages, _) in written.items()]

        return patch.object(fp, '_all', return_value=(fp.PublicPages(
            prefix='notes', name=('ملاحظات', 'Notes'), read=read, entries=entries, module='helpdesk'),))

    async def test_a_modules_pages_open_at_their_addresses_in_the_sites_languages(self):
        from datetime import datetime, timezone

        from app.framework.public_pages import Card

        await self.sql("UPDATE site_pages SET titles = CAST(:ti AS jsonb) WHERE tenant_id = :t",
                       ti=json.dumps({'ar': 'الورشة', 'en': 'Workshop'}))

        def nodes(lang):
            return tuple(n for i in range(1, 4) for n in (
                {'id': f'n_noteh{i}', 'type': 'heading', 'settings': {'desktop': {'level': 2}}, 'content': {lang: {'text': f'{lang} {i}'}}},
                {'id': f'n_notet{i}', 'type': 'text', 'settings': {}, 'content': {lang: {'html': f'<p>{"كلمة " * 100}</p>'}}}))

        both, arabic = ('ar', 'en'), ('ar',)
        written = {
            '': (both, {'title': lambda lang: {'ar': 'كل الملاحظات', 'en': 'All notes'}[lang],
                        'cards': (Card('one', 'الأولى', 'سطر'), Card('two', 'التانية'))}),
            'one': (both, {'title': lambda lang: {'ar': 'الأولى', 'en': 'The first'}[lang], 'description': 'وصف <قصير>',
                           'nodes': nodes, 'published': datetime(2026, 12, 3, tzinfo=timezone.utc),
                           'photo': f'/uploads/t/{self.t}/record_photo/a.webp'}),
            'two': (arabic, {'title': 'التانية'}),
            'three': (('en',), {'title': 'Only English'}),
        }
        with self.notes(written):
            status, body = await self.visit('/notes')
            self.assertEqual(status, 200)
            self.assertIn('كل الملاحظات</h1>', body)
            self.assertIn('href="/notes/one"', body)
            self.assertEqual(self.asked[-1], (self.t, 'ar', 'public', ''))
            status, body = await self.visit('/notes/one')
            self.assertEqual(status, 200)
            self.assertEqual(body.count('<h1'), 1)
            self.assertIn(f'<link rel="canonical" href="https://{self.host}/notes/one">', body)
            self.assertIn(f'<link rel="alternate" hreflang="en" href="https://{self.host}/en/notes/one">', body)
            self.assertIn(f'<meta property="og:image" content="https://{self.host}/uploads/t/{self.t}/record_photo/a.webp">', body)
            self.assertIn('content="وصف &lt;قصير&gt;"', body)
            way = body.split('<ol class="mz-crumbs">')[1].split('</ol>')[0]
            self.assertTrue(way.endswith('<li><a href="/notes">ملاحظات</a></li>'), way)  # the heading below says the page itself
            self.assertIn('3 ديسمبر 2026', body)
            self.assertIn('قراءة دقيقتين', body)
            self.assertEqual([body.count(f'id="mz-part-{i}"') for i in (0, 2, 4)], [1, 1, 1])
            self.assertIn('href="#mz-part-2"', body)
            status, body = await self.visit('/en/notes/one')
            self.assertEqual(status, 200)
            self.assertIn('The first</h1>', body)
            self.assertIn('<a href="/en/notes">Notes</a>', body)
            self.assertIn('3 December 2026', body)
            self.assertEqual(await self.visit('/en/notes/two'), (302, '/notes/two'))  # not written in English
            status, body = await self.visit('/notes/three')
            self.assertEqual((status, 'Only English</h1>' in body), (200, True))
            for missing in ('/notes/four', '/en/notes/four', '/notes/one/more', '/other'):
                status, body = await self.visit(missing)
                self.assertEqual((missing, status), (missing, 404))
                self.assertIn('<html lang="en"' if missing.startswith('/en') else '<html lang="ar"', body)

    async def test_the_shops_own_page_wins_and_a_module_that_is_off_has_none(self):
        written = {'': (('ar',), {'title': 'كل الملاحظات'}), 'one': (('ar',), {'title': 'الأولى'})}
        with self.notes(written):
            await self.page('notes', 'heading')
            status, body = await self.visit('/notes')
            self.assertEqual((status, 'كل الملاحظات' in body), (200, False))
            self.assertEqual((await self.visit('/notes/one'))[0], 200)
            await self.sql("UPDATE site_pages SET status = 'draft' WHERE tenant_id = :t AND slug = 'notes'")
            self.assertIn('كل الملاحظات', (await self.visit('/notes'))[1])
            await self.sql("UPDATE tenants SET active_modules = '[\"website\"]' WHERE id = :t")
            self.assertEqual((await self.visit('/notes'))[0], 404)

    async def test_a_closed_site_shows_none_of_them(self):
        with self.notes({'': (('ar',), {'title': 'كل الملاحظات'}), 'one': (('ar',), {'title': 'الأولى'})}):
            await self.sql("UPDATE tenants SET active_modules = '[\"helpdesk\"]' WHERE id = :t")
            for path in ('/notes', '/notes/one', '/notes/four'):
                status, body = await self.visit(path)
                self.assertEqual((path, status, 'الأولى' in body or 'كل الملاحظات' in body), (path, 503, False))
            self.assertEqual(self.asked, [])
            await self.sql("UPDATE tenants SET active_modules = '[\"helpdesk\", \"website\"]' WHERE id = :t")
            self.assertEqual((await self.visit('/notes/one'))[0], 200)

    async def test_what_a_page_leads_to_is_shown_only_on_a_site_that_shows_the_shops_data(self):
        """The words are the shop's own, published by it: a home page with no products on it doesn't hide them."""
        from app.framework import site_records

        async def read(db, ids):
            return {ids[0]: site_records.SiteRecord(id=ids[0], name=('تغيير شاشة', 'New screen'), price=('من 200 ج.م', 'From 200 EGP'))}

        source = site_records.RecordSource(id='helpdesk.things', kind='service', many=('خدمات', 'Services'), search=read, read=read)
        with self.notes({'one': (('ar',), {'title': 'الأولى', 'record': ('helpdesk.things', self.service)})}), \
                patch.object(site_records, '_all', return_value=(source,)):
            body = (await self.visit('/notes/one'))[1]
            self.assertIn('تغيير شاشة', body)
            self.assertIn('من 200 ج.م', body)
            self.assertNotIn('mz-mp-record"><a', body)  # nowhere to ask for it: no button
            await self.sql('UPDATE site_activation SET allow_connected_data = false WHERE tenant_id = :t')
            status, body = await self.visit('/notes/one')
            self.assertEqual((status, 'الأولى' in body, 'تغيير شاشة' in body), (200, True, False))

    async def test_a_strip_shows_the_newest_on_a_page_of_the_shops_own(self):
        from app.framework.public_pages import Card, PublicPages, Strip

        asked = []

        async def newest(db, ctx, count):
            asked.append((ctx.language, count))
            return [Card('one', 'الأولى' if ctx.language == 'ar' else 'The first')] if self.there else []

        async def nothing(*_):
            return None

        def strip(content=None, **settings):
            tree = {'id': 'n_strip001', 'type': 'module_strip', 'settings': {'desktop': {'pages': 'notes', **settings}}, 'content': content or {}}
            for kind in ('column', 'columns', 'section'):
                tree = {'id': f'n_{kind}001', 'type': kind, 'settings': {}, 'content': {}, 'children': [tree]}
            return json.dumps(tree)

        notes = PublicPages(prefix='notes', name=('ملاحظات', 'Notes'), read=nothing, entries=nothing, module='helpdesk',
                            strip=Strip(title=('آخر الملاحظات', 'Latest notes'), line=('', ''), empty=('', ''), read=newest))
        await self.sql("UPDATE site_pages SET titles = CAST(:ti AS jsonb), published_tree = CAST(:tr AS jsonb) WHERE tenant_id = :t",
                       ti=json.dumps({'ar': 'الورشة', 'en': 'Workshop'}), tr=strip(limit=4))
        from app.framework import public_pages
        self.there = True
        with patch.object(public_pages, '_all', return_value=(notes,)):
            body = (await self.visit('/'))[1]
            self.assertIn('آخر الملاحظات</h2>', body)
            self.assertIn('<a class="mz-mp-card" href="/notes/one">', body)
            self.assertIn('<a href="/notes">عرض الكل</a>', body)
            body = (await self.visit('/en'))[1]
            self.assertIn('Latest notes</h2>', body)
            self.assertIn('href="/en/notes/one"', body)
            self.assertEqual(asked, [('ar', 4), ('en', 4)])
            await self.sql("UPDATE site_pages SET published_tree = CAST(:tr AS jsonb) WHERE tenant_id = :t", tr=strip({'ar': {'title': 'نصايح الورشة'}}))
            self.assertIn('نصايح الورشة</h2>', (await self.visit('/'))[1])  # the shop's own words first
            self.assertIn('Latest notes</h2>', (await self.visit('/en'))[1])
            self.there = False
            self.assertNotIn('class="mz-mp', (await self.visit('/'))[1])
            self.there = True
            await self.sql("UPDATE tenants SET active_modules = '[\"website\"]' WHERE id = :t")
            self.assertNotIn('class="mz-mp', (await self.visit('/'))[1])

    async def test_a_site_built_from_sections_draws_them_in_its_own_sections(self):
        """The same page as a document of the theme's sections: a reading band, the contents, the text, what it leads
        to and the others, in the languages of the site document."""
        import re
        from datetime import datetime, timezone

        from app.framework import site_records
        from app.framework.public_pages import Card

        home = {'schema': 2, 'kind': 'page', 'sections': [
            {'id': 's_home0001', 'type': 'rich-text', 'type_version': 1, 'variant': 'prose', 'variant_phone': None, 'motion': {},
             'settings': {}, 'content': {'title': {'ar': 'الورشة', 'en': 'Workshop'}, 'body': {'ar': '<p>أهلا</p>', 'en': '<p>Hi</p>'}}}]}
        site = {'schema': 2, 'kind': 'site', 'languages': {'list': ['ar', 'en'], 'default': 'ar'},
                'identity': {'name': {'ar': 'ورشة النور', 'en': 'Nour workshop'}}}
        await self.sql("UPDATE site_pages SET published_tree = CAST(:tr AS jsonb) WHERE tenant_id = :t", tr=json.dumps(home))
        await self.sql("INSERT INTO site_pages (id, tenant_id, kind, titles, status, published_tree, is_home)"
                       " VALUES (gen_random_uuid(), :t, 'site', '{}', 'published', CAST(:tr AS jsonb), false)", tr=json.dumps(site))

        def nodes(lang):
            return tuple(n for i in range(1, 4) for n in (
                {'id': f'n_noteh{i}', 'type': 'heading', 'settings': {'desktop': {'level': 2}}, 'content': {lang: {'text': f'{lang} <{i}'}}},
                {'id': f'n_notet{i}', 'type': 'text', 'settings': {}, 'content': {lang: {'html': f'<p>{"كلمة " * 100}</p>'}}}))

        async def read(db, ids):
            return {ids[0]: site_records.SiteRecord(id=ids[0], name=('تغيير شاشة', 'New screen'), price=('من 200 ج.م', 'From 200 EGP'), path='/shop')}

        source = site_records.RecordSource(id='helpdesk.things', kind='product', many=('خدمات', 'Services'), search=read, read=read)
        photo = f'/uploads/t/{self.t}/record_photo/a.webp'
        written = {
            '': (('ar', 'en'), {'title': lambda lang: 'الملاحظات' if lang == 'ar' else 'All notes', 'cards': lambda lang: tuple(
                Card(f'n{i}', f'{lang} card {i}', 'سطر') for i in range(14))}),
            'one': (('ar', 'en'), {'title': lambda lang: 'الأولى' if lang == 'ar' else 'The first', 'description': 'عنها', 'nodes': nodes,
                                   'published': datetime(2026, 12, 29, tzinfo=timezone.utc), 'photo': photo,
                                   'record': ('helpdesk.things', self.service),
                                   'cards': (Card('two', 'التانية'),), 'cards_title': 'كمان'}),
            'two': (('ar',), {'title': 'التانية'}),
        }
        with self.notes(written), patch.object(site_records, '_all', return_value=(source,)):
            status, body = await self.visit('/notes/one')
            self.assertEqual(status, 200)
            self.assertEqual(re.findall(r'<h1[^>]*>(.*?)</h1>', body), ['الأولى'])
            self.assertNotIn('class="mz-mp', body)  # nothing of the pages built the other way
            self.assertIn('ورشة النور', body)
            way = re.search(r'<nav class="mz-crumbs".*?</nav>', body, re.S)[0]
            self.assertIn('<a href="/notes">ملاحظات</a>', way)
            self.assertNotIn('الأولى', way)  # the heading right below says it
            self.assertIn('29 ديسمبر 2026', body)
            self.assertIn('قراءة دقيقتين', body)
            for i in (1, 2, 3):  # each line of the contents leads to its own part
                target = re.search(rf'<a href="#([\w-]+)"[^>]*>ar &lt;{i}</a>', body)[1]
                self.assertIn(f'id="{target}">ar &lt;{i}<', body)
            self.assertIn('تغيير شاشة', body)
            self.assertIn('من 200 ج.م', body)
            self.assertRegex(body, r'<a [^>]*href="/shop"')
            self.assertIn('href="/notes/two"', body)
            self.assertIn(f'<meta property="og:image" content="https://{self.host}{photo}">', body)
            self.assertIn('<meta name="description" content="عنها">', body)
            self.assertIn(f'<link rel="canonical" href="https://{self.host}/notes/one">', body)
            self.assertIn(f'hreflang="en" href="https://{self.host}/en/notes/one"', body)
            status, body = await self.visit('/en/notes/one')
            self.assertEqual((status, 'The first' in body, 'New screen' in body, 'href="/en/notes/two"' in body), (200, True, True, True))
            # The list: every card, though one section holds twelve.
            body = (await self.visit('/notes'))[1]
            self.assertEqual([f'href="/notes/n{i}"' in body for i in range(14)], [True] * 14)
            self.assertEqual((await self.visit('/en/notes/two')), (302, '/notes/two'))  # not written in English
            self.assertEqual((await self.visit('/notes/none'))[0], 404)
            self.assertIn('<meta name="robots" content="noindex">', body)
            await self.sql("UPDATE site_activation SET theme = '{\"seo\": {\"index\": true}}' WHERE tenant_id = :t")
            self.assertNotIn('content="noindex"', (await self.visit('/notes'))[1])
            sitemap = (await self.visit('/sitemap.xml'))[1]
            self.assertIn(f'<loc>https://{self.host}/en/notes/one</loc>', sitemap)

    async def test_a_modules_words_never_bring_what_a_shops_page_cant_have(self):
        def one(kind, **content):
            return (('ar',), {'title': 'الأولى', 'nodes': ({'id': 'n_notet1', 'type': kind, 'settings': {}, 'content': {'ar': content}},)})

        with self.notes({'one': one('text', html='<p>كلام</p><script>x()</script>'), 'two': one('html', code='x')}):
            status, body = await self.visit('/notes/one')
            self.assertEqual((status, 'كلام' in body, '<script>x()' in body), (200, True, False))
            with self.assertLogs('website_api.routers.public_module_pages', 'WARNING'):
                self.assertEqual((await self.visit('/notes/two'))[0], 503)

    async def test_the_sitemap_lists_them_with_their_languages(self):
        from website_api.routers import public_sitemap

        await self.sql("UPDATE site_pages SET titles = CAST(:ti AS jsonb) WHERE tenant_id = :t",
                       ti=json.dumps({'ar': 'الورشة', 'en': 'Workshop'}))
        written = {'': (('ar', 'en'), {'title': 'x'}), 'one': (('en', 'ar'), {'title': 'x'}), 'two': (('ar',), {'title': 'x'})}

        async def listed():
            from app.platform.tenancy.context import current_tenant_id

            async with self.sm() as s:
                try:
                    return [e[:2] for e in await public_sitemap._entries(s, self.host, self.slug) if e[0].startswith('/notes')]
                finally:
                    current_tenant_id.set(None)

        with self.notes(written):
            self.assertEqual(await listed(), [('/notes', ('ar', 'en')), ('/notes/one', ('ar', 'en')), ('/notes/two', ('ar',))])
            await self.page('notes', 'heading')
            self.assertEqual([path for path, _ in await listed()], ['/notes', '/notes/one', '/notes/two'])
            await self.sql("UPDATE tenants SET active_modules = '[\"website\"]' WHERE id = :t")
            self.assertEqual([path for path, _ in await listed()], ['/notes'])  # the shop's own

    async def seen(self, page, lang):
        """A page as the module's own editor shows it."""
        from app.platform.site.module_pages import preview
        from app.platform.tenancy.context import bind_tenant, unbind_tenant

        async with self.sm() as s:
            await bind_tenant(s, self.t)
            try:
                return await preview(s, 'notes', page, lang)
            finally:
                await unbind_tenant(s)

    async def both_ways(self, page, lang='ar', *, rest='one'):
        """(what a visitor gets, what the module's own editor shows) of one page, from the body on, the addresses of the
        page itself aside: they aren't settled while it is written."""
        import re

        seen = await self.seen(page, lang)
        status, body = await self.visit(('/en' if lang == 'en' else '') + f'/notes/{rest}')
        self.assertEqual(status, 200)

        def colours(html):
            return re.findall(r'--(?:sf|mz)-(?:background|primary|card|bg|surface|text)[a-z-]*:[^;}]+', html)

        def drawn(html):
            html = re.sub(r'<script type="module"[^>]*></script>\n?', '', html[html.index('<body'):])
            return re.sub(rf'(href="[^"]*)/notes/(?:{rest}|preview)"', r'\1/notes/_"', html)

        return (colours(body), drawn(body)), (colours(seen), drawn(seen)), seen

    async def test_the_editor_shows_the_page_as_it_goes_on_the_site(self):
        """A module's page is on the site the moment it is published: in the look last published, with the shop's own
        details, the languages the site has, and what it leads to only where the site shows the shop's data."""
        from app.framework import site_records
        from app.framework.public_pages import Card, PublicPage

        async def read(db, ids):
            return {ids[0]: site_records.SiteRecord(id=ids[0], name=('تغيير شاشة', 'New screen'), price=('من 200 ج.م', 'From 200 EGP'))}

        source = site_records.RecordSource(id='helpdesk.things', kind='service', many=('خدمات', 'Services'), search=read, read=read)
        nodes = ({'id': 'n_notet1', 'type': 'text', 'settings': {}, 'content': {'ar': {'html': '<p>أول سطر</p>'}, 'en': {'html': '<p>First</p>'}}},)
        said = {'title': 'Note', 'description': 'about', 'nodes': nodes, 'record': ('helpdesk.things', self.service),
                'cards': (Card('two', 'Another'),), 'cards_title': 'More'}
        page = PublicPage(languages=('ar', 'en'), **said)
        theme = {'colors': {'light': {'background': '#FFFFFF', 'foreground': '#111111', 'primary': '#0A5BD3'}},
                 'header': {'brand': 'ورشة النور', 'links': [{'text': {'ar': 'الملاحظات', 'en': 'Notes'}, 'href': '/notes'}]}}
        await self.sql('UPDATE site_activation SET theme = CAST(:th AS jsonb) WHERE tenant_id = :t', th=json.dumps(theme))
        # What the shop changed since, and hasn't published.
        await self.sql("INSERT INTO site_settings (tenant_id, value) VALUES (:t, CAST(:v AS jsonb))",
                       v=json.dumps({'colors': {'light': {'background': '#001620', 'foreground': '#FAFAFA', 'primary': '#FF0000'}}}))
        await self.sql("INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, 'business_profile', :v)", v=json.dumps(
            {'values': {'whatsapp': '01012345678', 'email': 'shop@example.com'}, 'show': {'whatsapp': True, 'email': True}}))
        with self.notes({'one': (('ar', 'en'), said)}), patch.object(site_records, '_all', return_value=(source,)):
            public, mine, seen = await self.both_ways(page)
            self.assertEqual(mine, public)
            self.assertIn('#0A5BD3', seen)
            self.assertNotIn('#001620', seen)
            for part in ('shop@example.com', 'wa.me/', 'تغيير شاشة', 'noindex'):
                self.assertIn(part, seen)
            self.assertNotIn('/en/notes/preview"', seen)  # the site is in Arabic alone

            await self.sql("UPDATE site_pages SET titles = CAST(:ti AS jsonb) WHERE tenant_id = :t", ti=json.dumps({'ar': 'الورشة', 'en': 'Workshop'}))
            for lang, other in (('ar', '/en/notes/preview"'), ('en', '"/notes/preview"')):
                with self.subTest(lang=lang):
                    public, mine, seen = await self.both_ways(page, lang)
                    self.assertEqual(mine, public)
                    self.assertIn(other, seen)

            await self.sql('UPDATE site_activation SET allow_connected_data = false WHERE tenant_id = :t')
            public, mine, seen = await self.both_ways(page)
            self.assertEqual(mine, public)
            self.assertNotIn('تغيير شاشة', seen)

            # With no live site, what the shop has prepared.
            await self.sql('UPDATE site_activation SET enabled = false WHERE tenant_id = :t')
            seen = await self.seen(page, 'ar')
            self.assertIn('#001620', seen)
            self.assertIn('shop@example.com', seen)

    async def test_the_editor_shows_it_in_the_sections_of_a_site_built_from_them(self):
        from app.framework.public_pages import Card, PublicPage

        home = {'schema': 2, 'kind': 'page', 'sections': [
            {'id': 's_home0001', 'type': 'rich-text', 'type_version': 1, 'variant': 'prose', 'variant_phone': None, 'motion': {},
             'settings': {}, 'content': {'title': {'ar': 'الورشة', 'en': 'Workshop'}, 'body': {'ar': '<p>أهلا</p>', 'en': '<p>Hi</p>'}}}]}
        site = {'schema': 2, 'kind': 'site', 'languages': {'list': ['ar', 'en'], 'default': 'ar'}, 'theme': {'id': 'tech'},
                'identity': {'name': {'ar': 'ورشة النور', 'en': 'Nour workshop'}}}
        await self.sql("UPDATE site_pages SET published_tree = CAST(:tr AS jsonb) WHERE tenant_id = :t", tr=json.dumps(home))
        await self.sql("INSERT INTO site_pages (id, tenant_id, kind, titles, status, published_tree, draft_tree, is_home)"
                       " VALUES (gen_random_uuid(), :t, 'site', '{}', 'published', CAST(:tr AS jsonb), CAST(:tr AS jsonb), false)", tr=json.dumps(site))
        nodes = ({'id': 'n_notet1', 'type': 'text', 'settings': {}, 'content': {'ar': {'html': '<p>أول سطر</p>'}, 'en': {'html': '<p>First</p>'}}},)
        said = {'title': 'Note', 'description': 'about', 'nodes': nodes, 'cards': (Card('two', 'Another'),), 'cards_title': 'More'}
        page = PublicPage(languages=('ar', 'en'), **said)
        with self.notes({'one': (('ar', 'en'), said)}):
            for lang in ('ar', 'en'):
                with self.subTest(lang=lang):
                    public, mine, seen = await self.both_ways(page, lang)
                    self.assertEqual(mine[1], public[1])
                    self.assertIn('mz-theme-tech', seen)
                    # It stands alone: the ERP has none of the site's files.
                    self.assertNotIn('/_m/', seen)
                    self.assertIn('--mz-', seen)
            await self.sql('UPDATE site_activation SET enabled = false WHERE tenant_id = :t')
            seen = await self.seen(page, 'ar')
            self.assertIn('ورشة النور', seen)
            self.assertNotIn('class="mz-mp', seen)

    async def test_a_page_is_seen_while_it_is_still_being_written(self):
        from app.framework.public_pages import PublicPage
        from app.platform.site.module_pages import preview
        from app.platform.tenancy.context import bind_tenant, unbind_tenant

        nodes = ({'id': 'n_notet1', 'type': 'text', 'settings': {}, 'content': {'en': {'html': '<p>First line</p>'}}},)
        with self.notes({}):
            async with self.sm() as s:
                await bind_tenant(s, self.t)
                try:
                    self.assertIn('noindex', await preview(s, 'notes', PublicPage(title='', languages=()), 'ar'))
                    # Its English is being written, and has no title yet.
                    body = await preview(s, 'notes', PublicPage(title='', languages=('ar',), nodes=nodes), 'en')
                    self.assertIn('<html lang="en"', body)
                    self.assertIn('First line', body)
                finally:
                    await unbind_tenant(s)


if __name__ == '__main__':
    unittest.main()
