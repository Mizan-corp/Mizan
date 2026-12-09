"""The product form carries the two switches the stock guard depends on.

A per-product backorder setting nobody can reach is not a setting: the flag lives
in the product's `extra` JSON (`allow_backorder`), and the product form is where a
merchant turns it on. The field is declared by the inventory module's manifest, so
every workspace's product form shows it, and its key is the one the storefront
stock guard reads - pinned here so the two cannot drift apart. The control itself
(a switch bound to `extra.allow_backorder`) is pinned in the ERP frontend's
BackorderSwitch.test.tsx.
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.activities.general.modules.inventory.storefront.stock import BACKORDER_KEY
from app.framework.layouts import forms


class ProductBackorderFieldTests(unittest.TestCase):
    def setUp(self):
        self.fields = {f["key"]: f for f in forms()["product"]["fields"]}

    def test_the_product_form_declares_the_toggle(self):
        self.assertIn(BACKORDER_KEY, self.fields)

    def test_it_is_a_labelled_field_a_merchant_can_reach(self):
        field = self.fields[BACKORDER_KEY]
        self.assertTrue(field.get("label"))
        self.assertFalse(field.get("hidden"))
        self.assertFalse(field.get("locked"))

    def test_the_product_form_declares_the_tracking_switch(self):
        # The guard only applies to a product that is stock-counted, and nothing in
        # the ERP could mark one: without this field the guard could never fire.
        self.assertIn("stock_status", self.fields)
        self.assertTrue(self.fields["stock_status"].get("label"))
        self.assertFalse(self.fields["stock_status"].get("hidden"))

    def test_the_form_key_is_the_one_the_stock_guard_reads(self):
        # One key, two sides: the form writes extra.allow_backorder, the guard reads it.
        self.assertEqual(BACKORDER_KEY, "allow_backorder")
        self.assertIn(BACKORDER_KEY, self.fields)


if __name__ == "__main__":
    unittest.main()
