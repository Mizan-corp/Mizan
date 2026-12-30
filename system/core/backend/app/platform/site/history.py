"""A document's older versions (ADR-021 D18, PLAN M1-34): each one that was published, and the drafts kept while it was being
edited. The editor lists them, draws one in the preview (preview.py) and puts one back as an ordinary edit of the draft, so
visitors get it only at the next «انشر». Versions from before the site was made of sections are not listed: it can't draw them."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bound_tenant_id

from . import service
from .documents import SCHEMA, is_schema2
from .models import SitePage
from .versions import restored

history_router = APIRouter(prefix="/site", tags=["Site pages"], dependencies=[Depends(require_perm("site.design"))])


class Version(BaseModel):
    id: uuid.UUID
    kind: Literal["published", "draft"]
    at: datetime  # when it was published, or until when the draft was like this
    by: str | None
    live: bool  # what visitors get now


class History(BaseModel):
    items: list[Version]


class VersionDocument(BaseModel):
    tree: dict


class Discarded(BaseModel):
    documents: list[uuid.UUID]


@history_router.get("/pages/{page_id}/history", response_model=History)
async def history(page_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    page = await service.get_page(db, page_id)
    rows = (await db.execute(text(
        "SELECT v.id, v.kind, v.created_at, u.full_name, v.kind = 'published' AND v.tree = p.published_tree AS live FROM ("
        " SELECT id, 'published' AS kind, created_at, created_by, tree FROM site_page_revisions WHERE tenant_id = :t AND page_id = :p"
        " UNION ALL"
        " SELECT id, 'draft', created_at, created_by, tree FROM site_page_draft_snapshots WHERE tenant_id = :t AND page_id = :p"
        ") v JOIN site_pages p ON p.tenant_id = :t AND p.id = :p LEFT JOIN users u ON u.tenant_id = :t AND u.id = v.created_by"
        " WHERE v.tree->>'schema' = :schema ORDER BY v.created_at DESC, v.kind"
    ), {"t": bound_tenant_id(), "p": page.id, "schema": str(SCHEMA)})).all()
    items, live = [], False
    for r in rows:  # published twice with nothing changed since: the newest of them is the live one
        items.append(Version(id=r.id, kind=r.kind, at=r.created_at, by=r.full_name, live=bool(r.live) and not live))
        live = live or bool(r.live)
    return History(items=items)


async def version_tree(db: AsyncSession, version_id: uuid.UUID) -> tuple[uuid.UUID, dict] | None:
    """(the document it is a version of, the version as it goes back into the draft). The workspace is bound."""
    row = (await db.execute(text(
        "SELECT page_id, tree FROM site_page_revisions WHERE tenant_id = :t AND id = :v"
        " UNION ALL SELECT page_id, tree FROM site_page_draft_snapshots WHERE tenant_id = :t AND id = :v"
    ), {"t": bound_tenant_id(), "v": version_id})).first()
    return (row.page_id, restored(row.tree)) if row is not None and is_schema2(row.tree) else None


@history_router.get("/pages/{page_id}/history/{version_id}", response_model=VersionDocument)
async def read_version(page_id: uuid.UUID, version_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    found = await version_tree(db, version_id)
    if found is None or found[0] != page_id:
        raise HTTPException(404, "النسخة دي مش موجودة")
    return VersionDocument(tree=found[1])


@history_router.post("/pages/{page_id}/history", status_code=204)
async def keep_version(page_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.design"))):
    """Keep the draft as it is now, before an older version takes its place."""
    await service._snapshot_draft(db, await service.get_page(db, page_id, locked=True), user.id)
    await db.commit()


@history_router.post("/drafts/discard", response_model=Discarded)
async def discard_drafts(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.design"))):
    """Every document back to what is published, in one transaction; each draft is kept among its older versions. A page that
    was never published stays as it is: nobody but the owner sees it, and there is nothing to go back to."""
    from app.platform.audit import service as audit

    pages = (await db.execute(select(SitePage).where(SitePage.status != "archived", SitePage.published_tree.is_not(None))
                              .order_by(SitePage.id).with_for_update().execution_options(populate_existing=True))).scalars().all()
    done = []
    for page in pages:
        titles = dict(page.published_titles or page.titles or {})
        if not is_schema2(page.published_tree) or (page.draft_tree in (None, page.published_tree) and (page.titles or {}) == titles):
            continue
        await service._snapshot_draft(db, page, user.id)
        page.draft_tree, page.titles = page.published_tree, titles
        done.append(page.id)
    if done:
        await audit.log(db, "site_publish", "discard_drafts", user.id, getattr(user, "full_name", None),
                        changes={"documents": [str(d) for d in done]})
    await db.commit()
    return Discarded(documents=done)
