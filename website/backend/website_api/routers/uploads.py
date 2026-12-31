"""Public file serving for visitor pages: referenced public assets only.

The system API mounts the whole upload dir for its authenticated app. The
public host must never do that: business documents (purchase-order invoices)
share the same disk layout, and a blanket StaticFiles mount would expose them
to anonymous visitors who guess or learn a path.

Kind alone is not proof of public intent either: a workspace can hold a logo
it never published or a product image no listing consents to show. So this
route serves a file only when ALL of these hold:

1. the path is a well-formed tenant/kind/file triple;
2. a workspace_files row records the exact URL with a public site-asset kind
   (logo, logo_icon, cover, site_image, product_image, record_photo);
3. the asset is referenced by the workspace's CURRENT public surface:
   - logo / logo_icon / cover: an enabled site_activation theme contains the
     URL on this deployment's configured host;
   - site_image: the published tree of a page with an enabled activation on
     this host contains the URL (drafts and settings do not publish it), or, while such a
     page is built from sections (ADR-021), the published site document (its logo) or a
     published group (header, footer…) does: every one of those pages draws them;
   - a width of a photo (site_image_width, product_image_width, logo_width;
     platform/site/photos.py): whatever the rule says of the photo it was made
     from, read at the same time;
   - product_image: the inventory storefront's own exposure rules would show
     it right now - a v1+ display consent with show_image for the owning
     product, the product selected for website publication and active, and
     its stored image_url matching exactly; its extra photos, while its page
     shows them; a category's own photo, while the site shows the category;
   - record_photo: a page of an active module has it, and a visitor can open that page now
     (framework/public_pages.py, `photo_shown`).

Everything else - wrong shape, non-public kind, unrecorded URL, unreferenced
asset, missing file - gets the one generic 404: no existence oracle.

The lookups run under the request-local bypass because no tenant is bound
for anonymous requests; the bypass is cleared before any other work.
"""
from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.base import get_db
from app.framework import files

router = APIRouter()

# Kinds a public page is allowed to reference (see framework/files.py and
# platform/site/media.py), each still subject to the reference rule.
PUBLIC_KINDS = ("logo", "logo_icon", "cover", "site_image", "product_image", "record_photo")
# The widths of those photos: each answers for the photo it was made from.
WIDTH_KINDS = {kind + files.WIDTH_SUFFIX: kind for kind in files.PHOTO_KINDS}

# A product's extra photo sits one folder deeper, under its product (inventory services/catalog.image_owner).
_PATH = re.compile(r"^t/[0-9a-fA-F-]{36}/[a-z_]{1,32}/(?:[0-9a-fA-F-]{36}/)?[A-Za-z0-9_.-]{1,120}$")


def _not_found() -> HTTPException:
    return HTTPException(404, "Not found")


async def _site_asset_referenced(db: AsyncSession, tid: str, host: str, url: str) -> bool:
    row = (
        await db.execute(
            text(
                "SELECT 1 FROM site_activation"
                " WHERE tenant_id = :t AND host = :h AND enabled IS TRUE"
                " AND strpos(theme::text, :u) > 0 LIMIT 1"
            ),
            {"t": tid, "h": host, "u": url},
        )
    ).first()
    return row is not None


async def _site_image_referenced(db: AsyncSession, tid: str, host: str, url: str) -> bool:
    row = (
        await db.execute(
            text(
                "SELECT 1 FROM site_pages p"
                " JOIN site_activation a ON a.tenant_id = p.tenant_id AND a.host = :h AND a.enabled IS TRUE"
                " JOIN site_pages o ON o.tenant_id = p.tenant_id AND o.kind = 'page' AND o.slug = a.page_path"
                " WHERE p.tenant_id = :t AND strpos(p.published_tree::text, :u) > 0"
                "  AND (p.id = o.id OR (p.kind IN ('site', 'group') AND o.published_tree->>'schema' = '2')) LIMIT 1"
            ),
            {"t": tid, "h": host, "u": url},
        )
    ).first()
    if row is not None:
        return True
    # Theme chrome (header logo, footer art) publishes into the activation snapshot,
    # not into a page tree; the same public-exposure rule applies there.
    theme_row = (
        await db.execute(
            text(
                "SELECT 1 FROM site_activation"
                " WHERE tenant_id = :t AND host = :h AND enabled IS TRUE"
                " AND strpos(theme::text, :u) > 0 LIMIT 1"
            ),
            {"t": tid, "h": host, "u": url},
        )
    ).first()
    return theme_row is not None


async def _product_image_public(db: AsyncSession, tid: str, owner_id: str | None, url: str) -> bool:
    """Mirrors the inventory storefront provider's exposure conditions."""
    owner_id = str(owner_id or "")
    if "/" in owner_id or owner_id.startswith("category-"):
        return await _shop_photo_public(db, tid, owner_id, url)
    try:
        owner = uuid.UUID(owner_id)
    except (ValueError, TypeError):
        return False
    from app.activities.general.modules.inventory.models.product import Product
    from app.activities.general.modules.inventory.storefront import cards, provider
    from app.framework.activation import get_active_modules
    from app.framework.storefront_runtime import SourceContext
    from app.platform.settings.models import StoreSetting
    from sqlalchemy import select

    ctx = SourceContext(uuid.UUID(tid), "en", frozenset(await get_active_modules(db)), audience="public")
    consent = await cards.display_consent(db, ctx)
    if consent is None or not consent["show_image"] or owner not in consent["products"]:
        return False
    raw = await db.scalar(
        select(StoreSetting.value).where(
            StoreSetting.tenant_id == uuid.UUID(tid), StoreSetting.key == provider.SETTING_KEY
        )
    )
    if owner not in provider.publication_ids(raw)["products"]:
        return False
    image_url = await db.scalar(
        select(Product.image_url).where(
            Product.tenant_id == uuid.UUID(tid), Product.id == owner, Product.is_active.is_(True)
        )
    )
    return image_url == url


async def _shop_photo_public(db: AsyncSession, tid: str, owner_id: str, url: str) -> bool:
    """A product's extra photo or a category's own: asked of the reader that puts it on the page."""
    from app.activities.general.modules.inventory.storefront import catalog, rows
    from app.framework.activation import get_active_modules
    from app.framework.storefront_runtime import SourceContext, SourceUnavailable
    from app.platform.tenancy.context import current_tenant_id

    tenant = uuid.UUID(tid)
    bound = current_tenant_id.set(tenant)
    try:
        ctx = SourceContext(tenant, "en", frozenset(await get_active_modules(db)), audience="public")
        shown = catalog.extra_photo_shown if "/" in owner_id else rows.category_photo_shown
        return await shown(db, ctx, owner_id, url)
    except SourceUnavailable:
        return False
    finally:
        current_tenant_id.reset(bound)


async def _record_photo_public(db: AsyncSession, tid: str, host: str, url: str) -> bool:
    """A photo of a module's own page: asked of the modules this workspace has on, while its site is live."""
    from app.framework import public_pages
    from app.framework.activation import get_active_modules
    from app.framework.storefront_runtime import SourceContext, SourceUnavailable
    from app.platform.tenancy.context import bind_tenant, unbind_tenant

    if (await db.execute(text("SELECT 1 FROM site_activation WHERE tenant_id = :t AND host = :h AND enabled IS TRUE LIMIT 1"),
                         {"t": tid, "h": host})).first() is None:
        return False
    # A module's reader runs as on its page: in its workspace, never under the bypass.
    await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))
    await bind_tenant(db, uuid.UUID(tid))
    try:
        on = frozenset(await get_active_modules(db))
        ctx = SourceContext(uuid.UUID(tid), "ar", on, audience="public")
        for pages in public_pages.pages(on):
            if pages.photo_shown is not None and await pages.photo_shown(db, ctx, url):
                return True
        return False
    except SourceUnavailable:
        return False
    finally:
        await unbind_tenant(db)


async def _public_host_for(db: AsyncSession, tid: str) -> str:
    """The public host this workspace's storefront uses on this deployment.

    A literal PUBLIC_SITE_HOST is that host for every workspace; a per-workspace
    pattern fills its {slug} slot with this tenant's own slug.
    """
    from .public_pages import _host_pattern
    value = (settings.PUBLIC_SITE_HOST or "").strip().lower()
    pattern = _host_pattern()
    if pattern is None:
        return value
    slug = (await db.execute(
        text("SELECT slug FROM tenants WHERE id = :t"), {"t": tid}
    )).scalar()
    slug = (slug or "").strip().lower()
    if not slug:
        return ""
    before, after = pattern
    return f"{before}{slug}{after}"


async def _referenced_publicly(db: AsyncSession, tid: str, kind: str, owner_id: str | None, url: str) -> bool:
    host = await _public_host_for(db, tid)
    if not host:
        return False
    if kind in ("logo", "logo_icon", "cover"):
        return await _site_asset_referenced(db, tid, host, url)
    if kind == "site_image":
        return await _site_image_referenced(db, tid, host, url)
    if kind == "product_image":
        return await _product_image_public(db, tid, owner_id, url)
    if kind == "record_photo":
        return await _record_photo_public(db, tid, host, url)
    return False


async def _photo_of(db: AsyncSession, tid: str, kind: str, photo_id: str | None):
    """(url, owner_id) of the photo a width was made from, in the same workspace; None when gone."""
    try:
        photo = uuid.UUID(str(photo_id or ""))
    except ValueError:
        return None
    return (await db.execute(
        text("SELECT url, owner_id FROM workspace_files WHERE tenant_id = :t AND id = :id AND kind = :kind"),
        {"t": tid, "id": photo, "kind": kind})).first()


@router.get("/uploads/{path:path}")
async def public_upload(path: str, db: AsyncSession = Depends(get_db)):
    if not _PATH.fullmatch(path) or ".." in path:
        raise _not_found()
    tid, kind = path.split("/")[1], path.split("/")[2]
    if kind not in PUBLIC_KINDS and kind not in WIDTH_KINDS:
        raise _not_found()
    url = f"/uploads/{path}"
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    try:
        row = (
            await db.execute(
                text("SELECT owner_id FROM workspace_files"
                     " WHERE tenant_id = CAST(:tid AS uuid) AND url = :url AND kind = :kind LIMIT 1"),
                {"tid": tid, "url": url, "kind": kind},
            )
        ).first()
        asked, owner = url, row[0] if row else None
        if row is not None and kind in WIDTH_KINDS:
            row = await _photo_of(db, tid, WIDTH_KINDS[kind], owner)
            kind, asked, owner = WIDTH_KINDS[kind], *(row or (None, None))
        referenced = row is not None and await _referenced_publicly(db, tid, kind, owner, asked)
    finally:
        await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))
    if not referenced:
        raise _not_found()
    # Referenced public asset: still revalidate every request (private, no-cache) so unpublish,
    # delete or reference-removal stops every reader on their next view - a long private
    # lifetime would let a reader's own browser keep serving the bytes without re-running the
    # reference gate above (framework.files cache-policy note).
    res = await files.serve_file(db, url, None, cache=files.CACHE_REVALIDATE)  # content type from the metadata row on the db backend
    if res is None:
        raise _not_found()
    return res
