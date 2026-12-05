"""Offline tests for turning a website enquiry into work through the existing intake.

The work is the same property request the intake screen makes: open, zero cost,
no dispatch. Its text comes from the stored enquiry, an enquiry gets at most one,
and no price, invoice or booking appears anywhere.
"""

import asyncio
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.registry import load_all_models

load_all_models()

from fastapi import HTTPException
from pydantic import ValidationError

from app.activities.general.modules.helpdesk import enquiries as enq
from app.activities.general.modules.helpdesk import router as helpdesk_router
from app.activities.general.modules.helpdesk.models import HelpdeskEnquiry
from app.activities.general.modules.helpdesk.schemas import EnquiryWorkRequest

TENANT = UUID('00000000-0000-4000-8000-00000000000a')
OP = str(uuid4())
UNIT = str(uuid4())


class _Result:
    def __init__(self, row):
        self.row = row

    def scalars(self):
        return self

    def first(self):
        return self.row


class _Db:
    def __init__(self, row):
        self.row = row
        self.statements = []
        self.added = []

    async def execute(self, stmt):
        self.statements.append(stmt)
        return _Result(self.row)

    def add(self, obj):
        self.added.append(obj)


def enquiry(**kw):
    values = dict(id=uuid4(), reference='ENQ-0A1B2C3D4E', name='منى', phone='0100 123 4567',
                  service_name='تنظيف', note='يوم الجمعة', status='new', source='website',
                  offering_id=None, created_at=None, work_source=None, work_id=None,
                  work_reference=None)
    values.update(kw)
    return SimpleNamespace(**values)


USER = SimpleNamespace(id=uuid4(), tenant_id=TENANT, full_name='Sam')
INTAKE = {'source_module': 'real_estate', 'source_id': 'w-1', 'reference': 'HD-ABC123',
          'source_status': 'open', 'unit_id': UNIT, 'replayed': False}


def run(coro):
    return asyncio.run(coro)


class CreateWorkTests(unittest.TestCase):
    def call(self, row, intake=None):
        db = _Db(row)
        mock = AsyncMock(return_value=intake or INTAKE)
        with patch('app.activities.general.modules.helpdesk.intake.create_property_request', mock):
            result = run(enq.create_work_from_enquiry(db, user=USER, enquiry_id=row.id if row else uuid4(),
                                                      operation_id=OP, unit_id=UNIT, category='Cleaning'))
        return result, db, mock

    def test_links_the_request_and_builds_its_text_from_the_stored_enquiry(self):
        row = enquiry()
        result, db, mock = self.call(row)
        payload = mock.await_args.kwargs['payload']
        self.assertEqual(payload.unit_id, UNIT)
        self.assertEqual(payload.category, 'Cleaning')
        self.assertEqual(payload.description, 'ENQ-0A1B2C3D4E\nتنظيف\nيوم الجمعة')
        self.assertEqual(payload.reported_by, 'منى 0100 123 4567')
        self.assertEqual((row.work_source, row.work_id, row.work_reference),
                         ('real_estate', 'w-1', 'HD-ABC123'))
        self.assertEqual(result['reference'], 'HD-ABC123')
        self.assertEqual(result['enquiry']['work_reference'], 'HD-ABC123')

    def test_the_status_does_not_change_on_its_own(self):
        row = enquiry(status='new')
        self.call(row)
        self.assertEqual(row.status, 'new')

    def test_it_writes_exactly_one_audit_row_and_nothing_priced(self):
        _, db, _ = self.call(enquiry())
        self.assertEqual(len(db.added), 1)
        self.assertEqual(db.added[0].entity_type, 'helpdesk_enquiry')
        self.assertEqual(db.added[0].action_type, 'work_request')
        self.assertNotIn('price', db.added[0].details.lower())

    def test_asking_again_returns_the_linked_request_and_creates_nothing(self):
        row = enquiry(work_source='real_estate', work_id='w-1', work_reference='HD-ABC123')
        result, db, mock = self.call(row)
        mock.assert_not_awaited()
        self.assertEqual(db.added, [])
        self.assertTrue(result['replayed'])
        self.assertEqual(result['reference'], 'HD-ABC123')

    def test_a_closed_enquiry_cannot_start_work(self):
        row = enquiry(status='closed')
        with self.assertRaises(HTTPException) as cm:
            self.call(row)
        self.assertEqual(cm.exception.status_code, 409)

    def test_an_unknown_enquiry_is_a_404(self):
        db = _Db(None)
        with self.assertRaises(HTTPException) as cm:
            run(enq.create_work_from_enquiry(db, user=USER, enquiry_id=uuid4(), operation_id=OP,
                                             unit_id=UNIT, category='x'))
        self.assertEqual(cm.exception.status_code, 404)

    def test_the_lookup_is_tenant_scoped_and_locks_the_row(self):
        _, db, _ = self.call(enquiry())
        sql = str(db.statements[0].compile()).lower()
        self.assertIn('tenant_id', sql)
        self.assertIn('for update', sql)


class SchemaRouteAndMigrationTests(unittest.TestCase):
    def test_body_has_no_description_or_reporter_and_needs_uuids(self):
        self.assertEqual(EnquiryWorkRequest(operation_id=OP, unit_id=UNIT, category='c').category, 'c')
        for extra in ({'description': 'x'}, {'reported_by': 'x'}, {'price': 1}):
            with self.assertRaises(ValidationError):
                EnquiryWorkRequest(operation_id=OP, unit_id=UNIT, category='c', **extra)
        with self.assertRaises(ValueError):
            EnquiryWorkRequest(operation_id='nope', unit_id=UNIT, category='c')

    def test_route_uses_the_same_intake_gate_and_create_permission(self):
        route = next(r for r in helpdesk_router.router.routes if r.path.endswith('/work-request'))
        self.assertEqual(route.methods, {'POST'})
        self.assertEqual(route.status_code, 201)
        self.assertIn(helpdesk_router.intake_allowed, [d.dependency for d in route.dependencies])

    def test_projection_shows_the_link_only_not_the_work_id(self):
        out = enq.project(HelpdeskEnquiry(id=uuid4(), reference='R', name='n', phone='p', phone_tail='1' * 10,
                                          work_source='real_estate', work_id='w-1', work_reference='HD-1'))
        self.assertEqual((out['work_source'], out['work_reference']), ('real_estate', 'HD-1'))
        self.assertNotIn('work_id', out)

    def test_migration_adds_nullable_columns_and_no_unique_index(self):
        from app.db.migrations import MIGRATIONS
        name, sql = next(m for m in MIGRATIONS if m[0] == 'v137_helpdesk_enquiry_work_link')
        low = sql.lower()
        for col in ('work_source', 'work_id', 'work_reference'):
            self.assertIn(f'add column if not exists {col}', low)
        self.assertNotIn('not null', low.replace('is not null', ''))
        self.assertNotIn('unique', low)
        self.assertNotIn('create table', low)


if __name__ == '__main__':
    unittest.main()
