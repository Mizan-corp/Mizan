"""The widths of the photos a site shows, whichever screen uploaded them (after PLAN M1-08a).

`images.prepare()` makes a photo's widths; this stores them and offers them to a page:

- `store_widths`: the one place that writes them, for the Studio's library (`media.py`), the ERP's
  product photos and logo (`widths_for_upload`) and the backfill (`photo_backfill.py`). Each width is
  a workspace file of kind `<kind>_width` owned by the original's id, so the quota counts it and
  `files.remove` deletes it with the original; `site_media` keeps the photo's size and the list.
- `srcsets` and `photo_html`: what a page offers. A copy that isn't smaller than the original is
  never offered: at its full width the original itself is.
"""
from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Mapping
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import select

from app.framework import files
from app.framework.files import WorkspaceFile
from app.platform.site import images
from app.platform.site.models import SiteMedia

log = logging.getLogger(__name__)

# The kinds of file a site draws at different sizes: the Studio's library, product photos, the logo.
KINDS = ("site_image", "product_image", "logo")
TYPES = ("image/jpeg", "image/png", "image/gif", "image/webp")


def width_kind(kind: str) -> str:
    return kind + files.WIDTH_SUFFIX


def useful(prepared: images.Prepared, size: int) -> list[images.Width]:
    """The copies worth storing: those smaller than the original's `size` bytes."""
    return [w for w in prepared.widths if len(w.data) < size]


async def store_widths(db, row: WorkspaceFile, prepared: images.Prepared, widths, name: str | None) -> SiteMedia:
    """Store `widths` as files owned by `row` and record the photo in `site_media`. The caller
    commits; when storing fails half-way the files already written are deleted again."""
    stem = os.path.splitext((name or "photo").replace("\\", "/").split("/")[-1])[0][:200] or "photo"
    stored = []
    try:
        for w in widths:
            ext = ".avif" if w.content_type == "image/avif" else ".webp"
            url = await files.store(db, w.data, kind=width_kind(row.kind), filename=f"{stem}-{w.width}w{ext}",
                                    content_type=w.content_type, owner_id=str(row.id), replace=False)
            stored.append({"w": w.width, "h": w.height, "type": w.content_type, "url": url, "size": len(w.data)})
        media = SiteMedia(file_id=row.id, url=row.url, width=prepared.width, height=prepared.height, widths=stored)
        db.add(media)
        await db.flush()
    except Exception:
        await files.discard([w["url"] for w in stored])
        raise
    return media


async def widths_for_upload(db, url: str, data: bytes, name: str | None) -> None:
    """The widths of a photo an ERP screen just stored at `url`, in the caller's transaction. The
    upload stands without them: a file that isn't a readable photo, a full storage quota or a
    storage error leaves the photo as it was sent, and the backfill can make them later."""
    from app.framework.storage import ensure_room

    try:
        prepared = await asyncio.to_thread(images.prepare, data)
    except images.ImageRefused as err:
        log.info("no widths for %s: %s", url, err)
        return
    widths = useful(prepared, len(data))
    try:
        await ensure_room(db, len(data) + sum(len(w.data) for w in widths))
        await db.flush()  # the original's record, outside the savepoint: it stays whatever happens below
        async with db.begin_nested():
            row = (await db.execute(select(WorkspaceFile).where(WorkspaceFile.url == url))).scalar_one()
            await store_widths(db, row, prepared, widths, name)
    except HTTPException as err:
        log.warning("no widths for %s: %s", url, err.detail)
    except Exception:
        log.warning("could not store the widths of %s", url, exc_info=True)


# ---- What a page offers -------------------------------------------------------------------------


def srcsets(facts: Mapping, src: str | None = None) -> tuple[str, str]:
    """(webp, avif): the `srcset` of each type a page offers for a photo, "" for none. `facts` is
    `media_facts`' entry. With the original's `size` known, only copies smaller than it are listed;
    the original (`src`) stands in the first list where its own width has no smaller copy, and the
    AVIF list is offered only when it reaches as wide, so no browser is left with a smaller photo
    than the page needs."""
    size = facts.get("size") if isinstance(facts.get("size"), int) else None
    width = facts.get("width") if isinstance(facts.get("width"), int) else 0
    top = min(width, images.WIDTHS[-1])
    out = {}
    for content_type in ("image/webp", "image/avif"):
        out[content_type] = {w["w"]: w["url"] for w in facts.get("widths") or ()
                             if isinstance(w, dict) and w.get("type") == content_type
                             and isinstance(w.get("url"), str) and isinstance(w.get("w"), int)
                             and (size is None or not isinstance(w.get("size"), int) or w["size"] < size)}
    webp, avif = out["image/webp"], out["image/avif"]
    if size is not None:
        if webp and src and top == width and top not in webp:
            webp[top] = src
        if top not in avif:
            avif = {}
    return tuple(", ".join(f"{quote(url, safe='/:._-~')} {w}w" for w, url in sorted(found.items()))
                 for found in (webp, avif))


# The <picture> adds no box, and neither does its <source>: with `display:contents` alone the source
# is an item of the grid or flex box around it, an empty first row that pushes the photo down.
PICTURE_CSS = ".mz-picture{display:contents}.mz-picture>source{display:none}"


def contained(sizes: str, facts: Mapping, narrowest: float = 0.0) -> str:
    """`sizes` of a square box as wide as the photo is drawn inside it (`object-fit: contain`): a
    portrait photo fills the height, so it is narrower than the box, down to `narrowest` of it."""
    ratio = max(facts["width"] / facts["height"], narrowest)
    if ratio >= 1:
        return sizes
    parts = []
    for part in sizes.split(", "):
        condition, _, length = part.rpartition(") ") if part.startswith("(") else ("", "", part)
        parts.append((condition + ") " if condition else "") + f"calc({length} * {ratio:.3f})")
    return ", ".join(parts)


def photo_html(src: str, facts: Mapping | None, *, sizes: str, before: str = "", alt: str = "", box: str = "",
               after: str = "") -> str:
    """A photo as an `<img>`: `before`, `src`, `alt`, its size, `after`; the strings are attributes
    (or values) the caller has escaped. A photo the pipeline knows (`facts`) gets its widths and its
    own `width` and `height`; one it doesn't keeps `box`, the attributes it always had."""
    head = f'<img{before} src="{src}" alt="{alt}"'
    if not facts or not isinstance(facts.get("width"), int) or not isinstance(facts.get("height"), int):
        return f"{head}{box}{after}>"
    webp, avif = srcsets(facts, src)
    offered = f' srcset="{webp}" sizes="{sizes}"' if webp else ""
    img = f'{head}{offered} width="{facts["width"]}" height="{facts["height"]}"{after}>'
    if not avif:
        return img
    return (f'<picture class="mz-picture"><source type="image/avif" srcset="{avif}" sizes="{sizes}">'
            f'{img}</picture>')
