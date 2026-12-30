"""Site pages (ADR-015 S2/S3): the studio's page list, drafts, publish and revisions.

Mounted by the framework loader from this module's manifest (kind: platform, like themes).
Every route needs site.design, the site module's permission for pages and publishing; rows are
workspace-scoped by the tenancy layer (TenantScoped + RLS).
"""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.manifest import page_card_language_gaps
from app.platform.auth.models.user import User
from app.platform.site import page_access, service
from app.platform.site.documents import is_schema2
from app.platform.site.records import LeftOutRecords
from app.platform.site.shell import place_of

pages_router = APIRouter(prefix="/site/pages", tags=["Site pages"])
settings_router = APIRouter(prefix="/site/settings", tags=["Site settings"])
site_router = APIRouter(prefix="/site", tags=["Site pages"])


class PageIn(BaseModel):
    # A page has an address; a template or a group (ADR-021 D6) has a name in `template` instead;
    # the site document (D7) has neither, and no titles.
    slug: str | None = Field(default=None, min_length=1, max_length=80)
    titles: dict[str, str] = Field(default_factory=dict)
    tree: dict | None = None
    kind: Literal["page", "template", "group", "site"] = "page"
    template: str | None = Field(default=None, max_length=32)


class TitlesIn(BaseModel):
    titles: dict[str, str]


class HiddenIn(BaseModel):
    hidden: bool


class AddressIn(BaseModel):
    slug: str = Field(min_length=1, max_length=80)


class DraftIn(BaseModel):
    tree: dict
    expected_token: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    titles: dict[str, str] | None = None


def _summary(page) -> dict:
    return {
        "id": str(page.id), "kind": page.kind, "template": page.template, "slug": page.slug,
        "titles": page.titles, "status": page.status,
        "has_draft": page.draft_tree is not None, "published": page.published_tree is not None,
        "is_home": bool(page.is_home),
        # The kind of page an address of the platform's own makes it (`shop`, `cart`, …), else `page`.
        "place": place_of(page.slug),
        "created_at": page.created_at.isoformat() if page.created_at else None,
        "updated_at": page.updated_at.isoformat() if page.updated_at else None,
    }


def _detail(page) -> dict:
    # card_language_gaps: what the studio's publish dialog warns about before the saved draft
    # goes live. Publish copies the draft titles, so they are the languages the page will offer.
    return {**_summary(page), "draft_tree": page.draft_tree, "published_tree": page.published_tree, "edit_token": service.page_token(page),
            "card_language_gaps": [] if is_schema2(page.draft_tree)
            else page_card_language_gaps(page.draft_tree, tuple(page.titles or {}))}


def _draft_snapshot(snapshot) -> dict:
    return {
        "id": str(snapshot.id), "titles": snapshot.titles,
        "created_by": str(snapshot.created_by) if snapshot.created_by else None,
        "created_at": snapshot.created_at.isoformat() if snapshot.created_at else None,
    }


def _revision(rev) -> dict:
    return {
        "id": str(rev.id), "number": rev.number, "titles": rev.titles,
        "created_by": str(rev.created_by) if rev.created_by else None,
        "created_at": rev.created_at.isoformat() if rev.created_at else None,
    }


@pages_router.get("")
async def list_pages(kind: Literal["page", "template", "group", "site"] = "page", db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_perm("site.design"))):
    shown = await page_access.shown(db) if kind == "page" else {}
    return {"items": [{**_summary(p), "hidden": shown.get(p.slug) is False} for p in await service.list_pages(db, kind)]}


@pages_router.post("", status_code=201)
async def create_page(data: PageIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm("site.design"))):
    page = await service.create_page(db, slug=data.slug, titles=data.titles, tree=data.tree,
                                     kind=data.kind, template=data.template)
    return _detail(page)


@pages_router.get("/{page_id}")
async def get_page(page_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                   user: User = Depends(require_perm("site.design"))):
    return _detail(await service.get_page(db, page_id))


@pages_router.put("/{page_id}/draft")
async def save_draft(page_id: uuid.UUID, data: DraftIn, db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_perm("site.design"))):
    """Save and autosave: the draft only (page-engine.md)."""
    return _detail(await service.save_draft(db, page_id, tree=data.tree, titles=data.titles, expected_token=data.expected_token))


@pages_router.post("/{page_id}/publish")
async def publish(page_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                  user: User = Depends(require_perm("site.design"))):
    return _detail(await service.publish(db, page_id, user.id))


class DocumentRef(BaseModel):
    id: str
    kind: str
    template: str | None
    slug: str | None


class NewPage(DocumentRef):
    empty: bool  # no section on it yet


class PublishProblem(BaseModel):
    document: DocumentRef
    path: str
    message: str
    level: str


class PublishCheck(BaseModel):
    documents: list[DocumentRef]
    first_shown: list[NewPage]
    problems: list[PublishProblem]
    search_engines: bool
    left_out: list[LeftOutRecords]


@site_router.get("/publish", response_model=PublishCheck)
async def check_publish(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.design"))):
    """The checklist before «انشر» (ADR-021 D11). Writes nothing."""
    return await service.publish_check(db, user)


class PublishIn(BaseModel):
    # The pages the checklist said visitors open for the first time (PublishCheck.first_shown).
    first_shown: list[uuid.UUID] | None = Field(default=None, max_length=500)


@site_router.post("/publish")
async def publish_site(data: PublishIn | None = None, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm("site.design"))):
    """«انشر»: every changed schema-2 document and the site document in one transaction (ADR-021 D7)."""
    told = data.first_shown if data else None
    return await service.publish_site(db, user.id, getattr(user, "full_name", None), expected=None if told is None else set(told))


@pages_router.put("/{page_id}/titles")
async def rename_page(page_id: uuid.UUID, data: TitlesIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm("site.design"))):
    """Rename a page (its titles per language). The address and both trees are untouched,
    and a published page keeps its public title until the next publish."""
    return _detail(await service.rename_page(db, page_id, titles=data.titles))


@pages_router.put("/{page_id}/hidden", response_model=HiddenIn)
async def hide_page(page_id: uuid.UUID, data: HiddenIn, db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_perm("site.design"))):
    """Hidden from visitors or shown to them, at once; publishing never shows a page the owner hid."""
    return {"hidden": await page_access.set_hidden(db, page_id, data.hidden, user.id)}


@pages_router.put("/{page_id}/address", response_model=AddressIn)
async def set_address(page_id: uuid.UUID, data: AddressIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm("site.design"))):
    return {"slug": await page_access.set_address(db, page_id, data.slug)}


@pages_router.get("/{page_id}/revisions")
async def revisions(page_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_perm("site.design"))):
    return {"items": [_revision(r) for r in await service.list_revisions(db, page_id)]}


@pages_router.post("/{page_id}/rollback/{revision_id}")
async def rollback(page_id: uuid.UUID, revision_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                   user: User = Depends(require_perm("site.design"))):
    return _detail(await service.rollback(db, page_id, revision_id))


@pages_router.post("/{page_id}/home")
async def set_home(page_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                   user: User = Depends(require_perm("site.design"))):
    return _detail(await service.set_home_page(db, page_id))


@pages_router.delete("/{page_id}/home")
async def clear_home(page_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_perm("site.design"))):
    return _detail(await service.clear_home_page(db, page_id))


@pages_router.get("/{page_id}/draft-snapshots")
async def draft_snapshots(page_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_perm("site.design"))):
    return {"items": [_draft_snapshot(s) for s in await service.list_draft_snapshots(db, page_id)]}


@pages_router.post("/{page_id}/draft-snapshots/{snapshot_id}/restore")
async def restore_draft_snapshot(page_id: uuid.UUID, snapshot_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                                 user: User = Depends(require_perm("site.design"))):
    return _detail(await service.restore_draft_snapshot(db, page_id, snapshot_id, user.id))


@pages_router.post("/{page_id}/discard-draft")
async def discard_draft(page_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_perm("site.design"))):
    return _detail(await service.discard_draft(db, page_id, user.id))


@pages_router.post("/{page_id}/archive")
async def archive(page_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                  user: User = Depends(require_perm("site.design"))):
    return _summary(await service.archive(db, page_id))


@pages_router.post("/{page_id}/reopen")
async def reopen(page_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                 user: User = Depends(require_perm("site.design"))):
    return _summary(await service.reopen(db, page_id))


@pages_router.get("/{page_id}/public-access")
async def get_public_access(page_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_perm("site.design"))):
    """Anonymous-access state for this page on the deployment's public host."""
    return await service.get_public_access(db, page_id)


@pages_router.put("/{page_id}/public-access")
async def put_public_access(page_id: uuid.UUID, data: service.PublicAccessIn,
                            db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_perm("site.design"))):
    """Synthetic scope only: pins allow_connected_data=False and the
    deployment's own configured host; see service.set_public_access."""
    return await service.set_public_access(db, page_id, enabled=data.enabled, user_id=user.id)


@pages_router.put("/{page_id}/connected-data-access")
async def put_connected_data_access(page_id: uuid.UUID, data: service.ConnectedAccessIn,
                                    db: AsyncSession = Depends(get_db),
                                    user: User = Depends(require_perm("site.design"))):
    """The separately approved connected-data scope: dry-runs the published
    tree through the trusted registries and module consent machinery, then
    pins allow_connected_data=True with the exact approved source set. The
    ordinary availability toggle never manages these rows."""
    return await service.set_connected_data_access(db, page_id, enabled=data.enabled,
                                                   user_id=user.id,
                                                   audience_version=data.audience_version)


class SettingsIn(BaseModel):
    value: dict
    expected_token: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


@settings_router.get("")
async def get_settings(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.design"))):
    """The workspace's durable theme and chrome; {} when never saved. `resolved` and
    `base` are read-only views for previews: what visitors get (the workspace theme
    base merged under the stored settings for follow-workspace sites) and the base
    alone, so the studio canvas matches the served page without editing the stored doc."""
    value = await service.get_settings(db)
    return {"value": value, "resolved": await service.resolved_settings(db),
            "base": await service.workspace_theme_base(db),
            "edit_token": service.settings_token(value)}


@settings_router.put("")
async def put_settings(data: SettingsIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm("site.design"))):
    value = await service.put_settings(db, value=data.value, expected_token=data.expected_token)
    return {"value": value, "resolved": await service.resolved_settings(db),
            "base": await service.workspace_theme_base(db),
            "edit_token": service.settings_token(value)}


# Combined router: mounts pages and settings routes under the same site API.
router = APIRouter()
router.include_router(pages_router)
router.include_router(settings_router)
router.include_router(site_router)

# Experimental authenticated provider discovery and native preview.
from .storefront.router import router as storefront_data_router
router.include_router(storefront_data_router)
# The shop blocks' server render for the Studio canvas (ADR-020 P2-D7).
from .storefront.shop import router as storefront_shop_router
router.include_router(storefront_shop_router)

# Explicit reviewed website settings, each retaining its module permission.
from app.platform.core.storefront.router import router as core_website_router
from app.activities.general.modules.inventory.storefront.router import router as inventory_website_router
from app.activities.general.modules.helpdesk.storefront.router import router as helpdesk_website_router
router.include_router(core_website_router)
router.include_router(inventory_website_router)
router.include_router(helpdesk_website_router)

# Authenticated fixed first-party draft page sets.
from .page_kits_router import router as page_kits_router
router.include_router(page_kits_router)

# The Simple Studio: its state, the "store from data" kit's preview and build (ADR-017).
from .simple.router import router as simple_router
router.include_router(simple_router)

# A workspace's own opt-in to the Simple Studio (ADR-017 D6).
from .simple_opt_in import router as simple_opt_in_router
router.include_router(simple_opt_in_router)
from .simple.preview import router as simple_preview_router
router.include_router(simple_preview_router)

# The shop's site as sections, for its owner to try before anything changes.
from .tryout_router import tryout_router
router.include_router(tryout_router)
# The editor's preview of a draft, on the site's own host.
from .preview import preview_router
router.include_router(preview_router)
# A page's older versions.
from .history import history_router
router.include_router(history_router)

from .records import records_router
router.include_router(records_router)

# «اقفل الموقع»: the owner closes the site for a while.
from .closing import closing_router
router.include_router(closing_router)

# Section types for schema-2 documents (ADR-021 D3): the registry as JSON Schema for the editor.
from .sections.router import sections_router
router.include_router(sections_router)

# Site media library (studio image upload/list/delete).
from .media import media_router
router.include_router(media_router)

# A module's pages in the shop's menu, offered on the module's own screen.
from .module_menu import module_menu_router
router.include_router(module_menu_router)

# Website orders: the Website tab's admin surface for site-origin orders (the
# suspended storefront module's records; public commerce routes stay suspended).
from .orders import orders_router
router.include_router(orders_router)

# What visitors leave: the menu's counts.
from .arrivals import arrivals_router
router.include_router(arrivals_router)

# Delivery zones, fees and pickup the checkout offers (ADR-020 P2-D4).
from .delivery import delivery_router
router.include_router(delivery_router)

from .customers import customers_router
router.include_router(customers_router)

# Website form submissions: the Website tab's inbox for visitor contact-form
# messages (written by the anonymous public form endpoint, read here only).
from .forms import forms_router
router.include_router(forms_router)

# Website maintenance: the Website tab's merchant surface for repair-tracking
# records (docs/studio-maintenance-tracking-design.md; website-side per G11).
