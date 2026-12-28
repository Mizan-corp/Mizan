"""Workspace branding: the canonical workspace logo.

The logo belongs to the workspace (StoreSetting "logo_url"), not to any one
surface: the ERP settings page, the website onboarding wizard and sites that
follow the workspace all read the same value.
"""
from __future__ import annotations

import io
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework import files
from app.framework.settings import Refused
from app.framework.storage import ensure_room

logger = logging.getLogger(__name__)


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


async def store_logo(db: AsyncSession, contents: bytes, content_type: str) -> str:
    """Store the workspace's logo and square PWA icons made from it (#114), and return its address, which
    the caller writes. A storage outage is a 503 and nothing is kept, so the same save can be tried again."""
    from PIL import Image

    from app.platform.site.photos import widths_for_upload

    await ensure_room(db, len(contents))  # storage quota (ADR-006 D3)
    try:
        Image.open(io.BytesIO(contents)).verify()
        img = Image.open(io.BytesIO(contents))
        img.load()
    except Exception:
        raise Refused({"logo_url": ("الملف ده مش صورة سليمة. جرّب صورة تانية.", "This file isn't a valid picture. Try another one.")}) from None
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
