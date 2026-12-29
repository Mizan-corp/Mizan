"""«جرّب الشكل الجديد» from the ERP's website screen: whether this shop can, and the link that opens it (tryout.py)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.tenancy.context import bound_tenant_id

from . import passes, service, tryout

tryout_router = APIRouter(prefix="/site/try-out", tags=["Site pages"], dependencies=[Depends(require_perm("site.design"))])


class TryOutOut(BaseModel):
    offered: bool  # the shop's site is open to visitors and isn't built from sections yet


class TryOutLinkOut(BaseModel):
    url: str
    minutes: int  # how long the link opens for; the browser that opened it keeps the try-out longer


async def _live_home(db: AsyncSession) -> tuple[str, str] | None:
    """(the public host, the site's slug) of a site that is live with a home page from before sections."""
    slug = await service._tenant_site_slug(db)
    host = service._public_host_for(slug)
    if not host:
        return None
    slug = await service._site_slug(db)
    found = await db.scalar(text(
        "SELECT 1 FROM site_pages p JOIN site_activation a ON a.tenant_id = p.tenant_id AND a.page_path = p.slug"
        " WHERE p.tenant_id = :t AND p.is_home AND p.status = 'published' AND p.published_tree IS NOT NULL"
        " AND COALESCE(p.published_tree->>'schema', '') <> '2' AND a.host = :h AND a.slug = :s AND a.enabled IS TRUE"
    ), {"t": bound_tenant_id(), "h": host, "s": slug})
    return (host, slug) if found else None


@tryout_router.get("", response_model=TryOutOut)
async def get_try_out(db: AsyncSession = Depends(get_db)):
    return {"offered": await _live_home(db) is not None}


@tryout_router.post("", response_model=TryOutLinkOut)
async def open_try_out(db: AsyncSession = Depends(get_db)):
    """A link to the shop's own address, for this person alone. Nothing is written: no page, no setting."""
    home = await _live_home(db)
    if home is None:
        raise HTTPException(409, "التجربة بتفتح لما يكون موقعك ظاهر للناس وله صفحة رئيسية")
    host, slug = home
    value = passes.issue(tryout.LINK, bound_tenant_id(), tryout.LINK_SECONDS)
    return {"url": service.public_address(host, slug, f"/_try/{value}"), "minutes": tryout.LINK_SECONDS // 60}
