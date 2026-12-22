"""products.name_en reaches a database that is already past v26.

The column was first written into v26_model_column_backfill, a migration every live
database had applied long before the column existed there, so the statement never ran
and the release's migrate step refused: "columns the code expects but the database
lacks: products.name_en". A migration appended after v141 is what reaches those
databases.
"""
import unittest

from app.db.migrations import MIGRATIONS


class ProductsNameEnMigration(unittest.TestCase):
    def test_it_comes_after_the_last_migration_that_database_already_applied(self):
        # Later migrations may follow it; what matters is that it is not v26, which every
        # live database had already applied when the column was added there.
        names = [name for name, _ in MIGRATIONS]
        self.assertGreater(names.index("v142_products_name_en"), names.index("v141_site_page_home"))

    def test_it_adds_the_column_to_products(self):
        sql = dict(MIGRATIONS)["v142_products_name_en"]
        self.assertIn("ALTER TABLE products", sql)
        self.assertIn("ADD COLUMN IF NOT EXISTS name_en", sql)

    def test_it_is_idempotent(self):
        # Production may already carry the column from a fresh install; the migration
        # must be safe to run there too.
        self.assertIn("IF NOT EXISTS", dict(MIGRATIONS)["v142_products_name_en"])
