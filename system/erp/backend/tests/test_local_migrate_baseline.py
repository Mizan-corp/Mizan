"""`manage.py db migrate` on an empty database builds the database CI builds (M0-02).

CI and a local stack get the baseline schema (baseline_schema.sql) from docker compose: the db
container loads it on its first start, then `manage.py db migrate` creates the models' tables and
migrates. A database made by hand (CREATE DATABASE) has no baseline, and the local migrate made the
models' tables first, so the legacy tables came from the models, without the baseline's defaults,
keys and sequences (`nextval('purchase_seq')` fails there). On master the run still reported every
migration applied. Now the local schema step loads the baseline on an empty database first
(app.db.migrate.bootstrap), and the executor refuses a database that create_all alone built.

Each test builds scratch databases on DATABASE_URL's server and drops them.
"""
import asyncio
import importlib.util
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

REPO = Path(__file__).resolve().parents[4]
BASELINE = REPO / "system" / "core" / "backend" / "app" / "db" / "baseline_schema.sql"
needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
SEQUENCES = ("invoice_seq", "purchase_seq")


def _manage():
    spec = importlib.util.spec_from_file_location("manage_for_baseline_test", REPO / "manage.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up
    spec.loader.exec_module(module)
    return module


def _server() -> str:
    return os.environ["DATABASE_URL"].rsplit("/", 1)[0]


async def _admin(sql: str) -> None:
    engine = create_async_engine(f"{_server()}/postgres", isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text(sql))
    finally:
        await engine.dispose()


async def _schema(url: str) -> dict:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            async def rows(sql):
                return sorted(tuple(r) for r in (await conn.execute(text(sql))).all())
            return {
                "columns": await rows("SELECT table_name, column_name, data_type, is_nullable, column_default "
                                      "FROM information_schema.columns WHERE table_schema = 'public'"),
                "sequences": await rows("SELECT sequencename FROM pg_sequences WHERE schemaname = 'public'"),
                "indexes": await rows("SELECT indexdef FROM pg_indexes WHERE schemaname = 'public'"),
                "constraints": await rows("SELECT conrelid::regclass::text, pg_get_constraintdef(oid) FROM pg_constraint "
                                          "WHERE connamespace = 'public'::regnamespace"),
                "migrations": await rows("SELECT id FROM schema_migrations"),
            }
    finally:
        await engine.dispose()


def _local(monkeypatch, url: str):
    """manage.py aimed at `url`, with no API container running (CI's unit lane)."""
    manage = _manage()
    monkeypatch.setattr(manage, "DB_URL_HOST", url.replace("postgresql+asyncpg://", "postgresql://", 1))
    monkeypatch.setattr(manage, "require_db", lambda: None)
    monkeypatch.setattr(manage, "compose", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="", stderr=""))
    return manage


async def _sequences(url: str) -> list[str]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            return list((await conn.execute(text("SELECT sequencename FROM pg_sequences"))).scalars())
    finally:
        await engine.dispose()


@needs_db
def test_an_empty_database_gets_the_baseline_and_the_schema_ci_gets(monkeypatch):
    tag = uuid.uuid4().hex[:8]
    by_hand, like_ci = f"mz_test_empty_{tag}", f"mz_test_ci_{tag}"
    for db in (by_hand, like_ci):
        asyncio.run(_admin(f"CREATE DATABASE {db}"))
    try:
        # CI's database: the db container ran baseline_schema.sql (psql -f) on its first start.
        baseline = "\n".join(ln for ln in BASELINE.read_text(encoding="utf-8").splitlines() if not ln.startswith("\\"))
        engine = create_async_engine(f"{_server()}/{like_ci}")

        async def load():
            async with engine.connect() as conn:
                await (await conn.get_raw_connection()).driver_connection.execute(baseline)
            await engine.dispose()

        asyncio.run(load())
        # The schema step `db migrate` runs before the migrations: the baseline comes first.
        _local(monkeypatch, f"{_server()}/{by_hand}")._create_schema_locally()
        have = asyncio.run(_sequences(f"{_server()}/{by_hand}"))
        missing = [s for s in SEQUENCES if s not in have]
        assert not missing, f"the models' tables were made with no baseline: {missing} missing"

        for db in (by_hand, like_ci):
            _local(monkeypatch, f"{_server()}/{db}").migrate()
        built, ci = (asyncio.run(_schema(f"{_server()}/{db}")) for db in (by_hand, like_ci))
        for part in ("sequences", "columns", "indexes", "constraints", "migrations"):
            assert built[part] == ci[part], f"{part} differ from CI's database: {sorted(set(built[part]) ^ set(ci[part]))[:5]}"
    finally:
        for db in (by_hand, like_ci):
            asyncio.run(_admin(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)"))


@needs_db
def test_the_executor_refuses_a_database_create_all_alone_built():
    from app.db.base import Base
    from app.db.migrate import SchemaWithoutBaseline, migrate
    from app.models.registry import load_all_models

    db = f"mz_test_create_all_{uuid.uuid4().hex[:8]}"
    asyncio.run(_admin(f"CREATE DATABASE {db}"))

    async def build_then_migrate():
        engine = create_async_engine(f"{_server()}/{db}")
        try:
            load_all_models()
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            with pytest.raises(SchemaWithoutBaseline, match="not the baseline schema"):
                await migrate(engine, foundation=True, say=lambda _: None)
            async with engine.connect() as conn:
                return await conn.scalar(text("SELECT to_regclass('public.schema_migrations') IS NULL "
                                              "OR NOT EXISTS (SELECT 1 FROM schema_migrations)"))
        finally:
            await engine.dispose()

    try:
        assert asyncio.run(build_then_migrate()), "a refused database must have no migration recorded"
    finally:
        asyncio.run(_admin(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)"))
