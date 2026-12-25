"""Offline tests for the one rule that links an order to an account (design D7):
a signed-in checkout sets customer_id, a sign-in claims past guest orders by the
verified phone, and both the visitor's order history and the merchant panel read
the same two arms - the customer_id, or the last ten digits of the phone.
"""

import os
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.registry import load_all_models

load_all_models()  # mapper configuration cascades across the full registry

from app.platform.site import customer_orders as co

CID = uuid.uuid4()


def compiled(condition) -> str:
    return str(condition.compile(compile_kwargs={"literal_binds": True}))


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


class OwnerConditionTests(unittest.TestCase):
    """The condition the panel's order list uses: the same three spellings of one
    number must resolve identically, and a short number must not compare tails."""

    def test_three_spellings_of_one_number_build_the_same_condition(self):
        shapes = [co.owner_condition(CID, "+201012345678"),
                  co.owner_condition(CID, "01012345678"),
                  co.owner_condition(CID, "00201012345678")]
        texts = {compiled(shape) for shape in shapes}
        self.assertEqual(len(texts), 1)
        self.assertIn("1012345678", texts.pop())
        self.assertIn("customer_id", compiled(shapes[0]))

    def test_a_short_number_never_compares_tails(self):
        text = compiled(co.owner_condition(CID, "12345"))
        self.assertNotIn("regexp_replace", text)
        self.assertIn("customer_id", text)


class _BoundShop(unittest.IsolatedAsyncioTestCase):
    """The routes read and claim with the shop's workspace bound."""

    async def asyncSetUp(self):
        from app.platform.tenancy.context import current_tenant_id

        self._bound = current_tenant_id.set(uuid.uuid4())

    async def asyncTearDown(self):
        from app.platform.tenancy.context import current_tenant_id

        current_tenant_id.reset(self._bound)


class ReadOrdersTests(_BoundShop):
    async def test_a_short_phone_reads_nothing_and_never_queries(self):
        db = AsyncMock()
        self.assertEqual(await co.read_orders(db, "123"), [])
        db.execute.assert_not_called()

    async def test_it_matches_on_the_link_or_the_last_ten_digits(self):
        db = AsyncMock()
        out = AsyncMock()
        out.all = lambda: []
        db.execute = AsyncMock(return_value=out)
        await co.read_orders(db, "+201012345678", CID)
        sql, params = db.execute.await_args.args[0].text, db.execute.await_args.args[1]
        self.assertIn("FROM storefront_orders", sql)
        self.assertIn("customer_id = :c OR", sql)
        self.assertIn("right(regexp_replace(customer_phone, '[^0-9]', '', 'g'), 10)", sql)
        self.assertEqual(params["digits"], "1012345678")
        self.assertEqual(params["c"], CID)
        self.assertEqual(params["limit"], co.ORDER_LIMIT)

    async def test_a_signed_in_visitor_without_a_usable_phone_still_reads_by_id(self):
        db = AsyncMock()
        out = AsyncMock()
        out.all = lambda: []
        db.execute = AsyncMock(return_value=out)
        await co.read_orders(db, None, CID)
        params = db.execute.await_args.args[1]
        self.assertEqual(params["c"], CID)
        # No tail to compare, so the phone arm binds NULL and can never be true.
        self.assertIsNone(params["digits"])

    async def test_it_returns_the_rows_as_dicts(self):
        db = AsyncMock()

        class Row:
            _mapping = {"order_number": "ORD-2026-1042", "status": "pending",
                        "total_amount": 10.0, "created_at": None, "delivery_type": "delivery"}

        out = AsyncMock()
        out.all = lambda: [Row()]
        db.execute = AsyncMock(return_value=out)
        with patch("app.framework.stages.stages_for", new=AsyncMock(return_value=_stages())):
            rows = await co.read_orders(db, "+201012345678")
        self.assertEqual(rows[0]["order_number"], "ORD-2026-1042")
        self.assertEqual(rows[0]["status_shown"], "pending")
        self.assertNotIn("status_names", rows[0])

    async def test_the_visitor_reads_the_shops_names_and_only_stages_they_see(self):
        # ERP-GAPS G3: «مؤكد» renamed, «بيتحضّر» kept from customers.
        db = AsyncMock()

        class Row:
            _mapping = {"order_number": "ORD-2026-1043", "status": "preparing"}

        out = AsyncMock()
        out.all = lambda: [Row()]
        db.execute = AsyncMock(return_value=out)
        stages = _stages(confirmed={"name": "اتأكد", "name_en": "Accepted"}, preparing={"public": None})
        with patch("app.framework.stages.stages_for", new=AsyncMock(return_value=stages)):
            rows = await co.read_orders(db, "+201012345678")
        self.assertEqual(rows[0]["status_shown"], "confirmed")
        self.assertEqual(rows[0]["status_names"], {"ar": "اتأكد", "en": "Accepted"})


def _stages(**changes) -> list[dict]:
    from app.framework.stages import declared

    return [{**st, "hidden": False, "declared": {"name": st["name"], "name_en": st["name_en"], "public": st["public"]},
             **changes.get(st["id"], {})} for st in declared("website_order", None)]


class ClaimOrdersTests(_BoundShop):
    async def test_it_claims_only_unlinked_orders_with_the_same_phone(self):
        from app.platform.tenancy.context import current_tenant_id

        db = AsyncMock()
        db.execute = AsyncMock(return_value=type("R", (), {"rowcount": 2})())
        tid = uuid.uuid4()
        bound = current_tenant_id.set(tid)
        try:
            claimed = await co.claim_orders(db, CID, "01012345678")
        finally:
            current_tenant_id.reset(bound)
        sql, params = db.execute.await_args.args[0].text, db.execute.await_args.args[1]
        self.assertEqual(claimed, 2)
        self.assertIn("UPDATE storefront_orders SET customer_id = :c", sql)
        self.assertIn("tenant_id = :t AND customer_id IS NULL", sql)  # this shop's orders only, RLS or not
        self.assertIn("right(regexp_replace(customer_phone, '[^0-9]', '', 'g'), 10) = :digits", sql)
        self.assertEqual(params, {"t": tid, "c": CID, "digits": "1012345678"})

    async def test_a_second_sign_in_has_nothing_left_to_claim(self):
        db = AsyncMock()
        db.execute = AsyncMock(return_value=type("R", (), {"rowcount": 0})())
        self.assertEqual(await co.claim_orders(db, CID, "+201012345678"), 0)

    async def test_a_phone_too_short_to_match_claims_nothing_and_never_writes(self):
        db = AsyncMock()
        self.assertEqual(await co.claim_orders(db, CID, "123"), 0)
        db.execute.assert_not_called()


class UnboundTests(unittest.IsolatedAsyncioTestCase):
    async def test_with_no_workspace_bound_it_raises_instead_of_matching_nothing(self):
        # tenant_id = NULL would match no row: the visitor would silently see and claim nothing.
        from app.platform.tenancy.context import current_tenant_id

        unbound = current_tenant_id.set(None)
        try:
            db = AsyncMock()
            with self.assertRaisesRegex(RuntimeError, r"read_orders\(\) needs a bound workspace"):
                await co.read_orders(db, "+201012345678", CID)
            with self.assertRaisesRegex(RuntimeError, r"claim_orders\(\) needs a bound workspace"):
                await co.claim_orders(db, CID, "+201012345678")
            db.execute.assert_not_called()
        finally:
            current_tenant_id.reset(unbound)


if __name__ == "__main__":
    unittest.main()
