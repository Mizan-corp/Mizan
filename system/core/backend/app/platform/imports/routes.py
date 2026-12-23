"""The three routes of an import, mounted by the module that owns the records (ADR-019):

    GET  <prefix>/template   the .xlsx template (Arabic and English headers, an example row, a guide)
    POST <prefix>/preview    multipart `file` + `settings` JSON: what the import would do, row by row
    POST <prefix>/run        the same form: do it (all or nothing, or the valid rows only)
"""
from __future__ import annotations

import io
from collections.abc import Callable

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.imports import engine
from app.platform.imports.reader import MAX_BYTES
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

    @router.get("/template")
    async def template(db: AsyncSession = Depends(get_db), user=Depends(guard)):
        """The template to fill in, with this workspace's own columns (its warehouses, its fields)."""
        importer = make()
        columns = await importer.columns(db, user)
        data = template_xlsx(columns, getattr(importer, "notes", ()))
        return StreamingResponse(io.BytesIO(data), media_type=XLSX,
                                 headers={"Content-Disposition": f"attachment; filename={importer.entity}-template.xlsx"})

    @router.post("/preview")
    async def preview(file: UploadFile = File(...), settings: str | None = Form(None),
                      db: AsyncSession = Depends(get_db), user=Depends(guard)):
        """What importing the file would do: the matched columns, the counts (new, updated,
        skipped, errors) and each row's problems. Nothing is written."""
        content = await _content(file)
        return await engine.preview(db, user, make(), content, file.filename or "", engine.parse_settings(settings))

    @router.post("/run")
    async def run(file: UploadFile = File(...), settings: str | None = Form(None),
                  db: AsyncSession = Depends(get_db), user=Depends(guard)):
        """Import the file in one transaction (`mode` all: all or nothing; valid: skip the rows
        with errors). Returns what was done and a file of the rows that were not imported."""
        content = await _content(file)
        return await engine.run(db, user, make(), content, file.filename or "", engine.parse_settings(settings))

    return router
