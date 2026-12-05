"""Offline tests for the visitor's own-orders read (design D7): the match is on
the last ten digits of each side, and a phone that cannot match reads nothing."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import customer_orders as co


class PhoneDigitsTests(unittest.TestCase):
    def test_it_keeps_the_last_ten_digits_of_an_e164_number(self):
        # The shared rule (app/platform/site/phone_match.py): the panel and this
        # read must resolve one phone to one value.
        self.assertEqual(co.phone_digits("+201012345678"), "1012345678")
        self.assertEqual(co.phone_digits("01012345678"), "1012345678")

    def test_a_phone_short_of_ten_digits_matches_nothing(self):
        self.assertEqual(co.phone_digits("12345"), "")
        self.assertEqual(co.phone_digits(None), "")
        self.assertEqual(co.phone_digits(""), "")


class ReadOrdersTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_short_phone_reads_nothing_and_never_queries(self):
        db = AsyncMock()
        self.assertEqual(await co.read_orders(db, "123"), [])
        db.execute.assert_not_called()

    async def test_it_matches_on_the_last_ten_digits_within_the_tenant_binding(self):
        db = AsyncMock()
        out = AsyncMock()
        out.all = lambda: []
        db.execute = AsyncMock(return_value=out)
        await co.read_orders(db, "+201012345678")
        sql, params = db.execute.await_args.args[0].text, db.execute.await_args.args[1]
        self.assertIn("FROM storefront_orders", sql)
        self.assertIn("right(regexp_replace(customer_phone, '[^0-9]', '', 'g'), 10)", sql)
        self.assertEqual(params["digits"], "1012345678")
        self.assertEqual(params["limit"], co.ORDER_LIMIT)

    async def test_it_returns_the_rows_as_dicts(self):
        db = AsyncMock()

        class Row:
            _mapping = {"order_number": "ORD-2026-1042", "status": "pending",
                        "total_amount": 10.0, "created_at": None, "delivery_type": "delivery"}

        out = AsyncMock()
        out.all = lambda: [Row()]
        db.execute = AsyncMock(return_value=out)
        rows = await co.read_orders(db, "+201012345678")
        self.assertEqual(rows[0]["order_number"], "ORD-2026-1042")
