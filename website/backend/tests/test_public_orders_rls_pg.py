"""Two shops' checkouts, confirmations and visitor sign-ins over a real, migrated Postgres (M0-03b).

storefront_orders and storefront_order_items are among the tables v164 turns row-level security on
for. Each workspace numbers its own orders, so two shops' first orders carry the same code. The
confirmation looks its order up by that code, and a visitor's sign-in claims past orders by phone:
both stay in their shop through RLS, as the routes bind the workspace and so run as mizan_app, and
since #517 through their own tenant_id filter as well. With RLS turned off on storefront_orders in a
rolled-back transaction (a server before v164, or after the break-glass revert), the claim still
takes nothing from the other shop; before #517 it took the other shop's order.

Everything is the routes' real code against the database; only the storefront's product reader and
stock rule are stubbed. Runs on DATABASE_URL (CI's Unit tests job: the migrated inventory_db) or
MIZAN_SIMPLE_DB, and is skipped without a database. It creates two workspaces and deletes them.
"""
import os
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

DB_URL = os.environ.get('MIZAN_SIMPLE_DB') or os.environ.get('DATABASE_URL', '')
if '/unused' in DB_URL:
    DB_URL = ''
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

HOST = 'orders-rls-pg.example'
_CARDS = 'app.activities.general.modules.inventory.storefront.cards.read_route_item'
_STOCK = 'app.activities.general.modules.inventory.storefront.stock.stock_state'


class Form(dict):
    def multi_items(self):
        return list(self.items())


def post(fields: dict, ip: str, cookies: dict | None = None):
    async def form():
        return Form(fields)

    async def stream():
        return
        yield

    return types.SimpleNamespace(headers={'host': HOST, 'origin': f'https://{HOST}'},
                                 client=types.SimpleNamespace(host=ip), query_params={},
                                 form=form, stream=stream, cookies=cookies or {})


@unittest.skipUnless(DB_URL, 'needs a migrated Postgres (DATABASE_URL or MIZAN_SIMPLE_DB)')
class TwoShopsOrdersTests(unittest.IsolatedAsyncioTestCase):
    drives_messages = True

    async def asyncSetUp(self):
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.core.config import settings
        from app.models.registry import load_all_models
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant

        load_all_models()
        install_tenancy_events()
        self._saved_host = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = HOST
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.phone = f'010{uuid.uuid4().int % 10**8:08d}'  # its own, so no other test's order matches
        self.e164 = '+20' + self.phone[1:]
        self.shops = []
        async with self.sm() as s:
            for price in ('111.00', '222.00'):
                tid, slug = uuid.uuid4(), 'orders-' + uuid.uuid4().hex[:8]
                s.add(Tenant(id=tid, name=f'Shop {price}', slug=slug, active_modules=['inventory', 'website']))
                await s.flush()
                for page in ('account', 'shop'):
                    await s.execute(text(
                        "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data)"
                        " VALUES (:t, :h, :s, :p, true, true)"), {'t': tid, 'h': HOST, 's': slug, 'p': page})
                product = uuid.uuid4()
                await s.execute(text(
                    "INSERT INTO products (id, tenant_id, name, unit, retail_price, wholesale_price, cost_price, is_active)"
                    " VALUES (:id, :t, 'Mouse', 'pc', :p, :p, 0, true)"), {'id': product, 't': tid, 'p': price})
                self.shops.append(types.SimpleNamespace(tid=tid, slug=slug, price=price, product=str(product),
                                                        ip=f'203.0.113.{uuid.uuid4().int % 250 + 1}'))
            await s.commit()

    async def asyncTearDown(self):
        from sqlalchemy import text

        from app.core.config import settings

        settings.PUBLIC_SITE_HOST = self._saved_host
        ids = [shop.tid for shop in self.shops]
        async with self.engine.begin() as conn:
            for table in ('storefront_order_items', 'storefront_orders', 'site_customer_sessions', 'site_customers',
                          'site_customer_codes', 'site_carts', 'site_activation', 'products'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = ANY(:t)'), {'t': ids})
            await conn.execute(text('DELETE FROM tenants WHERE id = ANY(:t)'), {'t': ids})
        await self.engine.dispose()

    async def rows(self, sql: str, **params):
        from sqlalchemy import text

        async with self.engine.connect() as conn:  # the login role, unbound: every workspace's rows
            return (await conn.execute(text(sql), params)).all()

    async def order(self, shop, **more) -> tuple[str, str, str]:
        """The visitor adds a product and checks out: (cart cookie, order code, order token)."""
        from website_api.routers import public_cart as pc

        product = shop.product
        card = {'name': 'Mouse', 'price': {'amount': shop.price, 'currency': 'EGP'}}
        with patch(_CARDS, new=AsyncMock(return_value=card)), patch(_STOCK, new=AsyncMock(return_value=(None, {}))):
            async with self.sm() as db:
                res = await pc.cart_add(shop.slug, 'shop', post({'product': product}, shop.ip), db)
            cookie = res.headers['set-cookie'].split(f'{pc._CART_COOKIE}=', 1)[1].split(';', 1)[0]
            async with self.sm() as db:
                res = await pc.cart_checkout(shop.slug, 'shop', post({'name': 'Visitor', 'phone': self.phone, **more}, shop.ip,
                                                                     {pc._CART_COOKIE: cookie}), db)
        query = dict(p.split('=', 1) for p in res.headers['location'].split('?', 1)[1].split('&'))
        return cookie, query['ordered'], query['t']

    async def sign_in(self, shop) -> None:
        from website_api.routers import public_accounts as pa

        async with self.sm() as db:
            await pa.account_code(shop.slug, 'account', post({'phone': self.phone}, shop.ip), db)
        [code] = await self.rows('SELECT code_plain FROM site_customer_codes WHERE tenant_id = :t', t=shop.tid)
        async with self.sm() as db:
            res = await pa.account_verify(shop.slug, 'account', post({'phone': self.phone, 'code': code.code_plain}, shop.ip),
                                          db)
        self.assertEqual(res.headers['location'].split('?')[1], 'account=ok')

    async def test_each_shop_confirms_and_claims_only_its_own_order(self):
        from app.platform.site.customer_orders import read_orders
        from app.platform.tenancy.context import bind_tenant, current_tenant_id
        from website_api.routers import public_pages as pp

        a, b = self.shops
        cookie_a, code_a, token_a = await self.order(a)
        cookie_b, code_b, token_b = await self.order(b)
        self.assertEqual(code_a, code_b, 'each shop numbers its own orders: the first ones share a code')
        placed = await self.rows('SELECT o.tenant_id, o.total_amount, i.total_price FROM storefront_orders o'
                                 ' JOIN storefront_order_items i ON i.order_id = o.id WHERE o.tenant_id = ANY(:t)',
                                 t=[a.tid, b.tid])
        self.assertEqual(sorted((r.tenant_id, str(r.total_amount), str(r.total_price)) for r in placed),
                         sorted([(a.tid, '111.00', '111.00'), (b.tid, '222.00', '222.00')]))

        # The confirmation, by the cart's cookie (no token check) and by the address's token alone.
        for shop, cookie, token in ((a, cookie_a, token_a), (b, cookie_b, token_b)):
            for by in ((cookie, None), (None, token)):
                async with self.sm() as db:
                    await bind_tenant(db, shop.tid)
                    shown = await pp._order_confirmation(db, by[0], code_a, 'en', by[1])
                current_tenant_id.set(None)
                self.assertIsNotNone(shown)
                self.assertIn(shop.price.split('.')[0], shown['total'])

        # Signing in at shop A claims A's order only; B's guest order keeps no customer.
        await self.sign_in(a)
        claimed = await self.rows('SELECT o.tenant_id, c.tenant_id AS customer_tenant FROM storefront_orders o'
                                  ' LEFT JOIN site_customers c ON c.id = o.customer_id WHERE o.tenant_id = ANY(:t)',
                                  t=[a.tid, b.tid])
        self.assertEqual(sorted((r.tenant_id, r.customer_tenant) for r in claimed),
                         sorted([(a.tid, a.tid), (b.tid, None)]))
        [customer] = await self.rows('SELECT id FROM site_customers WHERE tenant_id = :t', t=a.tid)
        async with self.sm() as db:
            await bind_tenant(db, a.tid)
            mine = await read_orders(db, self.e164, customer.id)
        current_tenant_id.set(None)
        self.assertEqual([str(o['total_amount']) for o in mine], ['111.00'])

    async def test_the_customers_answer_about_messages_is_kept_with_their_order(self):
        """Yes or no at the checkout, for that shop only; a form without the question, or one left
        blank, writes nothing; and an answer that can't be kept never costs the order."""
        from app.platform.messaging import consent
        from app.platform.tenancy.context import bind_tenant, current_tenant_id

        a, b = self.shops

        async def said(shop):
            async with self.sm() as db:
                await bind_tenant(db, shop.tid)
                last = (await consent.of(db, [self.phone])).get(self.phone)
            current_tenant_id.set(None)
            return last and last['agreed']

        await self.order(a)
        self.assertIsNone(await said(a))
        await self.order(a, updates='yes')
        self.assertEqual((await said(a), await said(b)), (True, None))
        await self.order(a, updates='no')
        self.assertIs(await said(a), False)
        kept = await self.rows('SELECT c.phone, c.agreed, c.source, c.record, o.order_number, c.user_name FROM message_consents c'
                               ' JOIN storefront_orders o ON o.id = c.record_id WHERE c.tenant_id = :t ORDER BY c.created_at', t=a.tid)
        self.assertEqual([(r.phone, r.agreed, r.source, r.record, r.user_name) for r in kept],
                         [(self.e164, True, 'checkout', 'website_order', None), (self.e164, False, 'checkout', 'website_order', None)])

        with (patch.object(consent, 'record', side_effect=RuntimeError(f'no room for {self.e164}')),
              self.assertLogs('mizan.site.checkout', 'ERROR') as log):
            _, code, _ = await self.order(b, updates='yes')
        self.assertTrue(await self.rows('SELECT 1 FROM storefront_orders WHERE tenant_id = :t AND order_number = :n', t=b.tid, n=code))
        self.assertNotIn(self.phone[1:], ' '.join(log.output))

    async def test_a_new_order_waits_to_be_answered_unless_the_customer_said_no(self):
        """The queue holds «وصلنا الطلب» for the shop, and an order never depends on it."""
        from app.platform.messaging import queue

        a, b = self.shops

        async def waiting(shop):
            return [(r.message, r.status, r.order_number) for r in await self.rows(
                'SELECT m.message, m.status, o.order_number FROM customer_messages m JOIN storefront_orders o ON o.id = m.record_id'
                ' WHERE m.tenant_id = :t', t=shop.tid)]

        _, first, _ = await self.order(a)
        self.assertEqual((await waiting(a), await waiting(b)), ([('order.received', 'waiting', first)], []))
        await self.order(a, updates='no')
        self.assertEqual(len(await waiting(a)), 1)

        with (patch.object(queue, '_offer', side_effect=RuntimeError(f'no room for {self.e164}')),
              self.assertLogs('mizan.messaging', 'WARNING') as log):
            _, code, _ = await self.order(b, updates='yes')
        self.assertTrue(await self.rows('SELECT 1 FROM storefront_orders WHERE tenant_id = :t AND order_number = :n', t=b.tid, n=code))
        self.assertNotIn(self.phone[1:], ' '.join(log.output))

    async def test_without_rls_the_claim_still_keeps_to_its_shop(self):
        """storefront_orders without RLS (rolled back), as a server that lacks it: #517's filter holds."""
        from sqlalchemy import text

        from app.platform.site.customer_orders import claim_orders
        from app.platform.tenancy.context import bind_tenant, current_tenant_id

        a, b = self.shops
        await self.order(a)
        await self.order(b)
        await self.sign_in(a)  # claims A's order
        [customer] = await self.rows('SELECT id FROM site_customers WHERE tenant_id = :t', t=a.tid)
        for rls in (True, False):
            async with self.sm() as db:
                if not rls:
                    await db.execute(text('ALTER TABLE storefront_orders NO FORCE ROW LEVEL SECURITY'))
                    await db.execute(text('ALTER TABLE storefront_orders DISABLE ROW LEVEL SECURITY'))
                await bind_tenant(db, a.tid)
                taken = await claim_orders(db, customer.id, self.e164)
                b_owner = await db.scalar(text('SELECT customer_id FROM storefront_orders WHERE tenant_id = :t'),
                                          {'t': b.tid})
                await db.rollback()
            current_tenant_id.set(None)
            self.assertEqual((taken, b_owner), (0, None))

if __name__ == '__main__':
    unittest.main()
