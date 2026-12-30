"""Offline tests for the account orders block (docs/storefront-accounts-design.md
D7): the signed-in visitor's own orders and statuses, read-only, with an inert
sample in previews and no list at all when nobody is signed in."""

import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.render import render_page

CONTENT = {
    "en": {
        "title": "Your orders",
        "empty_text": "You have not placed an order yet.",
        "signin_text": "Sign in to see your orders.",
        "status_pending": "Pending",
        "status_confirmed": "Confirmed",
        "status_preparing": "Preparing",
        "status_out_for_delivery": "Out for delivery",
        "status_completed": "Completed",
        "status_cancelled": "Cancelled",
    }
}


def tree(**over):
    node = {"id": "ord01", "type": "account_orders", "settings": {}, "content": CONTENT}
    node.update(over)
    return node


def render(account, node=None):
    return render_page(node or tree(), lang="en", validate=False, account=account)


BASE = {"post_base": "/account/site/account", "state": "signed_in", "error": False,
        "name": None, "phone": None}

ORDERS = [
    {"order_number": "ORD-2026-1042", "status": "out_for_delivery", "total_amount": 249.5,
     "created_at": datetime(2026, 12, 3, 9, 30, tzinfo=timezone.utc), "delivery_type": "delivery"},
    {"order_number": "ORD-2026-1038", "status": "completed", "total_amount": 80.0,
     "created_at": datetime(2026, 11, 28, 18, 5, tzinfo=timezone.utc), "delivery_type": "delivery"},
]


class InertSampleTests(unittest.TestCase):
    def test_previews_get_a_sample_with_no_form_element(self):
        html = render(None)
        self.assertNotIn("<form", html)
        self.assertIn("mz-form-inert", html)
        self.assertIn("Your orders", html)
        self.assertIn("ORD-2026-1042", html)
        self.assertIn("mz-order-row", html)

    def test_the_sample_never_names_a_real_order_endpoint(self):
        self.assertNotIn("/address/", render(None))


class DayTests(unittest.TestCase):
    def test_an_order_made_after_midnight_in_cairo_has_that_day(self):
        made = datetime(2026, 12, 31, 22, 30, tzinfo=timezone.utc)
        html = render({**BASE, "orders": [{**ORDERS[0], "created_at": made}]})
        self.assertIn("2027-01-01", html)
        self.assertNotIn("2026-12-31", html)


class SignedOutTests(unittest.TestCase):
    def test_it_asks_the_visitor_to_sign_in(self):
        html = render({**BASE, "state": "signed_out"})
        self.assertIn("Sign in to see your orders.", html)
        self.assertNotIn("ORD-2026-1042", html)


class SignedInTests(unittest.TestCase):
    def account(self, **over):
        return {**BASE, "orders": ORDERS, **over}

    def test_it_lists_each_order_with_its_status_and_total(self):
        html = render(self.account())
        self.assertIn("ORD-2026-1042", html)
        self.assertIn("Out for delivery", html)
        self.assertIn("249.50 EGP", html)
        self.assertIn("ORD-2026-1038", html)
        self.assertIn("Completed", html)

    def test_an_exact_total_from_the_database_is_shown(self):
        # E1-01: totals are numeric(14,2), so the database hands back a Decimal.
        from decimal import Decimal

        orders = [dict(ORDERS[0], total_amount=Decimal("1855.10"))]
        self.assertIn("1,855.10 EGP", render(self.account(orders=orders)))

    def test_a_total_reads_as_the_shop_writes_money(self):
        # sf5 follow-up 2: the list wrote "265.00" with no currency. The Wirya orders are 265.00 and
        # 315.00; the piastres show only when there are some (money.format, E1-03).
        from decimal import Decimal

        orders = [dict(ORDERS[0], total_amount=Decimal("265.00")), dict(ORDERS[1], total_amount=Decimal("315.00"))]
        english = render(self.account(orders=orders))
        self.assertIn('<span class="mz-order-total">265 EGP</span>', english)
        self.assertIn('<span class="mz-order-total">315 EGP</span>', english)
        self.assertNotIn("265.00", english)
        arabic = render_page(tree(), lang="ar", validate=False, account=self.account(orders=orders))
        self.assertIn('<span class="mz-order-total">265 ج.م</span>', arabic)

    def test_it_shows_the_date_the_order_was_placed(self):
        html = render(self.account())
        self.assertIn("2026-12-03", html)
        self.assertIn("2026-11-28", html)

    def test_an_unknown_status_falls_back_to_a_readable_word(self):
        orders = [dict(ORDERS[0], status="refunded_partly")]
        html = render(self.account(orders=orders))
        self.assertIn("Refunded partly", html)

    def test_the_empty_state_says_so_and_lists_nothing(self):
        html = render(self.account(orders=[]))
        self.assertIn("You have not placed an order yet.", html)
        self.assertNotIn("mz-order-row", html)

    def test_a_missing_total_renders_blank_rather_than_zero(self):
        orders = [{"order_number": "ORD-2026-1", "status": "pending", "total_amount": None,
                   "created_at": None}]
        html = render(self.account(orders=orders))
        self.assertIn("ORD-2026-1", html)
        self.assertNotIn("0.00", html)

    def test_a_hostile_order_number_is_escaped(self):
        orders = [dict(ORDERS[0], order_number="<script>alert(1)</script>")]
        html = render(self.account(orders=orders))
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
