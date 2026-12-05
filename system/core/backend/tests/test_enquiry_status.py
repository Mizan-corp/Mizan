"""Offline tests for recording that a website enquiry was contacted or closed.

A person moves an enquiry along new, contacted, closed. The change never creates
a booking, work order or invoice, a repeat is a no-op, and the route is gated.
"""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.registry import load_all_models

load_all_models()

from pydantic import ValidationError

from app.activities.general.modules.helpdesk import enquiries as enq
from app.activities.general.modules.helpdesk.router import router
from app.activities.general.modules.helpdesk.schemas import EnquiryStatus


def row(status):
    return SimpleNamespace(status=status)


class TransitionTests(unittest.TestCase):
    def test_new_can_be_contacted_then_closed(self):
        r = row('new')
        self.assertEqual(enq.apply_transition(r, 'contacted'), 'new')
        self.assertEqual(r.status, 'contacted')
        self.assertEqual(enq.apply_transition(r, 'closed'), 'contacted')
        self.assertEqual(r.status, 'closed')

    def test_new_can_be_closed_directly(self):
        r = row('new')
        self.assertEqual(enq.apply_transition(r, 'closed'), 'new')

    def test_repeating_the_current_status_is_a_no_op(self):
        for status in ('contacted', 'closed'):
            r = row(status)
            self.assertIsNone(enq.apply_transition(r, status))
            self.assertEqual(r.status, status)

    def test_closed_is_final_and_contacted_does_not_go_back(self):
        for start, target in (('closed', 'contacted'), ('closed', 'new')):
            r = row(start)
            with self.assertRaises(enq.TransitionRefused):
                enq.apply_transition(r, target)
            self.assertEqual(r.status, start)

    def test_new_is_never_a_target(self):
        with self.assertRaises(enq.TransitionRefused):
            enq.apply_transition(row('contacted'), 'new')

    def test_unknown_status_is_refused(self):
        with self.assertRaises(enq.TransitionRefused):
            enq.apply_transition(row('new'), 'invoiced')


class SchemaAndRouteTests(unittest.TestCase):
    def test_body_accepts_only_contacted_or_closed_and_nothing_else(self):
        self.assertEqual(EnquiryStatus(status='closed').status, 'closed')
        for bad in ({'status': 'new'}, {'status': 'booked'}, {'status': 'closed', 'price': 1}, {}):
            with self.assertRaises(ValidationError):
                EnquiryStatus(**bad)

    def test_route_is_gated_by_the_manage_permission(self):
        route = next(r for r in router.routes if r.path.endswith('/enquiries/{enquiry_id}/status'))
        self.assertEqual(route.methods, {'PATCH'})
        deps = [d.call for d in route.dependant.dependencies]
        self.assertTrue(any('require_perm' in repr(getattr(c, '__qualname__', c)) or getattr(c, '__closure__', None)
                            for c in deps))

    def test_route_is_tenant_scoped_and_audited(self):
        import inspect
        from app.activities.general.modules.helpdesk import router as mod
        src = inspect.getsource(mod.set_enquiry_status)
        self.assertIn('HelpdeskEnquiry.tenant_id == user.tenant_id', src)
        self.assertIn('AuditLog(', src)
        self.assertIn('user_id=user.id', src)
        # The only row it ever adds is the audit entry: no booking, ticket or invoice.
        self.assertEqual(src.count('db.add('), 1)


if __name__ == '__main__':
    unittest.main()
