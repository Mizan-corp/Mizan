"""A visitor deletes their own account, against a real, migrated Postgres, two shops.

Two shops hold an account on the same phone, each signed in with its own session. The visitor of
shop A deletes theirs from shop A's account page (POST /account/<slug>/<page>/delete, confirm=yes):
their account, sessions, codes, addresses and wishlist go, their order and cart stay unlinked, and
shop B's account is untouched. A session of shop B's posted to shop A's page deletes nothing: the
session lookup is by token alone, and the delete names shop A's workspace.

Runs on DATABASE_URL or MIZAN_SIMPLE_DB, and is skipped without a database.
"""
import hashlib
import os
import secrets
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
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from tests import test_public_accounts as accounts  # noqa: E402  (the module: its tests stay its own)

PHONE = '+201012345678'


@unittest.skipUnless(DB_URL, 'needs a migrated Postgres (DATABASE_URL or MIZAN_SIMPLE_DB)')
class VisitorDeletesTheirAccountTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.models.registry import load_all_models
        from app.platform.tenancy.models import Tenant
        from website_api.routers import public_pages as pp

        accounts.SessionTests.setUp(self)
        self._saved = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = accounts.HOST
        load_all_models()
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.shops = []
        async with self.sm() as s:
            for i in range(2):
                tid = uuid.uuid4()
                s.add(Tenant(id=tid, name=f'Delete {i}', slug='del-' + uuid.uuid4().hex[:8], active_modules=['website']))
                self.shops.append(types.SimpleNamespace(tid=tid, customer=uuid.uuid4(), token=secrets.token_urlsafe(32)))
            await s.commit()
        for shop in self.shops:
            p = {'t': shop.tid, 'c': shop.customer, 'p': PHONE}
            await self.sql("INSERT INTO site_customers (id, tenant_id, phone_e164) VALUES (:c, :t, :p)", **p)
            await self.sql("INSERT INTO site_customer_sessions (id, tenant_id, customer_id, token_hash, expires_at)"
                           " VALUES (gen_random_uuid(), :t, :c, :h, now() + interval '1 day')",
                           t=shop.tid, c=shop.customer, h=hashlib.sha256(shop.token.encode()).hexdigest())
            await self.sql("INSERT INTO site_customer_addresses (id, tenant_id, customer_id, recipient_name, phone_e164,"
                           " address_text) VALUES (gen_random_uuid(), :t, :c, 'منى', :p, 'شارع الجيش')", **p)
            await self.sql("INSERT INTO site_customer_codes (id, tenant_id, phone_e164, code_hash, code_salt, expires_at)"
                           " VALUES (gen_random_uuid(), :t, :p, 'h', 's', now() + interval '5 minutes')", t=shop.tid, p=PHONE)
            await self.sql("INSERT INTO site_carts (id, tenant_id, token_hash, items, status, customer_id)"
                           " VALUES (gen_random_uuid(), :t, :h, '[]', 'open', :c)",
                           t=shop.tid, c=shop.customer, h=uuid.uuid4().hex * 2)
            await self.sql(
                "INSERT INTO storefront_orders (id, tenant_id, order_number, customer_name, customer_phone,"
                " delivery_type, status, payment_method, payment_status, subtotal, delivery_fee, discount_amount,"
                " total_amount, customer_id) VALUES (gen_random_uuid(), :t, 'WEB-000001', 'منى', '01012345678',"
                " 'delivery', 'pending', 'cod', 'unpaid', 100, 0, 0, 100, :c)", t=shop.tid, c=shop.customer)

    async def asyncTearDown(self):
        from website_api.routers import public_pages as pp

        ids = [shop.tid for shop in self.shops]
        for table in ('storefront_orders', 'site_carts', 'site_customer_codes', 'site_customer_addresses',
                      'site_customer_sessions', 'site_customers', 'audit_log'):
            await self.sql(f'DELETE FROM {table} WHERE tenant_id = ANY(:t)', t=ids)
        await self.sql('DELETE FROM tenants WHERE id = ANY(:t)', t=ids)
        await self.engine.dispose()
        pp.settings.PUBLIC_SITE_HOST = self._saved
        accounts.SessionTests.tearDown(self)

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            res = await conn.execute(text(statement), params)
            return res.all() if res.returns_rows else res

    async def post(self, site, token):
        """POST confirm=yes to `site`'s account page with the session cookie `token`."""
        from website_api.routers import public_accounts as pa

        req = accounts.make_request(form=accounts.make_form([('confirm', 'yes'), ('website', '')]), cookies={'mizan_acct_site': token})
        row = types.SimpleNamespace(tid=site.tid, tstatus='active')
        async with self.sm() as db:
            with patch('website_api.routers.public_accounts._activation', AsyncMock(return_value=row)):
                return await pa.account_delete('site', 'account', req, db)

    async def held(self, shop) -> dict:
        out = {}
        for table in ('site_customers', 'site_customer_sessions', 'site_customer_addresses', 'site_customer_codes'):
            out[table] = (await self.sql(f'SELECT count(*) FROM {table} WHERE tenant_id = :t', t=shop.tid))[0][0]
        out['cart_linked'] = (await self.sql('SELECT customer_id IS NOT NULL FROM site_carts WHERE tenant_id = :t',
                                             t=shop.tid))[0][0]
        out['order'] = tuple((await self.sql('SELECT customer_name, customer_phone, customer_id IS NOT NULL'
                                             ' FROM storefront_orders WHERE tenant_id = :t', t=shop.tid))[0])
        return out

    KEPT = {'site_customers': 1, 'site_customer_sessions': 1, 'site_customer_addresses': 1,
            'site_customer_codes': 1, 'cart_linked': True, 'order': ('منى', '01012345678', True)}

    async def test_a_visitor_deletes_their_own_account_and_no_other_shops(self):
        a, b = self.shops
        # Shop B's session at shop A's page: nothing goes, at either shop.
        res = await self.post(a, b.token)
        self.assertIn('account=out', res.headers['location'])
        self.assertEqual(await self.held(a), self.KEPT)
        self.assertEqual(await self.held(b), self.KEPT)

        res = await self.post(a, a.token)
        self.assertIn('account=deleted', res.headers['location'])
        self.assertEqual(await self.held(a), {
            'site_customers': 0, 'site_customer_sessions': 0, 'site_customer_addresses': 0,
            'site_customer_codes': 0, 'cart_linked': False, 'order': ('منى', '01012345678', False)})
        self.assertEqual(await self.held(b), self.KEPT)
        # The session is gone: posting again finds nobody.
        res = await self.post(a, a.token)
        self.assertIn('account=out', res.headers['location'])


if __name__ == '__main__':
    unittest.main()
