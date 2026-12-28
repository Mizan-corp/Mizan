"""API Router for Background Automation & Cron Worker."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.automation_worker.models import AutomationJobLog
from app.platform.automation_worker.runner import FAILED, JOB_REGISTRY, run_job

router = APIRouter(prefix="/modules/automation", tags=["automation-worker"])


class RunOut(BaseModel):
    """One run. Why it failed stays in the server's log: an error's text names tables, files and other shops' rows."""
    id: uuid.UUID
    job_name: str
    status: str
    start_time: datetime | None
    end_time: datetime | None
    duration_ms: int
    items_processed: int
    message: str


class JobOut(BaseModel):
    key: str
    title: str
    title_en: str
    description: str
    cron: str
    is_enabled: bool
    last_run: RunOut | None


class JobAnswer(BaseModel):
    """What the scheduler is told. A job that stopped has `error`, the kind of error only; one that went on past a
    workspace it couldn't do has the count in `message`."""
    status: str
    job_name: str
    title: str
    duration_ms: int
    items_processed: int | None = None
    message: str | None = None
    error: str | None = None


def _run(log: AutomationJobLog) -> RunOut:
    # Runs kept before 28 Dec 2026 have the error's text in their message.
    return RunOut(id=log.id, job_name=log.job_name, status=log.status, start_time=log.start_time, end_time=log.end_time,
                  duration_ms=log.duration_ms, items_processed=log.items_processed,
                  message=FAILED if log.status == "failed" else log.message)


@router.get("/jobs", response_model=list[JobOut])
async def list_automation_jobs(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("settings")),
) -> list[JobOut]:
    """The platform's jobs, each with its last run for this workspace, if it had one."""
    latest = {log.job_name: log for log in (await db.scalars(
        select(AutomationJobLog).where(AutomationJobLog.tenant_id == user.tenant_id)
        .distinct(AutomationJobLog.job_name).order_by(AutomationJobLog.job_name, desc(AutomationJobLog.start_time))))}
    return [JobOut(key=key, title=spec["title"], title_en=spec["title_en"], description=spec["description"], cron=spec["cron"],
                   is_enabled=True, last_run=_run(latest[key]) if key in latest else None)
            for key, spec in JOB_REGISTRY.items()]


@router.post("/cron/{job_name}", response_model=JobAnswer, response_model_exclude_unset=True)
async def scheduled_job(job_name: str, response: Response, x_cron_secret: str | None = Header(default=None),
                        db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Run a platform job for the scheduler (deploy/server/mizan-cron.sh, or jobs.yml by hand), authenticated by
    CRON_SECRET. No workspace is bound: each job goes through every workspace itself. A job that failed, for one
    workspace too, answers 500: the scheduler emails us about any answer but a 200."""
    import hmac

    from app.core.config import settings

    if not settings.CRON_SECRET or not hmac.compare_digest(x_cron_secret or "", settings.CRON_SECRET):
        raise HTTPException(status_code=403, detail="Forbidden")
    if job_name not in JOB_REGISTRY:
        raise HTTPException(status_code=404, detail=f"Job '{job_name}' not found.")
    out = await run_job(job_name, db)
    if out["status"] != "success":
        response.status_code = 500
    return out


@router.get("/logs", response_model=list[RunOut])
async def list_job_logs(
    limit: int = Query(25, ge=1, le=100),
    job_name: str | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("settings")),
) -> list[RunOut]:
    """This workspace's own runs, newest first. A run for every workspace belongs to none, and isn't here."""
    stmt = (select(AutomationJobLog).where(AutomationJobLog.tenant_id == user.tenant_id)
            .order_by(desc(AutomationJobLog.start_time)).limit(limit))
    if job_name:
        stmt = stmt.where(AutomationJobLog.job_name == job_name)
    return [_run(log) for log in await db.scalars(stmt)]
