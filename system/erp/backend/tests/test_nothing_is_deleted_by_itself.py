"""Nothing a shop recorded is deleted by itself (ADR-006 D2). What a module that was turned off recorded, or one that left with its
activity, is there until the shop deletes it, and no scheduled job deletes a shop's records."""
import os
import re
import uuid
from contextlib import contextmanager

import pytest
from sqlalchemy import event, text

from app.catalog import canonical_module
from app.db.base import AsyncSessionLocal, engine
from app.framework.loader import APP_DIR
from app.platform.automation_worker.runner import JOB_REGISTRY, run_job
from app.platform.tenancy import activity_change
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant
from tests.test_ready_sales_pos import _client, _env, _sql

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")

CLINIC = canonical_module("healthcare_clinic")
# All that a scheduled job may delete, and none of it is what a shop recorded. A job that deletes anything else fails here: ask first.
GOES = {
    "automation_job_logs": "the jobs' own runs, after 30 days",
    "idempotency_keys": "the answer to a request sent twice, after 7 days",
    "site_carts": "a visitor's cart left open for 30 days, or 90 for a signed-in customer; never one that became an order",
}


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _everywhere(db) -> None:
    current_tenant_id.set(None)
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))


async def _clinic() -> dict:
    """A clinic with a patient."""
    env = await _env()
    async with AsyncSessionLocal() as db:
        tenant = await db.get(Tenant, env["tid"])
        tenant.active_modules, tenant.sector, tenant.business_type = ["core", "inventory", "contacts", "finance", "pos", "sales", CLINIC], "healthcare", "healthcare"
        await db.commit()
    async with _client() as c:
        r = await c.post("/clinic/patients", headers=env["h"]["manager"], json={
            "patient_mrn": uuid.uuid4().hex[:12], "full_name": "مريض تجربة", "national_id": "29001010000000", "phone": "0100",
            "gender": "male", "date_of_birth": "1990-01-01"})
    assert r.status_code in (200, 201), r.text
    return env


async def _turn(env, on: bool) -> None:
    sent = {"presses": [{"name": CLINIC, "on": on}]}
    async with _client() as c:
        seen = (await c.post("/modules/shape/look", headers=env["h"]["manager"], json=sent)).json()
        r = await c.put("/modules/shape", headers=env["h"]["manager"], json={**sent, "expects": [x["name"] for x in seen["changes"]]})
    assert r.status_code == 200, r.text


async def _change_activity(env, back: bool) -> None:
    to = "healthcare" if back else "retail"
    async with AsyncSessionLocal() as db:
        await _everywhere(db)
        tenant = await db.get(Tenant, env["tid"])
        change = activity_change.ActivityChange(tenant_id=tenant.id, from_activity=tenant.sector, to_activity=to, data_mode="keep", status="requested")
        await activity_change.apply(db, change, tenant, None)


async def _days_pass(env, days: int) -> None:
    """Every date in the shop's rows is moved back, as if this many days had gone by."""
    async with AsyncSessionLocal() as db:
        await _everywhere(db)
        tables = (await db.execute(text("""
            SELECT c.table_name, array_agg(CAST(c.column_name AS text)) FROM information_schema.columns c
            JOIN information_schema.tables t USING (table_schema, table_name)
            WHERE table_schema = 'public' AND t.table_type = 'BASE TABLE' AND c.is_generated = 'NEVER'
              AND (c.data_type LIKE 'timestamp%' OR c.data_type = 'date')
              AND EXISTS (SELECT 1 FROM information_schema.columns k WHERE k.table_schema = 'public'
                          AND k.table_name = c.table_name AND k.column_name = 'tenant_id')
            GROUP BY 1"""))).all()
        for table, dates in tables:
            moved = ", ".join(f'"{d}" = "{d}" - make_interval(days => :days)' for d in dates)
            await db.execute(text(f'UPDATE "{table}" SET {moved} WHERE CAST(tenant_id AS text) = :t'), {"t": str(env["tid"]), "days": days})
        await db.commit()


async def _ids(env) -> dict[str, set[str]]:
    """What the shop has, in every table."""
    async with AsyncSessionLocal() as db:
        await _everywhere(db)
        tables = (await db.execute(text("""
            SELECT t.table_name FROM information_schema.tables t WHERE t.table_schema = 'public' AND t.table_type = 'BASE TABLE'
              AND 2 = (SELECT count(*) FROM information_schema.columns c WHERE c.table_schema = 'public'
                       AND c.table_name = t.table_name AND c.column_name IN ('id', 'tenant_id'))"""))).scalars().all()
        found = {t: set((await db.execute(text(f'SELECT CAST(id AS text) FROM "{t}" WHERE CAST(tenant_id AS text) = :t'),
                                          {"t": str(env["tid"])})).scalars()) for t in tables}
    return {table: ids for table, ids in found.items() if ids}


@contextmanager
def _deletes():
    """The tables that anything is deleted from meanwhile, in any shop."""
    found: set[str] = set()

    def heard(_conn, _cursor, statement, *_):
        found.update(re.findall(r'\b(?:DELETE\s+FROM|TRUNCATE(?:\s+TABLE)?)\s+(?:ONLY\s+)?"?(\w+)', statement, re.I))

    event.listen(engine.sync_engine, "before_cursor_execute", heard)
    try:
        yield found
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", heard)


async def _every_job() -> None:
    for name in JOB_REGISTRY:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            out = await run_job(name, db)
        assert out["status"] == "success", out


async def _patients(env) -> int:
    return (await _sql(env, "SELECT count(*) FROM clinic_patients WHERE tenant_id = :t", t=env["tid"]))[0][0]


@pytest.mark.parametrize("stop, come_back", [
    (lambda env: _turn(env, False), lambda env: _turn(env, True)),
    (lambda env: _change_activity(env, False), lambda env: _change_activity(env, True)),
], ids=["turned off", "another activity"])
async def test_what_was_kept_is_there_31_days_later(stop, come_back):
    env = await _clinic()
    await stop(env)
    active = (await _sql(env, "SELECT active_modules FROM tenants WHERE id = :t", t=env["tid"]))[0][0]
    assert CLINIC not in active and await _patients(env) == 1
    dates = await _sql(env, "SELECT purge_after FROM module_retention WHERE tenant_id = :t AND mode = 'kept'", t=env["tid"])

    await _days_pass(env, 31)
    # As if a release from before had run again meanwhile, and written its date.
    await _sql(env, "UPDATE module_retention SET purge_after = now() - interval '1 day' WHERE tenant_id = :t", t=env["tid"])
    await _every_job()
    assert await _patients(env) == 1
    await come_back(env)
    active = (await _sql(env, "SELECT active_modules FROM tenants WHERE id = :t", t=env["tid"]))[0][0]
    assert CLINIC in active and await _patients(env) == 1
    assert {d for d, in dates} == {None}, "no date is written"


async def test_a_release_from_before_finds_nothing_to_delete():
    """It deletes what is kept with a date that passed. The migration leaves it none."""
    env = await _env()
    await _sql(env, "INSERT INTO module_retention (id, tenant_id, module_id, mode, purge_after) "
                    "VALUES (gen_random_uuid(), :t, :m, 'kept', now() - interval '1 day')", t=env["tid"], m=CLINIC)
    async with AsyncSessionLocal() as db:
        await _everywhere(db)
        await db.execute(text((APP_DIR / "platform/core/migrations/20261230_01_kept_data_has_no_date.sql").read_text(encoding="utf-8")))
        due = (await db.execute(text("SELECT module_id FROM module_retention WHERE mode = 'kept' AND purge_after < now()"))).all()
        await db.commit()
    assert not due
    assert (await _sql(env, "SELECT mode FROM module_retention WHERE tenant_id = :t", t=env["tid"]))[0][0] == "kept"


async def test_no_scheduled_job_deletes_what_a_shop_recorded():
    env = await _clinic()
    await _turn(env, False)
    await _days_pass(env, 400)
    before = await _ids(env)
    assert {"clinic_patients", "products", "customers", "shifts", "module_retention"} <= set(before)
    with _deletes() as deleted:
        await _every_job()
    after = await _ids(env)
    assert deleted <= set(GOES), "a job deletes from a table that isn't among those a job may delete from"
    assert not {table: len(lost) for table, ids in before.items() if (lost := ids - after.get(table, set())) and table not in GOES}
