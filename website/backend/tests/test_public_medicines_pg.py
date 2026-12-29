"""A pharmacy's site and its medicines (QA, 29 December 2026: the site sold Tramadol to a visitor), the whole app over
a real, migrated Postgres.

A controlled medicine is nowhere on the site: no list, no search, no address, no sitemap. One sold by prescription is
shown with «بيتصرف بروشتة من الصيدلية» in place of every way to order it. And whatever a page sends, the server puts
neither in a cart nor in an order.
"""
import json
import unittest
import uuid
from urllib.parse import unquote

from tests import test_public_checkout_refused_pg as shop

PANADOL, AUGMENTIN, TRAMADOL = shop.MOUSE, shop.CABLE, shop.BAG  # free to order, by prescription, controlled
SAYS = 'بيتصرف بروشتة من الصيدلية'


@unittest.skipUnless(shop.DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class MedicineTests(shop.Shop):
    PAGES = (*shop.Shop.PAGES, ('shop', ('product_listing',)), ('product', ('product_detail',)))

    async def asyncSetUp(self):
        await super().asyncSetUp()
        for name, address in ((PANADOL, 'panadol'), (AUGMENTIN, 'augmentin'), (TRAMADOL, 'tramadol')):
            await self.sql("UPDATE products SET slug = :a WHERE tenant_id = :t AND id = :i", a=address, i=self.p[name])
        await self.sql("""UPDATE site_activation SET theme = theme || '{"seo": {"index": true}}' WHERE tenant_id = :t""")

    async def medicines(self):
        for name, extra in ((AUGMENTIN, {'requires_prescription': True}), (TRAMADOL, {'requires_prescription': True, 'is_controlled': True})):
            await self.sql("UPDATE products SET extra = CAST(:e AS jsonb) WHERE tenant_id = :t AND id = :i",
                           e=json.dumps(extra), i=self.p[name])

    async def in_cart(self):
        rows = await self.sql("SELECT items FROM site_carts WHERE tenant_id = :t")
        return sorted(i['p'] for (items,) in rows for i in items)

    async def add(self, c, name):
        return await c.post(f'/cart/{self.slug}/shop/add?lang=ar', data={'product': str(self.p[name]), 'qty': '1'})

    async def test_a_controlled_one_is_nowhere_and_one_by_prescription_is_shown_with_no_way_to_order(self):
        async with self.client() as c:
            for path in ('/shop', '/product/tramadol', '/sitemap.xml'):
                self.assertIn('tramadol', (await c.get(path)).text, path)  # until the shop says what it is
            await self.medicines()
            for path in ('/shop', f'/shop?q={TRAMADOL}', '/sitemap.xml'):
                html = (await c.get(path)).text
                self.assertNotIn('tramadol', html, path)
                self.assertNotIn(str(self.p[TRAMADOL]), html, path)
            self.assertEqual((await c.get('/product/tramadol')).status_code, 404)

            listed, page = (await c.get('/shop')).text, (await c.get('/product/augmentin')).text
            for html in (listed, page):
                self.assertIn(AUGMENTIN, html)
                self.assertIn(SAYS, html)
                self.assertNotIn(f'value="{self.p[AUGMENTIN]}"', html)
            self.assertIn(f'value="{self.p[PANADOL]}"', listed)
            self.assertNotIn(f'action="/cart/{self.slug}', page)
            self.assertIn('schema.org/InStoreOnly', page)
            self.assertIn('Sold at the pharmacy, with a prescription', (await c.get('/en/product/augmentin')).text)
            self.assertIn('augmentin', (await c.get('/sitemap.xml')).text)

    async def test_a_category_of_controlled_medicines_only_has_no_link_and_no_page(self):
        from app.activities.general.modules.inventory.storefront import provider

        await self.medicines()
        page = shop.tree('product_listing')
        page['children'][0]['children'][0]['children'][0]['settings'] = {'desktop': {'scope': 'route'}}
        await self.sql("INSERT INTO site_pages (id, tenant_id, slug, titles, status, published_tree, is_home)"
                       " VALUES (gen_random_uuid(), :t, 'category', CAST(:ti AS jsonb), 'published', CAST(:tr AS jsonb), false)",
                       ti=json.dumps({'ar': 'القسم', 'en': 'Category'}), tr=json.dumps(page))
        names = {name: str(uuid.uuid4()) for name in ('جدول', 'مسكنات', 'فاضي')}  # controlled only, some of each, empty
        for name, cid in names.items():
            await self.sql("INSERT INTO categories (id, tenant_id, name) VALUES (:c, :t, :n)", c=uuid.UUID(cid), n=name)
        for product, name in ((TRAMADOL, 'جدول'), (PANADOL, 'مسكنات')):
            await self.sql("UPDATE products SET category_id = :c WHERE tenant_id = :t AND id = :i", c=uuid.UUID(names[name]), i=self.p[product])
        await self.sql("UPDATE store_settings SET value = jsonb_set(value::jsonb, '{categories}', CAST(:c AS jsonb))::text WHERE tenant_id = :t AND key = :k",
                       c=json.dumps(list(names.values())), k=provider.SETTING_KEY)
        links = [{'label': name, 'href': f'/category/c/{cid}'} for name, cid in names.items()]
        theme = {**shop.THEME, 'header': {**shop.THEME['header'], 'bar_links': links}, 'footer': {'links': links}, 'seo': {'index': True}}
        await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                       " VALUES (:t, :h, :s, 'category', true, true, '{}')", h=self.host, s=self.slug)
        await self.sql("UPDATE site_activation SET theme = CAST(:th AS jsonb) WHERE tenant_id = :t", th=json.dumps(theme))
        async with self.client() as c:
            for path in ('/', '/cart', '/nothing-here', '/sitemap.xml'):
                self.assertNotIn('جدول', unquote((await c.get(path)).text), path)
            self.assertIn('فاضي', (await c.get('/')).text)
            found = {name: [(await c.get(at, follow_redirects=True)).status_code for at in (f'/category/{name}', f'/category/c/{cid}')]
                     for name, cid in names.items()}
            self.assertEqual(found, {'جدول': [404, 404], 'مسكنات': [200, 200], 'فاضي': [200, 200]})

    async def test_the_server_puts_neither_in_a_cart(self):
        await self.medicines()
        async with self.client() as c:
            for mode in ('add', 'set'):
                for name in (AUGMENTIN, TRAMADOL):
                    res = await c.post(f'/cart/{self.slug}/shop/{mode}?lang=ar', data={'product': str(self.p[name]), 'qty': '1'})
                    self.assertEqual(res.status_code, 303)
                    self.assertEqual('cart_error=prescription' in res.headers['location'], name == AUGMENTIN)
            self.assertEqual(await self.in_cart(), [])
            res = await self.add(c, AUGMENTIN)
            self.assertIn(SAYS, (await c.get(res.headers['location'], follow_redirects=True)).text)
            await self.add(c, PANADOL)
            self.assertEqual(await self.in_cart(), [str(self.p[PANADOL])])

    async def test_one_already_in_the_cart_is_never_ordered(self):
        async with self.client() as c:
            await self.fill(c, mouse=1, cable=1, bag=1)
            await self.medicines()
            cart = (await c.get('/cart')).text
            self.assertIn(SAYS, cart)
            self.assertIn('مبقاش معروض في المتجر', cart)
            _where, html = await self.send(c)
            self.assertIn(SAYS, html)
            self.assertEqual(await self.orders(), [])
            for name in ('cable', 'bag'):
                await self.fill(c, **{name: 0})
            await self.send(c)
            ((_total, names),) = await self.orders()
            self.assertEqual(names, [PANADOL])

    async def test_a_page_built_from_sections_offers_neither(self):
        await self.medicines()
        from app.activities.general.modules.inventory.storefront import rows
        from app.framework.storefront_runtime import SourceContext
        from app.platform.tenancy.context import bind_tenant

        async with self.sm() as s:
            await bind_tenant(s, self.t)
            drawn = await rows.read_products(s, SourceContext(self.t, 'ar', frozenset({'inventory'}), 'public'), 10)
        self.assertEqual({r['name']: r['offer'] for r in drawn}, {PANADOL: 'add', AUGMENTIN: 'rx'})

    async def test_a_button_an_editor_put_on_a_page_says_it_too(self):
        await self.medicines()
        from app.activities.general.modules.inventory.storefront.medicines import mark_page
        from app.platform.tenancy.context import bind_tenant

        def button(name):
            return {'id': f'n_{uuid.uuid4().hex[:8]}', 'type': 'add_to_cart', 'settings': {},
                    'content': {'ar': {'label': 'أضف', 'product': str(self.p[name])}}}

        page = {'type': 'section', 'children': [button(PANADOL), {'type': 'column', 'children': [button(AUGMENTIN), button(TRAMADOL)]}]}
        async with self.sm() as s:
            await bind_tenant(s, self.t)
            await mark_page(s, self.t, page)
        self.assertEqual([bool(n['settings'].get('by_prescription')) for n in (page['children'][0], *page['children'][1]['children'])],
                         [False, True, True])


if __name__ == '__main__':
    unittest.main()
