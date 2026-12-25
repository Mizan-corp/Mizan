"""A visitor's sign-in code and add-to-cart over a real, migrated Postgres (M0-03).

Both routes write in raw SQL (site_customer_codes, site_customers, site_customer_sessions,
site_carts) and leave id, tenant_id and other columns to the database's defaults. A database whose
tables came from the models (a new install, a local stack, CI: the models' tables first, then the
migrations) had none of those defaults until v162, so both writes failed there with a NOT NULL
violation, a 500 to the visitor (found by E1-A). Everything here is the routes' real code against
the database; only the storefront's product reader and stock rule are stubbed for the cart.

Runs on DATABASE_URL (CI's Unit tests job: the migrated inventory_db) or MIZAN_SIMPLE_DB, and is
skipped without a database. It creates one workspace and deletes it at the end.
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

HOST = 'visitor-pg.example'
PHONE = '01012345678'
_CARDS = 'app.activities.general.modules.inventory.storefront.cards.read_route_item'
_STOCK = 'app.activities.general.modules.inventory.storefront.stock.stock_state'


class Form(dict):
    def multi_items(self):
        return list(self.items())


def post(fields: dict, ip: str):
    async def form():
        return Form(fields)

    async def stream():
        return
        yield

    return types.SimpleNamespace(headers={'host': HOST, 'origin': f'https://{HOST}'},
                                 client=types.SimpleNamespace(host=ip), query_params={},
                                 form=form, stream=stream, cookies={})


@unittest.skipUnless(DB_URL, 'needs a migrated Postgres (DATABASE_URL or MIZAN_SIMPLE_DB)')
class VisitorWritesTests(unittest.IsolatedAsyncioTestCase):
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
        self.slug = 'visitor-' + uuid.uuid4().hex[:8]
        self.ip = f'198.51.100.{uuid.uuid4().int % 250 + 1}'
        self.tid = uuid.uuid4()
        async with self.sm() as s:
            s.add(Tenant(id=self.tid, name='Visitor writes', slug=self.slug, active_modules=['inventory', 'website']))
            await s.flush()
            for page in ('account', 'shop'):
                await s.execute(text(
                    "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data)"
                    " VALUES (:t, :h, :s, :p, true, true)"), {'t': self.tid, 'h': HOST, 's': self.slug, 'p': page})
            await s.commit()

    async def asyncTearDown(self):
        from sqlalchemy import text

        from app.core.config import settings

        settings.PUBLIC_SITE_HOST = self._saved_host
        async with self.engine.begin() as conn:
            for table in ('site_customer_sessions', 'site_customers', 'site_customer_codes', 'site_carts',
                          'site_activation'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': self.tid})
        await self.engine.dispose()

    async def rows(self, sql: str):
        from sqlalchemy import text

        async with self.engine.connect() as conn:
            return (await conn.execute(text(sql), {'t': self.tid})).all()

    async def test_a_visitor_gets_a_sign_in_code_and_signs_in_with_it(self):
        from website_api.routers import public_accounts as pa

        async with self.sm() as db:
            res = await pa.account_code(self.slug, 'account', post({'phone': PHONE}, self.ip), db)
        self.assertEqual((res.status_code, res.headers['location'].split('?')[1]), (303, 'account=sent'))
        [code] = await self.rows("SELECT id, attempts, sent_via, code_plain, created_at FROM site_customer_codes"
                                 " WHERE tenant_id = :t")
        self.assertTrue(code.id and code.created_at)
        self.assertEqual((code.attempts, code.sent_via), (0, 'merchant_visible'))

        async with self.sm() as db:
            res = await pa.account_verify(self.slug, 'account',
                                          post({'phone': PHONE, 'code': code.code_plain}, self.ip), db)
        self.assertEqual(res.headers['location'].split('?')[1], 'account=ok')
        self.assertIn(pa._cookie_name(self.slug), res.headers['set-cookie'])
        [customer] = await self.rows("SELECT id, phone_e164, created_at, updated_at FROM site_customers"
                                     " WHERE tenant_id = :t")
        self.assertEqual(customer.phone_e164, '+201012345678')
        self.assertTrue(customer.created_at and customer.updated_at)
        [session] = await self.rows("SELECT customer_id, created_at FROM site_customer_sessions WHERE tenant_id = :t")
        self.assertEqual(session.customer_id, customer.id)

    async def test_a_visitor_adds_a_product_to_the_cart(self):
        from website_api.routers import public_cart as pc

        product = str(uuid.uuid4())
        with patch(_CARDS, new=AsyncMock(return_value={'name': 'Mouse'})), \
                patch(_STOCK, new=AsyncMock(return_value=(None, {}))):
            async with self.sm() as db:
                res = await pc.cart_add(self.slug, 'shop', post({'product': product}, self.ip), db)
        self.assertEqual((res.status_code, res.headers['location']),
                         (303, f'/site/{self.slug}/shop?cart_added={product}'))
        self.assertIn(pc._CART_COOKIE, res.headers['set-cookie'])
        [cart] = await self.rows("SELECT id, status, items, created_at FROM site_carts WHERE tenant_id = :t")
        self.assertEqual((cart.status, cart.items), ('open', [{'p': product, 'q': 1}]))
        self.assertTrue(cart.id and cart.created_at)


if __name__ == '__main__':
    unittest.main()
