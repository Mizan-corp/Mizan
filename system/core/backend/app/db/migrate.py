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


class SchemaWithoutBaseline(MigrationError):
    """The database has the models' tables but not the baseline schema, and no migration recorded."""

    def __init__(self, missing: list[str]) -> None:
        self.migration = None
        RuntimeError.__init__(
            self, f"refused: this database has the models' tables but not the baseline schema (no "
            f"{', '.join(missing)}) and no migration recorded. It was built by create_all alone, so its "
            f"legacy tables lack the baseline's defaults, keys and sequences. Drop it and run the migrate "
            f"command on the empty database, which loads the baseline first (docs/DATABASE_DESIGN.md).")


async def baseline_missing(conn: AsyncConnection) -> list[str]:
    """The baseline's sequences this database lacks: all of them when the baseline never ran."""
    rows = await conn.execute(text("SELECT s FROM unnest(CAST(:names AS text[])) AS s "
                                   "WHERE to_regclass('public.' || s) IS NULL ORDER BY 1"),
                              {"names": list(BASELINE_SEQUENCES)})
    return list(rows.scalars())


async def _execute_script(conn: AsyncConnection, sql: str) -> None:
    """Run a whole SQL script inside `conn`'s open transaction, with RLS bypassed for it."""
    await conn.execute(text(_BYPASS))  # also opens the driver's transaction: asyncpg begins lazily
    raw = (await conn.get_raw_connection()).driver_connection
    if not raw.is_in_transaction():
        raise RuntimeError("refusing to run SQL outside a transaction")
    await raw.execute(sql)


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
        await _execute_script(conn, FOUNDATION_SQL)


async def apply_migrations(engine: AsyncEngine, *, migrations=None, say: Callable[[str], None] = print) -> list[str]:
    """Apply the pending migrations in order, each in its own transaction with its schema_migrations
    row; the first failure raises MigrationError. Returns the ids applied now."""
    migrations = MIGRATIONS if migrations is None else migrations
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE IF NOT EXISTS schema_migrations "
                                "(id text PRIMARY KEY, applied_at timestamptz DEFAULT now())"))
        pending = set((await status(conn, migrations))["pending"])
    await grant_app_role(engine)
    done: list[str] = []
    for mid, sql in migrations:
        if mid not in pending:
            continue
        try:
            async with engine.begin() as conn:
                if sql.startswith("python:"):
                    await _run_python(conn, sql.removeprefix("python:"))
                else:
                    await _execute_script(conn, sql)
                await conn.execute(text("INSERT INTO schema_migrations (id) VALUES (:id)"), {"id": mid})
        except Exception as e:
            raise MigrationError(mid, e) from e
        done.append(mid)
        say(f"  ✓ {mid}")
    await grant_app_role(engine)
    return done


async def migrate(engine: AsyncEngine, *, foundation: bool = False, say: Callable[[str], None] = print) -> list[str]:
    """Build an empty database's starting schema, then apply the pending migrations.
    foundation: also run the foundation SQL on a database that has a schema (local stacks, on site)."""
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


async def reverted_by_break_glass(conn: AsyncConnection) -> dict[str, tuple[bool, bool, bool]]:
    """What v199_break_glass_revert_v164 took off again, by table: (RLS, FORCE RLS, tenant_isolation)."""
    if not (await conn.execute(text("SELECT to_regclass('public.rls_v164_changes') IS NOT NULL"))).scalar():
        return {}
    rows = await conn.execute(text("SELECT table_name, enabled, forced, policy FROM rls_v164_changes"
                                   " WHERE reverted_at IS NOT NULL"))
    return {name: (enabled, forced, policy) for name, enabled, forced, policy in rows}


async def rls_gaps(conn: AsyncConnection) -> list[str]:
    """TenantScoped tables short of v45's state - row-level security enabled and forced, and a
    tenant_isolation policy - as "table: what is missing" (SYSTEM-REVIEW R4). What the break-glass
    revert of v164 took off is known and not a gap (reverted_by_break_glass)."""
    reverted = await reverted_by_break_glass(conn)
    rows = await conn.execute(text("""
        SELECT t.name, c.relrowsecurity, c.relforcerowsecurity,
               EXISTS (SELECT 1 FROM pg_policies p WHERE p.schemaname = 'public'
                       AND p.tablename = t.name AND p.policyname = 'tenant_isolation')
        FROM unnest(CAST(:names AS text[])) AS t(name)
        LEFT JOIN pg_class c ON c.oid = to_regclass(format('public.%I', t.name))
        ORDER BY 1"""), {"names": tenant_scoped_tables()})
    gaps = []
    for name, enabled, forced, policy in rows:
        undone = reverted.get(name, (False, False, False))
        lacks = (["table"] if enabled is None else
                 [what for what, ok, off in zip(("RLS", "FORCE RLS", "tenant_isolation"), (enabled, forced, policy), undone)
                  if not ok and not off])
        if lacks:
            gaps.append(f"{name}: no {', no '.join(lacks)}")
    return gaps


async def _main(args: argparse.Namespace) -> int:
    from app.db.base import engine

    try:
        if args.status:
            async with engine.connect() as conn:
                print(json.dumps(await status(conn)))
            return 0
        if args.check_rls:
            async with engine.connect() as conn:
                gaps = await rls_gaps(conn)
                reverted = await reverted_by_break_glass(conn)
            if reverted:
                print(f"{len(reverted)} table(s) short of row-level security by the break-glass revert of v164 "
                      f"(v199, known): {', '.join(sorted(reverted))}", file=sys.stderr)
            for gap in gaps:
                print(f"  ✘ {gap}", file=sys.stderr)
            print(f"{len(gaps)} TenantScoped table(s) short of row-level security." if gaps else
                  "Every other TenantScoped table has RLS enabled and forced and a tenant_isolation policy." if reverted else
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
