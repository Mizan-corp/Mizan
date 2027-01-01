"""The routes of an import, mounted by the module that owns the records (ADR-019):

    GET  <prefix>/template   the .xlsx template (Arabic and English headers, an example row, a guide)
    POST <prefix>/preview    multipart `file` + `settings` JSON: what the import would do, row by row
    POST <prefix>/run        the same form: do it (all or nothing, or the valid rows only), once per `client_id`
    POST <prefix>/start      the same form: begin it, and answer at once (jobs.py); what the window does
    GET  <prefix>/jobs/current           the import or undo under way
    GET  <prefix>/jobs/{id}              how far one has got, and at its end what it did
    GET  <prefix>/history    the latest imports, each with whether it can be undone and why not
    GET  <prefix>/history/{id}           one of them
    POST <prefix>/history/{id}/undo      «تراجع عن الاستيراد»
    POST <prefix>/history/{id}/undo/start      the same, answered at once
"""
from __future__ import annotations

import io
import uuid
from collections.abc import Callable

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework import idempotency
from app.platform.imports import engine, jobs
from app.platform.imports.reader import MAX_BYTES, FileProblem, read_table
from app.platform.imports.schemas import Batch, CurrentJob, Job, Preview, Result, Undone
from app.platform.imports.workbook import template_xlsx

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


async def _content(file: UploadFile) -> bytes:
    content = await file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(400, "حجم الملف أكبر من 5 ميجابايت — قسّمه على أكتر من ملف")
    return content


def import_router(prefix: str, make: Callable[[], engine.Importer], permission: str, tag: str) -> APIRouter:
    """The routes for one importer. `make` builds a fresh importer per request."""
    router = APIRouter(prefix=prefix, tags=[tag])
    guard = require_perm(permission)

    @router.get("/template", response_class=StreamingResponse)
    async def template(db: AsyncSession = Depends(get_db), user=Depends(guard)):
        """The template to fill in, with this workspace's own columns (its warehouses, its fields), and its
        records where the importer gives them (`rows`)."""
        importer = make()
        columns = await importer.columns(db, user)
        given = getattr(importer, "rows", None)
        data = template_xlsx(columns, getattr(importer, "notes", ()), rows=await given(db, user) if given else None)
        return StreamingResponse(io.BytesIO(data), media_type=XLSX,
                                 headers={"Content-Disposition": f"attachment; filename={importer.entity}-template.xlsx"})

    @router.post("/preview", response_model=Preview, response_model_exclude_unset=True)
    async def preview(file: UploadFile = File(...), settings: str | None = Form(None),
                      db: AsyncSession = Depends(get_db), user=Depends(guard)):
        """What importing the file would do: the matched columns, the counts (new, updated,
        skipped, errors) and each row's problems. Nothing is written."""
        content = await _content(file)
        return await engine.preview(db, user, make(), content, file.filename or "", engine.parse_settings(settings))

    @router.post("/run", response_model=Result, response_model_exclude_unset=True)
    async def run(file: UploadFile = File(...), settings: str | None = Form(None), client_id: uuid.UUID | None = Form(None),
                  db: AsyncSession = Depends(get_db), user=Depends(guard),
                  idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
        """Import the file in one transaction (`mode` all: all or nothing; valid: skip the rows
        with errors). Returns what was done and a file of the rows that were not imported. A retry with
        the same Idempotency-Key or client_id returns the first answer and writes nothing."""
        content = await _content(file)
        return await engine.run(db, user, make(), content, file.filename or "", engine.parse_settings(settings),
                                idempotency.key_of(idempotency_key, client_id))

    @router.post("/start", response_model=Job, response_model_exclude_unset=True)
    async def start(file: UploadFile = File(...), settings: str | None = Form(None), client_id: uuid.UUID = Form(...),
                    db: AsyncSession = Depends(get_db), user=Depends(guard)):
        """Begin the import and answer at once: it carries on by itself, and `jobs/{id}` says how far it got. Sent again
        with the same client_id it is the same import. 409 while another of this kind is under way."""
        content, name, chosen = await _content(file), file.filename or "", engine.parse_settings(settings)
        try:
            read_table(content, name)
        except FileProblem as exc:  # a file that can't be read, or has too many rows, begins nothing
            raise engine.file_problem(exc) from None
        return await jobs.start(db, user, make().entity, "import", str(client_id), engine.sent_of(content, name, chosen), name,
                                lambda own, who, saved: engine.run(own, who, make(), content, name, chosen, saved=saved))

    @router.get("/jobs/current", response_model=CurrentJob, response_model_exclude_unset=True)
    async def current(db: AsyncSession = Depends(get_db), user=Depends(guard)):
        """The import of these records, or the undo, that is under way in the workspace, whoever began it."""
        return {"job": await jobs.state(db, make().entity)}

    @router.get("/jobs/{job_id}", response_model=Job, response_model_exclude_unset=True)
    async def job(job_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(guard)):
        """How far it has got; at its end, what it did, or why it stopped with nothing saved."""
        return await jobs.state(db, make().entity, job_id)

    @router.get("/history", response_model=list[Batch], response_model_exclude_unset=True)
    async def history(limit: int = Query(20, ge=1, le=100), db: AsyncSession = Depends(get_db), user=Depends(guard)):
        """The latest imports of these records, newest first: file, who, when, counts, and whether
        each can still be undone (with the reasons when it can't)."""
        return await engine.history(db, user, make(), limit)

    @router.get("/history/{batch_id}", response_model=Batch, response_model_exclude_unset=True)
    async def batch(batch_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(guard)):
        return await engine.batch_state(db, user, make(), batch_id)

    @router.post("/history/{batch_id}/undo", response_model=Undone, response_model_exclude_unset=True)
    async def undo(batch_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(guard)):
        """Undo the import: its opening stock and balances reversed (reversing ledger entries), the
        fields it changed put back, the records it made deleted. 409 with the reason when anything
        happened to them since."""
        return await engine.undo(db, user, make(), batch_id)

    @router.post("/history/{batch_id}/undo/start", response_model=Job, response_model_exclude_unset=True)
    async def start_undo(batch_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(guard)):
        """Begin undoing the import and answer at once, as `start` does. Once, however often it is sent."""
        name = await engine.file_of(db, make(), batch_id)
        return await jobs.start(db, user, make().entity, "undo", f"undo:{batch_id}", {"undo": str(batch_id)}, name,
                                lambda own, who, saved: engine.undo(own, who, make(), batch_id, saved=saved))

    # They belong to the module that mounts them, and are counted as its own (tests/structure_rules.py).
    for route in router.routes:
        route.endpoint.__module__ = make.__module__
    return router
