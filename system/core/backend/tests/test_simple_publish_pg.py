"""One-button publish against a real, migrated Postgres (ADR-017 D5, Phase 2).

A fresh workspace is built by the Simple Studio kit, then published with one press through the
real routes: every page published and public (the ones that read data through the connected-data
approval), the home page marked, one audit row. A second press publishes nothing. A live page
whose new draft reads data is approved inside the press instead of being refused. And a refusal
part-way through rolls back every page already done in the same press: no page, revision or
activation row changes, and the refusal is audited on its own.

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
AUDIENCE = 'mizan.site-audience.connected-data.v1'


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class LivePublishTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.activities.general.modules.inventory.models.product import Category, Product
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant

        install_tenancy_events()
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.slug = 'simple-publish-' + uuid.uuid4().hex[:8]
        self.tid = uuid.uuid4()
        cat = uuid.uuid4()
        async with self.sm() as s:
            s.add(Tenant(id=self.tid, name='Simple publish', slug=self.slug, active_modules=['inventory', 'website']))
            await s.flush()
            s.add(Category(id=cat, tenant_id=self.tid, name='مشروبات'))
            await s.flush()
            s.add_all([Product(id=uuid.uuid4(), tenant_id=self.tid, name=n, name_en=e, retail_price=p, category_id=cat)
                       for n, e, p in (('شاي', 'Tea', 10), ('قهوة', 'Coffee', 20))])
            await s.commit()
        self.patches = [patch('app.core.config.settings.SIMPLE_STUDIO_WORKSPACES', self.slug),
                        patch('app.core.config.settings.PUBLIC_SITE_HOST', '{slug}-c.shop.test')]
        for p in self.patches:
            p.start()
        self.app = self._app()

    async def asyncTearDown(self):
        from sqlalchemy import text

        for p in reversed(self.patches):
            p.stop()
        async with self.engine.begin() as conn:
            await conn.execute(text('DELETE FROM site_activation WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM site_page_revisions WHERE page_id IN (SELECT id FROM site_pages WHERE tenant_id = :t)'), {'t': self.tid})
            await conn.execute(text('DELETE FROM site_page_draft_snapshots WHERE page_id IN (SELECT id FROM site_pages WHERE tenant_id = :t)'), {'t': self.tid})
            for table in ('site_pages', 'site_settings', 'audit_log', 'store_settings', 'products', 'categories'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': self.tid})
        await self.engine.dispose()

    def _app(self):
        from fastapi import FastAPI

        from app.db.base import get_db
        from app.dependencies import get_current_user
        from app.platform.site.router import pages_router
        from app.platform.site.simple.router import router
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
        app.include_router(pages_router)
        return app

    async def call(self, method, path, body=None):
        import httpx

        transport = httpx.ASGITransport(app=self.app)
        async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
            return await client.request(method, path, json=body)

    async def rows(self, sql):
        from sqlalchemy import text

        async with self.engine.connect() as conn:
            return [dict(r._mapping) for r in (await conn.execute(text(sql), {'t': self.tid}))]

    async def world(self):
        """Everything a publish may change, for before/after comparisons."""
        pages = await self.rows('SELECT slug, status, is_home, published_tree::text AS pub FROM site_pages'
                                ' WHERE tenant_id = :t ORDER BY slug')
        revisions = await self.rows('SELECT count(*) AS n FROM site_page_revisions r JOIN site_pages p ON p.id = r.page_id'
                                    ' WHERE p.tenant_id = :t')
        acts = await self.rows('SELECT page_path, enabled, allow_connected_data, approved_sources::text AS src'
                               ' FROM site_activation WHERE tenant_id = :t ORDER BY page_path')
        return pages, revisions[0]['n'], acts

    async def press(self):
        view = (await self.call('GET', '/site/simple/publish')).json()
        return await self.call('POST', '/site/simple/publish', {'audience_version': AUDIENCE,
                                                               'state_token': view['state_token']})

    async def build(self):
        from app.activities.general.modules.inventory.storefront import cards
        state = (await self.call('GET', '/site/simple/state')).json()
        body = {'state_token': state['state_token'], 'name': {'ar': 'شاي وقهوة', 'en': 'Tea and coffee'},
                'whatsapp': '01012345678', 'logo': {'kind': 'none'},
                'colors': {'primary': '#B3412A', 'dark': '#2B1712'}, 'languages': ['ar', 'en'], 'activity': 'retail',
                'sells': {'products': True, 'services': False, 'track': False, 'accounts': False},
                'products': {'selection': 'all_active', 'show_prices': True, 'show_images': False, 'currency': 'EGP',
                             'consent_version': cards.SCHEMA_V5, 'wording': 'mizan.simple-studio.products.v2'}}
        res = await self.call('POST', '/site/simple/build', body)
        self.assertEqual(res.status_code, 200, res.text)

    async def test_a_category_a_page_leads_to_goes_live_with_it(self):
        """A shop whose product was filed under a new category after it went on the site: the card's own page was missing."""
        from sqlalchemy import text

        from app.activities.general.modules.inventory.storefront import provider
        from app.platform.site.simple import sections

        await self.build()
        self.assertEqual((await self.press()).status_code, 200)
        new, unlinked = uuid.uuid4(), uuid.uuid4()

        async def on_site():
            row = await self.rows(f"SELECT value FROM store_settings WHERE tenant_id = :t AND key = '{provider.SETTING_KEY}'")
            return set(provider.publication_ids(row[0]['value'])['categories'])
        async with self.engine.begin() as conn:
            products = [r[0] for r in await conn.execute(text('SELECT id FROM products WHERE tenant_id = :t AND is_active ORDER BY id'), {'t': self.tid})]
            for category, product in zip((new, unlinked), products):
                await conn.execute(text('INSERT INTO categories (id, tenant_id, name) VALUES (:c, :t, :n)'), {'c': category, 't': self.tid, 'n': str(category)[:8]})
                await conn.execute(text('UPDATE products SET category_id = :c, subcategory_id = NULL WHERE id = :p'), {'c': category, 'p': product})
        self.assertFalse({new, unlinked} & await on_site())
        cards = sections.build('categories', {'categories': [{'id': str(new), 'name': 'كابلات'}], 'title': {}}, {'languages': ['ar', 'en']})
        async with self.engine.begin() as conn:
            await conn.execute(text("UPDATE site_pages SET draft_tree = jsonb_set(published_tree, '{children}', published_tree->'children' || CAST(:rows AS jsonb))"
                                    " WHERE tenant_id = :t AND slug = 'home'"), {'t': self.tid, 'rows': json.dumps(cards)})
        self.assertEqual((await self.press()).status_code, 200)
        self.assertEqual({new, unlinked} & await on_site(), {new})

    async def test_example_reviews_never_go_out_whichever_way_it_is_asked(self):
        from app.platform.site.sections import registry
        from app.platform.site.simple import sections

        rows = sections.build('reviews', {'count': 2}, {'languages': ('ar', 'en'), 'activity': 'retail'})

        def tree(words=None, line='كلام المحل'):
            made = {'id': 'n_exroot0001', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
                {'id': 'n_excols0001', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
                    {'id': 'n_excolm0001', 'type': 'column', 'settings': {}, 'content': {}, 'children': [
                        {'id': 'n_extext0001', 'type': 'text', 'settings': {}, 'content': {k: {'html': f'<p>{line}</p>'} for k in ('ar', 'en')}}]}]}, *rows]}
            said = json.dumps(made, ensure_ascii=False)
            for ours in (*sections.STARTER['review_quote'], *sections.STARTER['review_name']) if words else ():
                said = said.replace(ours, words)
            return json.loads(said)

        async def page(slug, content):
            res = await self.call('POST', '/site/pages', {'slug': slug, 'titles': {'ar': slug, 'en': slug}, 'tree': content})
            self.assertLess(res.status_code, 300, res.text)  # a draft may hold them
            return res.json()['id']

        async def refused(res):
            self.assertEqual(res.status_code, 422, res.text)
            self.assertIn('قسم «قالوا عننا»', res.text)
            self.assertIn('امسح القسم', res.text)

        about = await page('about', tree())
        await refused(await self.call('POST', f'/site/pages/{about}/publish'))
        self.assertEqual((await self.rows("SELECT status FROM site_pages WHERE tenant_id = :t AND slug = 'about'"))[0]['status'], 'draft')

        # The shop writes real ones, publishes, and then goes back to a version that had the examples.
        async def save(id_, content):
            token = (await self.call('GET', f'/site/pages/{id_}')).json()['edit_token']
            res = await self.call('PUT', f'/site/pages/{id_}/draft', {'tree': content, 'expected_token': token})
            self.assertEqual(res.status_code, 200, res.text)
        await save(about, tree('الشغل نضيف والسعر معروف'))
        self.assertEqual((await self.call('POST', f'/site/pages/{about}/publish')).status_code, 200)
        async with self.sm() as s:
            from sqlalchemy import text
            await s.execute(text("INSERT INTO site_page_revisions (id, tenant_id, page_id, number, tree, titles)"
                                 " VALUES (gen_random_uuid(), :t, :p, 99, CAST(:tr AS jsonb), '{}')"),
                            {'t': self.tid, 'p': about, 'tr': json.dumps(tree())})
            await s.commit()
        old = next(r for r in (await self.call('GET', f'/site/pages/{about}/revisions')).json()['items'] if r['number'] == 99)
        self.assertEqual((await self.call('POST', f'/site/pages/{about}/rollback/{old["id"]}')).status_code, 200)
        await refused(await self.call('POST', f'/site/pages/{about}/publish'))

        # A copy of it, one press of «انشر» for the whole site, and a page built from sections.
        await page('about-copy', tree())
        view = (await self.call('GET', '/site/simple/publish')).json()
        item = next(i for i in view['checklist'] if i['id'] == 'reviews')
        self.assertEqual((item['level'], item['ok'], item['titles'][0]['ar']), ('must', False, 'قالوا عننا'))
        res = await self.press()
        self.assertEqual(res.status_code, 409, res.text)
        ready = registry().types['reviews'].presets[0]
        section = {'id': 's_exreviews1', 'type': 'reviews', 'type_version': 1, 'variant': ready['variant'], 'content': ready['content'], 'settings': {}}
        made = await page('said', {'schema': 2, 'kind': 'page', 'template': None, 'sections': [section]})
        res = await self.call('POST', f'/site/pages/{made}/publish')
        self.assertEqual(res.status_code, 422, res.text)
        self.assertIn("in a customer's place", res.text)

        # Out with them since before this rule: everything else on that page can still be changed and published.
        async with self.sm() as s:
            await s.execute(text('UPDATE site_pages SET published_tree = CAST(:tr AS jsonb) WHERE id = :p'), {'p': about, 'tr': json.dumps(tree())})
            await s.commit()
        await save(about, tree(line='مواعيدنا الجديدة'))
        res = await self.call('POST', f'/site/pages/{about}/publish')
        self.assertEqual(res.status_code, 200, res.text)
        self.assertIn('مواعيدنا الجديدة', json.dumps(res.json()['published_tree'], ensure_ascii=False))

    async def test_one_press_and_its_guarantees(self):
        await self.build()
        view = (await self.call('GET', '/site/simple/publish')).json()
        self.assertEqual(view['blocking'], [], view['checklist'])
        self.assertFalse(view['published'])
        self.assertEqual({p['slug'] for p in view['pending']},
                         {'home', 'shop', 'product', 'category', 'cart', 'checkout', 'contact', 'policies'})

        # The first press: every page out, public, the home marked, one audit row.
        res = await self.press()
        self.assertEqual(res.status_code, 200, res.text)
        out = res.json()
        self.assertEqual(out['result'], 'published')
        self.assertEqual(out['pending'], [])
        self.assertEqual([p['slug'] for p in out['pages']][:2], ['product', 'category'])
        pages, revisions, acts = await self.world()
        self.assertTrue(all(p['status'] == 'published' for p in pages))
        self.assertEqual([p['slug'] for p in pages if p['is_home']], ['home'])
        self.assertEqual(revisions, 8)
        by_path = {a['page_path']: a for a in acts}
        self.assertEqual(set(by_path), {p['slug'] for p in pages})
        self.assertTrue(all(a['enabled'] for a in acts))
        self.assertTrue(by_path['shop']['allow_connected_data'])
        self.assertFalse(by_path['contact']['allow_connected_data'])
        audit = await self.rows("SELECT action_type, details FROM audit_log WHERE tenant_id = :t"
                                " AND entity_type = 'site_simple_publish'")
        self.assertEqual([a['action_type'] for a in audit], ['publish'])
        self.assertEqual(json.loads(audit[0]['details'])['audience_version'], AUDIENCE)

        # A second press publishes nothing and writes nothing.
        before = await self.world()
        res = await self.press()
        self.assertEqual(res.json()['result'], 'nothing_to_publish')
        self.assertEqual(await self.world(), before)

        # Contact is live as a static page. Its draft now lists products: the per-page publish
        # refuses that ("approve connected data first"); one press approves it inside.
        pages = {p['slug']: p for p in (await self.call('GET', '/site/pages')).json()['items']}
        contact = (await self.call('GET', f"/site/pages/{pages['contact']['id']}")).json()
        shop = (await self.call('GET', f"/site/pages/{pages['shop']['id']}")).json()
        import re
        card = next(ch for ch in shop['draft_tree']['children'] if '"product_listing"' in json.dumps(ch))
        tree = dict(contact['draft_tree'])
        tree['children'] = [*tree['children'], json.loads(re.sub(r'"n_[0-9a-z]', '"n_z', json.dumps(card)))]
        res = await self.call('PUT', f"/site/pages/{pages['contact']['id']}/draft", {'tree': tree})
        self.assertEqual(res.status_code, 200, res.text)
        refused = await self.call('POST', f"/site/pages/{pages['contact']['id']}/publish")
        self.assertEqual(refused.status_code, 409)
        res = await self.press()
        self.assertEqual(res.status_code, 200, res.text)
        contact_row = next(a for a in (await self.world())[2] if a['page_path'] == 'contact')
        self.assertTrue(contact_row['allow_connected_data'] and contact_row['enabled'])

        # A refusal part-way through: two pages changed, the second one refused after the first
        # was already published in the same transaction. Nothing changes; the refusal is audited.
        for slug in ('policies', 'shop'):
            page = (await self.call('GET', f"/site/pages/{pages[slug]['id']}")).json()
            tree = dict(page['draft_tree'])
            tree['settings'] = {'desktop': {'padding': 'l'}}
            self.assertEqual((await self.call('PUT', f"/site/pages/{pages[slug]['id']}/draft", {'tree': tree})).status_code, 200)
        before = await self.world()
        from fastapi import HTTPException

        from app.platform.site import service as site_service
        real = site_service.set_public_access
        order = []

        async def refuse_policies(db, page_id, **kw):
            order.append(str(page_id))
            if str(page_id) == pages['policies']['id']:
                raise HTTPException(422, 'This page cannot be made public: it references https://elsewhere.example.')
            return await real(db, page_id, **kw)
        real_publish = site_service.publish

        async def publish(db, page_id, *a, **kw):
            order.append(('published', str(page_id)))
            return await real_publish(db, page_id, *a, **kw)
        with patch.object(site_service, 'set_public_access', refuse_policies), \
                patch.object(site_service, 'publish', publish):
            res = await self.press()
        # Whichever went first was published (and approved) in this transaction before the
        # refusal; the rollback undid it too.
        self.assertEqual(order[0][0], 'published')
        self.assertEqual(res.status_code, 422, res.text)
        self.assertIn('ما نشرناش أي صفحة', res.json()['detail'])
        self.assertEqual(res.json()['page']['slug'], 'policies')
        self.assertEqual(res.json()['reason'][:40], 'This page cannot be made public: it refe')
        self.assertEqual(await self.world(), before)
        audit = await self.rows("SELECT action_type FROM audit_log WHERE tenant_id = :t"
                                " AND entity_type = 'site_simple_publish' ORDER BY created_at")
        self.assertEqual(audit[-1]['action_type'], 'publish_refused')

        # A failure after every page is done (here: the audit row cannot be written) still
        # leaves nothing behind: the whole press is one transaction.
        from app.platform.audit import service as audit
        real_log = audit.log

        async def broken_log(db, entity_type, action, *a, **kw):
            if action == 'publish':
                raise HTTPException(503, 'audit store unavailable')
            return await real_log(db, entity_type, action, *a, **kw)
        with patch.object(audit, 'log', broken_log):
            res = await self.press()
        self.assertEqual(res.status_code, 422, res.text)
        self.assertNotIn('page', res.json())
        self.assertEqual(await self.world(), before)

        # The same press, unrefused, publishes both; an archived page is never touched.
        self.assertEqual((await self.call('POST', f"/site/pages/{pages['cart']['id']}/archive")).status_code, 200)
        res = await self.press()
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual({p['slug'] for p in res.json()['pages']}, {'policies', 'shop'})
        self.assertIn({'slug': 'cart', 'reason': 'archived'},
                      [{'slug': s['slug'], 'reason': s['reason']} for s in res.json()['skipped']])


if __name__ == '__main__':
    unittest.main()
