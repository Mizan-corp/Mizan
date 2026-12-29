"""Which pages of a site made of sections a visitor may open, and at which address (ADR-021 D7; PLAN M1-31).

«انشر» makes every published page public, and is the owner's approval of the business data his published documents
read. A page he hid stays hidden through every publish until he shows it again; one he hid before it was ever published
too. Rows are `site_activation`'s, keyed by this deployment's host for the shop, its name and the page's address.
"""
from __future__ import annotations

import json
import uuid

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.site import service
from app.platform.site.documents import is_schema2
from app.platform.site.models import SitePage
from app.platform.tenancy.context import bound_tenant_id


async def _site(db: AsyncSession) -> dict[str, str] | None:
    """The key of this shop's rows, or None when it has no address of its own yet."""
    try:
        slug = await service._site_slug(db)
    except HTTPException:
        return None
    host = service._public_host_for(slug)
    return {"t": str(bound_tenant_id()), "h": host, "s": slug} if host else None


async def shown(db: AsyncSession) -> dict[str, bool]:
    """Page address -> whether visitors may open it; a page that was never published or hidden isn't in it."""
    site = await _site(db)
    if site is None:
        return {}
    return {r.page_path: r.enabled for r in (await db.execute(text(
        "SELECT page_path, enabled FROM site_activation WHERE tenant_id = CAST(:t AS uuid) AND host = :h AND slug = :s"), site)).all()}


async def first_shown(db: AsyncSession, rows: list[SitePage], changed: list[SitePage]) -> list[SitePage]:
    """Of the site's documents, the pages visitors could open for the first time once `changed` are published."""
    if await _site(db) is None:
        return []
    known = await shown(db)
    return [p for p in rows if p.kind == "page" and p.slug not in known
            and is_schema2(p.draft_tree if p in changed else p.published_tree if p.status == "published" else None)]


def sources(documents) -> list[str]:
    """The records these documents read: `inventory.products`, …"""
    return sorted({str(binding["source"]) for doc in documents if is_schema2(doc) for section in doc.get("sections") or []
                   for binding in (section.get("data") or {}).values() if isinstance(binding, dict) and binding.get("source")})


async def make_public(db: AsyncSession, user_id: uuid.UUID | None) -> None:
    """After a publish, in its transaction: every published page of the site is public, except those the owner hid."""
    from sqlalchemy import select

    site = await _site(db)
    if site is None:
        return
    rows = (await db.execute(select(SitePage).where(SitePage.status == "published"))).scalars().all()
    pages = [p for p in rows if p.kind == "page" and is_schema2(p.published_tree)]
    await _allow(db, site, [p.slug for p in pages], sources(p.published_tree for p in rows), user_id, show=False)


async def _allow(db: AsyncSession, site: dict, paths: list[str], reads: list[str], user_id: uuid.UUID | None, *, show: bool) -> None:
    if not paths:
        return
    theme = json.dumps(await service.resolved_settings(db), ensure_ascii=False)
    await db.execute(text(
        "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme,"
        " audience_policy_version, approved_sources, activated_by, created_at, updated_at)"
        " SELECT CAST(:t AS uuid), :h, :s, path, true, true, CAST(:theme AS jsonb), :policy, CAST(:reads AS jsonb), :uid, now(), now()"
        " FROM unnest(CAST(:paths AS text[])) AS path"
        " ON CONFLICT (host, slug, page_path) DO UPDATE SET enabled = site_activation.enabled OR :show, allow_connected_data = true,"
        " audience_policy_version = :policy, approved_sources = CAST(:reads AS jsonb), activated_by = :uid, updated_at = now()"
    ), {**site, "paths": paths, "theme": theme, "policy": service.AUDIENCE_POLICY_CONNECTED, "reads": json.dumps(reads),
        "uid": user_id, "show": show})


async def _sections_page(db: AsyncSession, page_id: uuid.UUID) -> SitePage:
    page = await service.get_page(db, page_id, locked=True)
    if page.kind != "page" or not is_schema2(page.draft_tree or page.published_tree):
        raise HTTPException(409, "ده بينفع لصفحات الموقع اللي بالأقسام بس")
    return page


async def set_hidden(db: AsyncSession, page_id: uuid.UUID, hidden: bool, user_id: uuid.UUID | None = None) -> bool:
    page = await _sections_page(db, page_id)
    site = await _site(db)
    if site is None:
        raise HTTPException(409, "موقعك لسه مالوش عنوان")
    if hidden and page.is_home:
        raise HTTPException(409, "الصفحة الرئيسية لازم تفضل ظاهرة. اختار صفحة رئيسية تانية الأول.")
    if hidden:
        await db.execute(text(
            "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, activated_by, created_at, updated_at)"
            " VALUES (CAST(:t AS uuid), :h, :s, :p, false, :uid, now(), now())"
            " ON CONFLICT (host, slug, page_path) DO UPDATE SET enabled = false, activated_by = :uid, updated_at = now()"
        ), {**site, "p": page.slug, "uid": user_id})
    elif page.published_tree is None:  # the next publish shows it, like any new page
        await db.execute(text("DELETE FROM site_activation WHERE tenant_id = CAST(:t AS uuid) AND host = :h AND slug = :s AND page_path = :p"),
                         {**site, "p": page.slug})
    else:
        await _allow(db, site, [page.slug], sources([page.published_tree]), user_id, show=True)
    await db.commit()
    return hidden


async def set_address(db: AsyncSession, page_id: uuid.UUID, address: str) -> str:
    """Another address for a page nobody has the old one of: once published it is in messages and in Google."""
    page = await _sections_page(db, page_id)
    if page.published_tree is not None:
        raise HTTPException(409, "الصفحة اتنشرت قبل كده، ولينكها ممكن يكون عند ناس، فعنوانها بيفضل زي ما هو")
    was, page.slug = page.slug, service.check_slug(address)
    site = await _site(db)
    try:
        await db.flush()
        if site is not None:
            await db.execute(text("UPDATE site_activation SET page_path = :new, updated_at = now()"
                                  " WHERE tenant_id = CAST(:t AS uuid) AND host = :h AND slug = :s AND page_path = :was"),
                             {**site, "new": page.slug, "was": was})
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "في صفحة تانية بالعنوان ده") from None
    return address
