"""The workspace's data as Excel files, for whoever runs it (README.md)."""
from __future__ import annotations

import asyncio
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.sheets import XLSX
from app.framework.activation import get_active_modules
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User
from app.platform.exports.files import File, listed, write

router = APIRouter(prefix="/exports", tags=["exports"])
_one = asyncio.Lock()  # a shop's whole data is heavy work: one at a time


class DataFile(BaseModel):
    id: str
    name: str
    name_en: str
    icon: str
    rows: int


@router.get("/files", response_model=list[DataFile])
async def data_files(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("admin"))):
    return [DataFile(id=f.id, name=f.name, name_en=f.name_en, icon=f.icon, rows=rows) for f, rows in await _files(db)]


@router.get("/files/{file_id}", response_class=FileResponse)
async def data_file(file_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("admin"))):
    file = next((f for f, _ in await _files(db) if f.id == file_id), None)
    if not file:
        raise HTTPException(404, "الملف ده مش موجود")
    return await _sent(db, user, [file], f"{file.id}.xlsx")


@router.get("/everything", response_class=FileResponse)
async def everything(lang: Literal["ar", "en"] = "ar", db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_perm("admin"))):
    """All the files in one zip, named in the language of whoever asks."""
    return await _sent(db, user, [f for f, _ in await _files(db)], "mizan-data.zip", lang)


async def _files(db: AsyncSession) -> list[tuple[File, int]]:
    return await listed(db, await get_active_modules(db))


async def _sent(db: AsyncSession, user: User, files: list[File], name: str, lang: str | None = None) -> FileResponse:
    folder = Path(tempfile.mkdtemp(prefix="mizan-data-"))
    try:
        async with _one:
            for file in files:
                await write(db, file, folder / f"{file.id}.xlsx")
            if lang:
                await asyncio.to_thread(_zip, folder, files, name, lang)
        await audit_log(db, "data", "download", user.id, user.full_name, changes={"files": [f.name for f in files]})
        await db.commit()
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return FileResponse(folder / name, media_type="application/zip" if lang else XLSX, filename=name,
                        background=BackgroundTask(shutil.rmtree, folder, ignore_errors=True))


def _zip(folder: Path, files: list[File], name: str, lang: str) -> None:
    with zipfile.ZipFile(folder / name, "w") as out:  # the files are compressed already
        for file in files:
            out.write(folder / f"{file.id}.xlsx", f"{file.name_en if lang == 'en' else file.name}.xlsx")
