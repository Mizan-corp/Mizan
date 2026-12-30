"""The pool survives a slow database (app/db/base.py).

On 2026-12-30 the box's disk slowed queries past the 15 s the pool waited for a connection; every
connection stayed busy with a query still running, the pool never came back by itself and the API
answered 503 until someone restarted it. So the pool is larger, a statement may not run longer than
DB_STATEMENT_TIMEOUT_MS (the server cancels it and the connection returns to the pool), a connection
left inside a transaction is not held forever, and migrations - which are not requests - lift the
statement limit for their own transaction.

The engine is read in a subprocess: app.core.config's settings are a singleton built at import, so
each case needs its own interpreter (test_models_registry.py does the same).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]

PROBE = """
import asyncio, json
from app.db import base

pool = base.engine.pool
print(json.dumps({
    "pool_size": pool.size(),
    "max_overflow": pool._max_overflow,
    "pool_timeout": pool._timeout,
    "recycle": pool._recycle,
    "pre_ping": pool._pre_ping,
    "server_settings": base._connect_args["server_settings"],
    "statement_timeout": base.STATEMENT_TIMEOUT_MS,
    "idle_in_transaction_timeout": base.IDLE_IN_TRANSACTION_TIMEOUT_MS,
    "settings": {"pool_size": base.settings.DB_POOL_SIZE, "pool_timeout": base.settings.DB_POOL_TIMEOUT,
                 "statement_timeout_ms": base.settings.DB_STATEMENT_TIMEOUT_MS},
}))

class Conn:
    def __init__(self):
        self.statements = []
    async def execute(self, statement):
        self.statements.append(str(statement))

async def main():
    from app.db import migrate
    conn = Conn()
    await base.allow_long_statements(conn)
    conn_migrate = Conn()
    await migrate._allow_long_statements(conn_migrate)   # what a migration transaction calls
    print(json.dumps({"long_statements": conn.statements, "migrate_long_statements": conn_migrate.statements}))

asyncio.run(main())
"""


def _probe(**env: str) -> dict:
    base_env = {
        "PATH": os.environ["PATH"],
        "DATABASE_URL": "postgresql+asyncpg://u:p@localhost:5432/mizan",
        "SECRET_KEY": "test-secret-key-not-for-production-32ch",
    }
    result = subprocess.run([sys.executable, "-c", PROBE], cwd=BACKEND, env={**base_env, **env},
                            capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    engine, statements = (json.loads(line) for line in result.stdout.strip().splitlines()[-2:])
    return {**engine, **statements}


class PoolSettings(unittest.TestCase):
    def test_the_pool_and_the_limits_come_from_the_settings(self):
        got = _probe()
        self.assertEqual((got["pool_size"], got["max_overflow"], got["pool_timeout"], got["recycle"]),
                         (10, 5, 20, 300))
        self.assertTrue(got["pre_ping"], "a connection that died in the pool must not be handed to a request")
        self.assertEqual(got["server_settings"]["statement_timeout"], "15000")
        self.assertEqual(got["server_settings"]["idle_in_transaction_session_timeout"], "300000")
        self.assertEqual(got["server_settings"]["search_path"], "public", "the search_path setting stays")

    def test_a_host_can_size_the_pool_without_a_release(self):
        got = _probe(DB_POOL_SIZE="4", DB_MAX_OVERFLOW="1", DB_POOL_TIMEOUT="7", DB_POOL_RECYCLE="60",
                     DB_STATEMENT_TIMEOUT_MS="2500", DB_IDLE_IN_TRANSACTION_TIMEOUT_MS="45000")
        self.assertEqual((got["pool_size"], got["max_overflow"], got["pool_timeout"], got["recycle"]), (4, 1, 7, 60))
        self.assertEqual(got["server_settings"]["statement_timeout"], "2500")
        self.assertEqual(got["server_settings"]["idle_in_transaction_session_timeout"], "45000")

    def test_zero_turns_a_limit_off(self):
        got = _probe(DB_STATEMENT_TIMEOUT_MS="0", DB_IDLE_IN_TRANSACTION_TIMEOUT_MS="0")
        self.assertNotIn("statement_timeout", got["server_settings"])
        self.assertNotIn("idle_in_transaction_session_timeout", got["server_settings"])
        self.assertEqual(got["long_statements"], [], "nothing to lift when the limit is off")

    def test_a_migration_lifts_the_statement_limit_for_its_transaction(self):
        got = _probe()
        self.assertEqual(got["long_statements"], ["SET LOCAL statement_timeout = 0"])
        self.assertEqual(got["migrate_long_statements"], ["SET LOCAL statement_timeout = 0"],
                         "app/db/migrate.py's transactions must lift it, or a CREATE INDEX is killed")

    def test_a_request_waiting_for_a_connection_outlives_one_stuck_statement(self):
        got = _probe()
        self.assertGreater(got["settings"]["pool_timeout"] * 1000, got["settings"]["statement_timeout_ms"],
                           "pool_timeout must be longer than statement_timeout: the queued request is the one "
                           "that should not fail first")


if __name__ == "__main__":
    unittest.main()
