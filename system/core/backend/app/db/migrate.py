"""The one migration executor (SYSTEM-REVIEW R2).

    python -m app.db.migrate [--foundation] [--check-drift] [--status] [--check-rls]   (DATABASE_URL: the database)

Every path that changes a database's schema runs this code: a release (`manage.py db migrate
--production`, which deploy/server/deploy.sh runs in the new API image), local stacks and CI
(`manage.py db migrate`), and on-site installs and updates (app.onprem.setup). Request handlers
never do (there is no HTTP endpoint for it).

- Each pending migration runs in one transaction together with its schema_migrations row. SQL is
  sent whole, the way psql sends a file: no statement splitting and no bind parameters.
- The first failure rolls that migration back, stops the run and raises MigrationError (exit code
  1): nothing is skipped and nothing is recorded that did not apply. Migrations are idempotent
  (IF NOT EXISTS, DROP ... IF EXISTS before CREATE); no error text is ever matched to skip one.
- A database with no schema yet (no tenants table) first gets what the migrations build on: the
  legacy baseline schema (baseline_schema.sql), the models' tables and the foundation SQL. A
  database that has the models' tables but neither the baseline nor any recorded migration was
  built by create_all alone (a database made by hand, then given the models' tables before the
  baseline): it is refused, because its legacy tables lack the baseline's defaults, keys and
  sequences and the migrations would build on a broken schema.
- A database that has migrations this code should know and doesn't is refused when there is something to run on
  it (`refuse_unknown_state`). With nothing to run it passes: that is a release going back to older code.
- mizan_app's rights (#112) are granted again before and after.
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import sys
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from app.db.migrations import APP_ROLE_GRANTS, FOUNDATION_SQL, MIGRATIONS
from app.framework.migrations import owners, problems, table_owners

BASELINE = Path(__file__).resolve().parent / "baseline_schema.sql"
# Objects only the baseline makes (no model or migration does): their absence means it never ran.
BASELINE_SEQUENCES = ("dispatch_seq", "invoice_seq", "purchase_seq", "quotation_seq")
_BYPASS = "SELECT set_config('app.bypass', 'on', true)"
DRIFT_EXIT = 3
RLS_EXIT = 4


class MigrationError(RuntimeError):
    """A migration failed: it was rolled back and the ones after it were not run."""

    def __init__(self, migration: str, error: BaseException) -> None:
        self.migration = migration
        super().__init__(f"{migration} failed and was rolled back; later migrations were not run: "
                         f"{type(error).__name__}: {error}")


class MigrationsRefused(MigrationError):
    """A module's or platform part's migration file breaks the rules (ADR-022 D11); nothing was run."""

    def __init__(self, found: list[str]) -> None:
        self.migration = "migration files"
        RuntimeError.__init__(self, "refused, and nothing was run:\n" + "\n".join(f"  {p}" for p in found))


# Ids taken out of the old list on purpose: a database that has one is still one this code knows.
RETIRED = frozenset({"v66_role_layouts"})  # v66_workspace_layouts within a day (#103); production and shops never had it


class UnknownState(MigrationError):
    """The database has migrations this code should know and doesn't, and this code has some to run on it."""

    def __init__(self, strange: list[str], pending: list[str]) -> None:
        self.migration, self.strange = "unknown state", strange
        named = ", ".join(strange[:5]) + (f" and {len(strange) - 5} more" if len(strange) > 5 else "")
        RuntimeError.__init__(
            self, f"refused, and nothing was run: another version of the code has changed this database.\n"
            f"  It has {len(strange)} migration(s) this code doesn't have: {named}\n"
            f"  This code has {len(pending)} of its own to run, and was never tested on top of those.\n"
            f"  What to do: release code that has both, usually this branch with master merged into it.\n"
            f"  To go back to an older release, release that commit itself: it has nothing to run, so it isn't refused.\n"
            f"  A migration that was taken out of the code on purpose is named in RETIRED (app/db/migrate.py).")


class SchemaWithoutBaseline(MigrationError):
    """The database has the models' tables but not the baseline schema, and no migration recorded."""

    def __init__(self, missing: list[str]) -> None:
        self.migration = None
        RuntimeError.__init__(
            self, f"refused: this database has the models' tables but not the baseline schema (no "
            f"{', '.join(missing)}) and no migration recorded. It was built by create_all alone, so its "
            f"legacy tables lack the baseline's defaults, keys and sequences. Drop it and run the migrate "
            f"command on the empty database, which loads the baseline first (docs/DATABASE_DESIGN.md).")


def refuse_bad_files() -> None:
    if found := problems(table_owners()):
        raise MigrationsRefused(found)


async def refuse_unknown_state(conn: AsyncConnection) -> None:
    """UnknownState when something is to run on a database that has migrations this code should know: of the old
    list, or of an owner that is here. One whose owner's folder is gone was a removed module's, and stays recorded."""
    state = await status(conn)
    here = {folder.name for folder in owners()}
    strange = [mid for mid in state["unknown"] if mid not in RETIRED and ("/" not in mid or mid.partition("/")[0] in here)]
    if strange and state["pending"]:
        raise UnknownState(strange, state["pending"])


async def baseline_missing(conn: AsyncConnection) -> list[str]:
    """The baseline's sequences this database lacks: all of them when the baseline never ran."""
    rows = await conn.execute(text("SELECT s FROM unnest(CAST(:names AS text[])) AS s "
                                   "WHERE to_regclass('public.' || s) IS NULL ORDER BY 1"),
                              {"names": list(BASELINE_SEQUENCES)})
    return list(rows.scalars())


async def _execute_script(conn: AsyncConnection, sql: str, say: Callable[[str], None] = print) -> None:
    """Run a whole SQL script inside `conn`'s open transaction, with RLS bypassed for it. `say` is told what the
    script itself says with RAISE NOTICE."""
    await conn.execute(text(_BYPASS))  # also opens the driver's transaction: asyncpg begins lazily
    raw = (await conn.get_raw_connection()).driver_connection
    if not raw.is_in_transaction():
        raise RuntimeError("refusing to run SQL outside a transaction")

    def heard(_, message) -> None:  # PostgreSQL's own notices ("already exists, skipping") have other codes
        if message.sqlstate == "00000":
            say(f"    {message.message}")

    raw.add_log_listener(heard)
    try:
        await raw.execute(sql)
    finally:
        raw.remove_log_listener(heard)


async def _run_python(conn: AsyncConnection, target: str) -> None:
    """A data migration written in Python ("module:function"), in `conn`'s transaction."""
    from app.models.registry import load_all_models

    load_all_models()
    module_name, _, fn_name = target.partition(":")
    fn = getattr(importlib.import_module(module_name), fn_name)
    await conn.execute(text(_BYPASS))
    session = AsyncSession(bind=conn, expire_on_commit=False)  # joins the transaction, never commits it
    try:
        await fn(session)
        await session.flush()
    finally:
        await session.close()


async def status(conn: AsyncConnection, migrations=None) -> dict:
    """The pending migrations, in order, and the recorded ones this code does not know."""
    migrations = MIGRATIONS if migrations is None else migrations
    applied: set[str] = set()
    if await conn.scalar(text("SELECT to_regclass('public.schema_migrations') IS NOT NULL")):
        applied = set((await conn.execute(text("SELECT id FROM schema_migrations"))).scalars())
    known = {mid for mid, _ in migrations}
    return {"pending": [mid for mid, _ in migrations if mid not in applied],
            "unknown": sorted(applied - known), "applied": len(applied & known)}


async def _allow_long_statements(conn) -> None:
    """A migration is not a request: the statement limit every connection carries (app/db/base.py)
    would kill a CREATE INDEX or a backfill over a real table. Lifted for the transaction that runs
    it, and for nothing else."""
    from app.db import base as db_base

    await db_base.allow_long_statements(conn)


async def grant_app_role(engine: AsyncEngine) -> None:
    """mizan_app's rights on every table (#112), granted again on every migrate: default privileges
    only cover tables made by the role that set them."""
    async with engine.begin() as conn:
        if await conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = 'mizan_app'")):
            await _execute_script(conn, APP_ROLE_GRANTS)


async def bootstrap(engine: AsyncEngine) -> bool:
    """Give a database with no schema yet what the migrations build on: the legacy baseline schema
    (unless docker compose loaded it already), the models' tables and the safe_deposit enum value.
    Returns False, doing nothing, when the database has a schema (a tenants table)."""
    from app.db.base import Base
    from app.models.registry import load_all_models

    async with engine.begin() as conn:
        await _allow_long_statements(conn)
        if await conn.scalar(text("SELECT to_regclass('public.tenants') IS NOT NULL")):
            return False
        if await baseline_missing(conn):
            # pg_dump's \restrict lines are psql commands, not SQL.
            script = "\n".join(ln for ln in BASELINE.read_text(encoding="utf-8").splitlines() if not ln.startswith("\\"))
            await conn.execute(text("SELECT 1"))  # opens the driver's transaction
            await (await conn.get_raw_connection()).driver_connection.execute(script)
            # The dump's session settings stay on this pooled connection: put them back. With
            # row_security = off every query RLS would filter fails for mizan_app (#112).
            await conn.execute(text("SET search_path TO public"))
            await conn.execute(text("RESET row_security"))
        load_all_models()
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("ALTER TYPE doc_type_enum ADD VALUE IF NOT EXISTS 'safe_deposit'"))
    return True


async def run_foundation(engine: AsyncEngine) -> None:
    """The foundation SQL (app.db.migrations.FOUNDATION_SQL) in one transaction."""
    async with engine.begin() as conn:
        await _allow_long_statements(conn)
        await _execute_script(conn, FOUNDATION_SQL)


async def apply_migrations(engine: AsyncEngine, *, migrations=None, say: Callable[[str], None] = print,
                           starting: Callable[[str], None] = lambda _: None) -> list[str]:
    """Apply the pending migrations in order, each in its own transaction with its schema_migrations
    row; the first failure raises MigrationError. Returns the ids applied now. `starting` is told each
    one before it runs."""
    if migrations is None:
        refuse_bad_files()
        migrations = MIGRATIONS
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE IF NOT EXISTS schema_migrations "
                                "(id text PRIMARY KEY, applied_at timestamptz DEFAULT now())"))
        pending = set((await status(conn, migrations))["pending"])
    await grant_app_role(engine)
    done: list[str] = []
    for mid, sql in migrations:
        if mid not in pending:
            continue
        starting(f"{mid} ({len(done) + 1} of {len(pending)})")
        try:
            async with engine.begin() as conn:
                await _allow_long_statements(conn)
                if sql.startswith("python:"):
                    await _run_python(conn, sql.removeprefix("python:"))
                else:
                    await _execute_script(conn, sql, say)
                await conn.execute(text("INSERT INTO schema_migrations (id) VALUES (:id)"), {"id": mid})
        except Exception as e:
            raise MigrationError(mid, e) from e
        done.append(mid)
        say(f"  ✓ {mid}")
    await grant_app_role(engine)
    return done


async def migrate(engine: AsyncEngine, *, foundation: bool = False, say: Callable[[str], None] = print) -> list[str]:
    """Build an empty database's starting schema, then apply the pending migrations.
    foundation: a local stack. Also run the foundation SQL on a database that has a schema, and only warn when
    another branch has changed it."""
    async with engine.connect() as conn:
        try:
            await refuse_unknown_state(conn)
        except UnknownState as e:
            if not foundation:
                raise
            say(f"  ⚠ another branch changed this database ({', '.join(e.strange[:5])}): if something looks wrong, "
                f"rebuild it from empty")
    if await bootstrap(engine):
        say("  ✓ new database: baseline, model tables")
        foundation = True
    else:
        async with engine.connect() as conn:
            missing = await baseline_missing(conn)
            recorded = missing and (await status(conn))["applied"]
        if missing and not recorded:
            raise SchemaWithoutBaseline(missing)
        if missing:
            say(f"  ⚠ no baseline sequences ({', '.join(missing)}): this database was built without the "
                f"baseline schema, so its legacy tables may lack defaults and keys; rebuild it from empty")
    if foundation:
        await run_foundation(engine)
    return await apply_migrations(engine, say=say)


async def schema_drift(conn: AsyncConnection) -> list[str]:
    """What the models declare and the database lacks: whole tables ("table") and columns
    ("table.column"). Local databases get their tables from create_all, which hides a missing
    migration; a release only has what migrations made, and production never runs create_all
    (app.factory.prepare_tables), so a missing table stops the release here."""
    from app.db.base import Base
    from app.models.registry import load_all_models

    load_all_models()
    rows = await conn.execute(text(
        "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'"))
    have: dict[str, set[str]] = {}
    for table, column in rows:
        have.setdefault(table, set()).add(column)
    return sorted([t.name for t in Base.metadata.sorted_tables if t.name not in have]
                  + [f"{t.name}.{c.name}" for t in Base.metadata.sorted_tables if t.name in have
                     for c in t.columns if c.name not in have[t.name]])


def tenant_scoped_tables() -> list[str]:
    """The tables of every TenantScoped model: tenant data, which RLS isolates."""
    from app.db.base import Base
    from app.models.registry import load_all_models
    from app.platform.tenancy.context import TenantScoped

    load_all_models()
    return sorted({m.local_table.name for m in Base.registry.mappers
                   if issubclass(m.class_, TenantScoped) and m.local_table is not None})


async def rls_gaps(conn: AsyncConnection) -> list[str]:
    """TenantScoped tables short of v45's state - row-level security enabled and forced, and a
    tenant_isolation policy - as "table: what is missing" (SYSTEM-REVIEW R4)."""
    rows = await conn.execute(text("""
        SELECT t.name, c.relrowsecurity, c.relforcerowsecurity,
               EXISTS (SELECT 1 FROM pg_policies p WHERE p.schemaname = 'public'
                       AND p.tablename = t.name AND p.policyname = 'tenant_isolation')
        FROM unnest(CAST(:names AS text[])) AS t(name)
        LEFT JOIN pg_class c ON c.oid = to_regclass(format('public.%I', t.name))
        ORDER BY 1"""), {"names": tenant_scoped_tables()})
    gaps = []
    for name, enabled, forced, policy in rows:
        lacks = (["table"] if enabled is None else
                 [what for what, ok in (("RLS", enabled), ("FORCE RLS", forced), ("tenant_isolation", policy)) if not ok])
        if lacks:
            gaps.append(f"{name}: no {', no '.join(lacks)}")
    return gaps


async def _main(args: argparse.Namespace) -> int:
    from app.db.base import engine

    try:
        if args.status:
            refuse_bad_files()  # before the caller takes a backup and asks to go on
            async with engine.connect() as conn:
                await refuse_unknown_state(conn)
                print(json.dumps(await status(conn)))
            return 0
        if args.check_rls:
            async with engine.connect() as conn:
                gaps = await rls_gaps(conn)
            for gap in gaps:
                print(f"  ✘ {gap}", file=sys.stderr)
            print(f"{len(gaps)} TenantScoped table(s) short of row-level security." if gaps else
                  "Every TenantScoped table has RLS enabled and forced and a tenant_isolation policy.")
            return RLS_EXIT if gaps else 0
        applied = await migrate(engine, foundation=args.foundation)
        print(f"{len(applied)} migration(s) applied, {len(MIGRATIONS)} known.", flush=True)
        if args.check_drift:
            async with engine.connect() as conn:
                drift = await schema_drift(conn)
            if drift:
                print(f"Tables and columns the code expects but the database lacks (write a migration): "
                      f"{', '.join(drift)}", file=sys.stderr)
                return DRIFT_EXIT
            print("Schema matches the models.")
        return 0
    except MigrationError as e:
        print(f"✘ {e}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.db.migrate", description=__doc__.strip().splitlines()[0])
    p.add_argument("--status", action="store_true", help="print the pending and unknown migrations as JSON, change nothing")
    p.add_argument("--foundation", action="store_true", help="run the foundation SQL first (local stacks)")
    p.add_argument("--check-drift", action="store_true", help=f"exit {DRIFT_EXIT} when a model table or column is missing (releases)")
    p.add_argument("--check-rls", action="store_true",
                   help=f"exit {RLS_EXIT} when a TenantScoped table lacks row-level security; migrates nothing")
    return asyncio.run(_main(p.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
