"""One strict migration executor (SYSTEM-REVIEW R2).

Every path applies migrations through app.db.migrate: a failing migration is rolled back whole, is
not recorded and stops the run. The old runner behind on-site installs and updates (and an HTTP
endpoint) caught every statement's error, skipped "already exists / does not exist / duplicate",
logged the rest and recorded the migration anyway; manage.py's local path did the same through psql.
"""
import ast
import importlib.util
import json
import os
import subprocess
import sys
import uuid
from argparse import Namespace
from pathlib import Path

import pytest
from sqlalchemy import text

import main  # noqa: F401  (loads every model)
from app.db.migrations import MIGRATIONS

REPO = Path(__file__).resolve().parents[4]
needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()


async def _scalar(sql: str, **params):
    from app.db.base import engine

    async with engine.connect() as conn:
        return await conn.scalar(text(sql), params)


async def _on_site_migrate(extra: list[tuple[str, str]]):
    """Run the on-site install/update path (app.onprem.setup.build_schema) with `extra` appended to
    the tracked migrations; the database must already hold a workspace."""
    from app.onprem.setup import build_schema

    MIGRATIONS.extend(extra)
    try:
        return await build_schema(uuid.uuid4(), "unused: the database already has a workspace")
    finally:
        for m in extra:
            MIGRATIONS.remove(m)


async def _forget(ids: list[str], tables: list[str]) -> None:
    from app.db.base import engine

    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM schema_migrations WHERE id = ANY(:ids)"), {"ids": ids})
        for t in tables:
            await conn.execute(text(f'DROP TABLE IF EXISTS "{t}"'))


@needs_db
async def test_the_log_says_what_a_migration_says_and_not_what_postgres_does():
    from app.db.base import engine
    from app.db.migrate import apply_migrations

    table, said = f"zz_says_{uuid.uuid4().hex[:8]}", []
    twice = f"CREATE TABLE IF NOT EXISTS {table} (id int); " * 2  # PostgreSQL says it exists already
    try:
        await apply_migrations(engine, migrations=[(table, twice + "DO $$ BEGIN RAISE NOTICE '% rows moved', 3; END $$;")], say=said.append)
        assert said == ["    3 rows moved", f"  ✓ {table}"]
    finally:
        await _forget([table], [table])


@needs_db
async def test_a_failing_migration_is_rolled_back_not_recorded_and_stops_the_run():
    tag = uuid.uuid4().hex[:8]
    first, later = f"zz_strict_{tag}", f"zz_strict_later_{tag}"
    broken = (f"zz_test_broken_{tag}", f"CREATE TABLE {first} (id int); CREATE TABLE {first} (id int);")
    after = (f"zz_test_after_{tag}", f"CREATE TABLE {later} (id int);")
    try:
        with pytest.raises(Exception) as failure:
            await _on_site_migrate([broken, after])
        assert broken[0] in str(failure.value)
        assert await _scalar("SELECT count(*) FROM schema_migrations WHERE id IN (:a, :b)", a=broken[0], b=after[0]) == 0
        assert await _scalar("SELECT to_regclass(:t)", t=first) is None, "the statement before the failure was kept"
        assert await _scalar("SELECT to_regclass(:t)", t=later) is None, "a later migration ran"
    finally:
        await _forget([broken[0], after[0]], [first, later])


async def _python_step_that_fails(db):
    await db.execute(text("CREATE TABLE zz_strict_python_step (id int)"))
    raise RuntimeError("the data migration failed half way")


@needs_db
async def test_a_failing_python_migration_is_rolled_back_too():
    step = (f"zz_test_python_{uuid.uuid4().hex[:8]}", "python:tests.test_strict_migrator:_python_step_that_fails")
    try:
        with pytest.raises(Exception, match="half way"):
            await _on_site_migrate([step])
        assert await _scalar("SELECT count(*) FROM schema_migrations WHERE id = :id", id=step[0]) == 0
        assert await _scalar("SELECT to_regclass('zz_strict_python_step')") is None
    finally:
        await _forget([step[0]], ["zz_strict_python_step"])


@needs_db
async def test_sql_is_sent_whole_so_a_colon_word_is_not_a_bind_parameter():
    # v97_ready_hr's comment says "so no ':name' reads as a bind parameter". The old runner sent
    # each statement through SQLAlchemy text(), which read it as one, logged the error, skipped the
    # UPDATE and recorded v97 anyway: on-site installs updated across v97 never got it. psql (the
    # release path) and this executor send the SQL as written.
    tag = uuid.uuid4().hex[:8]
    table = f"zz_strict_colon_{tag}"
    step = (f"zz_test_colon_{tag}", f"""
        -- written like v97: no ':name' may read as a bind parameter
        CREATE TABLE {table} (note text);
        INSERT INTO {table} VALUES ('payroll:approve');
    """)
    try:
        await _on_site_migrate([step])
        assert await _scalar(f"SELECT count(*) FROM {table}") == 1
        assert await _scalar("SELECT count(*) FROM schema_migrations WHERE id = :id", id=step[0]) == 1
    finally:
        await _forget([step[0]], [table])


def test_no_http_route_runs_migrations():
    paths = {getattr(r, "path", "") for r in main.app.routes}
    assert not [p for p in paths if "migrate" in p], "migrations never run over HTTP (POST /platform/migrate-schema is gone)"


def test_migration_ids_are_unique():
    """The executor skips a migration whose id is recorded, so a second one with the same id would
    never run. Ids are applied in list order, not by number: a lower number merged later (v166 before
    #494's v162) is fine."""
    ids = [mid for mid, _ in MIGRATIONS]
    twice = sorted({mid for mid in ids if ids.count(mid) > 1})
    assert not twice, f"migration ids used twice: {twice}; give the later one a new id"


def _python_files():
    for top in ("system/core/backend/app", "system/erp/backend", "website/backend", "owner/backend",
                "admin/backend", "installer/server/mizan_server"):
        for path in (REPO / top).rglob("*.py"):
            if "tests" not in path.parts:
                yield path


def test_only_the_install_path_imports_the_executor():
    # Request handlers never run DDL (#112): auto_heal ran the migrations from healthcare list
    # routes when a query failed. Only the executor itself, on-site setup and the CI schema check
    # (which builds a scratch database migration by migration) may import it.
    allowed = {"system/core/backend/app/db/migrate.py", "system/core/backend/app/onprem/setup.py",
               "system/core/backend/app/db/schema_diff.py"}
    found = []
    for path in _python_files():
        rel = path.relative_to(REPO).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            if any(n == "app.db.migrate" or n.startswith("app.db.migrate.") or n.endswith(".apply_migrations")
                   for n in names) and rel not in allowed:
                found.append(rel)
    assert not found, f"only the install path runs migrations: {sorted(set(found))}"
    assert not (REPO / "system/core/backend/app/activities/healthcare/auto_heal.py").exists()


def _manage():
    spec = importlib.util.spec_from_file_location("manage_under_test", REPO / "manage.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up
    spec.loader.exec_module(module)
    return module


def _record(calls):
    def fake(cmd, **kw):
        calls.append([str(c) for c in cmd])
        out = ""
        if "--status" in cmd:
            out = json.dumps({"pending": [MIGRATIONS[-1][0]], "unknown": [], "applied": len(MIGRATIONS) - 1})
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
    return fake


def test_local_migrate_uses_the_executor_not_lenient_psql(monkeypatch):
    manage, calls = _manage(), []
    monkeypatch.setattr(manage, "require_db", lambda: None)
    monkeypatch.setattr(manage, "_create_schema_locally", lambda: None)
    monkeypatch.setattr(manage, "_local_backend_run", _record(calls), raising=False)
    monkeypatch.setattr(manage, "run", _record(calls))
    manage.migrate()
    assert any(c[-3:] == ["-m", "app.db.migrate", "--foundation"] for c in calls), calls[:5]
    assert not [c for c in calls if "ON_ERROR_STOP=0" in c], "migrations applied through psql with errors ignored"


def test_the_release_step_uses_the_same_executor(monkeypatch):
    manage, calls = _manage(), []
    monkeypatch.setenv("MIZAN_PROD_DATABASE_URL", "postgresql://u:p@db.invalid:5432/mizan")
    monkeypatch.setattr(manage, "run", _record(calls))
    manage.migrate_production(Namespace(yes=True, no_backup=True))
    executor = [c for c in calls if "app.db.migrate" in c]
    assert [c[c.index("app.db.migrate") + 1:] for c in executor] == [["--status"], ["--check-drift"]], calls
