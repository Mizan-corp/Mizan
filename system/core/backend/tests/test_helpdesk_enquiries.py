"""Offline tests for website enquiries as Help Desk work intake.

A request from a published site is an enquiry, not an order: it carries who
asked, how to reach them, which published service they picked and what they
want, and it carries no price at all. The same phone asking for the same service
inside the dedupe window is one enquiry, matched on the single site-wide phone
rule (digits, last ten).
"""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.registry import load_all_models

load_all_models()

from app.activities.general.modules.helpdesk import enquiries as enq
from app.activities.general.modules.helpdesk.models import HelpdeskEnquiry

TENANT = UUID('00000000-0000-4000-8000-00000000000a')
OFFERING = UUID('00000000-0000-4000-8000-0000000000b1')
OTHER_OFFERING = UUID('00000000-0000-4000-8000-0000000000b2')
NOW = datetime(2026, 12, 5, 16, 30, tzinfo=timezone.utc)


class _Result:
    def __init__(self, rows):
        self._rows = list(rows)

    def scalars(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


class _Session:
    """Just enough of a session for the write path: it answers the dedupe lookup.

    prior_for says which offering the stored row belongs to. The lookup only
    finds it when the statement actually filters on that offering, so a replay
    test cannot pass on a query that ignores the service.
    """

    def __init__(self, prior=None, prior_for=None):
        self.prior = prior
        self.prior_for = prior_for
        self.added = []
        self.flushed = False
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        if self.prior is None:
            return _Result([])
        if self.prior_for is not None and str(self.prior_for) not in str(statement):
            return _Result([])
        return _Result([self.prior])

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        self.flushed = True


class CreateEnquiryTests(unittest.IsolatedAsyncioTestCase):
    async def test_stores_one_enquiry_with_the_site_phone_rule(self):
        db = _Session()
        row, replayed = await enq.create_enquiry(
            db, tenant_id=TENANT, name='  منى  ', phone='+20 101 234 5678',
            note='عايزة تنظيف', offering_id=OFFERING, service_name='تنظيف', now=NOW)
        self.assertFalse(replayed)
        self.assertEqual(db.added, [row])
        self.assertTrue(db.flushed)
        self.assertEqual(row.name, 'منى')
        self.assertEqual(row.phone, '+20 101 234 5678')
        self.assertEqual(row.phone_tail, '1012345678')
        self.assertEqual(row.status, 'new')
        self.assertEqual(row.source, 'website')
        self.assertEqual(row.offering_id, OFFERING)
        self.assertEqual(row.service_name, 'تنظيف')
        self.assertEqual(row.created_at, NOW)
        self.assertTrue(row.reference.startswith('ENQ-'))
        self.assertEqual(len(row.reference), 14)

    async def test_same_phone_same_service_inside_window_replays(self):
        prior = HelpdeskEnquiry(id=uuid4(), tenant_id=TENANT, reference='ENQ-PRIOR',
                                name='منى', phone='01012345678', phone_tail='1012345678',
                                offering_id=OFFERING, service_name='تنظيف', note='', status='new',
                                source='website', created_at=NOW - timedelta(minutes=5))
        db = _Session(prior=prior)
        row, replayed = await enq.create_enquiry(
            db, tenant_id=TENANT, name='منى', phone='00201012345678',
            offering_id=OFFERING, now=NOW)
        self.assertTrue(replayed)
        self.assertIs(row, prior)
        self.assertEqual(db.added, [])

    async def test_a_different_service_is_a_second_enquiry(self):
        prior = HelpdeskEnquiry(id=uuid4(), tenant_id=TENANT, reference='ENQ-PRIOR',
                                name='منى', phone='01012345678', phone_tail='1012345678',
                                offering_id=OTHER_OFFERING, service_name='دهان', note='', status='new',
                                source='website', created_at=NOW - timedelta(minutes=5))
        db = _Session(prior=prior, prior_for=OTHER_OFFERING)
        row, replayed = await enq.create_enquiry(
            db, tenant_id=TENANT, name='منى', phone='01012345678',
            offering_id=OFFERING, now=NOW)
        self.assertFalse(replayed)
        self.assertEqual(db.added, [row])

    async def test_dedupe_query_is_scoped_to_the_tenant_and_the_window(self):
        db = _Session()
        await enq.create_enquiry(db, tenant_id=TENANT, name='منى', phone='01012345678',
                                 offering_id=OFFERING, now=NOW)
        statement = str(db.statements[0])
        self.assertIn('phone_tail', statement)
        self.assertIn('offering_id', statement)
        self.assertIn('created_at', statement)

    async def test_phone_too_short_to_match_is_refused(self):
        db = _Session()
        with self.assertRaises(ValueError):
            await enq.create_enquiry(db, tenant_id=TENANT, name='منى', phone='12345', now=NOW)
        self.assertEqual(db.added, [])

    async def test_blank_name_and_over_long_fields_are_refused(self):
        db = _Session()
        cases = [
            dict(name='   ', phone='01012345678'),
            dict(name='x' * (enq.NAME_MAX + 1), phone='01012345678'),
            dict(name='منى', phone='1' * (enq.PHONE_MAX + 1)),
            dict(name='منى', phone='01012345678', note='x' * (enq.NOTE_MAX + 1)),
            dict(name='منى', phone='01012345678', service_name='x' * (enq.SERVICE_NAME_MAX + 1)),
        ]
        for case in cases:
            with self.assertRaises(ValueError):
                await enq.create_enquiry(db, tenant_id=TENANT, now=NOW, **case)
        self.assertEqual(db.added, [])

    async def test_tenant_is_required(self):
        with self.assertRaises(ValueError):
            await enq.create_enquiry(_Session(), tenant_id=None, name='منى',
                                     phone='01012345678', now=NOW)


class ValidateEnquiryTests(unittest.TestCase):
    """The input rules on their own: the same function create_enquiry runs before it writes,
    and the one the public request route's validate-only path answers from."""

    def test_cleans_the_same_values_a_stored_enquiry_holds(self):
        from app.activities.general.modules.helpdesk.enquiries import validate_enquiry
        self.assertEqual(validate_enquiry(name="  Mona ", phone=" 0100 123 4567 ",
                                          note=" Tap leaks ", service_name=" Bathroom repair "),
                         ("Mona", "0100 123 4567", "1001234567", "Tap leaks", "Bathroom repair"))

    def test_refuses_what_create_enquiry_refuses(self):
        from app.activities.general.modules.helpdesk.enquiries import validate_enquiry
        for kwargs in ({"name": " ", "phone": "0100 123 4567"},
                       {"name": "x" * 121, "phone": "0100 123 4567"},
                       {"name": "Mona", "phone": "12"},
                       {"name": "Mona", "phone": "1" * 41},
                       {"name": "Mona", "phone": "0100 123 4567", "note": "n" * 2001},
                       {"name": "Mona", "phone": "0100 123 4567",
                        "service_name": "s" * 257}):
            with self.assertRaises(ValueError, msg=kwargs):
                validate_enquiry(**kwargs)

    def test_the_message_names_the_field_it_refuses(self):
        from app.activities.general.modules.helpdesk.enquiries import validate_enquiry
        with self.assertRaises(ValueError) as cm:
            validate_enquiry(name="Mona", phone="12")
        self.assertEqual(str(cm.exception), "phone too short")


class ProjectionAndShapeTests(unittest.TestCase):
    def test_projection_carries_no_price(self):
        row = HelpdeskEnquiry(id=uuid4(), tenant_id=TENANT, reference='ENQ-1', name='منى',
                              phone='01012345678', phone_tail='1012345678',
                              offering_id=OFFERING, service_name='تنظيف', note='ملاحظة',
                              status='new', source='website', created_at=NOW)
        data = enq.project(row)
        self.assertEqual(data['service_id'], str(OFFERING))
        self.assertEqual(data['service_name'], 'تنظيف')
        self.assertEqual(data['created_at'], NOW.isoformat())
        for forbidden in ('starting_amount', 'price', 'currency', 'total', 'amount'):
            self.assertNotIn(forbidden, data)

    def test_the_enquiry_list_carries_the_offering_names_for_the_erp_language(self):
        import asyncio
        from types import SimpleNamespace
        from app.activities.general.modules.helpdesk.router import list_enquiries

        picked = HelpdeskEnquiry(id=uuid4(), tenant_id=TENANT, reference='ENQ-1', name='Mona',
                                 phone='01012345678', phone_tail='1012345678', offering_id=OFFERING,
                                 service_name='Computer and laptop repair', note='', status='new',
                                 source='website', created_at=NOW)
        removed = HelpdeskEnquiry(id=uuid4(), tenant_id=TENANT, reference='ENQ-2', name='منى',
                                  phone='01012345679', phone_tail='1012345679',
                                  offering_id=OTHER_OFFERING, service_name='تنظيف', note='',
                                  status='new', source='website', created_at=NOW)

        class _Db:
            def __init__(self):
                self.statements = []

            async def execute(self, statement):
                self.statements.append(statement)
                if len(self.statements) == 1:
                    return _Result([picked, removed])
                return _Result([(OFFERING, 'صيانة الكمبيوتر واللابتوب', 'Computer and laptop repair')])

        db = _Db()
        out = asyncio.run(list_enquiries(db=db, user=SimpleNamespace(tenant_id=TENANT)))
        first, second = out['items']
        self.assertEqual(first['service_name'], 'Computer and laptop repair')
        self.assertEqual(first['service_names'], {'name': 'صيانة الكمبيوتر واللابتوب',
                                                  'name_en': 'Computer and laptop repair'})
        self.assertIsNone(second['service_names'])
        self.assertEqual(second['service_name'], 'تنظيف')
        lookup = str(db.statements[1])
        self.assertIn('helpdesk_offerings.tenant_id', lookup)
        self.assertNotIn('starting_amount', lookup)
        self.assertFalse(out['truncated'])

    def test_model_has_no_money_columns(self):
        columns = set(HelpdeskEnquiry.__table__.columns.keys())
        for forbidden in ('starting_amount', 'price', 'currency', 'total', 'amount_paid'):
            self.assertNotIn(forbidden, columns)
        self.assertIn('phone_tail', columns)
        self.assertIn('tenant_id', columns)
        self.assertIn('offering_id', columns)

    def test_migration_declares_the_table_and_tenant_isolation(self):
        text = (Path(__file__).resolve().parents[1] / 'app/db/migrations.py').read_text()
        self.assertIn('v136_helpdesk_enquiries', text)
        block = text.split('v136_helpdesk_enquiries', 1)[1]
        self.assertIn('CREATE TABLE IF NOT EXISTS helpdesk_enquiries', block)
        self.assertIn('FORCE ROW LEVEL SECURITY', block)
        self.assertIn('tenant_isolation', block)
        self.assertIn('phone_tail', block)


if __name__ == '__main__':
    unittest.main()
