"""Row-level security on every TenantScoped table, also on an upgraded database (SYSTEM-REVIEW R4).

A cloud boot used to run create_all after the release's migrations, so a model added without a
migration got its table at boot with no row-level security: v45's loop, which gave the tables of its
day RLS, had already run, and some 120 TenantScoped tables are named in no migration. The old check
(test_security_remediation's test_db_01) only ever saw a fresh database, where create_all runs
before v45, so it always passed. Now production boots never create tables (app.factory), v164 gives
every TenantScoped table v45's state, and scripts/check_migrations.py runs the same check on a
database the previous release built and booted, upgraded by this checkout's migrations (CI).

Here the test database stands in for the previous release: the tables none of its migrations creates
lose their RLS (the state a boot's create_all left them in), then the migrations since that release
run, with no create_all, in one transaction that is rolled back.
"""
import os
import re
import uuid

import pytest
from sqlalchemy import text

import main  # noqa: F401  (loads every model)
from app.db.base import Base
from app.db.migrate import BASELINE, _execute_script, _run_python, rls_gaps, tenant_scoped_tables
from app.db.migrations import MIGRATIONS

# The last migration of the release before this check: the ones after it are the upgrade.
PREVIOUS_RELEASE = "v163_schema_convergence"

# Tenant data the check does not cover yet, owned by E1-01 (make the storefront models
# tenant-scoped, ERP-GAPS G2; v156 did the orders and their items). When one becomes TenantScoped,
# take it off: the checks then cover it.
KNOWN_EXCEPTIONS = {
    "storefront_configs": "tenant_id, not TenantScoped",
    "storefront_coupons": "tenant_id, not TenantScoped",
}

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
CREATES = re.compile(r'CREATE TABLE (?:IF NOT EXISTS )?(?:public\.)?"?(\w+)', re.I)


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()


def _made_by_boot(migrations, later=()) -> list[str]:
    """The model tables neither the baseline nor `migrations` create: a production boot made them.
    A table one of the `later` migrations creates did not exist in that release at all."""
    made = set(CREATES.findall(BASELINE.read_text(encoding="utf-8")))
    for _, sql in [*migrations, *later]:
        made |= set(CREATES.findall(sql))
    return sorted(set(Base.metadata.tables) - made)


@needs_db
async def test_an_upgraded_database_has_rls_on_every_tenant_scoped_table():
    from app.db.base import engine

    ids = [mid for mid, _ in MIGRATIONS]
    cut = ids.index(PREVIOUS_RELEASE) + 1
    previous, upgrade = MIGRATIONS[:cut], MIGRATIONS[cut:]
    async with engine.connect() as conn:
        tx = await conn.begin()
        try:
            for table in _made_by_boot(previous, upgrade):
                await conn.execute(text(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY'))
                await conn.execute(text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))
                await conn.execute(text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
            short = {gap.split(":")[0] for gap in await rls_gaps(conn)}
            assert short, "the previous release's state was not reproduced"
            # In that release the repair tickets' table still had the name v169 changed.
            await conn.execute(text("DROP VIEW site_maintenance_requests"))
            await conn.execute(text("ALTER TABLE repair_tickets RENAME TO site_maintenance_requests"))
            await conn.execute(text("DROP INDEX ix_repair_tickets_extra_serial"))  # made since, under the old name
            # Nor had it money paid before Mizan, which other tests leave here: sales/20261230_01 run again refuses it, being nowhere.
            paid_before = "(SELECT id FROM held_payments WHERE method = 'before')"
            for table, column in (("drawer_transactions", "held_payment_id"), ("held_uses", "payment_id"), ("held_payments", "id")):
                await conn.execute(text(f"DELETE FROM {table} WHERE {column} IN {paid_before}"))
            for _, sql in upgrade:
                if sql.startswith("python:"):
                    await _run_python(conn, sql.removeprefix("python:"))
                else:
                    await _execute_script(conn, sql)
            gaps = await rls_gaps(conn)
            recorded = {r.table_name: (r.enabled, r.forced, r.policy) for r in (await conn.execute(text(
                "SELECT table_name, enabled, forced, policy FROM rls_v164_changes WHERE reverted_at IS NULL"))).all()}
        finally:
            await tx.rollback()
    assert gaps == [], f"{len(gaps)} TenantScoped tables short of RLS after the upgrade: {gaps}"
    # v164 keeps what it changed, so that exactly that can be undone (the break-glass revert).
    assert {t: recorded.get(t) for t in short} == {t: (True, True, True) for t in short}


@needs_db
async def test_v164_refuses_a_login_role_that_row_level_security_applies_to():
    """FORCE would hide these tables from every job and page that runs without a workspace."""
    from app.db.base import engine

    role = f"v164_plain_{uuid.uuid4().hex[:8]}"
    async with engine.connect() as conn:
        tx = await conn.begin()
        try:
            await conn.execute(text(f'CREATE ROLE "{role}" NOLOGIN NOSUPERUSER NOBYPASSRLS'))
            await conn.execute(text(f'SET LOCAL ROLE "{role}"'))
            with pytest.raises(Exception, match="v164 refused: the login role"):
                await _execute_script(conn, dict(MIGRATIONS)["v164_tenant_scoped_rls"])
        finally:
            await tx.rollback()


@needs_db
async def test_every_tenant_scoped_table_has_rls_on_this_database():
    from app.db.base import engine

    async with engine.connect() as conn:
        assert await rls_gaps(conn) == []


def test_the_storefront_tables_are_the_known_exceptions():
    scoped = set(tenant_scoped_tables())
    for table in KNOWN_EXCEPTIONS:
        assert table in Base.metadata.tables, f"{table} is gone: take it off KNOWN_EXCEPTIONS"
        assert table not in scoped, f"{table} is TenantScoped now: take it off KNOWN_EXCEPTIONS (E1-01)"
