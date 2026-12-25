"""Two shops' order confirmation and visitor orders stay in their shop without row-level security.

Each workspace numbers its own orders, so two shops' first orders carry the same code. The
confirmation looked its order up by that code alone, and a visitor's sign-in claimed and listed past
orders by phone alone: on a server table without RLS (a production boot made many), shop B's visitor
was shown shop A's order and a sign-in at shop A took shop B's. Each read or claim here runs with the
shop bound (mizan_app), as the routes run it, in a transaction with RLS off on the order and cart
tables, rolled back at the end.

Runs on DATABASE_URL (CI's Unit tests job: the migrated inventory_db) or MIZAN_SIMPLE_DB, and is
skipped without a database. It creates two workspaces and deletes them.
"""
import os
import secrets
import sys
import types
import unittest
import uuid
from pathlib import Path

DB_URL = os.environ.get('MIZAN_SIMPLE_DB') or os.environ.get('DATABASE_URL', '')
if '/unused' in DB_URL:
    DB_URL = ''
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

CODE = 'WEB-000001'


@unittest.skipUnless(DB_URL, 'needs a migrated Postgres (DATABASE_URL or MIZAN_SIMPLE_DB)')
class TwoShopsWithoutRlsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.models.registry import load_all_models
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant
        from website_api.routers.public_cart import _token_hash

        load_all_models()
        install_tenancy_events()
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.phone = f'010{uuid.uuid4().int % 10**8:08d}'  # its own, so no other test's order matches
        self.e164 = '+20' + self.phone[1:]
        self.shops = []
        async with self.sm() as s:
            for total in ('111.00', '222.00'):
                tid, order = uuid.uuid4(), uuid.uuid4()
                s.add(Tenant(id=tid, name=f'Shop {total}', slug='filters-' + uuid.uuid4().hex[:8]))
                await s.flush()
                shop = types.SimpleNamespace(tid=tid, total=total, cookie=secrets.token_urlsafe(32), token=secrets.token_hex(16))
                # The checkout's rows (public_cart.cart_checkout), written here directly.
                await s.execute(text(
                    "INSERT INTO storefront_orders (id, tenant_id, order_number, access_token, customer_name,"
                    " customer_phone, delivery_type, status, payment_method, payment_status, subtotal, delivery_fee,"
                    " discount_amount, total_amount) VALUES (:id, :t, :n, :tok, 'Visitor', :ph, 'delivery', 'pending',"
                    " 'cod', 'unpaid', :v, 0, 0, :v)"),
                    {'id': order, 't': tid, 'n': CODE, 'tok': shop.token, 'ph': self.phone, 'v': total})
                await s.execute(text(
                    "INSERT INTO storefront_order_items (id, tenant_id, order_id, product_name, unit_price, quantity,"
                    " total_price) VALUES (gen_random_uuid(), :t, :o, 'Mouse', :v, 1, :v)"),
                    {'t': tid, 'o': order, 'v': total})
                await s.execute(text(
                    "INSERT INTO site_carts (id, tenant_id, token_hash, status, order_number, items)"
                    " VALUES (gen_random_uuid(), :t, :h, 'converted', :n, CAST('[]' AS jsonb))"),
                    {'t': tid, 'h': _token_hash(shop.cookie), 'n': CODE})
                self.shops.append(shop)
            await s.commit()

    async def asyncTearDown(self):
        from sqlalchemy import text

        ids = [shop.tid for shop in self.shops]
        async with self.engine.begin() as conn:
            for table in ('storefront_order_items', 'storefront_orders', 'site_carts', 'site_customers'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = ANY(:t)'), {'t': ids})
            await conn.execute(text('DELETE FROM tenants WHERE id = ANY(:t)'), {'t': ids})
        await self.engine.dispose()

    async def _without_rls(self):
        from sqlalchemy import text

        db = self.sm()
        for table in ('storefront_orders', 'storefront_order_items', 'site_carts'):
            await db.execute(text(f'ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY'))
            await db.execute(text(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY'))
        return db

    async def test_the_confirmation_shows_the_bound_shops_order(self):
        from app.platform.tenancy.context import bind_tenant, current_tenant_id
        from website_api.routers import public_pages as pp

        b = self.shops[1]
        for cookie, token in ((b.cookie, None), (None, b.token)):  # by the cart's cookie, by the address's token
            db = await self._without_rls()
            try:
                await bind_tenant(db, b.tid)
                shown = await pp._order_confirmation(db, cookie, CODE, 'en', token)
            finally:
                current_tenant_id.set(None)
                await db.rollback()
                await db.close()
            self.assertIsNotNone(shown, "shop B's own order was not found")
            self.assertIn('222', shown['total'], f"shop B's visitor was shown another shop's order: {shown}")

    async def test_a_sign_in_claims_and_lists_only_the_shops_own_orders(self):
        from sqlalchemy import text

        from app.platform.site.customer_orders import claim_orders, read_orders
        from app.platform.tenancy.context import bind_tenant, current_tenant_id

        a, b = self.shops
        customer = uuid.uuid4()
        async with self.engine.begin() as conn:
            await conn.execute(text("INSERT INTO site_customers (id, tenant_id, phone_e164) VALUES (:id, :t, :p)"),
                               {'id': customer, 't': a.tid, 'p': self.e164})
        db = await self._without_rls()
        try:
            await bind_tenant(db, a.tid)
            claimed = await claim_orders(db, customer, self.e164)
            listed = await read_orders(db, self.e164, customer)
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            owners = dict((await db.execute(text(
                'SELECT tenant_id, customer_id FROM storefront_orders WHERE tenant_id = ANY(:t)'),
                {'t': [a.tid, b.tid]})).all())
        finally:
            current_tenant_id.set(None)
            await db.rollback()
            await db.close()
        self.assertEqual(owners, {a.tid: customer, b.tid: None}, "a sign-in at shop A took shop B's order")
        self.assertEqual(claimed, 1)
        self.assertEqual([str(o['total_amount']) for o in listed], ['111.00'])


if __name__ == '__main__':
    unittest.main()
