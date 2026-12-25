"""A boot does not walk 327 tables to learn that they are all already there; production never walks.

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
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

from app import factory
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


class ProductionBootTest(unittest.IsolatedAsyncioTestCase):
    """APP_ENV=production, the server's API slots: a boot runs no DDL (SYSTEM-REVIEW R4).

    create_all at boot made a model's table after the release's migrations, so it never got
    row-level security. Now a table the models declare and the database lacks stops the boot (the
    release never moves traffic to a slot that did not start); local stacks and CI still create it.
    """

    @staticmethod
    def _database(missing: list[str]):
        conn = MagicMock()
        conn.execute = AsyncMock(return_value=MagicMock(scalar_one=lambda: len(missing),
                                                        scalars=lambda: iter(missing)))
        conn.run_sync = AsyncMock()

        @asynccontextmanager
        async def begin():
            yield conn

        return conn, MagicMock(begin=begin)

    async def test_a_missing_table_stops_the_boot_instead_of_being_created(self):
        conn, engine = self._database(["whatsapp_message_log"])
        app = factory.create_app(title="boot", routers=[], create_tables=True)
        with patch.object(factory, "engine", engine), patch.object(factory.settings, "APP_ENV", "production"):
            with self.assertRaisesRegex(RuntimeError, r"refused: 1 of the .*\(whatsapp_message_log\)"):
                async with app.router.lifespan_context(app):
                    pass
        conn.run_sync.assert_not_awaited()

    async def test_a_complete_database_boots_without_ddl(self):
        conn, engine = self._database([])
        with patch.object(factory, "engine", engine), patch.object(factory.settings, "APP_ENV", "production"):
            await factory.prepare_tables()
        conn.run_sync.assert_not_awaited()
        self.assertEqual([c for c in conn.execute.await_args_list if "ALTER" in str(c.args[0])], [])

    async def test_outside_production_a_missing_table_is_still_created(self):
        conn, engine = self._database(["whatsapp_message_log"])
        with patch.object(factory, "engine", engine), patch.object(factory.settings, "APP_ENV", "development"):
            await factory.prepare_tables()
        conn.run_sync.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
