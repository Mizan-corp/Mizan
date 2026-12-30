"""Workspace branding: the canonical workspace logo.

The logo belongs to the workspace (StoreSetting "logo_url"), not to any one
surface: the ERP settings page, the website onboarding wizard and sites that
follow the workspace all read the same value.
"""
from __future__ import annotations

import io
import logging

from fastapi import HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework import files
from app.framework.settings import Refused
from app.framework.storage import ensure_room

# The sign-in page's looks, as `login_look` keeps the one the owner chose; the first is every shop's until then.
SIGN_IN_LOOKS = ("people", "big_name", "card")

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
MAX_UPLOAD_SIZE = 5 * 1024 * 1024  # 5 MB


async def upsert_setting(db: AsyncSession, key: str, value) -> None:
    from app.platform.settings.models import StoreSetting
    row = (await db.execute(select(StoreSetting).where(StoreSetting.key == key))).scalar_one_or_none()
    if row:
        row.value = value
    else:
        db.add(StoreSetting(key=key, value=value))


async def get_workspace_logo(db: AsyncSession) -> str:
    from app.platform.settings.models import StoreSetting
    row = (await db.execute(select(StoreSetting).where(StoreSetting.key == "logo_url"))).scalar_one_or_none()
    return row.value if row and isinstance(row.value, str) else ""


async def _opened(db: AsyncSession, key: str, contents: bytes):
    """The picture given for `key`, once there is room for it (ADR-006 D3); Refused when it isn't one."""
    from PIL import Image

    await ensure_room(db, len(contents))
    try:
        Image.open(io.BytesIO(contents)).verify()
        img = Image.open(io.BytesIO(contents))
        img.load()
        return img
    except Exception:
        raise Refused({key: ("الملف ده مش صورة سليمة. جرّب صورة تانية.", "This file isn't a valid picture. Try another one.")}) from None


async def store_cover(db: AsyncSession, contents: bytes, content_type: str) -> str:
    """Store the picture behind the sign-in page's card, and return its address, which the caller writes."""
    await _opened(db, "login_cover_url", contents)
    return await files.store(db, contents, kind="cover", filename=f"cover.{content_type.partition('/')[2]}", content_type=content_type)


async def store_logo(db: AsyncSession, contents: bytes, content_type: str) -> str:
    """Store the workspace's logo and square PWA icons made from it (#114), and return its address, which
    the caller writes. A storage outage is a 503 and nothing is kept, so the same save can be tried again."""
    from PIL import Image

    from app.platform.site.photos import widths_for_upload

    img = await _opened(db, "logo_url", contents)
    filename = f"logo.{content_type.partition('/')[2]}"
    url = await files.store(db, contents, kind="logo", filename=filename, content_type=content_type)
    await widths_for_upload(db, url, contents, filename)  # a site can show this logo
    try:
        w, h = img.size
        side = min(w, h)
        square = img.crop(((w - side) // 2, (h - side) // 2, (w - side) // 2 + side, (h - side) // 2 + side))
        for size in (192, 512):
            buf = io.BytesIO()
            square.resize((size, size), Image.LANCZOS).save(buf, "PNG")
            await upsert_setting(db, f"logo_icon_{size}", await files.store(
                db, buf.getvalue(), kind="logo_icon", owner_id=str(size), filename="icon.png", content_type="image/png"))
    except Exception:
        logger.warning("could not make PWA icons from the logo", exc_info=True)
    return url


async def store_workspace_logo(db: AsyncSession, file: UploadFile) -> dict:
    """The logo uploaded on its own, right after signup (the website's wizard): checked, stored and saved.
    When storage is out it is a 503 and nothing is saved, so the wizard can send the same file again."""
    if (file.content_type or "").lower() not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(400, "Unsupported file type. Allowed types: JPEG, PNG, GIF, WebP.")
    contents = await file.read()
    if not contents:
        raise HTTPException(400, "The file is empty.")
    if len(contents) > MAX_UPLOAD_SIZE:
        raise HTTPException(400, "The file is larger than 5 MB.")
    try:
        url = await store_logo(db, contents, file.content_type.lower())
    except Refused:
        raise HTTPException(400, "The file is not a valid image.") from None
    except HTTPException as exc:
        if exc.status_code == 503:
            raise HTTPException(503, "File storage is not configured on this server. Contact support.") from exc
        raise
    await upsert_setting(db, "logo_url", url)
    await db.commit()
    try:
        from app.platform.site.service import refresh_activation_themes
        await refresh_activation_themes(db)  # the sites that follow the workspace
    except Exception:
        logger.warning("could not refresh site activation themes after logo change", exc_info=True)
    return {"logo_url": url}
