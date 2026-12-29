"""The shop is told of what a visitor leaves on its site, over a real, migrated Postgres, two shops: an
order, a contact message, a service request (platform/site/arrivals.py).

The visitor's routes are the real ones; only the product, stock and service readers are
stubbed. Runs on DATABASE_URL or MIZAN_SIMPLE_DB, and is skipped without a database.
"""
import json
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
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

HOST = 'arrivals-pg.example'
CARDS = 'app.activities.general.modules.inventory.storefront.cards.read_route_item'
STOCK = 'app.activities.general.modules.inventory.storefront.stock.stock_state'
SERVICES = 'app.activities.general.modules.helpdesk.storefront.provider.helpdesk_providers'
FORM, ASK = 'n_form001', 'n_ask0001'
TREE = {'schema': 1, 'type': 'page', 'children': [
    {'id': FORM, 'type': 'form', 'settings': {'desktop': {'field_name': True, 'field_phone': True}}, 'content': {}, 'children': []},
    {'id': ASK, 'type': 'service_request', 'settings': {}, 'content': {}, 'children': []}]}


class Form(dict):
    def multi_items(self):
        return list(self.items())


@unittest.skipUnless(DB_URL, 'needs a migrated Postgres (DATABASE_URL or MIZAN_SIMPLE_DB)')
class ArrivalTests(unittest.IsolatedAsyncioTestCase):
    drives_arrivals = True  # conftest.py

    async def asyncSetUp(self):
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
        from sqlalchemy.pool import NullPool

        from app.core.config import settings
        from app.db import base
        from app.models.registry import load_all_models
        from app.platform.tenancy.context import install_tenancy_events

        load_all_models()
        install_tenancy_events()
        self.engine = create_async_engine(DB_URL, poolclass=NullPool)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        for p in (patch.object(base, 'AsyncSessionLocal', self.sm), patch.object(settings, 'PUBLIC_SITE_HOST', HOST)):
            p.start()
            self.addCleanup(p.stop)
        self.a, self.b = await self.shop('وريا'), await self.shop('تاني')

    async def asyncTearDown(self):
        for s in (self.a, self.b):
            for table in ('notifications', 'storefront_order_items', 'storefront_orders', 'site_form_submissions', 'helpdesk_enquiries',
                          'site_carts', 'site_activation', 'site_pages', 'user_role_assignments', 'users', 'sys_roles', 'store_settings', 'products'):
                await self.sql(f'DELETE FROM {table} WHERE tenant_id = :t', t=s.tid)
            await self.sql('DELETE FROM tenants WHERE id = :t', t=s.tid)
            await self.sql('DELETE FROM owner_accounts WHERE id = :o', o=s.owner_account)
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            res = await conn.execute(text(statement), params)
            return res.all() if res.returns_rows else None

    async def shop(self, name):
        """A shop with its owner (whose role has none of the site's permissions, to see that owning it is
        enough), a clerk for each kind, a cashier, and someone who left."""
        from app.activities.general.modules.inventory.models.product import Product
        from app.platform.tenancy.models import Tenant

        s = types.SimpleNamespace(tid=uuid.uuid4(), slug='arr-' + uuid.uuid4().hex[:8], owner_account=uuid.uuid4(), product=uuid.uuid4(), people={})
        async with self.sm() as db:
            db.add(Tenant(id=s.tid, name=name, slug=s.slug, active_modules=['inventory', 'website', 'helpdesk']))
            await db.flush()
            db.add(Product(id=s.product, tenant_id=s.tid, name='ماوس', name_en='Mouse', retail_price=132))
            await db.commit()
        await self.sql("INSERT INTO owner_accounts (id, login, full_name, password_hash, is_active) VALUES (:i, :l, 'Owner', 'x', true)",
                       i=s.owner_account, l=s.slug)
        for person, grants in {'owner': ['reports'], 'orders': ['site.orders'], 'messages': ['site.messages'],
                               'requests': ['helpdesk:view'], 'cashier': ['pos'], 'left': ['site.orders']}.items():
            uid, rid = uuid.uuid4(), uuid.uuid4()
            s.people[uid] = person
            await self.sql("INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, grants) VALUES (:r, :t, :c, :c, :c, false, CAST(:g AS jsonb))",
                           r=rid, t=s.tid, c=person, g=json.dumps(grants))
            await self.sql("INSERT INTO users (id, tenant_id, username, full_name, password_hash, role, is_active, owner_account_id)"
                           " VALUES (:u, :t, :n, :n, 'x', 'cashier', :on, :o)", u=uid, t=s.tid, n=f'{person}-{s.slug}',
                           on=person != 'left', o=s.owner_account if person == 'owner' else None)
            await self.sql("INSERT INTO user_role_assignments (id, tenant_id, user_id, role_id, is_active) VALUES (gen_random_uuid(), :t, :u, :r, true)",
                           t=s.tid, u=uid, r=rid)
        await self.sql("INSERT INTO site_pages (id, tenant_id, slug, titles, kind, status, published_tree, draft_tree)"
                       " VALUES (gen_random_uuid(), :t, 'shop', '{\"ar\": \"المحل\"}', 'page', 'published', CAST(:tree AS jsonb), CAST(:tree AS jsonb))",
                       t=s.tid, tree=json.dumps(TREE))
        await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data)"
                       " VALUES (:t, :h, :s, 'shop', true, true)", t=s.tid, h=HOST, s=s.slug)
        return s

    def request(self, fields, cookies=None):
        async def form():
            return Form(fields)

        async def stream():
            return
            yield

        return types.SimpleNamespace(headers={'host': HOST, 'origin': f'https://{HOST}'}, query_params={}, form=form, stream=stream,
                                     client=types.SimpleNamespace(host=f'198.51.100.{uuid.uuid4().int % 250 + 1}'), cookies=cookies or {})

    async def order(self, shop, name='منى علي', **more):
        import hashlib

        from website_api.routers import public_cart as pc

        token = secrets.token_urlsafe(32)
        await self.sql("INSERT INTO site_carts (id, tenant_id, token_hash, status, items) VALUES (gen_random_uuid(), :t, :h, 'open', CAST(:i AS jsonb))",
                       t=shop.tid, h=hashlib.sha256(token.encode()).hexdigest(), i=json.dumps([{'p': str(shop.product), 'q': 2}]))
        item = {'name': 'ماوس', 'names': {'name': 'ماوس', 'name_en': 'Mouse'}, 'price': {'amount': '132.50', 'currency': 'EGP'}}
        with patch(CARDS, AsyncMock(return_value=item)), patch(STOCK, AsyncMock(return_value=(None, {}))):
            async with self.sm() as db:
                res = await pc.cart_checkout(shop.slug, 'shop', self.request(
                    {'name': name, 'phone': '01012345678', 'address': '5 شارع الجيش', **more}, {pc._CART_COOKIE: token}), db)
        self.assertIn('ordered=', res.headers['location'])
        [order] = await self.sql("SELECT * FROM storefront_orders WHERE tenant_id = :t ORDER BY created_at DESC LIMIT 1", t=shop.tid)
        return order

    async def message(self, shop, **fields):
        from website_api.routers import public_forms as pf

        async with self.sm() as db:
            res = await pf.submit_form(shop.slug, 'shop', FORM, self.request(
                {'name': 'سارة', 'email': 'sara@example.com', 'phone': '', 'message': 'فاتحين\nالجمعة؟', **fields}), db)
        self.assertIn('form_sent=', res.headers['location'])

    async def ask(self, shop, phone='01012345679'):
        from website_api.routers import public_requests as pr

        service = str(uuid.uuid5(uuid.NAMESPACE_DNS, shop.slug))
        reader = types.SimpleNamespace(read=AsyncMock(return_value=[{'item_key': service, 'name': 'صيانة لابتوب'}]))
        with patch(SERVICES, return_value=[reader]):
            async with self.sm() as db:
                res = await pr.submit_request(shop.slug, 'shop', ASK, self.request(
                    {'name': 'كريم', 'phone': phone, 'service': service, 'note': 'الشاشة'}), db)
        self.assertIn('form_sent=', res.headers['location'])

    async def told(self, shop):
        """{who: [notification]} of the shop, oldest first."""
        out = {}
        for n in await self.sql("SELECT * FROM notifications WHERE tenant_id = :t ORDER BY created_at, id", t=shop.tid):
            out.setdefault(shop.people.get(n.user_id, 'everyone'), []).append(n)
        return out

    # ── The notification ──

    async def test_an_order_is_told_to_the_owner_and_who_handles_orders_only(self):
        order = await self.order(self.a)
        told = await self.told(self.a)
        self.assertEqual(set(told), {'owner', 'orders'})
        [n] = told['orders']
        self.assertEqual((n.type, n.is_read, n.link), ('storefront_order', False, f'/website/orders?order={order.id}'))
        self.assertEqual((n.title, n.title_en), (f'طلب جديد من الموقع (\u2068{order.order_number}\u2069)', f'New website order (\u2068{order.order_number}\u2069)'))
        self.assertEqual(n.body, 'من \u2068منى علي\u2069، بإجمالي \u2068265 ج.م\u2069. افتحه وأكّده مع العميل.')
        self.assertEqual(n.body_en, 'From \u2068منى علي\u2069, \u2068265 EGP\u2069 in total. Open it and confirm it with the customer.')
        self.assertEqual(await self.told(self.b), {}, 'the other shop hears nothing')

    async def test_a_message_and_a_request_are_told_to_those_who_handle_them(self):
        await self.message(self.a)
        told = await self.told(self.a)
        self.assertEqual(set(told), {'owner', 'messages'})
        [n] = told['messages']
        self.assertEqual((n.type, n.body, n.body_en, n.link),
                         ('site_message', 'من \u2068سارة\u2069: \u2068فاتحين الجمعة؟\u2069', 'From \u2068سارة\u2069: \u2068فاتحين الجمعة؟\u2069', '/website/messages'))
        await self.ask(self.b)
        await self.ask(self.b)  # sent twice: the same request, told once
        told = await self.told(self.b)
        self.assertEqual({who: len(ns) for who, ns in told.items()}, {'owner': 1, 'requests': 1})
        [n] = told['requests']
        self.assertEqual((n.type, n.body, n.link), ('site_request', 'من \u2068كريم\u2069: \u2068صيانة لابتوب\u2069. راجعه ورد عليه.', '/helpdesk'))

    async def test_a_notice_that_fails_never_loses_the_order(self):
        from app.platform.site import arrivals

        real = arrivals.people

        async def broken(db, tenant_id, permission):
            from sqlalchemy import text
            await db.execute(text("SELECT no_such_column FROM users"))  # poisons the transaction, as a real fault would

        with patch.object(arrivals, 'people', broken), self.assertLogs('mizan.site_arrivals', 'WARNING'):
            order = await self.order(self.a)
        self.assertEqual((str(order.total_amount), order.status), ('265.00', 'pending'))
        self.assertEqual(await self.told(self.a), {})
        self.assertIs(arrivals.people, real)


if __name__ == '__main__':
    unittest.main()
