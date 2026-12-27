"""The site's side of framework/tracking.py: where its visitors look a record up by its code."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.site import service
from app.platform.site.addresses import Addresses
from app.platform.tenancy.context import bound_tenant_id

BLOCK_TYPE = "maintenance_track"  # the block visitors look a code up in (website: public_track.py)


def has_block(node) -> bool:
    """Whether a page's tree holds the block."""
    return isinstance(node, dict) and (node.get("type") == BLOCK_TYPE or any(map(has_block, node.get("children") or [])))


async def page_url(db: AsyncSession, lang: str) -> str | None:
    """The live tracking page's address in `lang` (the page's first language when it hasn't that one),
    or None: no site here, or no such page a visitor can open now."""
    try:
        slug = await service._site_slug(db)
    except HTTPException:
        return None
    host = service._public_host_for(slug)
    if not host:
        return None
    # What the visitor's lookup accepts: a page its activation row opens, by its published tree.
    rows = (await db.execute(text(
        "SELECT p.slug, p.published_tree, COALESCE(p.published_titles, p.titles) AS titles FROM site_pages p JOIN site_activation a"
        " ON a.tenant_id = p.tenant_id AND a.page_path = p.slug AND a.host = :host AND a.slug = :slug AND a.enabled IS TRUE"
        " WHERE p.tenant_id = :tid AND p.status = 'published' AND p.published_tree::text LIKE :block ORDER BY p.slug"
    ), {"host": host, "slug": slug, "tid": bound_tenant_id(), "block": f'%"{BLOCK_TYPE}"%'})).all()
    page = next((r for r in rows if has_block(r.published_tree)), None)
    if page is None:
        return None
    # A page speaks the languages of its titles, Arabic first (website: _page_language).
    spoken = sorted(page.titles or {}, key=lambda code: code != "ar") or ["ar"]
    address = Addresses(slug, default=spoken[0], prefixed=service._public_host_pattern() is not None)
    return f"https://{host}{address.page('/' + page.slug, lang if lang in spoken else None)}"


PAGE = page_url
