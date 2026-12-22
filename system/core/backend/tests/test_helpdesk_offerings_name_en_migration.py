"""helpdesk_offerings.name_en reaches a database that is already past v142.

Same shape and same reason as v142_products_name_en: the column is new, the model expects
it, and the migrate step refuses a database whose columns do not match the code. A fresh
install gets it from the tracked table contract; a live database needs a migration appended
after v142.
"""
import unittest

from app.db.migrations import MIGRATIONS


class HelpdeskOfferingsNameEnMigration(unittest.TestCase):
    def test_it_comes_after_the_migration_that_database_already_applied(self):
        # Later migrations follow it; what matters is that it is appended after v142,
        # which every live database had already applied when the column was added to
        # the model. Pinning "the last migration" instead broke the moment the next
        # migration landed, which says nothing about whether this one reaches a live
        # database.
        names = [name for name, _ in MIGRATIONS]
        self.assertGreater(names.index("v143_helpdesk_offerings_name_en"),
                           names.index("v142_products_name_en"))

    def test_it_adds_the_column_to_the_offerings_table(self):
        sql = dict(MIGRATIONS)["v143_helpdesk_offerings_name_en"]
        self.assertIn("ALTER TABLE helpdesk_offerings", sql)
        self.assertIn("ADD COLUMN IF NOT EXISTS name_en", sql)

    def test_it_is_idempotent(self):
        self.assertIn("IF NOT EXISTS", dict(MIGRATIONS)["v143_helpdesk_offerings_name_en"])

    def test_the_tracked_table_contract_carries_the_column_too(self):
        # create_all adopts the ORM table against this contract by exact column match.
        from pathlib import Path
        sql = (Path(__file__).resolve().parents[1] / "app" / "activities" / "general" /
               "modules" / "helpdesk" / "migrations" / "001_offerings.sql").read_text()
        self.assertIn("name_en varchar(256)", sql)
