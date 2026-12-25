"""One rule for matching orders to accounts (design D7, slice 2b + 5b).

The merchant's customers panel and the visitor's own order history must resolve
the same phone the same way. This pins the rule once - the last ten digits - and
pins that both call sites use it, so the two surfaces cannot drift apart again.
"""

import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.activities.general.modules.storefront.models import StorefrontOrder
from app.platform.site import customer_orders, customers
from app.platform.site.phone_match import PHONE_TAIL_DIGITS, phone_digits, phone_tail_expr, phone_tail_sql

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
SPELLINGS = ["01012345678", "+201012345678", "00201012345678", "0101 234 5678"]


class TheRuleTests(unittest.TestCase):
    def test_the_rule_is_ten_digits(self):
        self.assertEqual(PHONE_TAIL_DIGITS, 10)

    def test_every_spelling_of_one_number_resolves_identically(self):
        resolved = {phone_digits(value) for value in SPELLINGS}
        self.assertEqual(resolved, {"1012345678"})

    def test_a_phone_short_of_ten_digits_matches_nothing(self):
        self.assertEqual(phone_digits("123456789"), "")
        self.assertEqual(phone_digits(None), "")
        self.assertEqual(phone_digits(""), "")

    def test_two_numbers_differing_only_in_the_trunk_digit_stay_distinct(self):
        # Nine digits would collide these two; ten keeps them apart.
        self.assertNotEqual(phone_digits("01012345678"), phone_digits("01012345679"))

    def test_the_sql_and_orm_forms_carry_the_same_number(self):
        self.assertIn("right(regexp_replace(customer_phone, '[^0-9]', '', 'g'), 10)",
                      phone_tail_sql("customer_phone"))
        compiled = str(phone_tail_expr(StorefrontOrder.customer_phone).compile(
            compile_kwargs={"literal_binds": True}))
        self.assertIn("regexp_replace", compiled)
        self.assertTrue(compiled.rstrip().endswith("10)"), compiled)


class BothSidesUseItTests(unittest.IsolatedAsyncioTestCase):
    def test_the_visitor_order_read_uses_the_shared_rule(self):
        sql = customer_orders._ORDERS_SQL.text
        self.assertIn(phone_tail_sql("customer_phone"), sql)
        self.assertIn("= :digits", sql)

    async def test_the_visitor_order_read_binds_the_shared_digits(self):
        from app.platform.tenancy.context import current_tenant_id

        db = AsyncMock()
        out = AsyncMock()
        out.all = lambda: []
        db.execute = AsyncMock(return_value=out)
        bound = current_tenant_id.set(uuid.uuid4())  # the page binds the site's workspace first
        try:
            await customer_orders.read_orders(db, "+201012345678")
        finally:
            current_tenant_id.reset(bound)
        self.assertEqual(db.execute.await_args.args[1]["digits"], phone_digits("01012345678"))

    async def test_the_panel_matches_the_same_digits(self):
        customer = SimpleNamespace(
            id=uuid.uuid4(), phone_e164="+201012345678", name="Ammar",
            verified_at=None, last_seen_at=None, created_at=None)

        def _one():
            out = AsyncMock()
            out.scalar_one_or_none = lambda: customer
            out.scalars = lambda: SimpleNamespace(all=lambda: [])
            return out

        db = AsyncMock()
        db.execute = AsyncMock(return_value=_one())
        await customers.customer_orders(customer_id=customer.id, db=db,
                                        user=SimpleNamespace(tenant_id=TID))
        compiled = str(db.execute.call_args_list[1][0][0].compile(
            compile_kwargs={"literal_binds": True}))
        self.assertIn(phone_digits(customer.phone_e164), compiled)
        self.assertIn("regexp_replace", compiled)
        # D7's other arm: an order the checkout linked to this account is this
        # customer's whatever phone it carries.
        self.assertIn("storefront_orders.customer_id", compiled)

    async def test_the_panel_counts_orders_under_the_same_key(self):
        customer = SimpleNamespace(
            id=uuid.uuid4(), phone_e164="+201012345678", name="Ammar",
            verified_at=None, last_seen_at=None, created_at=None)
        # Grouped by the two arms of D7's rule: the customer_id an order carries
        # and the phone tail it was placed with.
        rows = [(customer.id, "1012345678", 3, None)]

        def _first():
            out = AsyncMock()
            out.scalars = lambda: SimpleNamespace(all=lambda: [customer])
            return out

        def _second():
            out = AsyncMock()
            out.all = lambda: rows
            return out

        db = AsyncMock()
        db.execute = AsyncMock(side_effect=[_first(), _second()])
        out = await customers.list_customers(search=None, page=1, page_size=50, db=db,
                                             user=SimpleNamespace(tenant_id=TID))
        self.assertEqual(out["items"][0]["orders_count"], 3)
        count_sql = str(db.execute.call_args_list[1][0][0].compile(
            compile_kwargs={"literal_binds": True}))
        self.assertIn("storefront_orders.customer_id", count_sql)
        self.assertIn(phone_digits(customer.phone_e164), count_sql)
