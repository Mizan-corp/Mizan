"""Selling without stock and how long it takes (sf3 trial), against a real, migrated Postgres.

- The order's preparation time (stock.order_lead) over real SQL: a counted product with no
  balance takes its own days, a product whose stock is not counted is always sold on order, and
  a product whose days were never set makes the whole order's date unknown.
- «اسمح بالبيع لو مش متوفر لكل المنتجات» (simple.put_backorder): every active product at once,
  with the count it changed, optionally one preparation time; inactive products are left alone,
  days out of order are refused, and one audit row says how many changed.

Skipped unless MIZAN_SIMPLE_DB names a migrated database (`python manage.py db migrate`).
"""
import os
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_simple_product_switches_pg import DB_URL, LiveSwitchTests  # noqa: E402


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class LeadDaysTests(unittest.IsolatedAsyncioTestCase):
    # The same workspace as the switches test: products a, b, c, e active, d inactive.
    asyncSetUp = LiveSwitchTests.asyncSetUp
    asyncTearDown = LiveSwitchTests.asyncTearDown
    _app = LiveSwitchTests._app
    call = LiveSwitchTests.call

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            return (await conn.execute(text(statement), params)).all() if statement.lstrip().upper().startswith(
                'SELECT') else await conn.execute(text(statement), params)

    async def lead(self, lines):
        from app.activities.general.modules.inventory.storefront.stock import order_lead
        from app.platform.tenancy.context import current_tenant_id

        token = current_tenant_id.set(self.tid)
        try:
            async with self.sm() as s:
                return await order_lead(s, self.tid, lines)
        finally:
            current_tenant_id.reset(token)

    async def test_the_orders_preparation_time(self):
        await self.sql("UPDATE products SET stock_status = 'tracked', lead_days_min = 2, lead_days_max = 4 "
                       "WHERE id = :p", p=self.a)
        await self.sql("UPDATE products SET lead_days_min = 1, lead_days_max = 1 WHERE id = :p", p=self.e)
        # a is counted with nothing in stock: its own days. e is not counted: on order, its days.
        self.assertEqual(await self.lead([(str(self.a), 1)]), {'days_min': 2, 'days_max': 4})
        self.assertEqual(await self.lead([(str(self.e), 2)]), {'days_min': 1, 'days_max': 1})
        self.assertEqual(await self.lead([(str(self.a), 1), (str(self.e), 1)]), {'days_min': 2, 'days_max': 4})
        # b never said how long: the order's date is confirmed by phone.
        self.assertEqual(await self.lead([(str(self.a), 1), (str(self.b), 1)]), {'unknown': True})
        # Nothing, or nothing readable.
        self.assertIsNone(await self.lead([]))
        self.assertIsNone(await self.lead([('not-a-uuid', 1)]))
        # Another workspace's product is never read.
        self.assertIsNone(await self.lead([(str(uuid.uuid4()), 1)]))

    async def test_sell_without_stock_for_every_product_at_once(self):
        await self.sql("UPDATE products SET stock_status = 'tracked' WHERE id = :p", p=self.a)
        await self.sql("UPDATE products SET allow_backorder = true WHERE id = :p", p=self.b)
        with patch('app.core.config.settings.SIMPLE_STUDIO_WORKSPACES', self.slug):
            seen = await self.call('GET', '/backorder')
            self.assertEqual(seen.json(), {'products': 4, 'allowed': 1, 'tracked': 1, 'with_days': 0, 'lead_days': []})
            out = (await self.call('PUT', '/backorder', {})).json()
            self.assertEqual((out['changed'], out['allowed']), (3, 4))
            self.assertEqual((await self.call('PUT', '/backorder', {})).json()['changed'], 0)
            out = (await self.call('PUT', '/backorder', {'days_min': 2, 'days_max': 4})).json()
            self.assertEqual((out['changed'], out['with_days']), (4, 4))
            self.assertEqual((await self.call('PUT', '/backorder', {'days_max': 3})).json()['changed'], 4)
            refused = await self.call('PUT', '/backorder', {'days_min': 5, 'days_max': 2})
            self.assertEqual(refused.status_code, 422)
            self.assertEqual((await self.call('PUT', '/backorder', {'days_min': 91})).status_code, 422)
        rows = dict((r.id, (r.allow_backorder, r.lead_days_min, r.lead_days_max)) for r in await self.sql(
            "SELECT id, allow_backorder, lead_days_min, lead_days_max FROM products WHERE tenant_id = :t",
            t=self.tid))
        self.assertEqual(rows[self.a], (True, 3, 3))
        self.assertEqual(rows[self.d], (False, None, None))  # inactive: left alone
        audit = await self.sql("SELECT details FROM audit_log WHERE tenant_id = :t AND action_type = 'bulk_backorder'",
                               t=self.tid)
        self.assertEqual(len(audit), 4)

    async def test_the_card_reads_back_what_is_set(self):
        # sf6 trial: after a save the boxes went empty and the owner could not see that 5 differ.
        await self.sql("UPDATE products SET lead_days_min = 1, lead_days_max = 2 WHERE id IN (:a, :b)", a=self.a, b=self.b)
        await self.sql("UPDATE products SET lead_days_min = 1, lead_days_max = 3 WHERE id = :c", c=self.c)
        await self.sql("UPDATE products SET lead_days_min = 4, lead_days_max = 4 WHERE id = :d", d=self.d)  # inactive
        with patch('app.core.config.settings.SIMPLE_STUDIO_WORKSPACES', self.slug):
            seen = (await self.call('GET', '/backorder')).json()
        self.assertEqual(seen['lead_days'], [{'days_min': 1, 'days_max': 2, 'count': 2},
                                             {'days_min': 1, 'days_max': 3, 'count': 1}])
        self.assertEqual((seen['products'], seen['with_days']), (4, 3))

    async def test_it_needs_the_simple_studio(self):
        with patch('app.core.config.settings.SIMPLE_STUDIO_WORKSPACES', 'other'):
            self.assertEqual((await self.call('PUT', '/backorder', {})).status_code, 404)
        rows = await self.sql("SELECT count(*) FROM products WHERE tenant_id = :t AND allow_backorder", t=self.tid)
        self.assertEqual(rows[0][0], 0)


if __name__ == '__main__':
    unittest.main()
