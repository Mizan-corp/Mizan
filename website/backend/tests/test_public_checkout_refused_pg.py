"""A checkout the shop can't take as it is (tester, 28 Dec 2026), the whole app over a real, migrated Postgres.

A customer filled in the checkout while the shop removed a product's price: no order, no message, and
all he typed gone; the cart said «السلة فاضية» while the bar still counted 1. Pins, for a price removed,
a product hidden, sold out, or fewer left than asked: the form comes back filled, names the product and
why, and orders the rest in one press; the cart lists it as not available, with a way to take it out;
the cart's number is the same on every page. What he typed is still there after a visit to the cart: it
is kept in his own browser only, never on the server, and wiped once he has ordered. A shop that closed
meanwhile says so, to the visitor holding a cart there only.

Runs against MIZAN_SIMPLE_DB, or DATABASE_URL when it names a database (CI's migrated one); it creates
one workspace with a random slug and deletes it at the end.
"""
import json
import os
import re
import sys
import unittest
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

import httpx

_DEFAULT = os.environ.get('DATABASE_URL', '')
DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '') or ('' if 'unused' in _DEFAULT else _DEFAULT)

THEME = {'header': {'brand': 'متجر', 'links': [{'label': 'السلة', 'href': '/cart'}]}, 'storefront': {'version': 1}}
TYPED = {'name': 'منى أحمد', 'phone': '01012345678', 'address': 'شارع الجيش، السويس', 'notes': 'اتصل قبلها'}
MOUSE, CABLE, BAG = 'ماوس لوجيتك B100', 'كابل شاحن', 'شنطة لابتوب'


def tree(*types):
    return {'id': 'n_r000', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
        {'id': 'n_cols01', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
            {'id': 'n_col001', 'type': 'column', 'settings': {}, 'content': {}, 'children': [
                {'id': 'n_' + t.replace('_', ''), 'type': t, 'settings': {}, 'content': {}, 'children': []} for t in types]}]}]}


class Shop(unittest.IsolatedAsyncioTestCase):
    """A shop of three products with a home, a cart and a checkout page."""
    PAGES = (('home', ()), ('cart', ('cart',)), ('checkout', ('checkout',)))

    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.activities.general.modules.inventory.models.product import Product
        from app.activities.general.modules.inventory.models.stock_balance import StockBalance
        from app.activities.general.modules.inventory.models.warehouse import Warehouse
        from app.activities.general.modules.inventory.models.warehouse_product_status import WarehouseProductStatus
        from app.core.config import settings
        from app.db import base
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant
        from main import app
        from website_api import ratelimit
        from website_api.routers import public_cart, public_pages

        install_tenancy_events()
        self.t, self.slug = uuid.uuid4(), f'chk-{uuid.uuid4().hex[:8]}'
        self.host = f'{self.slug}-c.example'
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        for p in (patch.object(settings, 'PUBLIC_SITE_HOST', '{slug}-c.example'),
                  patch.object(public_pages, '_page_rate_ok', new=AsyncMock(return_value=True)),
                  patch.object(ratelimit, 'allow', new=AsyncMock(return_value=True)),
                  patch.object(base, 'AsyncSessionLocal', self.sm)):
            p.start()
            self.addCleanup(p.stop)

        async def session():
            async with self.sm() as s:
                yield s

        self.app, self.cookie_name = app, public_cart._CART_COOKIE
        app.dependency_overrides[base.get_db] = session
        self.addCleanup(app.dependency_overrides.clear)
        self.p = {name: uuid.uuid4() for name in (MOUSE, CABLE, BAG)}
        async with self.sm() as s:
            s.add(Tenant(id=self.t, name='متجر', slug=self.slug, active_modules=['inventory', 'storefront', 'website']))
            await s.flush()
            shop = Warehouse(id=uuid.uuid4(), tenant_id=self.t, code='W1', name='المحل')
            s.add_all([shop, *(Product(id=pid, tenant_id=self.t, name=name, retail_price=100, stock_status='tracked')
                               for name, pid in self.p.items())])
            await s.flush()
            for pid in self.p.values():
                s.add_all([StockBalance(tenant_id=self.t, product_id=pid, warehouse_id=shop.id, qty=5),
                           WarehouseProductStatus(tenant_id=self.t, product_id=pid, warehouse_id=shop.id, status='tracked')])
            await s.commit()
        await self.publish(self.p.values())
        for page, blocks in self.PAGES:
            await self.sql("INSERT INTO site_pages (id, tenant_id, slug, titles, status, published_tree, is_home)"
                           " VALUES (:id, :t, :s, CAST(:ti AS jsonb), 'published', CAST(:tr AS jsonb), :h)",
                           id=uuid.uuid4(), s=page, ti=json.dumps({'ar': page, 'en': page}), tr=json.dumps(tree(*blocks)),
                           h=page == 'home')
            await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                           " VALUES (:t, :h, :s, :p, true, true, CAST(:th AS jsonb))",
                           h=self.host, s=self.slug, p=page, th=json.dumps(THEME))

    async def asyncTearDown(self):
        for table in ('site_carts', 'site_activation', 'site_pages'):
            await self.sql(f'DELETE FROM {table} WHERE tenant_id = :t')
        await self.sql("DELETE FROM tenants WHERE id = :t")
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            res = await conn.execute(text(statement), {'t': self.t, **params} if ':t' in statement else params)
            return res.all() if res.returns_rows else res

    async def publish(self, products):
        from app.activities.general.modules.inventory.storefront import cards, provider

        ids = [str(x) for x in products]
        for key, value in ((provider.SETTING_KEY, {'schema': provider.SCHEMA, 'products': ids, 'categories': []}),
                           (cards.SETTING_KEY, {'schema': cards.SCHEMA_V4, 'products': ids, 'show_price': True,
                                                'show_image': False, 'currency': 'EGP', 'show_description': False})):
            await self.sql("DELETE FROM store_settings WHERE tenant_id = :t AND key = :k", k=key)
            await self.sql("INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :k, :v)", k=key, v=json.dumps(value))

    def client(self):
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url=f'https://{self.host}')

    async def fill(self, c, **quantities):
        for name, qty in quantities.items():
            res = await c.post(f'/cart/{self.slug}/cart/set', data={
                'product': str(self.p[{'mouse': MOUSE, 'cable': CABLE, 'bag': BAG}[name]]), 'qty': str(qty)})
            self.assertEqual(res.status_code, 303)

    async def send(self, c, **more):
        """Press «تأكيد الطلب» and open the page it lands on."""
        res = await c.post(f'/cart/{self.slug}/checkout/checkout?lang=ar', data={**TYPED, **more})
        self.assertEqual(res.status_code, 303, res.text)
        where = res.headers['location']
        # Nothing he typed is on the server, on his cart or anywhere near it.
        for (row,) in await self.sql("SELECT to_jsonb(c)::text FROM site_carts c WHERE tenant_id = :t"):
            for value in TYPED.values():
                self.assertNotIn(value, row)
        return where, (await c.get(where, follow_redirects=True)).text

    def assert_filled(self, html):
        for value in TYPED.values():
            self.assertIn(value, html)

    async def orders(self):
        return await self.sql("SELECT o.total_amount, (SELECT array_agg(i.product_name ORDER BY i.product_name)"
                              " FROM storefront_order_items i WHERE i.order_id = o.id) FROM storefront_orders o"
                              " WHERE o.tenant_id = :t")

    async def numbers(self, c):
        """The cart's number on the home, cart and checkout pages."""
        return [re.findall(r'mz-header-icon-count">([^<]+)<', (await c.get(path)).text) for path in ('/', '/cart', '/checkout')]


@unittest.skipUnless(DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class CheckoutRefusedTests(Shop):
    async def test_whatever_the_product_lost_the_form_says_so_and_orders_the_rest(self):
        mouse = self.p[MOUSE]
        for why, lose, back in (
                ('من غير سعر دلوقتي', "UPDATE products SET retail_price = 0 WHERE id = :p",
                 "UPDATE products SET retail_price = 100 WHERE id = :p"),
                ('خلص من عندنا', "UPDATE stock_balances SET qty = 0 WHERE product_id = :p",
                 "UPDATE stock_balances SET qty = 5 WHERE product_id = :p"),
                ('مبقاش معروض في المتجر', "UPDATE products SET is_active = false WHERE id = :p",
                 "UPDATE products SET is_active = true WHERE id = :p")):
            with self.subTest(why=why):
                async with self.client() as c:
                    await self.fill(c, mouse=2, cable=1)
                    await self.sql(lose, p=mouse)
                    before = len(await self.orders())
                    where, html = await self.send(c)
                    self.assertIn('cart_error=checkout_items', where)
                    self.assertEqual(len(await self.orders()), before)
                    self.assert_filled(html)
                    self.assertIn(f'<li><b dir="auto">{MOUSE}</b>{why}</li>', html)
                    self.assertIn(f'form="mz-co-n_checkout" name="without" formnovalidate value="{mouse}">كمّل الطلب من غيره</button>', html)
                    # The summary counts what the press above orders, never what can't be.
                    summary = html.split('<aside class="mz-co-sum"')[1].split('</aside>')[0]
                    self.assertIn(CABLE, summary)
                    self.assertNotIn(MOUSE, summary)
                    # To the cart and back: what he typed waits.
                    cart = await c.get('/cart')
                    self.assertNotIn('mizan_checkout', cart.request.headers['cookie'])  # the checkout page's only
                    cart = cart.text
                    self.assertIn(MOUSE, cart)
                    self.assertIn(why, cart)
                    self.assertNotIn('السلة فاضية', cart)
                    self.assert_filled((await c.get('/checkout')).text)
                    self.assertEqual(await self.numbers(c), [['3']] * 3)
                    where, html = await self.send(c, without=str(mouse))
                    self.assertIn('ordered=', where)
                    # Ordered: wiped from his browser, so the next checkout starts empty.
                    self.assertNotIn('mizan_checkout', c.cookies)
                    self.assertNotIn(TYPED['address'], (await c.get('/checkout')).text)
                    self.assertIn([CABLE], [names for _, names in await self.orders()])
                    self.assertEqual(len(await self.orders()), before + 1)
                    await self.sql(back, p=mouse)

    async def test_fewer_than_he_asked_for_are_counted_and_one_press_orders_them(self):
        mouse = self.p[MOUSE]
        async with self.client() as c:
            await self.fill(c, mouse=4, cable=1)
            await self.sql("UPDATE stock_balances SET qty = 3 WHERE product_id = :p", p=mouse)
            where, html = await self.send(c)
            self.assertIn('cart_error=checkout_items', where)
            self.assertIn('الطلب ما اتبعتش. المتاح أقل من اللي طلبته:', html)
            self.assertIn(f'<li><b dir="auto">{MOUSE}</b>طلبت 4، والمتاح 3 بس</li>', html)
            self.assertIn(f'name="left" formnovalidate value="{mouse}:3">كمّل الطلب بالمتاح (3)</button>', html)
            self.assertIn(f'name="without" formnovalidate value="{mouse}">كمّل الطلب من غيره</button>', html)
            self.assertIn('طلبت 4، والمتاح 3 بس', (await c.get('/cart')).text)
            # The summary counts what the first button orders.
            summary = html.split('<aside class="mz-co-sum"')[1].split('</aside>')[0]
            self.assertIn('<small>×&nbsp;3</small>', summary)
            self.assertIn('400', summary)
            # One was sold meanwhile: it is said again, and never more than there is is ordered.
            await self.sql("UPDATE stock_balances SET qty = 2 WHERE product_id = :p", p=mouse)
            where, html = await self.send(c, left=f'{mouse}:3')
            self.assertIn('cart_error=checkout_items', where)
            self.assertIn('طلبت 3، والمتاح 2 بس', html)
            self.assertEqual(await self.orders(), [])
            where, _ = await self.send(c, left=f'{mouse}:2')
            self.assertIn('ordered=', where)
            self.assertEqual(await self.sql("SELECT i.product_name, i.quantity::int FROM storefront_order_items i JOIN storefront_orders o"
                                            " ON o.id = i.order_id WHERE o.tenant_id = :t ORDER BY i.quantity"),
                             [(CABLE, 1), (MOUSE, 2)])

    async def test_a_pharmacys_expired_packs_are_not_stock(self):
        """The site said «متوفر» of a drug that had only expired packs left, and took the order."""
        from app.activities.general.modules.inventory.storefront.stock import availability_for
        from app.platform.tenancy import clock
        from app.platform.tenancy.context import bind_tenant, current_tenant_id

        mouse, today = self.p[MOUSE], clock.today()
        lot = ("INSERT INTO batches_lots (id, tenant_id, product_id, warehouse_id, batch_number, expiry_date, qty)"
               " SELECT :i, :t, :p, w.id, :b, :e, :q FROM warehouses w WHERE w.tenant_id = :t AND w.code = :w")

        async def state():
            async with self.sm() as s:
                await bind_tenant(s, self.t)
                row = SimpleNamespace(id=mouse, stock_status='tracked', allow_backorder=False)
                out = (await availability_for(s, self.t, [row]))[mouse]
            current_tenant_id.set(None)
            return out

        await self.sql("UPDATE tenants SET sector = 'pharmacy' WHERE id = :t")
        await self.sql("INSERT INTO warehouses (id, tenant_id, code, name, is_active) VALUES (:i, :t, 'W2', 'فرع ما جردش', true)", i=uuid.uuid4())
        await self.sql(lot, i=uuid.uuid4(), p=mouse, b='GOOD', e=today, q=5, w='W1')
        await self.sql(lot, i=uuid.uuid4(), p=mouse, b='OLD', e=today - timedelta(days=1), q=9, w='W2')  # not in the site's number, nor off it
        async with self.client() as c:
            await self.fill(c, mouse=4, cable=1)
            self.assertEqual(await state(), 'in_stock')
            await self.sql("UPDATE batches_lots SET qty = 2 WHERE product_id = :p AND batch_number = 'GOOD'", p=mouse)
            await self.sql(lot, i=uuid.uuid4(), p=mouse, b='OLD', e=today - timedelta(days=1), q=3, w='W1')
            where, html = await self.send(c)
            self.assertIn('cart_error=checkout_items', where)
            self.assertIn('طلبت 4، والمتاح 2 بس', html)
            res = await c.post(f'/cart/{self.slug}/cart/set', data={'product': str(mouse), 'qty': '3'})
            self.assertIn('cart_error=cart_stock', res.headers['location'])
            where, _ = await self.send(c, left=f'{mouse}:2')
            self.assertIn('ordered=', where)
            await self.sql("UPDATE batches_lots SET expiry_date = :e WHERE product_id = :p", e=today - timedelta(days=1), p=mouse)
            self.assertEqual(await state(), 'out_of_stock')

    async def test_a_quantity_never_goes_up_by_the_button(self):
        async with self.client() as c:
            await self.fill(c, mouse=1)
            where, _ = await self.send(c, left=f'{self.p[MOUSE]}:5')
            self.assertIn('ordered=', where)
            self.assertEqual([int(q) for q, in await self.sql(
                "SELECT i.quantity FROM storefront_order_items i JOIN storefront_orders o ON o.id = i.order_id WHERE o.tenant_id = :t")], [1])
            res = await c.post(f'/cart/{self.slug}/checkout/checkout?lang=ar', data={**TYPED, 'left': 'x:1'})
            self.assertEqual(res.status_code, 400)

    async def test_a_cart_with_nothing_left_to_sell_lists_it_and_lets_it_go(self):
        async with self.client() as c:
            await self.fill(c, mouse=1)
            await self.publish([self.p[CABLE]])   # hidden from the site
            where, html = await self.send(c)
            self.assertNotIn('تأكيد الطلب', html)   # nothing to order: no form, no button
            self.assertNotIn('name="phone"', html)
            self.assertIn('مفيش حاجة تانية في السلة تتطلب.', html)
            self.assertNotIn('name="without"', html)
            cart = (await c.get('/cart')).text
            self.assertIn(MOUSE, cart)
            self.assertNotIn('mz-cart-checkout"', cart)
            self.assertNotIn('mz-cart-totalrow"', cart)
            self.assertEqual(await self.numbers(c), [['1']] * 3)
            await self.fill(c, cable=1)                # something to order again: what he typed is still there
            self.assert_filled((await c.get('/checkout')).text)
            await self.fill(c, mouse=0, cable=0)
            self.assertIn('السلة فاضية', (await c.get('/cart')).text)
            self.assertEqual(await self.numbers(c), [[]] * 3)
            where, html = await self.send(c)
            self.assertIn('السلة فاضية', html)

    async def test_it_is_said_before_he_types_and_one_press_takes_it_out(self):
        async with self.client() as c:
            await self.fill(c, mouse=1, cable=1)
            await self.sql("UPDATE products SET retail_price = 0 WHERE id = :p", p=self.p[MOUSE])
            html = (await c.get('/checkout')).text
            self.assertIn('فيه حاجة في سلتك مش متاحة دلوقتي:', html)
            res = await c.post(f'/cart/{self.slug}/checkout/checkout?lang=ar', data={
                'name': '', 'phone': '', 'address': '', 'notes': '', 'without': str(self.p[MOUSE])})
            self.assertNotIn('cart_error', res.headers['location'])
            html = (await c.get('/checkout')).text
            self.assertNotIn(MOUSE, html)
            self.assertNotIn('role="alert"', html)
            self.assertEqual(await self.orders(), [])

    async def test_another_refusal_after_going_on_without_it_does_not_bring_it_back(self):
        async with self.client() as c:
            await self.fill(c, mouse=1, cable=1)
            await self.sql("UPDATE products SET retail_price = 0 WHERE id = :p", p=self.p[MOUSE])
            where, html = await self.send(c, without=str(self.p[MOUSE]), phone='12')
            self.assertIn('cart_error=phone', where)
            self.assertNotIn(MOUSE, html)
            self.assertIn('منى أحمد', html)
            self.assertIn('ordered=', (await self.send(c))[0])

    async def test_a_quantity_the_cart_refuses_is_explained(self):
        async with self.client() as c:
            await self.fill(c, mouse=2)
            res = await c.post(f'/cart/{self.slug}/cart/set', data={'product': str(self.p[MOUSE]), 'qty': '9'})
            html = (await c.get(res.headers['location'], follow_redirects=True)).text
            self.assertIn('أكتر من المتاح', html)
            self.assertIn('value="2"', html)

    async def test_a_long_arabic_address_is_taken(self):
        async with self.client() as c:
            await self.fill(c, cable=1)
            self.assertIn('ordered=', (await self.send(c, address='ش' * 1000, notes='م' * 1000))[0])

    async def test_a_shop_that_closed_meanwhile_says_so_to_the_visitor_holding_a_cart(self):
        for off in ("page_path = 'checkout'", 'TRUE'):
            with self.subTest(off=off):
                async with self.client() as c, self.client() as stranger:
                    await self.fill(c, cable=1)
                    await self.sql(f"UPDATE site_activation SET enabled = false WHERE tenant_id = :t AND {off}")
                    url = f'/cart/{self.slug}/checkout/checkout?lang=ar'
                    res = await c.post(url, data=TYPED)
                    self.assertEqual(res.status_code, 503)
                    self.assertIn('المحل مش بياخد طلبات دلوقتي', res.text)
                    self.assertEqual((await stranger.post(url, data=TYPED)).status_code, 404)
                    await self.sql("UPDATE site_activation SET enabled = true WHERE tenant_id = :t")
                    self.assert_filled((await c.get('/checkout')).text)

    async def test_an_old_address_split_by_a_shadda_leads_to_the_whole_word(self):
        await self.sql("UPDATE products SET name = 'كابل اتعدّش' WHERE id = :p", p=self.p[CABLE])
        await self.sql("INSERT INTO site_pages (id, tenant_id, slug, titles, status, published_tree, is_home)"
                       " VALUES (:id, :t, 'product', '{\"ar\": \"منتج\"}', 'published', CAST(:tr AS jsonb), false)",
                       id=uuid.uuid4(), tr=json.dumps(tree('product_detail')))
        await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                       " VALUES (:t, :h, :s, 'product', true, true, '{}')", h=self.host, s=self.slug)
        from urllib.parse import unquote
        async with self.client() as c:
            self.assertEqual((await c.get('/product/كابل-اتعدش')).status_code, 200)
            res = await c.get('/product/كابل-اتعد-ش')
            self.assertEqual(res.status_code, 301)
            self.assertTrue(unquote(res.headers['location']).endswith('/product/كابل-اتعدش'))


if __name__ == '__main__':
    unittest.main()
