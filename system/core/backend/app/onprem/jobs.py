"""The scheduled jobs of a shop's own server, run by the service itself.

In production timers call them (deploy/server/mizan-cron.sh); on a shop's computer nothing did. The groups are
the same (`group` in JOB_REGISTRY), less the two that are Mizan Cloud's own: trials and subscriptions (here the
licence decides) and the owners' billing emails.

- Each group strikes in the shop's time zone. A job runs once for its last strike; strikes missed while the
  computer was off are one run, made when it is on again.
- One at a time, in the list's order, and by one server only: a lock in the database is held meanwhile.
- A job cut off by a shutdown or an update runs again, once. One that failed waits for its next strike, as in
  production.
- None runs while the licence isn't active: the workspace is read-only then.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.db.base import AsyncSessionLocal, engine
from app.onprem import licence
from app.platform.automation_worker.runner import JOB_REGISTRY, run_job
from app.platform.tenancy.context import unbind_tenant

logger = logging.getLogger("mizan.onprem.jobs")

GROUPS = ("hourly", "nightly", "weekly")
START_AFTER = 10  # soon: a forgotten shift is best closed before the day's first sale
LOOK_EVERY = 60
CUT_OFF = "interrupted"
_LOCK = 0x4D495A4A  # any number, the same for every server of this database


def last_strike(group: str, now: datetime, zone: ZoneInfo) -> datetime:
    """When `group` last struck, up to `now`: quarter past each hour, each midnight, or Sundays at three."""
    if group == "hourly":
        at = now.replace(minute=15, second=0, microsecond=0)
        return at if at <= now else at - timedelta(hours=1)
    hour = {"nightly": 0, "weekly": 3}[group]
    day = now.astimezone(zone).date()
    while True:
        # A midnight that summer time skips is still a moment: an hour later on the clock.
        at = datetime.combine(day, time(hour), zone).astimezone(UTC)
        if at <= now and (group == "nightly" or day.isoweekday() == 7):
            return at
        day -= timedelta(days=1)


async def due_jobs(now: datetime) -> list[tuple[str, datetime]]:
    """(job, when it should have run), in the order they run."""
    from app.platform.settings.countries import workspace_time_zone

    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        shop = (await db.execute(text("SELECT id, created_at FROM tenants ORDER BY created_at LIMIT 1"))).first()
        if shop is None:
            return []
        zone = ZoneInfo(await workspace_time_zone(db, shop.id))
        out = []
        for name, job in JOB_REGISTRY.items():
            if job["group"] not in GROUPS:
                continue
            at = last_strike(job["group"], now, zone)
            if at < shop.created_at:
                continue  # before there was a shop
            # Up to `now`: a computer whose clock was once years ahead has runs from then.
            runs, cut_off = (await db.execute(text(
                "SELECT count(*), count(*) FILTER (WHERE error_details = :cut) FROM automation_job_logs "
                "WHERE job_name = :job AND tenant_id IS NULL AND start_time BETWEEN :at AND :now"),
                {"cut": CUT_OFF, "job": name, "at": at, "now": now})).one()
            if runs == 0 or (runs == 1 and cut_off == 1):
                out.append((name, at))
        return out


async def run_due(now: datetime | None = None) -> list[str]:
    """Run what is due. Returns the jobs run; none while another server of this database is at it."""
    if licence.current()["status"] != "active":
        return []
    async with engine.connect() as held:
        held = await held.execution_options(isolation_level="AUTOCOMMIT")
        if not await held.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": _LOCK}):
            return []
        try:
            # With the lock held nobody runs one, so a job still "running" was cut off.
            async with AsyncSessionLocal() as db:
                await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
                await db.execute(text(
                    "UPDATE automation_job_logs SET status = 'failed', error_details = :cut, end_time = now() "
                    "WHERE status = 'running' AND tenant_id IS NULL"), {"cut": CUT_OFF})
                await db.commit()
            ran = []
            for name, at in await due_jobs(now or datetime.now(UTC)):
                await asyncio.create_task(_run(name, at))  # a task of its own: the workspace it binds ends with it
                ran.append(name)
            return ran
        finally:
            await held.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK})


async def _run(name: str, at: datetime) -> None:
    async with AsyncSessionLocal() as db:
        try:
            result = await run_job(name, db, due=at)
            logger.info("%s, due %s: %s", name, at.isoformat(timespec="minutes"), result["status"])
        except Exception:
            logger.exception("%s, due %s, couldn't be recorded", name, at.isoformat(timespec="minutes"))
            await db.rollback()
        finally:
            await unbind_tenant(db)


async def run_forever() -> None:
    await asyncio.sleep(START_AFTER)
    while True:
        try:
            await run_due()
        except Exception:
            logger.exception("The scheduled jobs couldn't run")
        await asyncio.sleep(LOOK_EVERY)
