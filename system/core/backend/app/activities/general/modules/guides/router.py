"""Guides: API routes. Routes parse the request, check permissions and call service.py."""
import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.guides import service
from app.activities.general.modules.guides.schemas import Filter, GuideIn, GuideOut, GuidesOut, PhotoOut, PreviewIn, PreviewOut, RecordsOut, SiteOut
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.activation import require_module
from app.platform.auth.models.user import User

router = APIRouter(prefix="/guides", tags=["Guides"], dependencies=[Depends(require_module("guides"))])
writes = require_perm("guides:manage")


@router.get("", response_model=GuidesOut)
async def list_guides(show: Filter = "all", q: str = Query(default="", max_length=120), db: AsyncSession = Depends(get_db), _: User = Depends(writes)):
    return await service.all_guides(db, show, q)


@router.post("", response_model=GuideOut, status_code=201)
async def add_guide(data: GuideIn, db: AsyncSession = Depends(get_db), user: User = Depends(writes)):
    return await service.save(db, None, data, user)


@router.get("/site", response_model=SiteOut)
async def get_site(db: AsyncSession = Depends(get_db), _: User = Depends(writes)):
    return await service.site(db)


@router.get("/records", response_model=RecordsOut)
async def find_records(source: str = Query(max_length=64), q: str = Query(default="", max_length=120), db: AsyncSession = Depends(get_db),
                       _: User = Depends(writes)):
    """The services or products on the website, to choose what a guide leads to."""
    return {"items": await service.search_records(db, source, q)}


@router.post("/preview", response_model=PreviewOut)
async def preview_guide(data: PreviewIn, db: AsyncSession = Depends(get_db), _: User = Depends(writes)):
    """How the form's guide will look on the website. Nothing is saved."""
    return {"html": await service.preview(db, data)}


@router.post("/photos", response_model=PhotoOut, status_code=201)
async def add_photo(file: UploadFile = File(...), db: AsyncSession = Depends(get_db), _: User = Depends(writes)):
    return {"url": await service.upload_photo(db, await file.read(), file.filename, file.content_type)}


@router.get("/{guide_id}", response_model=GuideOut)
async def get_guide(guide_id: uuid.UUID, db: AsyncSession = Depends(get_db), _: User = Depends(writes)):
    return await service.one(db, guide_id)


@router.put("/{guide_id}", response_model=GuideOut)
async def save_guide(guide_id: uuid.UUID, data: GuideIn, db: AsyncSession = Depends(get_db), user: User = Depends(writes)):
    return await service.save(db, guide_id, data, user)


@router.delete("/{guide_id}", status_code=204)
async def delete_guide(guide_id: uuid.UUID, version: int, db: AsyncSession = Depends(get_db), user: User = Depends(writes)):
    await service.delete(db, guide_id, version, user)
