"""A shop's own server runs the scheduled jobs production's timers run. It ran none of them: recurring
expenses, forgotten shifts and the nightly clean-up waited for a timer no shop has."""
import asyncio
import os
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

CAIRO = ZoneInfo("Africa/Cairo")


@pytest.fixture(autouse=True)
def models():
    from app.models.registry import load_all_models

    load_all_models()


def at(moment: str) -> datetime:
    return datetime.fromisoformat(moment).astimezone(UTC)


@pytest.mark.parametrize("group, now, struck", [
    ("hourly", "2026-12-28T10:15:00+00:00", "2026-12-28T10:15:00+00:00"),
    ("hourly", "2026-12-28T10:14:59+00:00", "2026-12-28T09:15:00+00:00"),
    # Midnight in Cairo: 22:00 UTC in winter, 21:00 in summer.
    ("nightly", "2026-12-28T21:59:00+00:00", "2026-12-28T00:00:00+02:00"),
    ("nightly", "2026-12-28T22:00:00+00:00", "2026-12-29T00:00:00+02:00"),
    ("nightly", "2026-07-10T21:00:00+00:00", "2026-07-11T00:00:00+03:00"),
    # Summer time starts at midnight: that night strikes at one.
    ("nightly", "2026-04-23T21:59:00+00:00", "2026-04-23T00:00:00+02:00"),
    ("nightly", "2026-04-23T22:00:00+00:00", "2026-04-24T01:00:00+03:00"),
    ("weekly", "2026-12-28T10:00:00+00:00", "2026-12-27T03:00:00+02:00"),
    ("weekly", "2026-12-27T00:59:00+00:00", "2026-12-20T03:00:00+02:00"),
])
def test_when_a_group_last_struck(group, now, struck):
    from app.onprem.jobs import last_strike

    assert last_strike(group, at(now), CAIRO) == at(struck)


def test_the_groups_are_productions():
    """A job added to one list and not the other would run in only one of the two places."""
    from app.onprem import jobs
    from app.platform.automation_worker.runner import JOB_REGISTRY

    script = (Path(__file__).parents[4] / "deploy/server/mizan-cron.sh").read_text(encoding="utf-8")
    timers = {job: group for group, names in re.findall(r'^\s+([a-z-]+)\)\s+jobs="([^"$]+)"', script, re.M) for job in names.split()}
    assert timers.pop("paymob_reconcile") == "hourly"  # the owner panel's own, not a job of the system
    assert {name: job["group"] for name, job in JOB_REGISTRY.items()} == timers
    assert {name for name, job in JOB_REGISTRY.items() if job["group"] not in jobs.GROUPS} == {
        "enforce_subscription_expiry", "owner_billing_reminders"}


@pytest.fixture
async def shop(monkeypatch):
    """A shop's server with two nightly jobs of its own, which note when they start, when they end and for when."""
    from app.db.base import AsyncSessionLocal, engine
    from app.onprem import jobs, licence
    from app.platform.automation_worker import runner
    from app.platform.tenancy.context import current_tenant_id

    await engine.dispose()
    current_tenant_id.set(None)
    did, names, tid = [], [f"test_{uuid.uuid4().hex[:8]}_{n}" for n in "ab"], uuid.uuid4()

    def job(name):
        async def handler(db):
            did.append(f"{name[-1]} starts")
            await asyncio.sleep(0.05)
            if (now := outcome.get(name[-1])) is not None:
                raise now
            did.append(f"{name[-1]} ends")
            return {"message": "", "items_processed": 1}
        return {"title": name, "title_en": name, "group": "nightly", "handler": handler}

    outcome, active = {}, {"status": "active"}
    registry = {name: job(name) for name in names}
    monkeypatch.setattr(runner, "JOB_REGISTRY", registry)
    monkeypatch.setattr(jobs, "JOB_REGISTRY", registry)
    monkeypatch.setattr(licence, "current", lambda: active)

    async def sql(statement, **params):
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            r = await db.execute(text(statement), params)
            rows = r.all() if r.returns_rows else None
            await db.commit()
            return rows

    # The first workspace of the database, as a shop's only one is.
    await sql("INSERT INTO tenants (id, name, slug, status, created_at) VALUES (:t, 'Shop', :s, 'active', '2001-01-01T00:00:00Z')",
              t=tid, s=f"shop-{tid.hex[:8]}")

    class Shop:
        a, b = names

        async def logs(self):
            return [tuple(r) for r in await sql("SELECT right(job_name, 1), status FROM automation_job_logs "
                                                "WHERE job_name = ANY(:n) ORDER BY start_time", n=names)]

    s = Shop()
    s.did, s.outcome, s.licence, s.sql, s.tid = did, outcome, active, sql, tid
    yield s
    await sql("DELETE FROM automation_job_logs WHERE job_name = ANY(:n)", n=names)
    await sql("DELETE FROM tenants WHERE id = :t", t=tid)
    current_tenant_id.set(None)
    await engine.dispose()


BOTH = ["a starts", "a ends", "b starts", "b ends"]


async def test_each_runs_once_for_its_last_strike_one_after_the_other(shop):
    from app.onprem.jobs import run_due

    # Off for a week: seven nights missed, one run of each.
    await run_due()
    assert shop.did == BOTH
    await run_due()
    assert shop.did == BOTH
    # The next night they run again: those runs are from before it.
    await shop.sql("UPDATE automation_job_logs SET start_time = start_time - interval '1 day' WHERE job_name IN (:a, :b)", a=shop.a, b=shop.b)
    await run_due()
    assert shop.did == BOTH * 2


async def test_two_servers_of_one_database_never_run_a_job_twice(shop):
    from app.onprem.jobs import run_due

    ran = await asyncio.gather(run_due(), run_due(), run_due())
    assert sorted(ran, key=len) == [[], [], [shop.a, shop.b]]
    assert shop.did == BOTH


async def test_nothing_runs_for_a_night_before_the_shop_was_there(shop):
    from app.onprem.jobs import run_due

    assert await run_due(at("2001-01-01T09:00:00+00:00")) == []  # opened that midnight, after Cairo's
    assert await run_due(at("2001-01-02T09:00:00+00:00")) == [shop.a, shop.b]


async def test_a_job_cut_off_runs_again_once(shop):
    from app.onprem.jobs import run_due

    cut = "INSERT INTO automation_job_logs (id, job_name, status, duration_ms, items_processed, message) VALUES (gen_random_uuid(), :a, 'running', 0, 0, '')"
    await run_due()
    await shop.sql("DELETE FROM automation_job_logs WHERE job_name = :a", a=shop.a)
    shop.did.clear()
    await shop.sql(cut, a=shop.a)  # the computer was switched off in the middle
    assert await run_due() == [shop.a]
    assert shop.did == ["a starts", "a ends"]
    assert (await shop.logs())[-2:] == [("a", "failed"), ("a", "success")]

    await shop.sql("DELETE FROM automation_job_logs WHERE job_name = :a", a=shop.a)
    await shop.sql(cut, a=shop.a)
    await shop.sql(cut, a=shop.a)  # twice: it waits for the next night, and doesn't take the server down again and again
    assert await run_due() == []


async def test_a_job_that_fails_waits_for_the_next_night_and_stops_no_other(shop):
    from app.onprem.jobs import run_due

    shop.outcome["a"] = RuntimeError("no")
    await run_due()
    assert shop.did == ["a starts", "b starts", "b ends"]
    assert await shop.logs() == [("a", "failed"), ("b", "success")]
    assert await run_due() == []


async def test_a_clock_that_was_once_ahead_stops_nothing(shop):
    from app.onprem.jobs import run_due

    await run_due()
    await shop.sql("UPDATE automation_job_logs SET start_time = start_time + interval '4 years' WHERE job_name IN (:a, :b)", a=shop.a, b=shop.b)
    assert await run_due() == [shop.a, shop.b]


async def test_nothing_runs_while_the_workspace_is_read_only(shop):
    from app.onprem.jobs import run_due

    shop.licence["status"] = "expired"
    assert await run_due() == []
    shop.licence["status"] = "active"
    assert await run_due() == [shop.a, shop.b]


async def test_a_digest_that_runs_late_is_of_the_day_it_was_due_for(monkeypatch):
    """The night's digest, made when the shop opens at ten the next evening, is still of the day before."""
    from app.db.base import AsyncSessionLocal, engine
    from app.platform.automation_worker import runner

    days = []

    async def day_sales(db, tenant_id, day, *branches):
        days.append(day.isoformat())
        raise RuntimeError("enough")

    await engine.dispose()
    monkeypatch.setattr("app.activities.general.modules.reporting.service.workspace_day_sales", day_sales)
    monkeypatch.setattr(runner, "_now", lambda: at("2026-12-28T22:00:00+02:00"))
    tid = uuid.uuid4()
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await db.execute(text("INSERT INTO tenants (id, name, slug, status) VALUES (:t, 'Shop', :s, 'active')"), {"t": tid, "s": f"shop-{tid.hex[:8]}"})
        await db.commit()
        try:
            for due in (at("2026-12-28T00:00:00+02:00"), None):
                await runner.run_job("generate_daily_metrics_digest", db, due=due)
        finally:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": tid})
            await db.execute(text("DELETE FROM automation_job_logs WHERE error_details = 'enough'"))
            await db.commit()
    await engine.dispose()
    assert days == ["2026-12-27", "2026-12-28"]


async def test_the_server_starts_the_jobs(monkeypatch):
    from fastapi import FastAPI

    from app.onprem import checkin, jobs, server

    started = []

    def loop(name):
        async def forever():
            started.append(name)
            await asyncio.sleep(3600)
        return forever

    monkeypatch.setattr(checkin, "run_forever", loop("check-in"))
    monkeypatch.setattr(jobs, "run_forever", loop("jobs"))
    app = server.build_server_app(FastAPI())
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0)
    assert started == ["check-in", "jobs"]
