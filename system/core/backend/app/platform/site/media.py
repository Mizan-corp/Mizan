"""Site media library: upload, list and delete the images a workspace uses in its
studio pages (the renderer's image/gallery blocks reference durable URLs; this is how
a tenant gets those URLs without leaving the platform).

Same storage service, allowed types and limits as product images
(app/framework/files.py): Vercel Blob when a token is configured, the platform database
on serverless hosts without one (workspace_file_blobs), local disk otherwise. The plan's
storage quota caps the aggregate (ensure_room, ADR-006 D3). No storage provisioning is
added here. Every route needs site.design; rows are workspace-scoped (TenantScoped + RLS),
and list/delete additionally filter the bound workspace explicitly.

An upload also gets its widths (PLAN M1-08a, site/images.py): the photo at each width below its
own in AVIF and WebP, stored as files of kind site_image_width owned by the original, with its
size as drawn and a focal point in `site_media`, so a page offers srcset, width and height
(site/assemble.py). The original is kept as sent and stays the address documents store. Whether a
file is still used is read from `site_media_refs`, which the database keeps at every save (v172).
"""
from __future__ import annotations

import asyncio
import os
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework import files
from app.framework.files import WorkspaceFile
from app.platform.auth.models.user import User
from app.platform.site import images
from app.platform.site.models import SiteMedia, SiteMediaRef
from app.platform.tenancy.context import current_tenant_id

media_router = APIRouter(prefix="/site/media", tags=["Site media"])

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
MAX_UPLOAD_SIZE = 5 * 1024 * 1024
KIND = "site_image"
WIDTH_KIND = "site_image_width"  # one width of a site_image, owned by its id

# Real file signatures for the four allowed types. The declared Content-Type is a
# claim; the bytes are the evidence. Mismatch, truncation or anything else refuses.
_SIGNATURES = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/gif": (b"GIF87a", b"GIF89a"),
    "image/webp": (b"RIFF",),  # + WEBP at offset 8, checked separately
}


def _signature_matches(data: bytes, content_type: str) -> bool:
    if content_type == "image/webp":
        return len(data) > 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return any(data.startswith(sig) for sig in _SIGNATURES[content_type])


_PIL_FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG", "image/gif": "GIF", "image/webp": "WEBP"}


def _decodes_as(data: bytes, content_type: str) -> bool:
    """Structural validation: the whole payload must parse as the declared image type,
    not only start with its signature. Truncated or appended-garbage files fail."""
    from io import BytesIO

    try:
        from PIL import Image
        with Image.open(BytesIO(data)) as img:
            img.verify()
            return img.format == _PIL_FORMATS[content_type]
    except Exception:
        return False


def _row(f: WorkspaceFile, m: SiteMedia | None = None) -> dict:
    out = {"id": str(f.id), "url": f.url, "size": f.size, "content_type": f.content_type,
           "name": f.name, "created_at": f.created_at.isoformat() if f.created_at else None,
           "width": None, "height": None, "focal": None, "widths": []}
    if m is not None:
        out.update(width=m.width, height=m.height, focal=[m.focal_x, m.focal_y],
                   widths=sorted({w["w"] for w in m.widths or []}))
    return out


async def _media_file(db: AsyncSession, file_id: uuid.UUID) -> tuple[WorkspaceFile, SiteMedia | None]:
    tid = current_tenant_id.get()
    found = (await db.execute(
        select(WorkspaceFile, SiteMedia).outerjoin(SiteMedia, SiteMedia.file_id == WorkspaceFile.id)
        .where(WorkspaceFile.id == file_id, WorkspaceFile.kind == KIND, WorkspaceFile.tenant_id == tid))).first()
    if found is None:
        raise HTTPException(404, "File not found.")
    return found[0], found[1]


@media_router.get("")
async def list_media(db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_perm("site.design"))):
    tid = current_tenant_id.get()
    rows = (await db.execute(
        select(WorkspaceFile, SiteMedia).outerjoin(SiteMedia, SiteMedia.file_id == WorkspaceFile.id)
        .where(WorkspaceFile.kind == KIND, WorkspaceFile.tenant_id == tid)
        .order_by(WorkspaceFile.created_at.desc()))).all()
    total = await db.scalar(
        select(func.coalesce(func.sum(WorkspaceFile.size), 0))
        .where(WorkspaceFile.tenant_id == tid))
    return {"items": [_row(f, m) for f, m in rows], "total_bytes": int(total or 0)}


@media_router.post("", status_code=201)
async def upload_media(file: UploadFile = File(...), db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm("site.design"))):
    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(400, "Unsupported file type. Allowed types: JPEG, PNG, GIF, WebP.")
    data = await file.read()
    if not data:
        raise HTTPException(400, "The file is empty.")
    if len(data) > MAX_UPLOAD_SIZE:
        raise HTTPException(400, "The file is larger than 5 MB.")
    if not _signature_matches(data, content_type) or not _decodes_as(data, content_type):
        raise HTTPException(400, "The file content does not match its declared type. Upload a valid image.")
    try:
        # Seconds of CPU for a large photo: off the event loop, which serves every other request.
        prepared = await asyncio.to_thread(images.prepare, data)
    except images.ImageRefused as err:
        raise HTTPException(400, str(err)) from None
    from app.framework.storage import ensure_room
    # Storage quota (ADR-006 D3), like every other upload route; the widths count too.
    await ensure_room(db, len(data) + sum(len(w.data) for w in prepared.widths))
    try:
        url = await files.store(db, data, kind=KIND, filename=file.filename,
                                content_type=content_type, owner_id=None, replace=False)
        await db.flush()
        row = (await db.execute(select(WorkspaceFile).where(WorkspaceFile.url == url))).scalar_one()
        stem = os.path.splitext((file.filename or "photo").replace("\\", "/").split("/")[-1])[0][:200] or "photo"
        widths = []
        for w in prepared.widths:
            ext = ".avif" if w.content_type == "image/avif" else ".webp"
            width_url = await files.store(db, w.data, kind=WIDTH_KIND, filename=f"{stem}-{w.width}w{ext}",
                                          content_type=w.content_type, owner_id=str(row.id), replace=False)
            widths.append({"w": w.width, "h": w.height, "type": w.content_type, "url": width_url, "size": len(w.data)})
    except HTTPException as exc:
        if exc.status_code == 503:
            # The shared files service raises an Arabic 503 for ERP callers; the
            # studio surface reports the same honest state in English.
            raise HTTPException(503, "File storage is not configured on this server. Contact support.") from exc
        raise
    media = SiteMedia(file_id=row.id, url=url, width=prepared.width, height=prepared.height, widths=widths)
    db.add(media)
    await db.commit()
    return _row(row, media)


class FocalIn(BaseModel):
    focal: list[float] = Field(min_length=2, max_length=2)


@media_router.patch("/{file_id}")
async def set_focal(file_id: uuid.UUID, body: FocalIn, db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_perm("site.design"))):
    """The photo's focal point: where a crop keeps it, in every use that does not set its own."""
    if not all(0 <= v <= 1 for v in body.focal):
        raise HTTPException(422, "The focal point is two numbers from 0 to 1 (across, down).")
    row, media = await _media_file(db, file_id)
    if media is None:
        raise HTTPException(409, "This image was uploaded before photos had sizes. Upload it again to set its focal point.")
    media.focal_x, media.focal_y = body.focal
    await db.commit()
    return _row(row, media)


@media_router.delete("/{file_id}", status_code=204)
async def delete_media(file_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm("site.design"))):
    tid = current_tenant_id.get()
    row, _ = await _media_file(db, file_id)
    if await _in_use(db, tid, row.url):
        raise HTTPException(409, "This image is still used by a page or the site design. Remove that use first.")
    await files.remove(db, kind=WIDTH_KIND, owner_id=str(row.id))
    await files.remove(db, url=row.url)
    await db.commit()


async def _in_use(db: AsyncSession, tenant_id, url: str) -> bool:
    """True when anything durable of the workspace still names the URL: a page's draft or
    published tree (every block kind and language variant) or the site settings document (logo,
    theme, chrome), as `site_media_refs` lists them (written by the database at every save,
    v172). A deleted image must never leave a published page or the site chrome rendering a dead
    frame."""
    used = select(SiteMediaRef.id).where(SiteMediaRef.tenant_id == tenant_id, SiteMediaRef.url == url).limit(1)
    return (await db.execute(used)).first() is not None
