"""A category's own photo in the blocks shops have today: the home page's tiles, «تسوّق بالفئة» and the category's own
page, in both languages, and the category itself reaching the site with its products. The whole app over a real,
migrated Postgres, on the shop's own host, with the photo uploaded as the ERP uploads it.

Runs on DATABASE_URL or MIZAN_SIMPLE_DB, and is skipped without a database.
"""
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

NAMES = [('كابلات', 'Cables'), ('شاشات', 'Monitors'), ('سماعات', 'Headsets')]


def node(id_, type_, children=None, content=None, **settings):
    return {'id': id_, 'type': type_, 'settings': {'desktop': settings} if settings else {}, 'content': content or {},
            **({'children': children} if children is not None else {})}


def page(*rows):
    return node('n_root00', 'section', [node(f'n_row{i:03}', 'columns', r if isinstance(r, list) else [node(f'n_col{i:03}', 'column', [r])])
                                        for i, r in enumerate(rows)])


LISTING = node('n_list00', 'product_listing', scope='route')


def picture():
    from PIL import Image

    out = BytesIO()
    Image.new('RGB', (900, 900), 'red').save(out, 'JPEG')
    return out.getvalue()


@unittest.skipUnless(DB_URL, 'needs a migrated Postgres (DATABASE_URL or MIZAN_SIMPLE_DB)')
class CategoryPhotoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from httpx import ASGITransport, AsyncClient
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
        from sqlalchemy.pool import NullPool

        import main
        from app.activities.general.modules.inventory.models.product import Category, Product
        from app.core.config import settings
        from app.db import base
        from app.platform.site.simple import sections
        from app.platform.site.storefront import shop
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
        for p in (patch.object(settings, 'PUBLIC_SITE_HOST', '{slug}-c.categories-pg.example'), patch.object(settings, 'UPLOAD_DIR', folder.name),
                  patch.object(settings, 'SIMPLE_STUDIO_WORKSPACES', '*'),
                  patch.object(base, 'AsyncSessionLocal', self.sm), patch.object(ratelimit, '_open_session', self.sm)):
            p.start()
            self.addCleanup(p.stop)

        self.tid, self.slug = uuid.uuid4(), 'cats-' + uuid.uuid4().hex[:8]
        self.host = f'{self.slug}-c.categories-pg.example'
        self.cats, self.products = [uuid.uuid4() for _ in NAMES], [uuid.uuid4() for _ in NAMES]
        async with self.sm() as s:
            s.add(Tenant(id=self.tid, name='Categories', slug=self.slug, status='active', active_modules=['inventory', 'website']))
            await s.commit()
        async with self.sm() as s:
            await bind_tenant(s, self.tid)
            s.add_all([Category(id=c, tenant_id=self.tid, name=ar, name_en=en) for c, (ar, en) in zip(self.cats, NAMES)])
            await s.flush()
            s.add_all([Product(id=p, tenant_id=self.tid, name=f'صنف {ar}', name_en=f'{en} item', slug=en.lower(), retail_price=100,
                               category_id=c, stock_status='untracked') for p, c, (ar, en) in zip(self.products, self.cats, NAMES)])
            await s.commit()
        current_tenant_id.set(None)
        # The section as «+ أضف قسم» builds it.
        chosen = [{'id': str(c), 'name': ar, 'name_en': en} for c, (ar, en) in zip(self.cats, NAMES)]
        home = page(node('n_tiles0', 'category_tiles', limit=6))
        home['children'] += sections.build('categories', {'categories': chosen, 'title': {}}, {'languages': ['ar', 'en']})
        self.assertEqual(shop.category_rows(home), [{c['id']: str(cid) for c, cid in zip(home['children'][-1]['children'], self.cats)}])
        for slug, tree in (('home', home), ('category', page(node('n_band00', 'page_band'), LISTING))):
            await self.sql("INSERT INTO site_pages (id, tenant_id, kind, slug, titles, status, draft_tree, published_tree, is_home) VALUES"
                           " (gen_random_uuid(), :t, 'page', :s, '{\"ar\": \"الرئيسية\", \"en\": \"Home\"}', 'published', CAST(:d AS jsonb),"
                           " CAST(:d AS jsonb), :h)", s=slug, d=json.dumps(tree), h=slug == 'home')
            await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                           " VALUES (:t, :h, :s, :p, true, true, '{\"storefront\": {\"version\": 1}}')", h=self.host, s=self.slug, p=slug)
        await self.show(self.cats)
        self.client = AsyncClient(transport=ASGITransport(app=main.app, client=('198.51.100.45', 1)), base_url=f'https://{self.host}',
                                  follow_redirects=True)

    async def asyncTearDown(self):
        from app.platform.tenancy.context import current_tenant_id

        current_tenant_id.set(None)
        await self.client.aclose()
        for table in ('site_activation', 'site_pages', 'store_settings', 'audit_log', 'workspace_files', 'products', 'categories'):
            await self.sql(f'DELETE FROM {table} WHERE tenant_id = :t')
        await self.sql('DELETE FROM tenants WHERE id = :t')
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text
        async with self.engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            return await conn.execute(text(statement), {'t': self.tid, **params})

    async def show(self, categories):
        """Every product on the site, and these categories."""
        from app.activities.general.modules.inventory.storefront import cards, provider

        products = [str(p) for p in self.products]
        await self.sql('DELETE FROM store_settings WHERE tenant_id = :t')
        for key, value in ((provider.SETTING_KEY, {'schema': provider.SCHEMA, 'products': products, 'categories': [str(c) for c in categories]}),
                           (cards.SETTING_KEY, {'schema': cards.SCHEMA_V5, 'products': products, 'show_price': True, 'show_image': True,
                                                'show_description': True, 'show_availability': True, 'currency': 'EGP'})):
            await self.sql('INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :k, :v)', k=key, v=json.dumps(value))

    async def on_site(self):
        from app.activities.general.modules.inventory.storefront import provider

        row = await self.sql('SELECT value FROM store_settings WHERE tenant_id = :t AND key = :k', k=provider.SETTING_KEY)
        return set(provider.publication_ids(row.scalar())['categories'])

    async def bound(self, call):
        """One ERP call as the shop's own request makes it."""
        from app.platform.tenancy.context import bind_tenant, current_tenant_id

        async with self.sm() as s:
            await bind_tenant(s, self.tid)
            try:
                return await call(s)
            finally:
                current_tenant_id.set(None)

    async def photo(self, category):
        from app.activities.general.modules.inventory.services import products

        return (await self.bound(lambda s: products.upload_category_image(s, category, picture(), 'cables.jpg', 'image/jpeg'))).image_url

    async def test_a_photo_shows_on_the_home_tiles_in_the_section_and_on_the_categorys_page(self):
        plain = (await self.client.get('/')).text
        self.assertNotIn('class="mz-cat-photo"', plain)
        self.assertNotIn('mz-cat-plate"', plain)
        self.assertEqual(plain.count('mz-cat-ic"'), 3)  # as before, while no category has a photo
        url = await self.photo(self.cats[0])
        self.assertEqual((await self.client.get(url)).status_code, 200)
        for start, name in (('/', 'كابلات'), ('/en', 'Cables')):
            home = (await self.client.get(start)).text
            tiles = re.findall(r'<a class="mz-cat" .*?</a>', home, re.S)
            self.assertEqual([url in x for x in tiles], [name in x for x in tiles])
            self.assertEqual(len(tiles), 3)
            self.assertEqual(sum('mz-cat-plate"' in x for x in tiles), 3)  # one size for all three
            row = home[home.index('mz-cat-row"'):]
            cards = re.findall(r'<div class="mz-cat-photo">(.*?)</div>.*?<a class="mz-button mz-button-ghost" href="([^"]+)"', row, re.S)
            self.assertEqual(len(cards), 3)
            self.assertEqual([url in x for x, _ in cards], [True, False, False])
            self.assertIn(f'>{name}</h3>', home)
            # The category's page says its name once, in the band, with its photo; one without a photo has only the name.
            for (_, href), photo in zip(cards, (True, False, False), strict=True):
                got = await self.client.get(href)
                self.assertEqual(got.status_code, 200)
                band = re.search(r'<section class="mz-band.*?</section>', got.text, re.S)[0]
                self.assertEqual((url in band, 'mz-band-cat' in band), (photo, photo))
                self.assertEqual(got.text.count('<h1'), 1)
                self.assertNotIn('class="mz-lst-title"', got.text)
                self.assertNotIn('class="mz-lst-head"', got.text)
        # A category page the shop took its band out of: the list says the name, with the photo.
        await self.sql("UPDATE site_pages SET published_tree = CAST(:d AS jsonb) WHERE tenant_id = :t AND slug = 'category'", d=json.dumps(page(LISTING)))
        bare = (await self.client.get(cards[0][1])).text
        self.assertIn(url, re.search(r'<div class="mz-lst-head">.*?</div>', bare, re.S)[0])
        self.assertIn('Cables</h', bare)

    async def test_a_category_without_a_photo_shows_its_first_product_that_has_one(self):
        from app.activities.general.modules.inventory.services import products

        own = await self.photo(self.cats[0])
        for product in self.products[:2]:
            await self.bound(lambda s, product=product: products.upload_product_image(s, product, picture(), 'item.jpg', 'image/jpeg'))
        of = [r[0] for r in await self.sql('SELECT image_url FROM products WHERE tenant_id = :t AND image_url IS NOT NULL AND id = :p', p=self.products[1])][0]
        home = (await self.client.get('/')).text
        cards = re.findall(r'<div class="mz-cat-photo">(.*?)</div>', home[home.index('mz-cat-row"'):], re.S)
        tiles = re.findall(r'<a class="mz-cat" .*?</a>', home, re.S)
        tiles.sort(key=lambda tile: next(n for n, cat in enumerate(self.cats) if str(cat) in tile))  # by name on the page
        for drawn in (cards, tiles):
            self.assertEqual([(own in x, of in x, '<img' in x) for x in drawn], [(True, False, True), (False, True, True), (False, False, False)])
        # The category's page has its own photo or none: its products are right under its name.
        got = (await self.client.get(f'/category/c/{self.cats[1]}')).text
        self.assertNotIn('mz-band-cat', re.search(r'<section class="mz-band.*?</section>', got, re.S)[0])

    async def test_a_photo_the_site_can_not_show_is_never_named(self):
        url = await self.photo(self.cats[0])
        await self.show(self.cats[1:])
        home = (await self.client.get('/')).text
        self.assertNotIn(url, home)
        self.assertNotIn('class="mz-cat-photo"', home)
        self.assertEqual((await self.client.get(url)).status_code, 404)

    async def test_a_category_follows_its_product_to_the_site(self):
        from app.activities.general.modules.inventory.schemas.product import ProductUpdate
        from app.activities.general.modules.inventory.services import products

        user = SimpleNamespace(id=None, full_name='Owner')

        async def file(product, category):
            await self.bound(lambda s: products.update_product(s, product, ProductUpdate(category_id=category), user))
        await self.show(self.cats[:1])
        await file(self.products[1], self.cats[2])
        self.assertEqual(await self.on_site(), {self.cats[0], self.cats[2]})
        await self.show(self.cats[:1])
        await self.photo(self.cats[2])  # a photo is chosen for the site
        self.assertEqual(await self.on_site(), {self.cats[0], self.cats[2]})
        await self.sql('UPDATE products SET is_active = false WHERE tenant_id = :t AND id = :p', p=self.products[1])
        await self.sql('UPDATE products SET category_id = NULL WHERE tenant_id = :t')
        await self.show(self.cats[:1])
        await self.photo(self.cats[1])  # holds nothing the site shows
        await file(self.products[1], self.cats[2])  # stopped: it isn't on the site
        self.assertEqual(await self.on_site(), {self.cats[0]})

    async def test_an_owner_who_chooses_categories_himself_keeps_his_choice(self):
        from app.core.config import settings

        await self.show(self.cats[:1])
        with patch.object(settings, 'SIMPLE_STUDIO_WORKSPACES', ''):
            await self.photo(self.cats[1])
        self.assertEqual(await self.on_site(), {self.cats[0]})


if __name__ == '__main__':
    unittest.main()
