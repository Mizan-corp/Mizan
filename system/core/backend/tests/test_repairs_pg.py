"""The Website tab's repair-stage and cancel calls against a real Postgres session.

The offline tests (test_repairs.py) hand _row() a plain namespace, so they never saw
what a real session does after an UPDATE: updated_at is set by the database (onupdate=now()),
so SQLAlchemy expires it at flush, and reading it after the commit is a lazy load that an async
session refuses (MissingGreenlet). The step was saved, then the answer failed with a 500. These
tests run the real route functions on a real session and read the answer back, with the moves
in the stage history (app/framework/stages.py) as the app role writes them.

Skipped unless MIZAN_SIMPLE_DB names a migrated database (`python manage.py db migrate`), for
example postgresql+asyncpg://postgres:postgres@127.0.0.1:5433/inventory_db. It creates one
workspace with a random slug and deletes it at the end.
"""
import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '')


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class LiveMaintenanceStepTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.platform.tenancy.context import current_tenant_id, install_tenancy_events
        from app.platform.tenancy.models import Tenant

        install_tenancy_events()
        self.engine = create_async_engine(DB_URL)
        # The app's own session settings (app/db/base.py).
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.tid = uuid.uuid4()
        async with self.sm() as s:
            s.add(Tenant(id=self.tid, name='Maintenance step', slug='mnt-step-' + uuid.uuid4().hex[:8],
                         active_modules=['website']))
            await s.commit()
        self.token = current_tenant_id.set(self.tid)
        self.user = SimpleNamespace(tenant_id=self.tid)

    async def asyncTearDown(self):
        from sqlalchemy import text

        from app.platform.tenancy.context import current_tenant_id

        current_tenant_id.reset(self.token)
        async with self.engine.begin() as conn:
            await conn.execute(text('DELETE FROM record_stage_events WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM repair_tickets WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': self.tid})
        await self.engine.dispose()

    async def _create(self):
        from app.activities.general.modules.repairs.router import create_ticket
        from app.activities.general.modules.repairs.schemas import TicketIn

        async with self.sm() as s:
            out = await create_ticket(
                TicketIn(customer_name='عميل', customer_phone='01001234567',
                              device_label='HP EliteBook', fault='لا يعمل'),
                db=s, user=self.user)
        return uuid.UUID(out['item']['id'])

    async def _stored(self, request_id):
        from sqlalchemy import select

        from app.activities.general.modules.repairs.models import RepairTicket

        async with self.sm() as s:
            return (await s.execute(select(RepairTicket)
                                    .where(RepairTicket.id == request_id))).scalar_one()

    async def test_changing_the_stage_answers_with_the_saved_record(self):
        from app.activities.general.modules.repairs.router import move_ticket, ticket_history
        from app.activities.general.modules.repairs.schemas import StageMoveIn

        request_id = await self._create()
        self.assertEqual((await self._stored(request_id)).stage, 'received')
        async with self.sm() as s:
            out = await move_ticket(
                request_id, StageMoveIn(stage='waiting_parts', public_note=' جاهز قريبًا ', internal_note='بطارية'),
                db=s, user=self.user)
        self.assertTrue(out['ok'])
        item = out['item']
        self.assertEqual((item['stage'], item['step'], item['public_note'], item['internal_note']),
                         ('waiting_parts', 2, 'جاهز قريبًا', 'بطارية'))
        self.assertIsNotNone(item['updated_at'])
        self.assertIsNotNone(item['created_at'])
        stored = await self._stored(request_id)
        self.assertEqual((stored.stage, stored.step), ('waiting_parts', 2))
        self.assertEqual(item['updated_at'], stored.updated_at.isoformat())

        # A second change answers too (updated_at moves with it).
        async with self.sm() as s:
            again = await move_ticket(request_id, StageMoveIn(stage='repairing'), db=s, user=self.user)
        self.assertEqual((again['item']['stage'], again['item']['step']), ('repairing', 3))
        self.assertEqual(again['item']['public_note'], 'جاهز قريبًا')

        # Both moves are in the history, newest first, with the notes the first one set.
        async with self.sm() as s:
            moves = (await ticket_history(request_id, db=s, user=self.user))['items']
        self.assertEqual([(m['from'], m['to']) for m in moves], [('waiting_parts', 'repairing'), ('received', 'waiting_parts')])
        self.assertEqual((moves[1]['public_note'], moves[1]['internal_note']), ('جاهز قريبًا', 'بطارية'))

    async def test_cancelling_answers_with_the_saved_record(self):
        from app.activities.general.modules.repairs.router import cancel_ticket

        request_id = await self._create()
        async with self.sm() as s:
            out = await cancel_ticket(request_id, db=s, user=self.user)
        self.assertTrue(out['item']['cancelled'])
        self.assertIsNotNone(out['item']['updated_at'])
        stored = await self._stored(request_id)
        self.assertIsNotNone(stored.cancelled_at)
        self.assertEqual(stored.stage, 'cancelled')


if __name__ == '__main__':
    unittest.main()
