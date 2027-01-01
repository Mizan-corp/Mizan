"""Offline tests for the Website tab's customers panel
(app/platform/site/customers.py): pending codes are only the unused, unexpired,
plaintext rows inside the caller's workspace; the customer list counts orders by
phone tail; a customer of another workspace is a 404."""

import os
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException

from app.models.registry import load_all_models

load_all_models()  # mapper configuration cascades across the full registry

from app.platform.site import customers

TID = uuid.uuid4()
OTHER_TID = uuid.uuid4()
NOW = datetime.now(timezone.utc)


def result_scalars(value):
    r = MagicMock()
    r.scalars.return_value.all.return_value = value
    return r


def result_rows(rows):
    r = MagicMock()
    r.all.return_value = rows
    return r


def result_one(value):
    r = MagicMock()
    r.scalar_one_or_none.return_value = value
    return r


def db_with(*results):
    db = AsyncMock()
    db.execute.side_effect = list(results)
    return db


def compiled(stmt) -> str:
    return str(stmt.compile(compile_kwargs={"literal_binds": True}))


def make_code(**over):
    now = datetime.now(timezone.utc)  # not NOW: the code lives 4 minutes, and the whole run takes longer
    c = SimpleNamespace(
        id=uuid.uuid4(), tenant_id=TID, phone_e164="+201012345678", code_plain="123456",
        code_hash="h", code_salt="s", attempts=0, sent_via="merchant_visible",
        expires_at=now + timedelta(minutes=4), used_at=None, created_at=now,
    )
    for k, v in over.items():
        setattr(c, k, v)
    return c


def make_customer(**over):
    c = SimpleNamespace(
        id=uuid.uuid4(), tenant_id=TID, phone_e164="+201012345678", name="منى",
        verified_at=NOW, last_seen_at=NOW, created_at=NOW, updated_at=None,
    )
    for k, v in over.items():
        setattr(c, k, v)
    return c


def make_order(**over):
    o = SimpleNamespace(
        id=uuid.uuid4(), tenant_id=TID, order_number="WEB-1001", customer_name="منى",
        customer_phone="01012345678", customer_email=None, delivery_type="delivery",
        delivery_address="عنوان", table_number=None, notes=None, subtotal=100.0,
        delivery_fee=30.0, discount_amount=0.0, coupon_code=None, total_amount=130.0,
        status="pending", payment_method="cod", payment_status="unpaid", created_at=NOW,
        items=[SimpleNamespace(product_name="عصير", unit_price=25.0, quantity=2.0,
                               total_price=50.0, notes=None)],
    )
    for k, v in over.items():
        setattr(o, k, v)
    return o


# send_ceiling.last_reached's query in a shop that never reached it: one row of nothing.
NEVER_REACHED = MagicMock(first=MagicMock(return_value=SimpleNamespace(reached_at=None, kept=0)))


class PendingCodeTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_unused_unexpired_plaintext_codes_in_the_workspace(self):
        db = db_with(result_scalars([make_code()]), result_rows([]), NEVER_REACHED)
        user = SimpleNamespace(tenant_id=TID)
        out = await customers.list_pending_codes(db=db, user=user)
        self.assertTrue(out["interim"])
        self.assertIsNone(out["ceiling"])
        self.assertEqual(len(out["items"]), 1)
        item = out["items"][0]
        self.assertEqual(item["code"], "123456")
        self.assertEqual(item["phone_e164"], "+201012345678")
        self.assertGreater(item["seconds_left"], 0)
        self.assertLessEqual(item["seconds_left"], 300)
        query = compiled(db.execute.call_args_list[0][0][0])
        self.assertIn(TID.hex, query.replace("-", ""))
        self.assertIn("used_at IS NULL", query)
        self.assertIn("expires_at >", query)
        self.assertIn("code_plain IS NOT NULL", query)

    async def test_pending_code_carries_the_known_customer_name(self):
        db = db_with(result_scalars([make_code()]), result_rows([("+201012345678", "منى")]), NEVER_REACHED)
        user = SimpleNamespace(tenant_id=TID)
        out = await customers.list_pending_codes(db=db, user=user)
        self.assertEqual(out["items"][0]["customer_name"], "منى")

    async def test_no_codes_skips_the_name_lookup(self):
        db = db_with(result_scalars([]), NEVER_REACHED)
        user = SimpleNamespace(tenant_id=TID)
        out = await customers.list_pending_codes(db=db, user=user)
        self.assertEqual(out["items"], [])
        self.assertEqual(db.execute.await_count, 2)  # the codes, and the ceiling on sent ones


class SenderStatusTests(unittest.IsolatedAsyncioTestCase):
    """The panel's sender line: the fallback says so, and a WhatsApp session
    reports its own state once, then from a short cache."""

    def setUp(self):
        customers._sender_cache.clear()

    async def test_the_default_channel_is_the_merchant_visible_fallback(self):
        user = SimpleNamespace(tenant_id=TID)
        out = await customers.sender_status(user=user)
        self.assertEqual(out["channel"], "merchant_visible")
        self.assertIsNone(out["state"])
        self.assertFalse(out["ready"])

    async def test_a_ready_whatsapp_session_is_reported_and_cached(self):
        class Sender:
            channel = "whatsapp"
            cache_key = "http://gw|otp"
            calls = 0

            async def session_state(self):
                type(self).calls += 1
                return "ready"

        with patch.object(customers, "build_code_sender", return_value=Sender()), \
                patch.object(customers, "WhatsAppSender", Sender):
            user = SimpleNamespace(tenant_id=TID)
            first = await customers.sender_status(user=user)
            second = await customers.sender_status(user=user)
        self.assertEqual(first, {"channel": "whatsapp", "state": "ready", "ready": True})
        self.assertEqual(second, first)
        self.assertEqual(Sender.calls, 1)  # the second answer came from the cache

    async def test_a_dropped_session_reports_its_state(self):
        class Sender:
            channel = "whatsapp"
            cache_key = "http://gw|otp"

            async def session_state(self):
                return "disconnected"

        with patch.object(customers, "build_code_sender", return_value=Sender()), \
                patch.object(customers, "WhatsAppSender", Sender):
            user = SimpleNamespace(tenant_id=TID)
            out = await customers.sender_status(user=user)
        self.assertEqual(out["state"], "disconnected")
        self.assertFalse(out["ready"])


class CustomerListTests(unittest.IsolatedAsyncioTestCase):
    async def test_list_is_workspace_scoped_and_counts_orders(self):
        customer = make_customer()
        db = db_with(
            result_scalars([customer]),
            result_rows([(customer.id, "1012345678", 2, NOW)]),
        )
        user = SimpleNamespace(tenant_id=TID)
        out = await customers.list_customers(page=1, page_size=50, db=db, user=user)
        self.assertEqual(len(out["items"]), 1)
        item = out["items"][0]
        self.assertEqual(item["orders_count"], 2)
        self.assertEqual(item["name"], "منى")
        self.assertIsNotNone(item["last_order_at"])
        query = compiled(db.execute.call_args_list[0][0][0])
        self.assertIn(TID.hex, query.replace("-", ""))
        # The count query is workspace scoped too, and groups on the two things that
        # can link an order to a customer: its customer_id and the shared phone tail
        # (phone_match.PHONE_TAIL_DIGITS) - the same rule the account page reads.
        count_query = compiled(db.execute.call_args_list[1][0][0])
        self.assertIn(TID.hex, count_query.replace("-", ""))
        self.assertIn("regexp_replace", count_query)
        self.assertIn("customer_id", count_query)
        self.assertIn("GROUP BY", count_query.upper())

    async def test_a_linked_order_with_another_phone_still_counts(self):
        # D7: a signed-in order carries the customer_id even when the visitor typed
        # someone else's number (a gift), so it must count under the account.
        customer = make_customer()
        db = db_with(
            result_scalars([customer]),
            result_rows([(customer.id, "5555555555", 3, NOW)]),
        )
        user = SimpleNamespace(tenant_id=TID)
        out = await customers.list_customers(page=1, page_size=50, db=db, user=user)
        self.assertEqual(out["items"][0]["orders_count"], 3)

    async def test_a_guest_order_and_a_linked_order_both_count_once_each(self):
        customer = make_customer()
        db = db_with(
            result_scalars([customer]),
            result_rows([
                (customer.id, "5555555555", 1, NOW),   # linked, another phone
                (None, "1012345678", 2, NOW),          # guest, same phone
            ]),
        )
        user = SimpleNamespace(tenant_id=TID)
        out = await customers.list_customers(page=1, page_size=50, db=db, user=user)
        self.assertEqual(out["items"][0]["orders_count"], 3)

    async def test_a_customer_without_orders_reads_zero(self):
        db = db_with(result_scalars([make_customer()]), result_rows([]))
        user = SimpleNamespace(tenant_id=TID)
        out = await customers.list_customers(page=1, page_size=50, db=db, user=user)
        self.assertEqual(out["items"][0]["orders_count"], 0)
        self.assertIsNone(out["items"][0]["last_order_at"])

    async def test_search_is_workspace_scoped(self):
        db = db_with(result_scalars([]), result_rows([]))
        user = SimpleNamespace(tenant_id=TID)
        await customers.list_customers(search="منى", page=1, page_size=50, db=db, user=user)
        query = compiled(db.execute.call_args_list[0][0][0])
        self.assertIn(TID.hex, query.replace("-", ""))
        self.assertIn("%منى%", query)

    async def test_search_by_digits_matches_the_phone(self):
        db = db_with(result_scalars([]), result_rows([]))
        user = SimpleNamespace(tenant_id=TID)
        await customers.list_customers(search="01012345678", page=1, page_size=50, db=db, user=user)
        query = compiled(db.execute.call_args_list[0][0][0])
        self.assertIn("%01012345678%", query)


class CustomerOrderTests(unittest.IsolatedAsyncioTestCase):
    async def test_orders_match_on_the_phone_tail(self):
        customer = make_customer()
        db = db_with(result_one(customer), result_scalars([make_order()]))
        user = SimpleNamespace(tenant_id=TID)
        stages = [{"id": "pending", "name": "جديد", "name_en": "New", "kind": "open", "public": 1, "hidden": False,
                   "required": True, "notify": False},
                  {"id": "confirmed", "name": "اتأكد", "name_en": "Accepted", "kind": "active", "public": 2,
                   "hidden": False, "required": False, "notify": True}]
        with patch.object(customers, "_stages", AsyncMock(return_value=stages)):
            out = await customers.customer_orders(customer_id=customer.id, db=db, user=user)
        self.assertEqual(len(out["items"]), 1)
        self.assertEqual(out["items"][0]["order_number"], "WEB-1001")
        # The workspace's stage names come with the orders (ERP-GAPS G3): renamed «اتأكد» / "Accepted".
        self.assertEqual([(st["id"], st["name"], st["name_en"]) for st in out["stages"]],
                         [("pending", "جديد", "New"), ("confirmed", "اتأكد", "Accepted")])
        self.assertEqual(out["items"][0]["items"][0]["product_name"], "عصير")
        query = compiled(db.execute.call_args_list[1][0][0])
        self.assertIn(TID.hex, query.replace("-", ""))
        self.assertIn("regexp_replace", query)
        self.assertIn("012345678", query)
        # Both arms of the shared rule: the link a signed-in checkout writes, and
        # the phone tail that claims a guest order (customer_orders.owner_condition).
        self.assertIn("customer_id", query)

    async def test_a_missing_customer_is_404(self):
        db = db_with(result_one(None))
        user = SimpleNamespace(tenant_id=TID)
        with self.assertRaises(HTTPException) as ctx:
            await customers.customer_orders(customer_id=uuid.uuid4(), db=db, user=user)
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(db.execute.await_count, 1)

    async def test_a_foreign_customer_is_404_and_reads_no_orders(self):
        # The lookup filters on the caller's workspace, so another tenant's row
        # simply does not come back - and no order query runs afterwards.
        db = db_with(result_one(None))
        user = SimpleNamespace(tenant_id=OTHER_TID)
        with self.assertRaises(HTTPException) as ctx:
            await customers.customer_orders(customer_id=uuid.uuid4(), db=db, user=user)
        self.assertEqual(ctx.exception.status_code, 404)
        query = compiled(db.execute.call_args_list[0][0][0])
        self.assertIn(OTHER_TID.hex, query.replace("-", ""))
        self.assertEqual(db.execute.await_count, 1)


if __name__ == "__main__":
    unittest.main()
