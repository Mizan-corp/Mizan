"""An import, or undoing one, carried out after its press is answered (ADR-019).

5,000 products take a minute and a half, and Cloudflare cuts a request after 125 seconds. The press saves a row
(`import_jobs`) and is answered at once; this process carries it out, one at a time for the whole server, and the
window asks how far it has got.

- **Once.** The press names its attempt. Sent again, it gets the same import; only one that saved nothing begins again.
  In a workspace one import of a kind, or its undo, is under way at a time.
- **Its end is true.** «done» is saved by the transaction that saves the records, so neither is there without the other.
- **The server may stop in the middle** (a release, a restart), and then nothing is saved. Whoever asks next finds it out:
  one being carried out holds a lock to the end of its transaction, and one still waiting has to change its own row to
  begin, so once the row says «stopped» it never does.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Refusal
from app.db.base import AsyncSessionLocal
from app.framework.idempotency import KEY_REUSED
from app.platform.auth.models.user import User
from app.platform.imports import progress
from app.platform.imports.engine import Saved
from app.platform.imports.models import ImportJob
from app.platform.imports.spec import Msg
from app.platform.permissions.access import load_acting
from app.platform.tenancy.context import bound_tenant_id

logger = logging.getLogger("mizan.imports")

WAITING, RUNNING, DONE, STOPPED = "waiting", "running", "done", "stopped"
GOING = (WAITING, RUNNING)
KEEP_DAYS = 7  # as the answers to a request sent twice
ANOTHER = ("فيه استيراد شغال دلوقتي. استنى لما يخلص، وبعدين ابدأ ده", "Another import is under way. Start this one when it finishes")
NOT_FOUND = "عملية الاستيراد مش موجودة"
CUT = Msg("ميزان اتقفل واتفتح تاني قبل ما الاستيراد يخلص، فمفيش حاجة اتحفظت. ابدأ من تاني",
          "Mizan was restarted before the import finished, so nothing was saved. Start again")
CUT_UNDO = Msg("ميزان اتقفل واتفتح تاني قبل ما التراجع يخلص، فالاستيراد لسه زي ما هو. ابدأ من تاني",
               "Mizan was restarted before the undo finished, so the import is still as it was. Start again")
FAULT = Msg("المشكلة من عندنا، ومفيش حاجة اتحفظت. استنى دقيقة وجرّب تاني",
            "The problem is on our side, and nothing was saved. Wait a minute and try again")

# What carries it out: (db, user, saved) → the answer. It awaits `saved(answer)` last, just before it commits.
Work = Callable[[AsyncSession, Any, Saved], Awaitable[dict]]

_going: dict[uuid.UUID, progress.Progress] = {}  # what waits or is carried out in this process
_last: asyncio.Task | None = None  # each waits for the one before


def _lock_of(job_id: uuid.UUID) -> dict:
    return {"k": f"import.job:{job_id}"}


async def _mark(db: AsyncSession, job_id: uuid.UUID, was: str, now: str, **values) -> bool:
    """Change what the job says of itself, if it still says `was`."""
    if now in (DONE, STOPPED):
        values["ended_at"] = datetime.now(UTC)
    return (await db.execute(update(ImportJob).where(ImportJob.id == job_id, ImportJob.status == was)
                             .values(status=now, **values).execution_options(synchronize_session=False))).rowcount == 1


async def _seen_to_end(db: AsyncSession, job: ImportJob) -> ImportJob:
    """The job as it is now: one whose process is gone is said to have stopped."""
    if job.status not in GOING or job.id in _going:
        return job
    if job.status == RUNNING and not await db.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext(:k))"), _lock_of(job.id)):
        return job  # the server's other process has it, while a release takes over
    await _mark(db, job.id, job.status, STOPPED, error=(CUT_UNDO if job.kind == "undo" else CUT).as_dict())
    await db.refresh(job)
    return job


def _saved_something(job: ImportJob) -> bool:
    return job.status == DONE and (job.kind == "undo" or bool(job.result.get("committed")))


def _out(job: ImportJob) -> dict:
    far = (_going.get(job.id) if job.status in GOING else None) or progress.Progress()
    return {"id": str(job.id), "kind": job.kind, "status": job.status, "file_name": job.file_name,
            "created_at": job.created_at.isoformat(), "created_by_name": job.created_by_name,
            "done": far.done, "total": far.total, "error": job.error,
            "result": job.result if job.kind == "import" else None, "undone": job.result if job.kind == "undo" else None}


async def start(db: AsyncSession, user, entity: str, kind: str, key: str, sent: dict, file_name: str, work: Work) -> dict:
    """Begin it, or find the one this key began. 409 while another is under way, 422 when the key was another file's."""
    global _last
    asked = hashlib.sha256(json.dumps(sent, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"import.start:{bound_tenant_id()}:{entity}"})
    await db.execute(delete(ImportJob).where(ImportJob.ended_at < datetime.now(UTC) - timedelta(days=KEEP_DAYS)))
    job = await db.scalar(select(ImportJob).where(ImportJob.entity == entity, ImportJob.key == key))
    if job is not None and ((await _seen_to_end(db, job)).status in GOING or _saved_something(job)):
        if job.request_hash != asked:
            raise HTTPException(422, KEY_REUSED)
        await db.commit()
        return _out(job)
    if (other := await going(db, entity)) is not None and other.status in GOING:
        raise Refusal(409, *ANOTHER)
    if job is None:
        db.add(job := ImportJob(id=uuid.uuid4(), entity=entity, kind=kind, key=key))
    job.request_hash, job.file_name, job.status = asked, (file_name or "")[:255], WAITING
    job.result = job.error = job.ended_at = None
    job.created_by, job.created_by_name, job.created_at = user.id, user.full_name, datetime.now(UTC)
    _going[job.id] = progress.Progress()  # before anybody can see it
    try:
        await db.commit()
    except BaseException:
        del _going[job.id]
        raise
    _last = asyncio.create_task(_in_turn(_last, job.id, user.id, work))
    return _out(job)


async def going(db: AsyncSession, entity: str) -> ImportJob | None:
    """The one under way in the workspace, or the one that was, if its process is gone."""
    job = await db.scalar(select(ImportJob).where(ImportJob.entity == entity, ImportJob.status.in_(GOING)))
    return None if job is None else await _seen_to_end(db, job)


async def state(db: AsyncSession, entity: str, job_id: uuid.UUID | None = None) -> dict | None:
    """The job, or without an id the one under way (None: there is none)."""
    job = await going(db, entity) if job_id is None else await db.scalar(
        select(ImportJob).where(ImportJob.entity == entity, ImportJob.id == job_id))
    if job is None:
        if job_id is None:
            return None
        raise HTTPException(404, NOT_FOUND)
    out = _out(await _seen_to_end(db, job))
    await db.commit()
    return out


async def _in_turn(before: asyncio.Task | None, job_id: uuid.UUID, user_id: uuid.UUID, work: Work) -> None:
    try:
        if before is not None and not before.done():
            await asyncio.wait({before})
        progress.shown.set(_going[job_id])
        await _carry_out(job_id, user_id, work)
    except Exception:  # the database is away: whoever asks next finds that it stopped
        logger.exception("import job %s", job_id)
    finally:
        del _going[job_id]


async def _carry_out(job_id: uuid.UUID, user_id: uuid.UUID, work: Work) -> None:
    answer, error = None, None
    async with AsyncSessionLocal() as db:
        async def saved(out: dict) -> None:
            if not await _mark(db, job_id, RUNNING, DONE, result=jsonable_encoder(out)):
                raise RuntimeError(f"import job {job_id} is over")

        await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), _lock_of(job_id))
        if not await _say(job_id, WAITING, RUNNING):
            return
        try:
            user = await db.get(User, user_id)
            await load_acting(db, user)
            answer = await work(db, user, saved)
        except HTTPException as exc:
            said = exc.detail if isinstance(exc.detail, str) else FAULT.ar
            error = {"message": said, "message_en": getattr(exc, "en", None) or (FAULT.en if said == FAULT.ar else "")}
        except Exception:
            logger.exception("import job %s", job_id)
            error = FAULT.as_dict()
        await db.rollback()
    # What was saved says so already, and this changes nothing.
    if error is not None:
        await _say(job_id, RUNNING, STOPPED, error=error)
    else:
        await _say(job_id, RUNNING, DONE, result=jsonable_encoder(answer))


async def _say(job_id: uuid.UUID, was: str, now: str, **values) -> bool:
    """`_mark` in a transaction of its own."""
    async with AsyncSessionLocal() as own:
        changed = await _mark(own, job_id, was, now, **values)
        await own.commit()
    return changed
