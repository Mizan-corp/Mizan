"""The platform's jobs, as a shop may see them: its managers only, its own runs only, and never an error's text.

Every signed-in user could read them, a cashier too, and a failed run carried the exception as it was raised
(28 Dec 2026). The scheduler's answer carried it as well, and a run by hand prints that answer in GitHub's log."""
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.platform.automation_worker.runner import JOB_REGISTRY
from app.platform.tenancy.context import current_tenant_id
from main import app
from tests.test_route_security_sweep import _user, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
SECRET = "relation secret_table does not exist"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _ran(tenant_id, message: str, status="success", minutes=0) -> None:
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await s.execute(text(
            "INSERT INTO automation_job_logs (id, tenant_id, job_name, status, start_time, duration_ms, items_processed, message, error_details) "
            "VALUES (gen_random_uuid(), :t, 'measure_storage', :s, now() - make_interval(mins => :ago), 5, 1, :m, :e)"),
            {"t": tenant_id, "s": status, "m": message, "ago": minutes, "e": SECRET if status == "failed" else None})
        await s.commit()


async def test_only_managers_see_them():
    shop = await _workspace()
    async with _client() as c:
        for role, answer in (("cashier", 403), ("storekeeper", 403), ("accountant", 403), ("manager", 200), ("admin", 200)):
            h = await _user(shop, role)
            for path in ("/modules/automation/jobs", "/modules/automation/logs"):
                assert (await c.get(path, headers=h)).status_code == answer, (role, path)


async def test_a_shop_sees_its_own_runs_only():
    shop, other = await _workspace(), await _workspace()
    await _ran(shop, "ours, before", minutes=5)
    await _ran(shop, "ours")
    await _ran(other, "theirs")
    await _ran(None, "every shop's")
    h = await _user(shop, "admin")
    async with _client() as c:
        logs = (await c.get("/modules/automation/logs", headers=h)).json()
        jobs = {j["key"]: j for j in (await c.get("/modules/automation/jobs", headers=h)).json()}
    assert [r["message"] for r in logs] == ["ours", "ours, before"]
    assert set(jobs) == set(JOB_REGISTRY) and jobs["measure_storage"]["last_run"]["message"] == "ours"
    assert [k for k, j in jobs.items() if j["last_run"]] == ["measure_storage"]


async def test_a_failed_run_says_so_and_no_more():
    shop = await _workspace()
    await _ran(shop, f"فشلت المهمة: {SECRET}", status="failed")  # as runs were kept before
    h = await _user(shop, "admin")
    async with _client() as c:
        for path in ("/modules/automation/jobs", "/modules/automation/logs"):
            r = await c.get(path, headers=h)
            assert r.status_code == 200 and "secret_table" not in r.text and "error" not in r.text, r.text
            assert '"failed"' in r.text and "المهمة ما اكتملتش" in r.text


async def test_the_scheduler_is_told_a_job_failed_but_not_the_errors_text(monkeypatch):
    async def breaks(db):
        raise RuntimeError(SECRET)

    name = f"breaks_{uuid.uuid4().hex[:8]}"
    monkeypatch.setitem(JOB_REGISTRY, name, {"title": "x", "title_en": "x", "description": "", "cron": "", "handler": breaks})
    monkeypatch.setattr(settings, "CRON_SECRET", "the-scheduler")
    async with _client() as c:
        r = await c.post(f"/modules/automation/cron/{name}", headers={"X-Cron-Secret": "the-scheduler"})
    assert r.json()["status"] == "failed" and r.json()["error"] == "RuntimeError" and "secret_table" not in r.text
    async with AsyncSessionLocal() as s:  # our own log keeps it
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        kept = (await s.execute(text("SELECT message, error_details FROM automation_job_logs WHERE job_name = :n"), {"n": name})).one()
    assert (kept.error_details, "secret_table" in kept.message) == (SECRET, False)


async def test_whatsapp_counts_are_for_who_reads_the_messages():
    shop = await _workspace()
    async with _client() as c:
        for permissions, answer in ((["inventory"], 403), (["sales"], 200)):
            h = await _user(shop, "clerk", permissions)
            for path in ("status", "messages"):
                assert (await c.get(f"/integrations/whatsapp/{path}", headers=h)).status_code == answer, (permissions, path)
