"""«النهارده في موقعك» against a real, migrated Postgres (ADR-017 A1).

A workspace with a website order, a Help Desk service request, a contact-form message and a
repair-tracking lookup: the owner gets them newest first with the customer, the amount, the
one-tap next step and the WhatsApp number; an old finished order stays out while an old pending
one stays in. The "last visit" marker turns "new" off, only moves forward and is the user's own.
Each kind follows the permission of the screen that already shows it, and the endpoint is off
while the Simple Studio is off.

Skipped unless MIZAN_SIMPLE_DB names a migrated database (`python manage.py db migrate`), for
example postgresql+asyncpg://postgres:postgres@127.0.0.1:5433/inventory_db. It creates one
workspace with a random slug and deletes it at the end.
"""
import os
import sys
import unittest
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '')
OWNER = frozenset({'site.design', 'site.orders', 'repairs:view', 'site.messages', 'inventory', 'helpdesk:view', 'helpdesk:manage'})


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class LiveTodayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant

        install_tenancy_events()
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.slug = 'simple-today-' + uuid.uuid4().hex[:8]
        self.tid = uuid.uuid4()
        self.user_id = uuid.uuid4()
        self.perms = OWNER
        async with self.sm() as s:
            s.add(Tenant(id=self.tid, name='Simple today', slug=self.slug,
                         active_modules=['inventory', 'website', 'helpdesk', 'repairs']))
            await s.commit()
        self.patches = [patch('app.core.config.settings.SIMPLE_STUDIO_WORKSPACES', self.slug)]
        for p in self.patches:
            p.start()
        self.app = self._app()
        self.now = datetime.now(UTC)
        await self.seed()

    async def asyncTearDown(self):
        from sqlalchemy import text

        for p in reversed(self.patches):
            p.stop()
        async with self.engine.begin() as conn:
            for table in ('site_track_tokens', 'repair_tickets', 'site_form_submissions',
                          'site_pages', 'helpdesk_enquiries', 'store_settings'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM storefront_order_items WHERE order_id IN'
                                    ' (SELECT id FROM storefront_orders WHERE tenant_id = :t)'), {'t': self.tid})
            await conn.execute(text('DELETE FROM storefront_orders WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': self.tid})
        await self.engine.dispose()

    def _app(self):
        from fastapi import FastAPI

        from app.db.base import get_db
        from app.dependencies import get_current_user
        from app.platform.site.simple.router import router
        from app.platform.tenancy.context import current_tenant_id

        app = FastAPI()

        @app.middleware('http')
        async def bind(request, call_next):
            token = current_tenant_id.set(self.tid)
            try:
                return await call_next(request)
            finally:
                current_tenant_id.reset(token)

        async def user():
            return SimpleNamespace(id=self.user_id, full_name='Owner', tenant_id=self.tid,
                                   effective_permissions=self.perms)

        async def db():
            async with self.sm() as session:
                yield session

        app.dependency_overrides[get_current_user] = user
        app.dependency_overrides[get_db] = db
        app.include_router(router)
        return app

    async def call(self, method, path, body=None):
        import httpx

        transport = httpx.ASGITransport(app=self.app)
        async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
            return await client.request(method, path, json=body)

    async def order(self, number, *, status='pending', ago=timedelta(0), phone='01012345678'):
        from app.activities.general.modules.storefront.models import StorefrontOrder, StorefrontOrderItem
        async with self.sm() as s:
            s.add(StorefrontOrder(
                tenant_id=self.tid, order_number=number, customer_name='منى علي', customer_phone=phone,
                delivery_type='delivery', delivery_address='مدينة نصر', subtotal=1855.0, total_amount=1855.0,
                status=status, payment_method='cod', payment_status='unpaid', created_at=self.now - ago,
                items=[StorefrontOrderItem(product_name='رامة 8 جيجا', unit_price=1560.0, quantity=1, total_price=1560.0),
                       StorefrontOrderItem(product_name='ماوس M90', unit_price=295.0, quantity=1, total_price=295.0)]))
            await s.commit()

    async def seed(self):
        from app.activities.general.modules.helpdesk.models import HelpdeskEnquiry
        from app.activities.general.modules.repairs.models import RepairTicket
        from app.platform.site.models import SiteFormSubmission, SitePage, SiteTrackToken
        await self.order('ORD-202612-1001', ago=timedelta(minutes=50))
        await self.order('ORD-202611-0001', status='completed', ago=timedelta(days=20))
        await self.order('ORD-202611-0002', status='pending', ago=timedelta(days=12))
        async with self.sm() as s:
            eid = uuid.uuid4()
            s.add(HelpdeskEnquiry(id=eid, tenant_id=self.tid, reference='ENQ-' + eid.hex[:10].upper(), name='كريم',
                                  phone='0111 222 3333', phone_tail='1112223333', service_name='صيانة لابتوب',
                                  note='الشاشة مش بتنور', status='new', source='website',
                                  created_at=self.now - timedelta(minutes=40)))
            page = SitePage(tenant_id=self.tid, slug='contact', titles={'ar': 'تواصل معنا'}, status='published')
            s.add(page)
            await s.flush()
            s.add(SiteFormSubmission(tenant_id=self.tid, page_id=page.id, block_id='n_form',
                                     payload={'name': 'سارة', 'phone': '٠١٢٢٣٣٤٤٥٥٦', 'message': 'عندكم شاحن HP؟'},
                                     created_at=self.now - timedelta(minutes=30)))
            req = RepairTicket(tenant_id=self.tid, tracking_code='MNT-ABCD2345', customer_name='حسن',
                                         customer_phone='01099887766', device_label='لابتوب Dell', step=3,
                                         stage='repairing')
            s.add(req)
            await s.flush()
            for minutes in (25, 20):
                s.add(SiteTrackToken(tenant_id=self.tid, token_hash=uuid.uuid4().hex * 2, record='repair_ticket', record_id=req.id,
                                            expires_at=self.now, created_at=self.now - timedelta(minutes=minutes)))
            await s.commit()

    async def today(self):
        res = await self.call('GET', '/site/simple/today')
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    async def test_the_owner_sees_everything_newest_first(self):
        out = await self.today()
        self.assertIsNone(out['since'])
        kinds = [(i['kind'], i.get('ref')) for i in out['items']]
        self.assertEqual(kinds[:4], [('tracking', 'MNT-ABCD2345'), ('message', None), ('request', kinds[2][1]),
                                     ('order', 'ORD-202612-1001')])
        # An old pending order still waits on the owner; an old finished one is not today's.
        refs = [i.get('ref') for i in out['items']]
        self.assertIn('ORD-202611-0002', refs)
        self.assertNotIn('ORD-202611-0001', refs)

        order = next(i for i in out['items'] if i['ref'] == 'ORD-202612-1001')
        self.assertEqual((order['status'], order['next'], order['amount'], order['name'], order['wa']),
                         ('pending', 'confirmed', '1855.00', 'منى علي', '201012345678'))
        # Both names of each line (E1-06); these products have no English name.
        self.assertEqual(order['lines'], [{'name': 'رامة 8 جيجا', 'name_en': None, 'qty': 1},
                                          {'name': 'ماوس M90', 'name_en': None, 'qty': 1}])
        self.assertEqual((order['lang'], order['delivery']), ('ar', 'delivery'))
        self.assertTrue(order['new'])
        request = next(i for i in out['items'] if i['kind'] == 'request')
        self.assertEqual((request['service'], request['next'], request['wa']), ('صيانة لابتوب', 'contacted', '201112223333'))
        message = next(i for i in out['items'] if i['kind'] == 'message')
        self.assertEqual((message['name'], message['wa'], message['next'], message['page']),
                         ('سارة', '201223344556', 'read', 'contact'))
        tracking = out['items'][0]
        self.assertEqual((tracking['device'], tracking['status'], tracking['times'], tracking['wa']),
                         ('لابتوب Dell', 'repairing', 2, '201099887766'))

        s = out['sections']
        self.assertEqual(s['orders'], {'allowed': True, 'can_act': True, 'new': 1, 'waiting': 2})
        self.assertEqual(s['requests'], {'allowed': True, 'can_act': True, 'new': 1, 'waiting': 1})
        self.assertEqual(s['messages'], {'allowed': True, 'can_act': True, 'new': 1, 'waiting': 1})
        self.assertEqual(s['tracking'], {'allowed': True, 'can_act': False, 'new': 1, 'waiting': 0})
        # The contact page here has no form block: nothing to suggest.
        self.assertEqual(out['suggestions'], [])

        counts = (await self.call('GET', '/site/simple/today?items=false')).json()
        self.assertIsNone(counts['items'])
        self.assertEqual(counts['sections'], s)

    async def test_the_last_visit_marker(self):
        first = await self.today()
        res = await self.call('POST', '/site/simple/today/seen', {'at': first['now']})
        self.assertEqual(res.status_code, 200, res.text)
        again = await self.today()
        self.assertEqual(again['since'], first['now'])
        self.assertFalse(any(i['new'] for i in again['items']))
        self.assertEqual([again['sections'][k]['new'] for k in ('orders', 'requests', 'messages', 'tracking')], [0, 0, 0, 0])
        # Still waiting is still waiting.
        self.assertEqual(again['sections']['orders']['waiting'], 2)

        # A new order after the visit is new; the marker never goes back, nor past the clock.
        self.now = datetime.now(UTC) + timedelta(seconds=1)
        await self.order('ORD-202612-1002')
        res = await self.call('POST', '/site/simple/today/seen', {'at': (self.now - timedelta(days=1)).isoformat()})
        self.assertEqual(res.json()['since'], first['now'])
        out = await self.today()
        self.assertEqual(out['sections']['orders']['new'], 1)
        self.assertEqual([i['ref'] for i in out['items'] if i['new']], ['ORD-202612-1002'])
        future = (datetime.now(UTC) + timedelta(days=3)).isoformat()
        res = await self.call('POST', '/site/simple/today/seen', {'at': future})
        self.assertLess(datetime.fromisoformat(res.json()['since']), datetime.now(UTC) + timedelta(seconds=5))

        # The marker is the user's own: a colleague still sees everything as new.
        self.user_id = uuid.uuid4()
        other = await self.today()
        self.assertIsNone(other['since'])
        self.assertEqual(other['sections']['orders']['new'], 2)

    async def test_each_kind_follows_its_own_permission(self):
        # Help Desk only: the requests, and nothing from the Website tab.
        self.perms = frozenset({'helpdesk:view'})
        out = await self.today()
        self.assertEqual({i['kind'] for i in out['items']}, {'request'})
        self.assertEqual(out['sections']['orders'], {'allowed': False})
        self.assertEqual(out['sections']['messages'], {'allowed': False})
        self.assertEqual(out['sections']['tracking'], {'allowed': False})
        self.assertFalse(out['sections']['requests']['can_act'])
        self.assertIsNone(out['items'][0]['next'])

        # The site without Help Desk rights: no requests.
        self.perms = frozenset({'site.design', 'site.orders', 'site.messages'})
        out = await self.today()
        self.assertNotIn('request', {i['kind'] for i in out['items']})
        self.assertEqual(out['sections']['requests'], {'allowed': False, 'module': True})

        # Repair tracking shows to whoever sees repair tickets.
        self.assertEqual(out['sections']['tracking'], {'allowed': False})
        self.perms = frozenset({'site.orders', 'repairs:view'})
        self.assertTrue((await self.today())['sections']['tracking']['allowed'])

        # Neither: refused.
        self.perms = frozenset({'inventory'})
        self.assertEqual((await self.call('GET', '/site/simple/today')).status_code, 403)
        self.assertEqual((await self.call('POST', '/site/simple/today/seen', {'at': self.now.isoformat()})).status_code, 403)

    async def test_off_while_the_simple_studio_is_off(self):
        with patch('app.core.config.settings.SIMPLE_STUDIO_WORKSPACES', ''):
            self.assertEqual((await self.call('GET', '/site/simple/today')).status_code, 404)
        res = await self.call('POST', '/site/simple/today/seen', {'at': self.now.isoformat(), 'extra': 1})
        self.assertEqual(res.status_code, 422)


if __name__ == '__main__':
    unittest.main()
