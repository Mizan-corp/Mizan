"""Site carts are not kept forever (#521), against a real, migrated Postgres.

The nightly job `idempotency_cleanup` removes, in every workspace, an open cart 30 days after its
last change, or 90 days when a signed-in customer last changed it (app/platform/site/cart_retention.py).
A cart that became an order is never touched, however old. The cart's items live on its row, so
they go with it.

Skipped unless MIZAN_SIMPLE_DB names a migrated database (`python manage.py db migrate`).
"""
import os
import sys
import unittest
import uuid
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_simple_product_switches_pg import DB_URL  # noqa: E402


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class CartRetentionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.models.registry import load_all_models
        from app.platform.tenancy.models import Tenant

        load_all_models()
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.tids = [uuid.uuid4(), uuid.uuid4()]
        async with self.sm() as s:
            for i, t in enumerate(self.tids):
                s.add(Tenant(id=t, name=f'Carts {i}', slug=f'carts-{i}-{t.hex[:8]}', active_modules=['website']))
            await s.commit()
        self.customers = []
        for i, t in enumerate(self.tids):
            c = uuid.uuid4()
            await self.sql("INSERT INTO site_customers (id, tenant_id, phone_e164) VALUES (:c, :t, :p)",
                           c=c, t=t, p=f'+20100000000{i}')
            self.customers.append(c)

    async def asyncTearDown(self):
        await self.sql("DELETE FROM site_carts WHERE tenant_id = ANY(:t)", t=self.tids)
        await self.sql("DELETE FROM site_customers WHERE tenant_id = ANY(:t)", t=self.tids)
        await self.sql("DELETE FROM tenants WHERE id = ANY(:t)", t=self.tids)
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            res = await conn.execute(text(statement), params)
            return res.all() if res.returns_rows else res

    async def cart(self, tid, days_ago, customer=None, status='open', order=None) -> str:
        h = uuid.uuid4().hex + uuid.uuid4().hex
        await self.sql("INSERT INTO site_carts (id, tenant_id, token_hash, items, status, order_number, customer_id,"
                       " created_at, updated_at) VALUES (gen_random_uuid(), :t, :h, '[{\"p\": \"x\", \"q\": 1}]',"
                       " :s, :o, :c, now() - make_interval(days => :d + 1), now() - make_interval(days => :d))",
                       t=tid, h=h, s=status, o=order, c=customer, d=days_ago)
        return h

    async def kept(self, *hashes) -> set:
        rows = await self.sql("SELECT token_hash FROM site_carts WHERE token_hash = ANY(:h)", h=list(hashes))
        return {r.token_hash for r in rows}

    async def test_the_nightly_job_removes_old_carts_in_every_workspace_and_keeps_the_rest(self):
        from app.platform.automation_worker.runner import run_job

        a, b = self.tids
        ca, cb = self.customers
        gone = [await self.cart(a, 31), await self.cart(b, 45),                 # guests, past 30 days
                await self.cart(a, 91, customer=ca), await self.cart(b, 400, customer=cb)]  # customers, past 90
        stay = [await self.cart(a, 29), await self.cart(b, 0),                  # guests, recent
                await self.cart(a, 31, customer=ca), await self.cart(b, 89, customer=cb),   # customers, under 90
                # Carts that became orders: never touched, however old.
                await self.cart(a, 400, status='converted', order='ORD-2611-0001'),
                await self.cart(b, 400, status='converted', order='ORD-2611-0002')]
        async with self.sm() as s:
            out = await run_job("idempotency_cleanup", s)
        self.assertIn("سلة متروكة", str(out))
        self.assertEqual(await self.kept(*gone), set())
        self.assertEqual(await self.kept(*stay), set(stay))

    async def test_a_removed_customer_leaves_a_guests_cart(self):
        # The cart outlives the account only as a guest's: 30 days, not 90.
        from app.platform.site.cart_retention import purge_abandoned

        h = await self.cart(self.tids[0], 31, customer=self.customers[0])
        await self.sql("DELETE FROM site_customers WHERE id = :c", c=self.customers[0])
        self.assertEqual((await self.sql("SELECT customer_id FROM site_carts WHERE token_hash = :h", h=h))[0][0], None)
        async with self.sm() as s:
            self.assertGreaterEqual(await purge_abandoned(s), 1)
        self.assertEqual(await self.kept(h), set())
