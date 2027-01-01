"""A customer answers a repair's price on the shop's tracking page (public_track.answer_price), on a real
Postgres (MIZAN_SIMPLE_DB): the answer is taken once, for the exact price the page showed, and never for
one that changed since."""
import json
import os
import re
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

DB = os.environ.get('MIZAN_SIMPLE_DB')
TREE = {'id': 'n_root01', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
    {'id': 'n_cols01', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
        {'id': 'n_col001', 'type': 'column', 'settings': {}, 'content': {}, 'children': [
            {'id': 'n_track1', 'type': 'maintenance_track', 'settings': {}, 'content': {}, 'children': []}]}]}]}


@unittest.skipUnless(DB, 'MIZAN_SIMPLE_DB not set')
class TrackPriceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.core.config import settings
        from app.db.base import get_db
        from app.platform.tenancy.context import current_tenant_id, install_tenancy_events
        from main import app
        from website_api import ratelimit
        from website_api.routers import public_pages

        install_tenancy_events()
        self.text, self.app, self.tenant = text, app, current_tenant_id
        self.engine = create_async_engine(DB)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.tid, self.slug = uuid.uuid4(), f'price{uuid.uuid4().hex[:8]}'
        self.host = f'{self.slug}-c.example'
        for p in (patch.object(settings, 'PUBLIC_SITE_HOST', '{slug}-c.example'),
                  patch.object(public_pages, '_page_rate_ok', new=AsyncMock(return_value=True)),
                  patch.object(ratelimit, 'allow', new=self.allow)):
            p.start()
            self.addCleanup(p.stop)

        async def session():
            async with self.sm() as s:
                yield s

        app.dependency_overrides[get_db] = session
        self.addCleanup(app.dependency_overrides.clear)
        self.addCleanup(current_tenant_id.set, None)
        self.ticket = uuid.uuid4()
        await self.sql("INSERT INTO tenants (id, name, slug, status, active_modules, sector) VALUES"
                       " (:t, 'Wirya', :s, 'active', '[\"core\", \"repairs\", \"website\"]', 'electronics')", s=self.slug)
        await self.sql("INSERT INTO repair_tickets (id, tenant_id, tracking_code, customer_name, customer_phone, device_label, stage)"
                       " VALUES (:k, :t, 'MNT-7K3Q9X2M', 'منى', '01012345678', 'Lenovo', 'quote_sent')", k=self.ticket)
        await self.sql("INSERT INTO site_pages (id, tenant_id, slug, titles, status, published_tree) VALUES (gen_random_uuid(), :t,"
                       " 'track', '{\"ar\": \"تتبع\", \"en\": \"Track\"}', 'published', CAST(:d AS jsonb))", d=json.dumps(TREE))
        await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                       " VALUES (:t, :h, :s, 'track', true, true, '{}')", h=self.host, s=self.slug)
        for person, grant in (('desk', 'repairs:manage'), ('till', 'pos')):
            who = dict(u=uuid.uuid4(), r=uuid.uuid4(), n=f'{person}-{self.slug}')
            await self.sql("INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, grants)"
                           " VALUES (:r, :t, :n, :n, :n, false, CAST(:g AS jsonb))", g=json.dumps([grant]), **{k: who[k] for k in 'rn'})
            await self.sql("INSERT INTO users (id, tenant_id, username, full_name, password_hash, role, is_active)"
                           " VALUES (:u, :t, :n, :n, 'x', 'cashier', true)", **{k: who[k] for k in 'un'})
            await self.sql("INSERT INTO user_role_assignments (id, tenant_id, user_id, role_id, is_active)"
                           " VALUES (gen_random_uuid(), :t, :u, :r, true)", **{k: who[k] for k in 'ur'})
        self.price = await self.give('1850')

    async def allow(self, key, *_):
        self.asked = [*getattr(self, 'asked', []), key.split(':')[0]]
        return key.split(':')[0] not in getattr(self, 'spent', ())

    async def asyncTearDown(self):
        for table in ('record_stage_events', 'notifications', 'user_role_assignments', 'users', 'sys_roles'):
            await self.sql(f"DELETE FROM {table} WHERE tenant_id = :t")
        await self.sql("DELETE FROM tenants WHERE id = :t")
        await self.engine.dispose()

    async def sql(self, statement, **values):
        async with self.engine.begin() as conn:
            await conn.execute(self.text("SELECT set_config('app.bypass', 'on', true)"))
            out = await conn.execute(self.text(statement), {'t': self.tid, **values} if ':t' in statement else values)
            return out.mappings().all() if out.returns_rows else None

    async def give(self, amount, number=1):
        return (await self.sql("INSERT INTO repair_prices (tenant_id, ticket_id, number, amount, currency, note) VALUES"
                               " (:t, :k, :n, CAST(:a AS numeric), 'EGP', 'تغيير الشاشة <b>') RETURNING id",
                               k=self.ticket, n=number, a=str(amount)))[0]['id']

    def client(self):
        from httpx import ASGITransport, AsyncClient

        return AsyncClient(transport=ASGITransport(app=self.app), base_url=f'https://{self.host}', follow_redirects=True)

    async def look_up(self, c, lang='en'):
        """The result page after a correct code and phone."""
        r = await c.post(f'/track/{self.slug}/track', params={'lang': lang}, data={'code': 'MNT-7K3Q9X2M', 'phone': '01012345678', 'website': ''})
        self.assertEqual(r.status_code, 200, r.text[:200])
        return r.text

    def token(self, page):
        return re.search(r'name="token" value="([^"]+)"', page).group(1)

    async def answer(self, c, token, answer='approved', lang='en', **over):
        return await c.post(f'/track/{self.slug}/track/answer', params={'lang': lang}, data={'token': token, 'answer': answer, **over})

    async def state(self):
        prices = await self.sql("SELECT amount::text, decision, decided_via, decided_by, decided_at FROM repair_prices WHERE tenant_id = :t ORDER BY number")
        stage = (await self.sql("SELECT stage FROM repair_tickets WHERE id = :k", k=self.ticket))[0]['stage']
        return [(p['amount'], p['decision'], p['decided_via']) for p in prices], stage

    async def test_the_page_shows_the_price_and_takes_one_answer_to_it(self):
        async with self.client() as c:
            page = await self.look_up(c)
            self.assertIn('<bdi>1,850 EGP</bdi>', page)
            self.assertIn('I approve 1,850 EGP', page)
            self.assertIn('<style>.mz-track-price{', page)
            self.assertIn('تغيير الشاشة &lt;b&gt;', page)
            token = self.token(page)
            done = await self.answer(c, token)
            self.assertEqual(done.status_code, 200)
            self.assertIn('You approved this price on', done.text)
            self.assertNotIn('name="token"', done.text)
            self.assertNotIn(token, str(done.url))
            self.assertEqual(await self.state(), ([('1850.00', 'approved', 'site')], 'approved'))
            # The same button again: the page has run out, and nothing changes.
            again = await self.answer(c, token, 'declined')
            self.assertIn('ran out of time', again.text)
            self.assertEqual((await self.state())[0], [('1850.00', 'approved', 'site')])
        notes = await self.sql("SELECT n.title, n.title_en, n.body, n.link, u.full_name FROM notifications n"
                               " LEFT JOIN users u ON u.id = n.user_id WHERE n.tenant_id = :t")
        self.assertEqual([n['full_name'] for n in notes], [f'desk-{self.slug}'])  # not the till's
        self.assertEqual(notes[0]['title_en'], 'The customer approved the repair price (\u2068MNT-7K3Q9X2M\u2069)')
        self.assertIn('1,850 ج.م', notes[0]['body'])
        self.assertEqual(notes[0]['link'], f'/repairs/tickets/{self.ticket}')

    async def test_a_price_that_changed_meanwhile_is_not_approved_and_the_new_one_is_asked(self):
        async with self.client() as c:
            token = self.token(await self.look_up(c, 'ar'))
            await self.give('2400', 2)
            page = (await self.answer(c, token, lang='ar')).text
            self.assertIn('السعر اتغيّر قبل ما ردك يتسجل', page)
            self.assertIn('موافق على 2,400 ج.م', page)
            self.assertEqual(await self.state(), ([('1850.00', None, None), ('2400.00', None, None)], 'quote_sent'))
            done = (await self.answer(c, self.token(page), 'declined', lang='ar')).text
            self.assertIn('رفضك لهذا السعر مسجّل', done)
            self.assertEqual(await self.state(), ([('1850.00', None, None), ('2400.00', 'declined', 'site')], 'declined'))

    async def test_an_answer_the_shop_wrote_first_stands(self):
        async with self.client() as c:
            token = self.token(await self.look_up(c))
            await self.sql("UPDATE repair_prices SET decision = 'declined', decided_at = now(), decided_via = 'phone' WHERE tenant_id = :t")
            page = (await self.answer(c, token)).text
            self.assertIn('You declined this price on', page)
            self.assertEqual((await self.state())[0], [('1850.00', 'declined', 'phone')])

    async def test_only_the_page_s_own_token_answers(self):
        async with self.client() as c:
            r = await c.post(f'/track/{self.slug}/track', data={'code': 'MNT-7K3Q9X2M', 'phone': '01012345678', 'website': ''}, follow_redirects=False)
            result_token = re.search(r'tr=([\w-]+)', r.headers['location']).group(1)
            for bad in (result_token, 'x' * 43, 'short', ''):
                self.assertIn('ran out of time', (await self.answer(c, bad)).text)
            page = (await c.get(f'/track?tr={result_token}', params=None)).text  # not spent by the attempt above
            token = self.token(page)
            self.assertNotIn('1,850', (await c.get('/track', params={'tr': token})).text, 'an answer token opens no result')
            for answer in ('maybe', ''):
                self.assertIn('ran out of time', (await self.answer(c, token, answer)).text)
            self.assertIn('ran out of time', (await self.answer(c, token, extra='1')).text)
            foreign = await c.post(f'/track/{self.slug}/track/answer', data={'token': token, 'answer': 'approved'}, headers={'origin': 'https://evil.example'})
            self.assertEqual(foreign.status_code, 404)
            self.assertEqual((await self.state())[0], [('1850.00', None, None)])
            await self.sql("UPDATE site_track_tokens SET expires_at = now() - interval '1 second' WHERE tenant_id = :t")
            self.assertIn('ran out of time', (await self.answer(c, token)).text)
            self.assertEqual((await self.state())[0], [('1850.00', None, None)])

    async def test_nothing_is_asked_once_the_ticket_is_closed_or_the_module_is_off(self):
        async with self.client() as c:
            token = self.token(await self.look_up(c))
            await self.sql("UPDATE repair_tickets SET stage = 'cancelled', cancelled_at = now() WHERE id = :k", k=self.ticket)
            closed = (await self.answer(c, token)).text
            self.assertNotIn('1,850', closed)
            self.assertEqual((await self.state())[0], [('1850.00', None, None)])
            await self.sql("UPDATE repair_tickets SET stage = 'quote_sent', cancelled_at = NULL WHERE id = :k", k=self.ticket)
            token = self.token(await self.look_up(c))
            await self.sql("UPDATE tenants SET active_modules = '[\"core\", \"website\"]' WHERE id = :t")
            self.assertIn('ran out of time', (await self.answer(c, token)).text)
            self.assertEqual((await self.state())[0], [('1850.00', None, None)])

    async def test_mistyping_the_code_does_not_use_up_the_answer(self):
        async with self.client() as c:
            token = self.token(await self.look_up(c))
            self.spent = ('track',)
            again = await c.post(f'/track/{self.slug}/track', data={'code': 'MNT-7K3Q9X2M', 'phone': '1', 'website': ''})
            self.assertEqual(again.status_code, 429)
            self.assertIn('You approved this price on', (await self.answer(c, token)).text)
            self.assertEqual(self.asked, ['track', 'track', 'track-answer'])

    async def test_an_answer_is_not_another_look_up(self):
        """«اللي وصلك» on the site counts how often a customer looked: the result after an answer isn't one."""
        async with self.client() as c:
            await self.answer(c, self.token(await self.look_up(c)))
        kinds = {r['record'] for r in await self.sql("SELECT record FROM site_track_tokens WHERE tenant_id = :t")}
        self.assertEqual(kinds, {'repair_ticket', 'repair_ticket.price', 'repair_ticket.answered'})


if __name__ == '__main__':
    unittest.main()
