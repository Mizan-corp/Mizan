"""The editor's preview on a site's host (website_api/preview.py): the draft, for the editor that asked and nobody else. Real
requests on a migrated Postgres."""
import json
import os
import re
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
DB_URL = os.environ.get('MIZAN_SIMPLE_DB') or os.environ.get('DATABASE_URL', '')
EDITOR = 'https://allmizan.live'


def section(uid, kind, variant, title, **content):
    return {'id': f's_{uid}', 'type': kind, 'type_version': 1, 'variant': variant, 'variant_phone': None, 'settings': {},
            'show_on': ['phone', 'computer'], 'languages': ['ar'], 'content': {'title': {'ar': title}, **content}}


def page(*sections):
    return {'schema': 2, 'kind': 'page', 'template': None, 'sections': list(sections)}


@unittest.skipUnless(DB_URL.startswith('postgresql') and 'unused' not in DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class EditorPreviewTests(unittest.IsolatedAsyncioTestCase):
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
        self.t, self.slug, self.page = uuid.uuid4(), f'pre-{uuid.uuid4().hex[:8]}', uuid.uuid4()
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
            s.add(Tenant(id=self.t, name='ورشة', slug=self.slug, active_modules=['website']))
            await s.commit()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f'https://{self.slug}-c.example')
        contact = uuid.uuid4()
        button = [{'id': 'i_button01', 'link': {'to': {'kind': 'page', 'page': str(contact)}, 'label': {'ar': 'كلمنا'}, 'style': 'primary'}}]
        # A shop that published nothing yet: a home page and a contact page, both drafts.
        await self.document(self.page, 'page', 'home', page(section('banner0001', 'cta-band', 'centered-buttons', 'من المسودة', actions=button)), home=True)
        await self.document(contact, 'page', 'contact', page(section('words00001', 'rich-text', 'prose', 'اتصل', body={'ar': '<p>س</p>'})))
        await self.document(uuid.uuid4(), 'site', None, {'schema': 2, 'theme': {'id': 'tech', 'overrides': {}}, 'identity': {'name': {'ar': 'ورشة'}}, 'menus': {},
                                                         'shell': {}, 'analytics': {}, 'languages': {'list': ['ar'], 'default': 'ar'}, 'search_engines': False})

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.sql('DELETE FROM site_pages WHERE tenant_id = :t')
        await self.sql('DELETE FROM tenants WHERE id = :t')
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            await conn.execute(text(statement), {'t': self.t, **params})

    async def document(self, uid, kind, slug, tree, *, home=False):
        await self.sql("INSERT INTO site_pages (id, tenant_id, kind, slug, titles, status, draft_tree, is_home)"
                       " VALUES (:i, :t, :k, :s, CAST(:ti AS jsonb), 'draft', CAST(:tr AS jsonb), :h)",
                       i=uid, k=kind, s=slug, ti=json.dumps({'ar': slug} if slug else {}), tr=json.dumps(tree), h=home)

    def address(self, tenant=None, seconds=600, purpose='preview', page_id=None):
        from app.platform.site import passes

        return f'/_preview/{passes.issue(purpose, tenant or self.t, seconds, EDITOR)}/{page_id or self.page}'

    async def test_the_editor_sees_the_draft_with_the_sites_own_theme(self):
        res = await self.client.get(self.address())
        self.assertEqual(200, res.status_code, res.text[:300])
        for part in ('من المسودة', 'mz-theme-tech', f'data-mz-editor="{EDITOR}"', 'editor-bridge', 'href="/contact"', 'id="s_banner0001"'):
            self.assertIn(part, res.text)
        self.assertNotIn('data-mz-runtime="nav', res.text)
        policy = res.headers['content-security-policy']
        self.assertIn(f'frame-ancestors {EDITOR}', policy)
        self.assertIn("form-action 'none'", policy)
        self.assertIn("script-src 'self';", policy)
        self.assertEqual(('no-store', 'noindex, nofollow'), (res.headers['cache-control'], res.headers['x-robots-tag']))
        self.assertEqual(404, (await self.client.get('/')).status_code, 'the site itself is still not published')

    async def test_the_preview_says_which_drafts_it_was_drawn_from(self):
        async def mark():
            return re.search(r'data-mz-draft="([0-9a-f]{16})"', (await self.client.get(self.address())).text)[1]

        first = await mark()
        self.assertEqual(first, await mark())
        await self.sql("UPDATE site_pages SET draft_tree = jsonb_set(draft_tree, '{sections,0,content,title,ar}', '\"كلام جديد\"') WHERE id = :i AND tenant_id = :t", i=self.page)
        self.assertNotEqual(first, await mark())

    async def test_nothing_else_opens(self):
        for address in (self.address(uuid.uuid4()), self.address(seconds=-1), self.address(purpose='tryout-link'),
                        self.address(page_id=uuid.uuid4()), f'/_preview/x/{self.page}'):
            self.assertEqual(404, (await self.client.get(address)).status_code, address)
        res = await self.client.get(self.address(), headers={'host': 'other-c.example'})
        self.assertEqual(404, res.status_code, 'on another shop\'s host')
        await self.sql("UPDATE site_pages SET draft_tree = '{\"type\": \"section\", \"children\": []}' WHERE tenant_id = :t AND slug = 'home'")
        self.assertEqual(404, (await self.client.get(self.address())).status_code, 'a page of the older kind')

    async def test_an_older_version_in_its_place(self):
        draft = json.dumps({'schema': 2, 'kind': 'page', 'template': None, 'sections': []})
        old, before = uuid.uuid4(), uuid.uuid4()
        await self.sql("INSERT INTO site_page_revisions (id, tenant_id, page_id, number, tree) SELECT :i, tenant_id, id, 1, draft_tree FROM site_pages"
                       " WHERE tenant_id = :t AND id = :p", i=old, p=self.page)
        await self.sql("INSERT INTO site_page_revisions (id, tenant_id, page_id, number, tree) VALUES (:i, :t, :p, 2, '{\"type\": \"section\"}')", i=before, p=self.page)
        await self.sql("UPDATE site_pages SET draft_tree = CAST(:d AS jsonb) WHERE tenant_id = :t AND id = :p", d=draft, p=self.page)
        self.assertNotIn('من المسودة', (await self.client.get(self.address())).text)
        shown = await self.client.get(self.address(), params={'version': str(old)})
        self.assertEqual(200, shown.status_code, shown.text[:300])
        self.assertIn('من المسودة', shown.text)
        other, theirs, page_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        await self.sql("INSERT INTO tenants (id, name, slug) VALUES (:o, 'محل تاني', :s)", o=other, s=f'other-{other.hex[:8]}')
        self.addAsyncCleanup(self.sql, "DELETE FROM tenants WHERE id = :o", o=other)
        await self.sql("INSERT INTO site_pages (id, tenant_id, kind, slug, titles, status, draft_tree, is_home)"
                       " VALUES (:i, :o, 'page', 'home', '{}', 'draft', CAST(:d AS jsonb), true)", i=page_id, o=other, d=draft)
        self.addAsyncCleanup(self.sql, "DELETE FROM site_pages WHERE tenant_id = :o", o=other)
        await self.sql("INSERT INTO site_page_revisions (id, tenant_id, page_id, number, tree) VALUES (:i, :o, :p, 1, CAST(:d AS jsonb))", i=theirs, o=other, p=page_id, d=draft)
        for wrong in (before, uuid.uuid4(), theirs):  # `theirs`: another shop's
            self.assertEqual(404, (await self.client.get(self.address(), params={'version': str(wrong)})).status_code)

    async def test_one_section_alone_as_a_picture_for_the_editor(self):
        at = self.address() + '/section'
        layout = await self.client.get(at, params={'section': 's_banner0001', 'variant': 'icon-text-buttons', 'lang': 'ar'})
        self.assertEqual(200, layout.status_code, layout.text[:300])
        self.assertIn('من المسودة', layout.text)
        self.assertIn('mz-theme-tech', layout.text)
        self.assertNotIn('data-mz-editor', layout.text)
        ready = await self.client.get(at, params={'type': 'faq', 'preset': 'questions'})
        self.assertEqual(200, ready.status_code, ready.text[:300])
        self.assertIn('أسئلة بتتكرر', ready.text)
        self.assertNotIn('من المسودة', ready.text)
        other = await self.client.get(at, params={'theme': 'classic'})
        self.assertIn('من المسودة', other.text)
        self.assertNotIn('mz-theme-tech', other.text)
        for wrong in ({}, {'theme': 'nope'}, {'section': 's_banner0001', 'variant': 'nope'}, {'section': 's_other', 'variant': 'icon-text-buttons'},
                      {'type': 'faq', 'preset': 'nope'}, {'type': 'nope', 'preset': 'questions'}):
            self.assertEqual(404, (await self.client.get(at, params=wrong)).status_code, wrong)


if __name__ == '__main__':
    unittest.main()
