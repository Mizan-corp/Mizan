"""Pages built from sections (ADR-021, PLAN M1-04) on the visitor route, over a real, migrated
Postgres with RLS on: the route draws a schema-2 page with the page assembler and a schema-1 page
as before, in the site document's languages, with links only to pages a visitor can open.

Runs against MIZAN_SIMPLE_DB, or DATABASE_URL when it names a database (CI's migrated one); it
creates one workspace with a random slug and deletes it at the end.
"""
import copy
import json
import os
import re
import sys
import types
import unittest
import uuid
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

_DEFAULT = os.environ.get('DATABASE_URL', '')
DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '') or ('' if 'unused' in _DEFAULT else _DEFAULT)
HOST = 'sites-s2.example'
PLAIN = {"id": "n_r000", "type": "section", "settings": {}, "content": {}, "children": []}
THEME = {"header": {"brand": "Schema one", "links": [], "actions": [],
                    "icons": [{"icon": "whatsapp", "href": "https://wa.me/201000000000"}]},
         "footer": {"lines": ["footer one"]}}
SITE = {"schema": 2, "theme": {"id": "classic", "overrides": {}},
        "identity": {"name": {"ar": "متجر تجريبي", "en": "Example shop"}},
        "languages": {"list": ["ar", "en"], "default": "ar"}}


def request(query=None, host=HOST):
    return types.SimpleNamespace(headers={"host": host}, client=types.SimpleNamespace(host="198.51.100.7"),
                                 query_params=query or {}, cookies={}, method="GET",
                                 url=types.SimpleNamespace(query=""), state=types.SimpleNamespace())


def fixture(type_id):
    from app.platform.site.sections import registry

    t = registry().types[type_id]
    return copy.deepcopy(t.fixtures[t.version])


@unittest.skipUnless(DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class Schema2RouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.core.config import settings
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant

        install_tenancy_events()
        self._saved_host = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = HOST
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.slug = 'schema2-' + uuid.uuid4().hex[:8]
        self.tid = t = uuid.uuid4()
        self.home_id, self.hidden_id = uuid.uuid4(), uuid.uuid4()
        text_section = fixture('rich-text')
        text_section['variant_phone'] = None
        text_section['content']['links'] = text_section['content']['links'][:1] + [
            {'id': 'i_lnkhome', 'link': {'label': {'ar': 'الرئيسية', 'en': 'Home'},
                                        'to': {'kind': 'page', 'page': str(self.home_id)}, 'style': 'primary'}},
            {'id': 'i_lnkhide', 'link': {'label': {'ar': 'مخفية', 'en': 'Hidden page'},
                                        'to': {'kind': 'page', 'page': str(self.hidden_id)}, 'style': 'link'}}]
        about = {'schema': 2, 'kind': 'page', 'template': None, 'sections': [text_section, fixture('faq')]}
        async with self.sm() as s:
            s.add(Tenant(id=t, name='Schema two', slug=self.slug, active_modules=['website']))
            await s.flush()
            rows = [  # id, kind, slug, tree, home, served
                (self.home_id, 'page', 'home', PLAIN, True, True),
                (uuid.uuid4(), 'page', 'about', about, False, True),
                (self.hidden_id, 'page', 'hidden', PLAIN, False, False),
                (uuid.uuid4(), 'page', 'services', PLAIN, False, True),
                (uuid.uuid4(), 'site', None, SITE, False, False),
            ]
            for pid, kind, slug, tree, home, served in rows:
                await s.execute(text(
                    "INSERT INTO site_pages (id, tenant_id, kind, slug, titles, status, draft_tree, published_tree, is_home)"
                    " VALUES (:id, :t, :k, :s, CAST(:ti AS jsonb), 'published', CAST(:tr AS jsonb), CAST(:tr AS jsonb), :h)"), {
                    "id": pid, "t": t, "k": kind, "s": slug, "h": home, "tr": json.dumps(tree),
                    "ti": json.dumps({"ar": "عن المتجر", "en": "About us"} if slug == 'about' else {"ar": slug or "", "en": slug or ""})})
                if served:
                    await s.execute(text(
                        "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                        " VALUES (:t, :h, :s, :p, true, false, CAST(:th AS jsonb))"),
                        {"t": t, "h": HOST, "s": self.slug, "p": slug, "th": json.dumps(THEME)})
            await s.commit()

    async def asyncTearDown(self):
        from sqlalchemy import text

        from app.core.config import settings

        settings.PUBLIC_SITE_HOST = self._saved_host
        async with self.engine.begin() as conn:
            for table in ('site_activation', 'site_pages'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': self.tid})
        await self.engine.dispose()

    async def visit(self, page_path, query=None):
        from website_api.routers import public_pages as pp

        pp._rate_hits.clear()
        async with self.sm() as s:
            return await pp.public_page(self.slug, page_path, request(query), s)

    async def test_a_schema2_page_in_arabic(self):
        from website_api.routers import public_pages as pp

        res = await self.visit('about')
        body = res.body.decode()
        self.assertEqual(res.status_code, 200)
        self.assertTrue(body.startswith('<!doctype html>\n<html lang="ar" dir="rtl"'))
        self.assertIn('<title>عن المتجر · متجر تجريبي</title>', body)
        self.assertIn('<a class="mz-skip" href="#mz-main">انتقل إلى المحتوى</a>', body)
        self.assertEqual(len(re.findall(r'<h1\b', body)), 1)
        self.assertIn('<meta name="robots" content="noindex">', body, 'one literal host is never indexed')
        self.assertIn(f'<link rel="canonical" href="https://{HOST}/site/{self.slug}/about">', body)
        self.assertIn('href="https://wa.me/201000000000?text=', body, "the shop's WhatsApp from its settings")
        self.assertNotIn('Schema one', body, 'not the schema-1 chrome')
        # No inline script: the one <script> is the runtime's core, a file on the site's own host
        # (ADR-021 D10), under the pages' policy for sections.
        from app.platform.site.runtime_files import lookup, module_url
        self.assertEqual(re.findall(r'<script[^>]*>', body), [f'<script type="module" src="{module_url("core")}">'])
        self.assertEqual(res.headers['content-security-policy'], pp._SECTION_HEADERS['Content-Security-Policy'])
        sheets = re.findall(r'<link rel="stylesheet" href="/_m/([0-9a-f]{16})/([a-z_]+\.css)">', body)
        self.assertEqual([name for _, name in sheets], ['base.css', 'rich_text.css', 'faq.css'])
        for version, name in sheets:
            self.assertIsNotNone(lookup(version, name), f'the site serves {name}')

    async def test_a_schema2_page_in_english_and_an_unknown_language(self):
        body = (await self.visit('about', {'lang': 'en'})).body.decode()
        self.assertTrue(body.startswith('<!doctype html>\n<html lang="en" dir="ltr"'))
        self.assertIn('Common questions', body)
        self.assertIn(f'href="/site/{self.slug}/services?lang=en"', body)
        self.assertIn(f'<link rel="canonical" href="https://{HOST}/site/{self.slug}/about?lang=en">', body)
        body = (await self.visit('about', {'lang': 'fr'})).body.decode()
        self.assertTrue(body.startswith('<!doctype html>\n<html lang="ar" dir="rtl"'), 'not a site language')

    async def test_links_lead_only_to_pages_a_visitor_can_open(self):
        body = (await self.visit('about')).body.decode()
        self.assertIn(f'<a class="mz-link mz-link--primary" href="/site/{self.slug}">الرئيسية</a>', body)
        self.assertNotIn('مخفية', body)
        self.assertIn(f'href="/site/{self.slug}/services"', body, 'a template route a page answers')
        self.assertNotIn('/book', body, 'a template route nothing answers yet')
        self.assertIn(f'<a class="mz-brand" href="/site/{self.slug}">متجر تجريبي</a>', body)

    async def test_the_search_engines_switch_as_for_schema1_pages(self):
        """«يظهر في جوجل» (the activation snapshot's seo.index) on a per-workspace host."""
        from sqlalchemy import text

        from app.core.config import settings
        from website_api.routers import public_pages as pp
        from website_api.routers import public_robots

        settings.PUBLIC_SITE_HOST = '{slug}-s2.example.test'
        host = f'{self.slug}-s2.example.test'
        async with self.sm() as s:
            await s.execute(text(
                "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                " VALUES (:t, :h, :s, 'about', true, false, CAST(:th AS jsonb))"),
                {"t": self.tid, "h": host, "s": self.slug, "th": json.dumps({**THEME, "seo": {"index": True}})})
            await s.commit()
        for on in (True, False):
            if not on:
                async with self.sm() as s:
                    await s.execute(text("UPDATE site_activation SET theme = CAST(:th AS jsonb) WHERE host = :h"),
                                    {"th": json.dumps(THEME), "h": host})
                    await s.commit()
            pp._rate_hits.clear()
            req = request(host=host)
            async with self.sm() as s:
                body = (await pp.public_page(self.slug, 'about', req, s)).body.decode()
            robots = 'index, follow, max-image-preview:large' if on else 'noindex'
            self.assertIn(f'<meta name="robots" content="{robots}">', body)
            self.assertEqual(getattr(req.state, public_robots._INDEXABLE, False), on)

    async def test_photos_of_the_site_document_and_the_groups_are_served(self):
        """The logo is in the site document and the footer's photos in a group, not in a page: a visitor gets
        them while a page built from sections is open to visitors, and only what is published."""
        import tempfile
        from unittest.mock import patch

        from fastapi import HTTPException
        from sqlalchemy import text

        from app.core.config import settings
        from website_api.routers import uploads

        def path(name):
            return f't/{self.tid}/site_image/{name}.png'

        async def status(name):
            async with self.sm() as s:
                try:
                    return (await uploads.public_upload(path(name), s)).status_code
                except HTTPException as err:
                    return err.status_code

        def holding(name, **doc):
            return json.dumps({**doc, 'photo': {'kind': 'image', 'file': '/uploads/' + path(name)}})

        names = ('logo', 'badge', 'draft', 'unused')
        with tempfile.TemporaryDirectory() as root, patch.object(settings, 'UPLOAD_DIR', root):
            folder = Path(root, 't', str(self.tid), 'site_image')
            folder.mkdir(parents=True)
            async with self.sm() as s:
                for name in names:
                    (folder / f'{name}.png').write_bytes(b'\x89PNG')
                    await s.execute(text("INSERT INTO workspace_files (tenant_id, kind, url, size) VALUES (:t, 'site_image', :u, 4)"),
                                    {'t': self.tid, 'u': '/uploads/' + path(name)})
                await s.execute(text("UPDATE site_pages SET published_tree = CAST(:p AS jsonb), draft_tree = CAST(:d AS jsonb)"
                                     " WHERE tenant_id = :t AND kind = 'site'"),
                                {'t': self.tid, 'p': holding('logo', **SITE), 'd': holding('draft', **SITE)})
                await s.execute(text(
                    "INSERT INTO site_pages (id, tenant_id, kind, template, titles, status, published_tree, is_home)"
                    " VALUES (:id, :t, 'group', 'footer', '{}', 'published', CAST(:p AS jsonb), false)"),
                    {'id': uuid.uuid4(), 't': self.tid, 'p': holding('badge', schema=2, kind='group', template='footer', sections=[])})
                await s.commit()
            self.assertEqual([await status(n) for n in names], [200, 200, 404, 404])

            # The page built from sections closes to visitors: the others don't draw these parts.
            async with self.sm() as s:
                await s.execute(text("UPDATE site_activation SET enabled = false WHERE tenant_id = :t AND page_path = 'about'"), {'t': self.tid})
                await s.commit()
            self.assertEqual([await status(n) for n in names], [404] * 4)

    async def test_schema1_pages_and_record_routes_are_unchanged(self):
        from website_api.routers import public_pages as pp

        res = await self.visit('home')
        self.assertEqual(res.status_code, 200)
        self.assertIn('Schema one', res.body.decode())
        self.assertNotIn('mz-skip', res.body.decode())
        pp._rate_hits.clear()
        async with self.sm() as s:
            res = await pp.public_page_item(self.slug, 'about', 'p', str(uuid.uuid4()), request(), s)
        self.assertEqual(res.status_code, 404)


if __name__ == '__main__':
    unittest.main()
