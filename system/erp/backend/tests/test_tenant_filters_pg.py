"""Workspace-bound raw SQL stays in its workspace without row-level security (M0-03b hotfix).

A production boot made many TenantScoped tables without RLS, and these paths had no WHERE on the
workspace: on such a table, removing a module ("delete now") or the nightly purge deleted every
workspace's rows of that module, its export carried them, the recurring-expenses job copied other
workspaces' expenses into the one it was serving, the storage measure counted every workspace's rows
and one workspace's storage alert silenced the others'. Each test turns RLS off on the tables it
touches inside a transaction that is rolled back, so the database is left as found; each also runs
as the paths run, with the workspace bound (mizan_app).

The runtime guard (app/platform/tenancy/context.py) refuses a bound transaction's bulk UPDATE or
DELETE on a TenantScoped table that neither filters on tenant_id nor pins the primary key; the ORM's
own saves pin it and pass; unbound and bypass transactions are not checked.
"""
import json
import gzip
import os
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select, text, update

import main  # noqa: F401  (loads every model)
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import UnfilteredTenantWrite, bind_tenant, current_tenant_id, unfiltered_write
from app.platform.tenancy.models import Tenant
from tests.test_route_security_sweep import _user

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")

CLINIC = "healthcare_clinic"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _two_workspaces(modules=("finance", CLINIC)) -> list[uuid.UUID]:
    ids = []
    async with AsyncSessionLocal() as s:
        for n in (1, 2):
            tid = uuid.uuid4()
            s.add(Tenant(id=tid, name=f"filters {n} {tid.hex[:6]}", slug=f"filters-{n}-{tid.hex[:6]}", status="active",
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


async def _patients(*tids) -> None:
    for tid in tids:
        await _as(tid, "INSERT INTO clinic_patients (id, tenant_id, patient_mrn, full_name, national_id, phone, gender,"
                       " date_of_birth, blood_group, allergies, chronic_conditions, insurance_provider,"
                       " insurance_policy_no, copay_percent) VALUES (:id, :t, :mrn, 'مريض', '29001010000000', '0100',"
                       " 'ذكر', '1990-01-01', 'A+', '-', '-', '-', '-', 0)",
                  id=str(uuid.uuid4()), t=tid, mrn=f"F-{tid.hex[:6]}")


async def _due_expense(tid) -> None:
    from app.platform.tenancy import clock

    await _as(tid, "INSERT INTO expenses (id, tenant_id, amount, description, date, status, is_recurring,"
                   " recurring_interval) VALUES (gen_random_uuid(), :t, 5, 'اشتراك', :d, 'approved', true, 'weekly')",
              t=tid, d=clock.today() - timedelta(days=7))


@asynccontextmanager
async def _without_rls(*tables):
    """A session whose transaction has RLS off on `tables` (as the server's boot-made tables are) and
    is rolled back at the end; commits inside become flushes, so nothing it does is kept."""
    async with AsyncSessionLocal() as s:
        for table in tables:
            await s.execute(text(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY'))
            await s.execute(text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))
        with patch.object(s, "commit", new=AsyncMock(side_effect=s.flush)):
            try:
                yield s
            finally:
                current_tenant_id.set(None)
                await s.rollback()


async def _by_workspace(s, sql: str, ids) -> dict:
    await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    return dict((await s.execute(text(sql), {"ids": list(ids)})).all())


# ── the paths, without RLS ──────────────────────────────────────────────────────────────────────


async def test_a_module_export_takes_only_its_workspaces_rows():
    from app.framework.composition import _export

    a, b = await _two_workspaces()
    await _patients(a, b)
    async with _without_rls("clinic_patients") as s:
        await bind_tenant(s, a)
        dump = json.loads(gzip.decompress(await _export(s, a, [CLINIC])))
    assert {r["tenant_id"] for r in dump["tables"]["clinic_patients"]} == {str(a)}


async def test_removing_a_module_with_delete_now_leaves_the_other_workspaces_rows():
    from app.framework.composition import uninstall

    a, b = await _two_workspaces()
    await _patients(a, b)
    async with _without_rls("clinic_patients") as s:
        await bind_tenant(s, a)
        tenant = (await s.execute(select(Tenant).where(Tenant.id == a))).scalar_one()
        await uninstall(s, tenant, CLINIC, "delete", None)
        await s.flush()
        left = await _by_workspace(s, "SELECT tenant_id, count(*) FROM clinic_patients WHERE tenant_id = ANY(:ids) GROUP BY 1",
                                   [a, b])
    assert left == {b: 1}, f"removing the module at one workspace deleted another's rows: {left}"


async def test_the_nightly_purge_deletes_only_the_due_workspaces_rows():
    from app.framework.composition import purge_due

    a, b = await _two_workspaces(modules=("finance",))
    await _patients(a, b)
    await _as(a, "INSERT INTO module_retention (id, tenant_id, module_id, mode, purge_after)"
                 " VALUES (gen_random_uuid(), :t, :m, 'kept', now() - interval '1 day')", t=a, m=CLINIC)
    async with _without_rls("clinic_patients") as s:
        await purge_due(s)
        left = await _by_workspace(s, "SELECT tenant_id, count(*) FROM clinic_patients WHERE tenant_id = ANY(:ids) GROUP BY 1",
                                   [a, b])
    assert left == {b: 1}, f"the purge of one workspace's module deleted another's rows: {left}"


async def test_the_recurring_job_makes_only_its_workspaces_expenses():
    from app.activities.general.modules.finance.services import recurring
    from app.platform.tenancy import clock

    a, b = await _two_workspaces()
    await _due_expense(a)
    await _due_expense(b)
    async with _without_rls("expenses") as s:
        await bind_tenant(s, a)
        made = await recurring.create_due(s, clock.today())
        rows = (await s.execute(text(
            "SELECT o.tenant_id AS source, n.tenant_id AS made_in FROM expenses n JOIN expenses o ON o.id = n.recurred_from"
            " WHERE o.tenant_id = ANY(:ids)"), {"ids": [a, b]})).all()
    assert made == 1
    assert [(r.source, r.made_in) for r in rows] == [(a, a)], rows


async def test_the_storage_measure_counts_only_its_workspaces_rows():
    from app.framework.storage import measure

    a, b = await _two_workspaces()
    await _patients(a, b)
    async with _without_rls("clinic_patients") as s:
        await bind_tenant(s, a)
        out = await measure(s, a)
    assert out["by_module"][CLINIC]["rows"] == 1


async def test_one_workspaces_storage_alert_does_not_silence_anothers():
    from app.framework import storage

    a, b = await _two_workspaces()
    for tid in (a, b):  # whoever runs the workspace gets it
        await _user(tid, "manager")
    await _as(a, "INSERT INTO notifications (id, tenant_id, type, severity, title, body, link, is_read)"
                 " VALUES (gen_random_uuid(), :t, 'storage_alert', 'warning', 'x', 'x', '/settings', false)", t=a)
    warning = AsyncMock(return_value={"state": "warning", "percent": 85})
    async with _without_rls("notifications") as s:
        with patch.object(storage, "usage", new=warning):
            await storage.measure_all(s)
        alerts = await _by_workspace(s, "SELECT tenant_id, count(*) FROM notifications WHERE type = 'storage_alert'"
                                        " AND tenant_id = ANY(:ids) GROUP BY 1", [a, b])
    assert alerts == {a: 1, b: 1}


# ── the runtime guard ───────────────────────────────────────────────────────────────────────────


def test_the_guard_reads_the_statement_shapes():
    assert unfiltered_write("DELETE FROM clinic_patients") == "clinic_patients"
    assert unfiltered_write('UPDATE "expenses" SET notes = $1 WHERE status = $2') == "expenses"
    assert unfiltered_write("UPDATE expenses SET notes = $1 WHERE expenses.id = $2::UUID") is None  # an ORM save
    assert unfiltered_write("DELETE FROM expenses WHERE expenses.id = $1::UUID") is None
    assert unfiltered_write("DELETE FROM stock_balances WHERE stock_balances.product_id = $1") == "stock_balances"
    assert unfiltered_write("DELETE FROM stock_balances WHERE stock_balances.product_id = $1"
                            " AND stock_balances.warehouse_id = $2") is None  # its composite key
    assert unfiltered_write("DELETE FROM clinic_patients WHERE tenant_id = $1") is None
    assert unfiltered_write("UPDATE tenants SET name = $1") is None  # not a workspace's table
    assert unfiltered_write("SELECT * FROM clinic_patients") is None


async def test_the_guard_refuses_an_unfiltered_bulk_write_while_bound():
    a, b = await _two_workspaces()
    await _patients(a, b)
    for sql in ("DELETE FROM clinic_patients", "UPDATE clinic_patients SET phone = '0' WHERE gender = 'ذكر'"):
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, a)
            with pytest.raises(UnfilteredTenantWrite, match="clinic_patients"):
                await s.execute(text(sql))
            await s.rollback()
        current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:  # filtered: runs
        await bind_tenant(s, a)
        await s.execute(text("UPDATE clinic_patients SET phone = '0' WHERE tenant_id = :t"), {"t": a})
        await s.rollback()


async def test_orm_saves_and_bulk_updates_pass_while_bound():
    from app.activities.healthcare.modules.healthcare_clinic.models import ClinicPatient

    a, _ = await _two_workspaces()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, a)
        p = ClinicPatient(patient_mrn="ORM-1", full_name="ORM", national_id="1", phone="1", gender="ذكر",
                          date_of_birth="1990-01-01")
        s.add(p)
        await s.flush()
        p.full_name = "ORM 2"
        await s.flush()
        await s.execute(update(ClinicPatient).where(ClinicPatient.patient_mrn == "ORM-1").values(phone="2"))
        await s.delete(p)
        await s.flush()
        await s.commit()


async def test_unbound_and_bypass_transactions_are_not_checked_and_the_bypass_ends_with_its_transaction():
    a, _ = await _two_workspaces()
    async with AsyncSessionLocal() as s:  # no workspace: platform code, scripts
        await s.execute(text("UPDATE clinic_patients SET phone = phone WHERE false"))
        await s.rollback()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, a)
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await s.execute(text("UPDATE clinic_patients SET phone = phone WHERE false"))
        await s.commit()  # the bypass ends here; the binding carries on
        with pytest.raises(UnfilteredTenantWrite):
            await s.execute(text("UPDATE clinic_patients SET phone = phone WHERE false"))
        await s.rollback()
