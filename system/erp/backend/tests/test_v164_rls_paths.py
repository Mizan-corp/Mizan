"""The paths v164's row-level security meets, under the role they run as (M0-03b, SYSTEM-REVIEW R4).

v164 turns RLS on for the TenantScoped tables a production boot made after v45's loop. CI's
databases have always had RLS on them (v45 runs after create_all there), so every bound path the
suites run already meets these policies; on the server they are new. Here that is made explicit:

- A transaction with a workspace bound runs as mizan_app, and RLS is active on every table v164
  lists; one with no workspace runs as the login role, a superuser in CI as on the server
  (deploy/server/compose.yaml: POSTGRES_USER), which RLS does not apply to.
- The nightly jobs that read and write these tables in raw SQL bind each workspace in turn and
  serve each workspace with its own rows only.
- Removing a module exports and deletes only the workspace's rows: under RLS, and since #517 also on a
  table without it (the server before v164, or after the break-glass revert), through its own
  tenant_id filter.
- A policy that refuses the app role makes these paths do nothing (the negative control), so a
  policy that blocked one of them would show up here.
"""
import gzip
import json
import os
import re
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

import main  # noqa: F401  (loads every model)
from app.db.base import AsyncSessionLocal
from app.db.migrations import MIGRATIONS
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from app.platform.tenancy.models import Tenant

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")

CLINIC = "healthcare_clinic"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _v164_tables() -> list[str]:
    sql = dict(MIGRATIONS)["v164_tenant_scoped_rls"]
    renamed = {"site_maintenance_requests": "repair_tickets"}  # by v169, which left a view of the old name
    return [renamed.get(t, t) for t in re.findall(r"'([a-z0-9_]+)'", sql.split("ARRAY[", 1)[1].split("]", 1)[0])]


async def _two_workspaces(modules_a=("finance", CLINIC), modules_b=("finance", CLINIC)) -> list[uuid.UUID]:
    ids = []
    async with AsyncSessionLocal() as s:
        for n, modules in ((1, modules_a), (2, modules_b)):
            tid = uuid.uuid4()
            s.add(Tenant(id=tid, name=f"v164 {n} {tid.hex[:6]}", slug=f"v164-{n}-{tid.hex[:6]}", status="active",
                         active_modules=list(modules)))
            ids.append(tid)
        await s.commit()
    return ids


async def _as(tid, sql: str, **params) -> None:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, tid)
        await s.execute(text(sql), params)
        await s.commit()
    current_tenant_id.set(None)


async def _count_by_workspace(table: str, ids) -> dict:
    """Rows per workspace, read across workspaces with the RLS bypass (as the test cleanup does)."""
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        rows = (await s.execute(text(f"SELECT tenant_id, count(*) FROM {table} WHERE tenant_id = ANY(:ids)"
                                     " GROUP BY 1"), {"ids": list(ids)})).all()
    return dict(rows)


async def _patients(*tids) -> None:
    for tid in tids:
        await _as(tid, "INSERT INTO clinic_patients (id, tenant_id, patient_mrn, full_name, national_id, phone, gender,"
                       " date_of_birth, blood_group, allergies, chronic_conditions, insurance_provider,"
                       " insurance_policy_no, copay_percent) VALUES (:id, :t, :mrn, 'مريض', '29001010000000', '0100',"
                       " 'ذكر', '1990-01-01', 'A+', '-', '-', '-', '-', 0)",
                  id=str(uuid.uuid4()), t=tid, mrn=f"V164-{tid.hex[:6]}")


async def _due_expense(tid) -> None:
    from app.platform.tenancy import clock

    await _as(tid, "INSERT INTO expenses (id, tenant_id, amount, description, date, status, is_recurring,"
                   " recurring_interval) VALUES (gen_random_uuid(), :t, 5, 'اشتراك', :d, 'approved', true, 'weekly')",
              t=tid, d=clock.today() - timedelta(days=7))


async def test_a_bound_transaction_runs_as_the_app_role_with_rls_on_every_v164_table():
    a, _ = await _two_workspaces()
    tables = _v164_tables()
    assert len(tables) >= 290 and "notification_user_states" in tables
    inactive = text("SELECT t FROM unnest(CAST(:ts AS text[])) AS t"
                    " WHERE to_regclass('public.' || t) IS NOT NULL AND NOT row_security_active('public.' || t)")
    async with AsyncSessionLocal() as s:
        existing = (await s.execute(text("SELECT t FROM unnest(CAST(:ts AS text[])) AS t"
                                         " WHERE to_regclass('public.' || t) IS NOT NULL"), {"ts": tables})).scalars().all()
        assert len(existing) >= 160  # v164 also names the prototypes' tables, which a new database never had (ADR-023)
        login, superuser = (await s.execute(text(
            "SELECT current_user, rolsuper FROM pg_roles WHERE rolname = current_user"))).one()
        assert superuser, "CI logs in as a superuser, as the server's API does"
        # No workspace bound: the login role, which RLS does not apply to (FORCE or not).
        assert sorted((await s.execute(inactive, {"ts": tables})).scalars().all()) == sorted(existing)
        await s.rollback()
        await bind_tenant(s, a)
        assert await s.scalar(text("SELECT current_user")) == "mizan_app" != login
        assert (await s.execute(inactive, {"ts": tables})).scalars().all() == [], "RLS is off for the app role"


async def test_the_recurring_expenses_job_serves_each_workspace_with_its_own_rows():
    from app.platform.automation_worker.runner import run_job

    a, b = await _two_workspaces()
    await _due_expense(a)
    await _due_expense(b)
    async with AsyncSessionLocal() as s:  # as the cron route calls it: no workspace bound
        out = await run_job("recurring_expenses", s)
    assert out["status"] == "success", out
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        made = dict((await s.execute(text(
            "SELECT n.tenant_id, count(*) FROM expenses n JOIN expenses o ON o.id = n.recurred_from"
            " WHERE n.tenant_id = ANY(:ids) AND o.tenant_id = n.tenant_id GROUP BY 1"), {"ids": [a, b]})).all())
    assert made == {a: 1, b: 1}


async def test_the_purge_job_deletes_only_the_workspace_whose_kept_data_is_due():
    from app.platform.automation_worker.runner import run_job

    a, b = await _two_workspaces(modules_a=("finance",))
    await _patients(a, b)
    await _as(a, "INSERT INTO module_retention (id, tenant_id, module_id, mode, purge_after)"
                 " VALUES (gen_random_uuid(), :t, :m, 'kept', now() - interval '1 day')", t=a, m=CLINIC)
    async with AsyncSessionLocal() as s:
        out = await run_job("purge_removed_module_data", s)
    assert out["status"] == "success", out
    left = await _count_by_workspace("clinic_patients", [a, b])
    assert left == {b: 1}, f"the purge of one workspace's module touched another's rows: {left}"


async def test_removing_a_module_exports_and_deletes_only_the_workspaces_rows():
    from app.framework.composition import _delete_data, _export

    a, b = await _two_workspaces()
    await _patients(a, b)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, a)
        dump = json.loads(gzip.decompress(await _export(s, a, [CLINIC])))
        await _delete_data(s, a, [CLINIC])
        await s.commit()
    assert {r["tenant_id"] for r in dump["tables"]["clinic_patients"]} == {str(a)}
    assert await _count_by_workspace("clinic_patients", [a, b]) == {b: 1}


async def test_without_rls_the_module_export_and_delete_still_keep_to_the_workspace():
    """clinic_patients with no RLS, as the server had it before v164 and has it after the break-glass
    revert, in a transaction that is rolled back. #517's tenant_id filters keep the export and the
    delete to the workspace there too (before #517 the export carried the other workspace's rows)."""
    from app.framework.composition import _delete_data, _export

    a, b = await _two_workspaces()
    await _patients(a, b)
    async with AsyncSessionLocal() as s:
        await s.execute(text("ALTER TABLE clinic_patients NO FORCE ROW LEVEL SECURITY"))
        await s.execute(text("ALTER TABLE clinic_patients DISABLE ROW LEVEL SECURITY"))
        await bind_tenant(s, a)
        dump = json.loads(gzip.decompress(await _export(s, a, [CLINIC])))
        await _delete_data(s, a, [CLINIC])
        left = (await s.execute(text("SELECT tenant_id FROM clinic_patients WHERE tenant_id = ANY(:ids)"),
                                {"ids": [a, b]})).scalars().all()
        await s.rollback()
    assert {r["tenant_id"] for r in dump["tables"]["clinic_patients"]} == {str(a)}
    assert left == [b]


async def test_a_policy_that_refuses_the_app_role_stops_these_paths():
    """Negative control: a restrictive policy that refuses mizan_app on expenses (rolled back). The
    recurring job's query then finds nothing due: a policy that blocked a real path would fail the
    tests above the same way."""
    from app.activities.general.modules.finance.services import recurring
    from app.platform.tenancy import clock

    a, _ = await _two_workspaces()
    await _due_expense(a)
    for refuse in (True, False):
        async with AsyncSessionLocal() as s:
            if refuse:
                await s.execute(text("CREATE POLICY zz_refuse_app_role ON expenses AS RESTRICTIVE TO mizan_app"
                                     " USING (false) WITH CHECK (false)"))
            await bind_tenant(s, a)
            made = await recurring.create_due(s, clock.today())
            await s.rollback()
        current_tenant_id.set(None)
        assert made == (0 if refuse else 1)
