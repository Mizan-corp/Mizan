"""The product form carries the two switches the stock guard depends on.

A per-product backorder setting nobody can save is not a setting. The flag is the
product's own `allow_backorder` column, and the product
form is where a merchant turns it on. The field is declared by the inventory
module's manifest, so every workspace's product form shows it, and its key is the
one the storefront stock guard reads - pinned here so the two cannot drift apart.

It used to live in the product's `extra` JSON. That could not work: `extra` only
accepts keys a variant or the workspace declares as fields (framework/fields.py,
clean_extra), and no variant declares this one, so saving the switch was refused
with "unknown field" on every shop and the setting never persisted. A column is
there for every workspace whatever activity variant it runs.
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.schemas.product import ProductCreate, ProductOut, ProductUpdate
from app.framework.layouts import forms

KEY = "allow_backorder"


class ProductBackorderFieldTests(unittest.TestCase):
    def setUp(self):
        self.fields = {f["key"]: f for f in forms()["product"]["fields"]}

    def test_the_product_form_declares_the_toggle(self):
        self.assertIn(KEY, self.fields)

    def test_it_is_a_labelled_field_a_merchant_can_reach(self):
        field = self.fields[KEY]
        self.assertTrue(field.get("label"))
        self.assertFalse(field.get("hidden"))
        self.assertFalse(field.get("locked"))

    def test_the_product_form_can_make_a_product_counted(self):
        # The guard only applies to a counted product. The form counts one by its first
        # quantity; whether it has stock at all, and is counted, are switches of their own.
        for key in ("opening_qty", "kind", "never_count"):
            self.assertTrue(self.fields[key].get("label"))
            self.assertFalse(self.fields[key].get("hidden"))
        self.assertNotIn("stock_status", self.fields)

    def test_the_flag_is_a_product_column_the_api_can_set_and_read(self):
        # The save path is the products API: a column that the schemas do not carry
        # is as unreachable as an undeclared extra key.
        self.assertIn(KEY, Product.__table__.columns)
        self.assertIn(KEY, ProductCreate.model_fields)
        self.assertIn(KEY, ProductUpdate.model_fields)
        self.assertIn(KEY, ProductOut.model_fields)

    def test_it_defaults_to_off(self):
        # Off by default: a shop that says nothing must not oversell.
        column = Product.__table__.columns[KEY]
        self.assertFalse(column.nullable)
        self.assertEqual(str(column.server_default.arg).strip().lower(), "false")
        self.assertIs(ProductCreate.model_fields[KEY].default, False)

    def test_it_is_the_key_the_stock_guard_reads(self):
        from app.activities.general.modules.inventory.storefront import stock

        self.assertEqual(KEY, "allow_backorder")
        self.assertIn(KEY, stock.stock_state.__doc__ or "")


class ProductsAllowBackorderMigration(unittest.TestCase):
    """The column reaches a database that is already live.

    A model column with no migration is not a column: the release's migrate step
    refuses when the code expects a column the database lacks, so the flag ships
    with its own appended migration.
    """

    def test_it_is_appended_after_the_migrations_live_databases_already_applied(self):
        from app.db.migrations import MIGRATIONS

        names = [name for name, _ in MIGRATIONS]
        self.assertIn("v144_products_allow_backorder", names)
        self.assertGreater(names.index("v144_products_allow_backorder"),
                           names.index("v142_products_name_en"))

    def test_it_adds_the_column_to_products_idempotently(self):
        from app.db.migrations import MIGRATIONS

        sql = dict(MIGRATIONS)["v144_products_allow_backorder"]
        self.assertIn("ALTER TABLE products", sql)
        self.assertIn("ADD COLUMN IF NOT EXISTS allow_backorder", sql)
        self.assertIn("DEFAULT false", sql)

    def test_it_carries_over_a_flag_an_earlier_build_stored_in_extra(self):
        from app.db.migrations import MIGRATIONS

        sql = dict(MIGRATIONS)["v144_products_allow_backorder"]
        self.assertIn("extra->>'allow_backorder'", sql)



class ProductLeadDaysFieldTests(unittest.TestCase):
    """sf3 trial: «مدة التجهيز لو مش متوفر», the days a product sold without stock takes to get
    ready; the site adds them to the delivery days (site/delivery.with_lead)."""

    def test_the_form_declares_it_right_after_the_switch(self):
        keys = [f["key"] for f in forms()["product"]["fields"]]
        self.assertEqual(keys.index("lead_days"), keys.index(KEY) + 1)
        self.assertEqual(dict((f["key"], f) for f in forms()["product"]["fields"])["lead_days"]["label"],
                         "مدة التجهيز لو مش متوفر")

    def test_two_columns_the_api_sets_and_reads(self):
        for col in ("lead_days_min", "lead_days_max"):
            self.assertIn(col, Product.__table__.columns)
            self.assertIn(col, ProductCreate.model_fields)
            self.assertIn(col, ProductUpdate.model_fields)
            self.assertIn(col, ProductOut.model_fields)
        self.assertIn("clear_lead_days", ProductUpdate.model_fields)

    def test_one_number_is_that_many_days_and_the_range_is_in_order(self):
        from pydantic import ValidationError

        one = ProductUpdate(lead_days_max=3)
        self.assertEqual((one.lead_days_min, one.lead_days_max), (3, 3))
        self.assertIn("lead_days_min", one.model_dump(exclude_unset=True))
        self.assertEqual(ProductUpdate().model_dump(exclude_unset=True), {})
        with self.assertRaises(ValidationError):
            ProductUpdate(lead_days_min=4, lead_days_max=2)
        with self.assertRaises(ValidationError):
            ProductCreate(name="x", lead_days_min=91)

    def test_the_migration_is_appended_and_idempotent(self):
        from app.db.migrations import MIGRATIONS

        names = [name for name, _ in MIGRATIONS]
        self.assertGreater(names.index("v160_product_lead_days"), names.index("v155_site_document"))
        sql = dict(MIGRATIONS)["v160_product_lead_days"]
        self.assertEqual(sql.count("ADD COLUMN IF NOT EXISTS lead_days_"), 2)
        self.assertEqual(sql.count("BETWEEN 0 AND 90"), 2)


if __name__ == "__main__":
    unittest.main()
