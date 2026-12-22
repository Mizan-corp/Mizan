"""A production boot does not walk 327 tables to learn that they are all already there.

`create_all` is a development convenience: it asks the database about every table in the metadata,
one round trip each, and on a database that is at head it can only find them in place. On the
server that walk is a large part of the ~40 s an API took to boot, on a box that is short of
memory and swapping - at the exact moment a release has the least room.

The replacement is one query, with the declared names passed as an array, asking which of them are
not there. It is exact: a database that happens to hold other tables cannot make it skip one of
ours. And it is deliberately one-sided - anything but a clean "none missing", including a query
that fails, runs `create_all` exactly as before. A slow boot is a nuisance; a database without its
tables is an outage.
"""
import unittest
from unittest.mock import AsyncMock, MagicMock

from app.factory import create_all_needed, missing_tables


class CreateAllDecisionTest(unittest.TestCase):
    def test_nothing_missing_skips_the_walk(self):
        self.assertFalse(create_all_needed(0))

    def test_a_first_boot_on_an_empty_database_walks(self):
        self.assertTrue(create_all_needed(327))

    def test_a_release_that_adds_one_table_walks(self):
        self.assertTrue(create_all_needed(1))

    def test_an_unanswered_question_walks(self):
        self.assertTrue(create_all_needed(None))


class MissingTablesTest(unittest.IsolatedAsyncioTestCase):
    async def test_every_declared_name_goes_in_one_query(self):
        conn = MagicMock()
        conn.execute = AsyncMock(return_value=MagicMock(scalar_one=lambda: 0))
        self.assertEqual(await missing_tables(conn, ["products", "sales", "parties"]), 0)
        self.assertEqual(conn.execute.await_count, 1)
        statement, params = conn.execute.await_args.args
        self.assertIn("to_regclass", str(statement))
        self.assertEqual(params, {"names": ["products", "sales", "parties"]})

    async def test_a_failed_query_means_create_all_runs(self):
        conn = MagicMock()
        conn.execute = AsyncMock(side_effect=RuntimeError("the database said no"))
        self.assertIsNone(await missing_tables(conn, ["products"]))


if __name__ == "__main__":
    unittest.main()
