"""A category's readable address, /category/<address> (PLAN M1-09c), over a real, migrated Postgres
with RLS on.

Pins: a published category or subcategory answers on its own address, or on its name's while it has
none, with that canonical; /category/c/<id>, another spelling and an address it had before a rename
answer 301 there with the visitor's filters kept; when two could answer on one address, an own
address wins over a name and a category over a subcategory, and two alike keep the id address; an
unpublished or unknown category gets the site's notice; every link the page draws to a category is
readable, those stored by id included; the same on a literal host; another workspace never shows.

Runs against MIZAN_SIMPLE_DB, or DATABASE_URL when it names a database (CI's migrated one); it
creates two workspaces with random slugs and deletes them at the end.
"""
import json
import os
import re
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import quote, unquote

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

import httpx

_DEFAULT = os.environ.get('DATABASE_URL', '')
DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '') or ('' if 'unused' in _DEFAULT else _DEFAULT)


def tree(*blocks):
    return {'id': 'n_r000', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
        {'id': 'n_cols01', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
            {'id': 'n_col001', 'type': 'column', 'settings': {}, 'content': {}, 'children': list(blocks)}]}]}


LISTING = {'id': 'n_list01', 'type': 'product_listing', 'settings': {'desktop': {'scope': 'route'}}, 'content': {},
           'children': []}


@unittest.skipUnless(DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class CategoryAddressTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.activities.general.modules.inventory.models.product import Category, Product, Subcategory
        from app.activities.general.modules.inventory.storefront import cards, provider
        from app.core.config import settings
        from app.db.base import get_db
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant
        from main import app
        from website_api.routers import public_pages

        install_tenancy_events()
        tag = uuid.uuid4().hex[:8]
        self.slug, self.other = f'cat-{tag}', f'two-{tag}'
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.settings = settings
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
        self.ids = {}
        async with self.sm() as s:
            for slug, t in self.tids.items():
                s.add(Tenant(id=t, name=slug, slug=slug, active_modules=['inventory', 'website']))
                await s.flush()
                c = {k: uuid.uuid4() for k in ('laptops', 'own', 'hidden', 'mice', 'bags1', 'bags2', 'clash')}
                s.add_all([Category(id=c['laptops'], tenant_id=t, name='لابتوبات'),
                           Category(id=c['own'], tenant_id=t, name='Screens & more', slug='monitors'),
                           Category(id=c['hidden'], tenant_id=t, name='Hidden')])
                await s.flush()
                s.add_all([Subcategory(id=c['mice'], tenant_id=t, category_id=c['own'], name='Mice'),
                           Subcategory(id=c['bags1'], tenant_id=t, category_id=c['own'], name='Bags'),
                           Subcategory(id=c['bags2'], tenant_id=t, category_id=c['laptops'], name='Bags'),
                           # Named like a category's address: the category keeps it.
                           Subcategory(id=c['clash'], tenant_id=t, category_id=c['laptops'], name='Monitors')])
                await s.flush()
                product = Product(id=uuid.uuid4(), tenant_id=t, name=f'Dell {slug}', retail_price=100,
                                  category_id=c['laptops'])
                s.add(product)
                await s.flush()
                published = [str(v) for k, v in c.items() if k != 'hidden']
                await s.execute(text("INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :pk, :pv), (:t, :k, :v)"), {
                    't': t, 'pk': provider.SETTING_KEY,
                    'pv': json.dumps({'schema': provider.SCHEMA, 'products': [str(product.id)], 'categories': published}),
                    'k': cards.SETTING_KEY, 'v': json.dumps({
                        'schema': cards.SCHEMA_V4, 'products': [str(product.id)], 'show_price': False, 'show_image': False,
                        'currency': None, 'show_description': False})})
                theme = {'header': {'brand': slug, 'links': [
                    {'label': 'Laptops', 'href': f"/category/c/{c['laptops']}"},
                    {'label': 'Bags', 'href': f"/category/c/{c['bags1']}"}]}}
                for host in (f'{slug}-c.example', f'{slug}.literal.example'):
                    for page in ('home', 'category'):
                        if host.endswith('-c.example'):
                            await s.execute(text(
                                "INSERT INTO site_pages (id, tenant_id, slug, titles, status, published_tree, is_home)"
                                " VALUES (:id, :t, :s, CAST(:ti AS jsonb), 'published', CAST(:tr AS jsonb), :h)"), {
                                'id': uuid.uuid4(), 't': t, 's': page, 'ti': json.dumps({'ar': 'صفحة', 'en': 'Page'}),
                                'tr': json.dumps(tree(LISTING) if page == 'category' else tree()), 'h': page == 'home'})
                        await s.execute(text(
                            "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                            " VALUES (:t, :h, :s, :p, true, true, CAST(:th AS jsonb))"),
                            {'t': t, 'h': host, 's': slug, 'p': page, 'th': json.dumps(theme)})
                self.ids[slug] = {k: str(v) for k, v in c.items()}
            await s.commit()
        self.c = self.ids[self.slug]

    async def asyncTearDown(self):
        from sqlalchemy import text

        self.app.dependency_overrides.clear()
        for p in self.patches:
            p.stop()
        async with self.engine.begin() as conn:
            for t in self.tids.values():
                for table in ('site_activation', 'site_pages', 'store_settings', 'products', 'subcategories', 'categories'):
                    await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': t})
                await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': t})
        await self.engine.dispose()

    def client(self, host=None):
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),
                                 base_url=f"https://{host or self.slug + '-c.example'}")

    async def rename(self, key, name):
        """The ERP's own rename (services/products.py)."""
        from app.activities.general.modules.inventory.models.product import Category
        from app.activities.general.modules.inventory.schemas.product import CategoryCreate, SubcategoryCreate
        from app.activities.general.modules.inventory.services import products
        from app.platform.tenancy.context import bind_tenant, current_tenant_id

        async with self.sm() as s:
            await bind_tenant(s, self.tids[self.slug])
            cid = uuid.UUID(self.c[key])
            try:
                if await s.get(Category, cid) is not None:
                    await products.update_category(s, cid, CategoryCreate(name=name), None)
                else:
                    await products.update_subcategory(s, cid, SubcategoryCreate(
                        name=name, category_id=uuid.UUID(self.c['own'])), None)
            finally:
                current_tenant_id.set(None)

    async def lands(self, c, asked, status=301):
        res = await c.get(asked)
        self.assertEqual(res.status_code, status, asked)
        return unquote(res.headers['location'])

    async def test_a_section_sites_category_bar_lists_what_the_shop_shows(self):
        """The header group of a schema-2 page (PLAN M1-20): the categories holding something the site shows,
        by name and readable address in each language, and the visitor's cart count."""
        from sqlalchemy import text

        from website_api.routers.public_cart import _token_hash

        slug, t, cookie = self.slug, self.tids[self.slug], 'c' * 43
        text_page = {'schema': 2, 'kind': 'page', 'template': None, 'sections': []}
        header = {'schema': 2, 'kind': 'group', 'template': 'header', 'sections': [
            {'id': 's_header0001', 'type': 'header', 'type_version': 1, 'variant': 'two-row', 'variant_phone': None,
             'content': {'actions': ['cart', 'account', 'language']}, 'settings': {}},
            {'id': 's_catbar0001', 'type': 'category-bar', 'type_version': 1, 'variant': 'pill-row', 'variant_phone': None,
             'content': {}, 'data': {'nav': {'source': 'inventory.shop_categories', 'mode': 'query'}}, 'settings': {}}]}
        phone = {'schema': 2, 'kind': 'group', 'template': 'phone', 'sections': [
            {'id': 's_appbar0001', 'type': 'phone-app-bar', 'type_version': 1, 'variant': 'home', 'variant_phone': None,
             'content': {}, 'settings': {}}]}
        site = {'schema': 2, 'identity': {'name': {'ar': 'متجر', 'en': 'Shop'}}, 'languages': {'list': ['ar', 'en'], 'default': 'ar'}}
        async with self.sm() as s:
            await s.execute(text("UPDATE categories SET name_en = 'Laptops' WHERE id = :c"), {'c': self.c['laptops']})
            for kind, page, template, tree_ in (('page', 'about', None, text_page), ('page', 'cart', None, text_page),
                                                ('group', None, 'header', header), ('group', None, 'phone', phone), ('site', None, None, site)):
                await s.execute(text(
                    "INSERT INTO site_pages (id, tenant_id, kind, template, slug, titles, status, draft_tree, published_tree, is_home)"
                    " VALUES (:id, :t, :k, :tp, :s, CAST(:ti AS jsonb), 'published', CAST(:tr AS jsonb), CAST(:tr AS jsonb), false)"), {
                    'id': uuid.uuid4(), 't': t, 'k': kind, 'tp': template, 's': page,
                    'ti': json.dumps({'ar': 'عنّا', 'en': 'About'}), 'tr': json.dumps(tree_)})
                if page:
                    await s.execute(text(
                        "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                        " VALUES (:t, :h, :s, :p, true, true, '{}')"), {'t': t, 'h': f'{slug}-c.example', 's': slug, 'p': page})
            await s.execute(text("INSERT INTO site_carts (id, tenant_id, token_hash, status, items)"
                                 " VALUES (:id, :t, :h, 'open', CAST(:i AS jsonb))"), {
                'id': uuid.uuid4(), 't': t, 'h': _token_hash(cookie), 'i': json.dumps([{'p': str(uuid.uuid4()), 'q': 3}])})
            await s.commit()
        try:
            async with self.client() as c:
                for path, name, address in (('/about', 'لابتوبات', '/category/لابتوبات'), ('/en/about', 'Laptops', '/en/category/لابتوبات')):
                    res = await c.get(path, headers={'cookie': f'mizan_cart={cookie}'})
                    self.assertEqual(res.status_code, 200, path)
                    bar = res.text.split('mz-cats-row')[1].split('</nav>')[0]
                    links = [(unquote(h), n) for h, n in re.findall(r'<a class="mz-menu-link" href="([^"]+)">([^<]+)</a>', bar)]
                    self.assertEqual(links, [(address, name)])  # neither the empty category nor the hidden one
                    self.assertEqual((await c.get(address)).status_code, 200)
                    self.assertIn('data-mz-count="cart">3</span>', res.text)
                    self.assertNotIn('mz-tool--account', res.text)  # this site has no account page
                    # The phone's bar on a page that isn't the home page: back and the page's title.
                    title = {'لابتوبات': 'عنّا', 'Laptops': 'About'}[name]
                    self.assertIn('data-mz-type="phone-app-bar" data-mz-variant="inner"', res.text)
                    self.assertIn(f'<p class="mz-ab-title" dir="auto">{title}</p>', res.text)
                self.assertIn('data-mz-count="cart" hidden></span>', (await c.get('/about')).text)
        finally:
            async with self.sm() as s:
                await s.execute(text('DELETE FROM site_carts WHERE tenant_id = :t'), {'t': t})
                await s.commit()

    async def test_a_sections_chosen_products_link_to_their_pages(self):
        """hero (PLAN M1-23a): bound products carry their public address in a section, and still none for
        today's repeats over them; none at all while the site has no product page."""
        from sqlalchemy import text

        from app.framework.storefront_runtime import SourceContext
        from app.platform.site.storefront.registry import product_links
        from app.platform.tenancy.context import bind_tenant, current_tenant_id

        t = self.tids[self.slug]
        async with self.sm() as s:
            await bind_tenant(s, t)
            try:
                pid = str((await s.execute(text('SELECT id FROM products WHERE tenant_id = :t'), {'t': t})).scalar_one())
                context = SourceContext(t, 'ar', frozenset({'inventory', 'website'}), audience='public')
                ask = lambda **kw: product_links(s, **kw)(context, 'inventory', 'products', [pid])  # noqa: E731
                self.assertEqual(await ask(link_products=True), {})
                await s.execute(text(
                    "INSERT INTO site_pages (id, tenant_id, slug, titles, status, published_tree, is_home)"
                    " VALUES (:id, :t, 'product', '{}', 'published', CAST(:tr AS jsonb), false)"),
                    {'id': uuid.uuid4(), 't': t, 'tr': json.dumps(tree())})
                self.assertEqual({k: unquote(v) for k, v in (await ask(link_products=True)).items()}, {pid: f'/product/dell-{self.slug}'})
                self.assertEqual(await ask(), {})
            finally:
                await s.rollback()
                current_tenant_id.set(None)

    async def test_each_category_answers_on_its_readable_address(self):
        async with self.client() as c:
            for path in ('/category/لابتوبات', '/en/category/لابتوبات', '/category/monitors', '/category/mice'):
                with self.subTest(path=path):
                    res = await c.get(path)
                    self.assertEqual(res.status_code, 200)
                    canonical = re.search(r'<link rel="canonical" href="([^"]+)"', res.text).group(1)
                    self.assertEqual(unquote(canonical), f'https://{self.slug}-c.example{path}')
            page = (await c.get('/category/لابتوبات')).text
            self.assertIn(f'Dell {self.slug}', page)
            self.assertNotIn(f'Dell {self.other}', page)

    async def test_ids_and_other_spellings_move_there_with_the_filters(self):
        async with self.client() as c:
            for asked, target in ((f"/category/c/{self.c['laptops']}", '/category/لابتوبات'),
                                  (f"/en/category/c/{self.c['laptops']}?q=dell&p=2", '/en/category/لابتوبات?q=dell&p=2'),
                                  (f"/category/c/{self.c['own']}", '/category/monitors'),
                                  ('/category/Monitors', '/category/monitors'), ('/category/Mice', '/category/mice'),
                                  # The name of a category that has an address of its own.
                                  ('/category/screens-more?q=x', '/category/monitors?q=x')):
                with self.subTest(asked=asked):
                    self.assertEqual(await self.lands(c, asked), target)

    async def test_two_alike_keep_the_id_address(self):
        async with self.client() as c:
            for key in ('bags1', 'bags2', 'clash'):
                self.assertEqual((await c.get(f'/category/c/{self.c[key]}')).status_code, 200, key)
            self.assertEqual((await c.get('/category/bags')).status_code, 404)
            # Renaming one of the two gives both an address.
            await self.rename('bags1', 'Backpacks')
            self.assertEqual(await self.lands(c, f"/category/c/{self.c['bags1']}"), '/category/backpacks')
            self.assertEqual(await self.lands(c, f"/category/c/{self.c['bags2']}"), '/category/bags')

    async def test_a_rename_keeps_the_old_address_arriving(self):
        async with self.client() as c:
            await self.rename('laptops', 'أجهزة لابتوب')
            self.assertEqual(await self.lands(c, '/category/لابتوبات?q=dell'), '/category/أجهزة-لابتوب?q=dell')
            await self.rename('laptops', 'Laptops')
            for old in ('لابتوبات', 'أجهزة-لابتوب'):
                self.assertEqual(await self.lands(c, f'/category/{old}'), '/category/laptops')
            self.assertEqual((await c.get('/category/laptops')).status_code, 200)
            # A category that takes the old name now answers there itself.
            await self.rename('mice', 'لابتوبات')
            self.assertEqual((await c.get('/category/لابتوبات')).status_code, 200)

    async def test_what_the_site_does_not_publish_gets_its_notice(self):
        async with self.client() as c:
            for path in ('/category/hidden', f"/category/c/{self.c['hidden']}", '/category/nothing',
                         f"/category/c/{self.ids[self.other]['laptops']}"):
                with self.subTest(path=path):
                    res = await c.get(path)
                    self.assertEqual(res.status_code, 404)
                    self.assertIn(self.slug, res.text, "the site's own page")

    async def test_every_drawn_link_is_readable(self):
        async with self.client() as c:
            for path, prefix in (('/', ''), ('/en', '/en'), ('/category/nothing', ''), ('/no-such-page', '')):
                with self.subTest(path=path):
                    html = unquote((await c.get(path)).text)
                    self.assertIn(f'href="{prefix}/category/لابتوبات"', html)
                    self.assertNotIn(f"/category/c/{self.c['laptops']}", html)
                    self.assertIn(f"/category/c/{self.c['bags1']}", html, 'no readable address: the id stays')

    async def test_the_same_on_a_literal_host(self):
        host = f'{self.slug}.literal.example'
        with patch.object(self.settings, 'PUBLIC_SITE_HOST', host):
            async with self.client(host) as c:
                base = f'/site/{self.slug}/category'
                self.assertEqual((await c.get(f'{base}/{quote("لابتوبات")}')).status_code, 200)
                self.assertEqual(await self.lands(c, f"{base}/c/{self.c['laptops']}?lang=en"), f'{base}/لابتوبات?lang=en')


if __name__ == '__main__':
    unittest.main()
