"""Which products and categories the page's shop rows read (`inventory/storefront/rows.py`), on a real database.

Skipped unless MIZAN_SIMPLE_DB names a migrated database.
"""
import json
import os
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '')
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class ShopRowsTests(unittest.IsolatedAsyncioTestCase):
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
        self.tid = t = uuid.uuid4()
        self.ids, self.categories = {}, {}
        # Category (in the owner's order) -> its products, oldest first: (name, price, sold out).
        shop = {'أ': [('غالي', 900, False), ('رخيص', 100, False), ('بدون سعر', 0, False), ('خلص', 50, True), ('وسط', 300, False)],
                'ب': [('واحد', 10, False), ('خلص ب', 20, True), ('اتنين', 30, False)],  # only two to buy
                'ج': [('ج1', 1, False), ('ج2', 2, False), ('ج3', 3, False), ('ج4', 4, False), ('ج5', 5, False), ('ج6', 6, False)]}
        async with self.sm() as s:
            s.add(Tenant(id=t, name='Rows', slug='rows-' + uuid.uuid4().hex[:8], active_modules=['inventory', 'website']))
            await s.flush()
            n = 0
            for order, (name, products) in enumerate(shop.items()):
                self.categories[name] = cid = uuid.uuid4()
                s.add(Category(id=cid, tenant_id=t, name=name, name_en=f'Category {order}', code=f'0{order}'))
                await s.flush()
                for product, price, sold_out in products:
                    n += 1
                    self.ids[product] = pid = uuid.uuid4()
                    s.add(Product(id=pid, tenant_id=t, name=product, retail_price=price, category_id=cid, created_at=NOW + timedelta(days=n),
                                  stock_status='tracked' if sold_out else 'untracked'))
            await s.commit()

    async def asyncTearDown(self):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            for table in ('store_settings', 'workspace_files', 'products', 'categories'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': self.tid})
        await self.engine.dispose()

    async def read(self, source, mode='query', ids=None, hidden=(), show_price=True, lang='ar', ask=None, **binding):
        """The rows of a section bound to `source`, with every product but `hidden` on the site; or what `ask` gives
        for that site's runtime and context."""
        from sqlalchemy import text

        from app.activities.general.modules.inventory.storefront import cards, provider
        from app.framework.storefront_runtime import SourceContext
        from app.platform.site.assemble import resolve_data
        from app.platform.site.storefront.registry import collection_registry
        from app.platform.tenancy.context import bind_tenant, current_tenant_id

        shown = [str(i) for name, i in self.ids.items() if name not in hidden]
        settings = {provider.SETTING_KEY: {'schema': provider.SCHEMA, 'products': shown, 'categories': [str(i) for i in self.categories.values()]},
                    cards.SETTING_KEY: {'schema': cards.SCHEMA_V5, 'products': shown, 'show_price': show_price, 'show_image': True,
                                        'show_description': True, 'show_availability': True, 'currency': 'EGP' if show_price else None}}
        section = {'id': 's', 'data': {'x': {'source': source, 'mode': mode, **({'ids': ids} if ids else {}), **binding}}}
        async with self.sm() as s:
            await bind_tenant(s, self.tid)
            self.session = s
            try:
                for key, value in settings.items():
                    await s.execute(text('INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :k, :v)'),
                                    {'t': self.tid, 'k': key, 'v': json.dumps(value)})
                context = SourceContext(self.tid, lang, frozenset({'inventory', 'website'}), audience='public')
                runtime = collection_registry(s, link_products=True)
                return await ask(runtime, context) if ask else (await resolve_data(runtime, context, [section]))['s']['x']
            finally:
                await s.rollback()
                current_tenant_id.set(None)

    async def test_a_row_for_each_category_with_three_to_buy_from_its_lowest_price(self):
        rows = await self.read('inventory.category_rows')
        self.assertEqual([(r['category'], r['name']) for r in rows], [
            ('أ', 'رخيص'), ('أ', 'وسط'), ('أ', 'غالي'), ('أ', 'بدون سعر'),  # sold out: left out; no price: last
            ('ج', 'ج1'), ('ج', 'ج2'), ('ج', 'ج3'), ('ج', 'ج4'), ('ج', 'ج5')])
        self.assertEqual([(r['offer'], r['price'] and r['price']['amount']) for r in rows[:4]],
                         [('add', '100.00'), ('add', '300.00'), ('add', '900.00'), ('ask', None)])
        self.assertTrue(rows[0]['category_path'].startswith('/category/'))

    async def test_a_used_product_says_so_and_a_new_one_only_on_its_page(self):
        from sqlalchemy import text

        from app.activities.general.modules.inventory.storefront import catalog

        async def said(condition, lang='ar', activity='electronics'):
            async with self.sm() as s:
                await s.execute(text('UPDATE tenants SET sector = :a WHERE id = :t'), {'a': activity, 't': self.tid})
                await s.execute(text('UPDATE products SET extra = CAST(:e AS jsonb) WHERE tenant_id = :t AND id = :p'),
                                {'e': json.dumps({'condition': condition, 'warranty_months': '3'} if condition else {}), 't': self.tid, 'p': self.ids['وسط']})
                await s.commit()

            async def ask(runtime, context):
                detail = await catalog.read_detail(self.session, context, str(self.ids['وسط']))
                return detail['tag'], [(x['name'], x['value']) for x in detail['specs']]
            return await self.read(None, ask=ask, lang=lang)

        self.assertEqual(await said('used'), ('مستعمل', [('حالة المنتج', 'مستعمل')]))
        self.assertEqual(await said('refurbished', 'en'), ('Refurbished', [('Condition', 'Refurbished')]))
        self.assertEqual(await said('new'), (None, [('حالة المنتج', 'جديد')]))
        self.assertEqual(await said(None), (None, []))
        self.assertEqual(await said('used', activity='retail'), (None, []))  # an activity without the field

    async def test_in_english_and_with_prices_hidden(self):
        rows = await self.read('inventory.category_rows', show_price=False, lang='en')
        self.assertEqual([r['name'] for r in rows if r['category'] == 'Category 0'], ['وسط', 'بدون سعر', 'رخيص', 'غالي'])  # the newest first
        self.assertEqual({r['price'] for r in rows}, {None})
        self.assertEqual([r['offer'] for r in rows[:2]], ['add', 'ask'])

    async def test_a_shop_too_small_for_rows_shows_its_newest_products_as_one(self):
        rows = await self.read('inventory.category_rows', hidden=('غالي', 'رخيص', 'ج1', 'ج2', 'ج3', 'ج4'))
        self.assertEqual([r['name'] for r in rows], ['ج6', 'ج5', 'اتنين', 'واحد', 'وسط'])
        self.assertEqual({(r['category'], r['category_path']) for r in rows}, {(None, None)})

    async def test_the_newest_products_and_the_ones_the_owner_chose(self):
        self.assertEqual([r['name'] for r in await self.read('inventory.shop_products', limit=3)], ['ج6', 'ج5', 'ج4'])
        chosen = [str(self.ids[k]) for k in ('خلص', 'غالي', 'ج1')]
        rows = await self.read('inventory.shop_products', mode='pick', ids=chosen, hidden=('ج1',))
        self.assertEqual([(r['name'], r['offer'], r['stock']) for r in rows], [('خلص', 'none', 'out_of_stock'), ('غالي', 'add', 'on_order')])

    async def test_an_owner_looks_for_what_the_site_shows_by_name(self):
        async def ask(runtime, context):
            return {source: [i.values['name'] for i in await runtime.named(context, 'inventory', source, words)]
                    for source, words in (('products', ' خلص '), ('shop_products', 'ج'), ('shop_categories', 'ب'), ('category_photos', ''))}
        self.assertEqual(await self.read(None, hidden=('ج5', 'خلص ب'), ask=ask),
                         {'products': ['خلص'], 'shop_products': ['ج6', 'ج4', 'ج3', 'ج2', 'ج1'], 'shop_categories': ['ب'],
                          'category_photos': ['أ', 'ب', 'ج']})

        async def offers(runtime, _context):
            return runtime.offers({'inventory'}), runtime.offers({'website'})
        named, off = await self.read(None, ask=offers)
        self.assertEqual({o['source'] for o in named if 'link' in o}, {'inventory.products', 'inventory.shop_categories'})
        self.assertTrue(all({'ar', 'en'} == set(o['name']) == set(o['first']) for o in named))
        self.assertEqual(off, [], 'nothing of a module that is off')

    async def test_a_link_to_a_record_leads_to_its_address_now(self):
        from app.platform.site.assemble import record_links, record_paths

        category, gone = str(self.categories['ج']), str(uuid.uuid4())
        links = record_links({'sections': [{'content': {'link': {'to': {'kind': 'record', 'source': 'inventory.shop_categories', 'id': i}}}}
                                           for i in (category, gone, category)]}, {'to': {'kind': 'record', 'source': 'nobody.things', 'id': 'x'}}, None)
        self.assertEqual(links, {'inventory.shop_categories': [category, gone], 'nobody.things': ['x']})

        async def ask(runtime, context):
            return await record_paths(runtime, context, links)
        paths = await self.read(None, ask=ask)
        self.assertEqual([('inventory.shop_categories', category)], list(paths))
        self.assertTrue(paths['inventory.shop_categories', category].startswith('/category/'))

    async def test_the_categories_in_the_owners_order_with_how_many_they_hold(self):
        rows = await self.read('inventory.category_photos', hidden=('ج1',))
        self.assertEqual([(r['name'], r['count'], r['image']) for r in rows], [('أ', '5', None), ('ب', '3', None), ('ج', '5', None)])
        self.assertTrue(all(r['href'].startswith('/category/') for r in rows))

    async def test_a_category_shows_its_own_photo_before_one_of_its_products(self):
        from sqlalchemy import text

        a, b, c = (str(self.categories[k]) for k in 'أبج')
        photo = f'/uploads/t/{self.tid}/product_image/%s.webp'
        async with self.engine.begin() as conn:
            for owner, name in ((f'category-{a}', 'own'), (str(self.ids['وسط']), 'product'), (str(self.ids['اتنين']), 'two')):
                await conn.execute(text("INSERT INTO workspace_files (id, tenant_id, kind, owner_id, url, size, content_type)"
                                        " VALUES (gen_random_uuid(), :t, 'product_image', :o, :u, 1, 'image/webp')"),
                                   {'t': self.tid, 'o': owner, 'u': photo % name})
            for product, name in (('وسط', 'product'), ('اتنين', 'two')):
                await conn.execute(text('UPDATE products SET image_url = :u WHERE id = :i AND tenant_id = :t'),
                                   {'u': photo % name, 'i': self.ids[product], 't': self.tid})
            # ج names a file that isn't its own upload: refused, as on a product.
            for category, name in ((a, 'own'), (c, 'own')):
                await conn.execute(text('UPDATE categories SET image_url = :u WHERE id = :i AND tenant_id = :t'),
                                   {'u': photo % name, 'i': category, 't': self.tid})
        rows = await self.read('inventory.category_photos')
        self.assertEqual([r['image'] and r['image']['src'].rsplit('/', 1)[1] for r in rows], ['own.webp', 'two.webp', None])


if __name__ == '__main__':
    unittest.main()
