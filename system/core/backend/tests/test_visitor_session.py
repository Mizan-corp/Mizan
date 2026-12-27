"""Offline tests for reading the signed-in visitor from a session cookie
(app/platform/site/visitor_session.py, design D4): a missing, unknown or expired
token is nobody, a live one is that customer, and the sliding expiry is written at
most once an hour."""

import hashlib
import os
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import visitor_session
from app.platform.tenancy.context import current_tenant_id

NOW = datetime.now(timezone.utc)


def db_first(row):
    db = AsyncMock()
    result = MagicMock()
    result.first.return_value = row
    db.execute.return_value = result
    return db


def row(last_seen):
    return SimpleNamespace(session_id=uuid.uuid4(), customer_id=uuid.uuid4(),
                           last_seen_at=last_seen, phone_e164="+201012345678", name="منى")


class ReadVisitorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tid = uuid.uuid4()
        self._bound = current_tenant_id.set(self.tid)  # the routes bind the site's workspace first

    async def asyncTearDown(self):
        current_tenant_id.reset(self._bound)

    async def test_with_no_workspace_bound_it_raises_instead_of_signing_the_visitor_out(self):
        # tenant_id = NULL would match no row: every signed-in visitor would silently be nobody.
        current_tenant_id.set(None)
        db = db_first(row(NOW))
        with self.assertRaisesRegex(RuntimeError, "needs a bound workspace"):
            await visitor_session.read_visitor(db, "tok")
        db.execute.assert_not_called()

    async def test_no_token_is_nobody_and_no_query(self):
        db = db_first(None)
        visitor, wrote = await visitor_session.read_visitor(db, None)
        self.assertIsNone(visitor)
        self.assertFalse(wrote)
        db.execute.assert_not_called()

    async def test_an_empty_token_is_nobody(self):
        db = db_first(None)
        visitor, wrote = await visitor_session.read_visitor(db, "")
        self.assertIsNone(visitor)
        self.assertFalse(wrote)
        db.execute.assert_not_called()

    async def test_a_live_session_is_the_customer(self):
        db = db_first(row(NOW))
        visitor, wrote = await visitor_session.read_visitor(db, "tok")
        self.assertEqual(visitor["phone_e164"], "+201012345678")
        self.assertEqual(visitor["name"], "منى")
        self.assertFalse(wrote)
        query = db.execute.call_args_list[0].args
        self.assertIn("site_customer_sessions", query[0].text)
        self.assertIn("expires_at > now()", query[0].text)
        # The lookup uses the hash of the token, never the token itself.
        self.assertEqual(query[1]["h"], hashlib.sha256(b"tok").hexdigest())
        self.assertIn("s.tenant_id = :tid", query[0].text)
        self.assertEqual(query[1]["tid"], self.tid)

    async def test_an_unknown_or_expired_token_is_nobody(self):
        db = db_first(None)
        visitor, wrote = await visitor_session.read_visitor(db, "tok")
        self.assertIsNone(visitor)
        self.assertFalse(wrote)

    async def test_a_stale_session_slides_its_expiry(self):
        db = db_first(row(NOW - timedelta(hours=3)))
        visitor, wrote = await visitor_session.read_visitor(db, "tok")
        self.assertIsNotNone(visitor)
        self.assertTrue(wrote)
        update = db.execute.call_args_list[1].args
        self.assertIn("UPDATE site_customer_sessions", update[0].text)
        self.assertEqual(update[1]["ttl"], visitor_session.SESSION_TTL_SECONDS)

    async def test_a_session_touched_recently_is_not_rewritten(self):
        db = db_first(row(NOW - timedelta(minutes=5)))
        visitor, wrote = await visitor_session.read_visitor(db, "tok")
        self.assertIsNotNone(visitor)
        self.assertFalse(wrote)
        self.assertEqual(db.execute.await_count, 1)


if __name__ == "__main__":
    unittest.main()
