"""The storefront stock guard's rules (shop must not sell past zero).

A shop could take any quantity and the checkout created the order anyway, so a
tracked product's balance went negative without a word. The rules here are the
ones a merchant expects: a line above what is on hand is refused, unless the
product is allowed to backorder or is not stock-counted at all. The refusal
itself (redirect + notice) is pinned in the website backend's
test_public_stock_guard.py; this file pins the arithmetic and the flag.
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.activities.general.modules.inventory.storefront.stock import (
    allows_backorder, exceeds_available)


class StockGuardRuleTests(unittest.TestCase):
    def test_untracked_product_is_never_exceeded(self):
        # None is "not stock-counted" - the product is always sellable, whatever
        # the requested quantity is.
        self.assertFalse(exceeds_available(None, 1, False))
        self.assertFalse(exceeds_available(None, 999, False))

    def test_request_above_the_balance_is_exceeded(self):
        self.assertTrue(exceeds_available(0, 1, False))
        self.assertTrue(exceeds_available(2, 3, False))

    def test_request_at_or_below_the_balance_is_fine(self):
        self.assertFalse(exceeds_available(1, 1, False))
        self.assertFalse(exceeds_available(5, 3, False))

    def test_a_negative_balance_counts_as_zero(self):
        # The oversold product from the rebuild test: -1 on hand serves nothing.
        self.assertTrue(exceeds_available(-1, 1, False))
        self.assertFalse(exceeds_available(-1, 0, False))

    def test_backorder_flag_allows_selling_past_zero(self):
        self.assertTrue(allows_backorder(True))
        self.assertFalse(exceeds_available(0, 5, True))

    def test_only_a_real_boolean_true_enables_backorders(self):
        # The flag is a boolean column, but it arrives from a JSON API and a stale
        # client: a string or a number is a client mistake, and it must not
        # silently allow overselling.
        for value in ("true", 1, "yes", None, 0, ""):
            self.assertFalse(allows_backorder(value), value)
            self.assertTrue(exceeds_available(0, 1, value), value)

    def test_the_default_is_off(self):
        self.assertFalse(allows_backorder(False))
        self.assertTrue(exceeds_available(0, 1))


if __name__ == "__main__":
    unittest.main()
