"""A database built from the models ends with the server's schema (M0-03).

A new install, a local stack and CI create the tables from the models before the migrations run, so
a migration's CREATE TABLE IF NOT EXISTS is skipped there; the server migrates first and has the
migration's table. v162/v163 bring both shapes to one (the shop's visitor writes on this kind of
database: website/backend/tests/test_public_visitor_writes_pg.py); the CI step
(scripts/check_migrations.py, app.db.schema_diff) compares the whole schema.
"""
import os

import pytest
from sqlalchemy import text

import main  # noqa: F401  (loads every model)
from app.db.migrate import _execute_script
from app.db.migrations import MIGRATIONS
from app.db.schema_diff import compare

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()


@needs_db
async def test_old_rows_that_break_a_new_foreign_key_leave_it_not_valid_instead_of_failing():
    from app.db.base import engine

    async with engine.connect() as conn:
        tx = await conn.begin()
        try:
            # v163 ran before v169 renamed the repair tickets' table: put its name back for the re-run.
            await conn.execute(text("DROP VIEW IF EXISTS site_maintenance_requests"))
            await conn.execute(text("ALTER TABLE repair_tickets RENAME TO site_maintenance_requests"))
            await conn.execute(text("ALTER TABLE hlt_cost_centers DROP CONSTRAINT hlt_cost_centers_tenant_id_fkey"))
            await conn.execute(text(
                "INSERT INTO hlt_cost_centers (code, name, tenant_id) VALUES ('ZZ', 'orphan', gen_random_uuid())"))
            await _execute_script(conn, dict(MIGRATIONS)["v163_schema_convergence"])
            fks = (await conn.execute(text(
                "SELECT convalidated FROM pg_constraint WHERE conrelid = 'hlt_cost_centers'::regclass "
                "AND pg_get_constraintdef(oid) LIKE 'FOREIGN KEY (tenant_id)%'"))).scalars().all()
        finally:
            await tx.rollback()
    assert fks == [False], "the key is back, enforced for new rows, and the old row did not fail the migration"


def test_names_and_duplicate_indexes_are_not_differences_definitions_are():
    def snap(**over):
        base = {"tables": {"t"}, "columns": {("t", "id"): ("uuid", True, None)}, "rls": {"t": (True, True)},
                "indexes": {("t", "CREATE INDEX ON public.t USING btree (id)")}, "constraints": set(),
                "policies": {}, "enums": {}, "sequences": {"t_id_seq": ("integer", 1, False, "t.id")}}
        return {**base, **over}

    assert compare(snap(), snap()) == []
    assert [k for k, _ in compare(snap(), snap(columns={("t", "id"): ("uuid", True, "gen_random_uuid()")}))] == [
        "column t.id default"]
    assert [k for k, _ in compare(snap(), snap(rls={"t": (True, False)}))] == ["rls t"]
    assert [k for k, _ in compare(snap(), snap(indexes=set()))] == [
        "index t: CREATE INDEX ON public.t USING btree (id)"]
    assert [k for k, _ in compare(snap(), snap(sequences={}))] == ["sequence t_id_seq"]
