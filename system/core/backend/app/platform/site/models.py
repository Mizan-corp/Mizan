"""Site pages and their publish revisions (ADR-015 step S2, docs/builder/page-engine.md).

A page is a JSON tree (block type, per-device settings, content per language, children).
The draft is what the studio edits and autosaves; the published tree is what the public
renderer serves. Publish copies the draft to the published tree and writes an immutable
revision; rollback copies a revision back into the draft. Nothing reaches the public site
until publish. Pages are archived, not deleted (docs/MODULE_STANDARD.md).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, Numeric, SmallInteger, String, Text,
                        UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

import app.framework.files  # noqa: F401  (workspace_files, which site_media references)
from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class SitePage(TenantScoped, Base):
    __tablename__ = "site_pages"
    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_site_pages_slug"),
        CheckConstraint("(kind = 'page' AND template IS NULL AND slug IS NOT NULL) OR (kind IN ('template', 'group') "
                        "AND template IS NOT NULL AND slug IS NULL AND NOT is_home) OR (kind = 'site' "
                        "AND template IS NULL AND slug IS NULL AND NOT is_home)", name="ck_site_pages_kind"),
        Index("uq_site_pages_template", "tenant_id", "kind", "template", unique=True,
              postgresql_where=text("kind <> 'page'")),
        Index("uq_site_pages_site", "tenant_id", unique=True, postgresql_where=text("kind = 'site'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # page | template | group (ADR-021 D6) | site (D7). A template is the page of one system route
    # (its name in `template`: product, cart, …) and a group a part of every page (header, phone,
    # footer, overlays); neither has an address of its own, so only pages have a slug. One template
    # and one group of each name per site (a partial unique index, v154). The site document holds
    # what belongs to the whole site (theme, identity, languages, menus; site_document.py), one per
    # site (v155).
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="page", server_default=text("'page'"))
    template: Mapped[str | None] = mapped_column(String(32), nullable=True)
    slug: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # Titles per language, e.g. {"ar": "…", "en": "…"} (ADR-015 D7).
    titles: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    # draft (studio only) | published (public) | archived (kept, not served; never hard-deleted)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    draft_tree: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    published_tree: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Language offering of the PUBLISHED page: copied from titles by publish, never by
    # draft save, so adding/editing a language in the draft never mutates the live
    # page's languages (or its title) before an explicit publish. NULL on legacy rows
    # predating the split; public serving coalesces to titles.
    published_titles: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # The page a visitor reaches at the site root. At most one per workspace (a
    # partial unique index enforces it), so marking a new home unmarks the old one;
    # the previous home keeps working at its own address.
    is_home: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())


class SitePageRevision(TenantScoped, Base):
    """An immutable snapshot written at publish. Rollback copies one back into the draft;
    nothing ever updates or deletes a revision row."""

    __tablename__ = "site_page_revisions"
    __table_args__ = (UniqueConstraint("page_id", "number", name="uq_site_page_revisions_number"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    page_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("site_pages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    tree: Mapped[dict] = mapped_column(JSONB, nullable=False)
    titles: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SitePageDraftSnapshot(TenantScoped, Base):
    """The draft as it stood at one save. Written before the draft is overwritten
    (autosave, explicit save, restore, discard), so every row is a state the page
    actually had and the newest one is never a duplicate of the current draft.
    Capped per page by the service, which prunes the oldest rows on write."""

    __tablename__ = "site_page_draft_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    page_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("site_pages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tree: Mapped[dict] = mapped_column(JSONB, nullable=False)
    titles: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SiteFormSubmission(TenantScoped, Base):
    """One visitor submission of a published form block. Written only by the
    public form endpoint after the activation gate, rate limit, honeypot and
    exact-key payload validation; read by the owning workspace in the Website
    tab. The block id pins which form on the page sent it; payload holds only
    the fields that block had enabled at render time."""

    __tablename__ = "site_form_submissions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    page_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("site_pages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    block_id: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    read_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class SiteSettings(TenantScoped, Base):
    """One row per workspace: the site's durable theme and chrome (ADR-015 D4/D5).

    The value is the validated theme document the renderer consumes (colors,
    typography, shape) plus the header and footer chrome. Until now theme and chrome
    were synthesized per preview call; this record makes them survive reloads.
    """

    __tablename__ = "site_settings"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_site_settings_tenant"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())


class SiteCart(TenantScoped, Base):
    """One anonymous visitor cart (store commerce slice, Functions blocks).

    Written only by the public cart endpoints after the activation gate, rate
    limit, honeypot and product exposability check; read server-side at cart
    render and checkout. token_hash is the SHA-256 of the cookie token - the
    raw token never reaches the database. items holds
    [{"p": product_id, "q": quantity}] with no prices: everything is re-priced
    from Inventory at render and checkout. status moves open -> converted at
    checkout and order_number pins the created order so a repeated submit
    cannot duplicate it."""

    __tablename__ = "site_carts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    items: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    order_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # The checkout's fields as the visitor last sent them when the order was refused, so the form
    # comes back filled (sf7 trial), and when; short-lived (platform/site/checkout_draft.py).
    checkout_draft: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    checkout_draft_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The signed-in customer who last changed it (#521), None for a guest's: a guest's cart is
    # kept 30 days after its last change, a customer's 90 (platform/site/cart_retention.py).
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("site_customers.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())


class SiteDeliveryZone(TenantScoped, Base):
    """An area the shop delivers to, with its fee (ADR-020 P2-D4). The checkout lists the active
    ones; the fee is the zone's, or nothing once the order's subtotal reaches `free_above`."""

    __tablename__ = "site_delivery_zones"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # The governorate the zone is, as the country profile's id ("EG-SUZ"); None for an area of the
    # owner's own (a district, "inside the city").
    region: Mapped[str | None] = mapped_column(String(16), nullable=True)
    fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    free_above: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    # How long a delivery there takes, in days (both None: the shop doesn't say; 0: the same day).
    days_min: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    days_max: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# The standard repair ladder (maintenance tracking D5), now the site's standard stage set for
# repair tickets (variants/standard/variant.json, ERP-GAPS G3); an activity's site variant may
# replace it. A request's stage is SiteMaintenanceRequest.stage; `step` keeps the index of the
# stage on this ladder (its public step's for another set's stages) for one release.
MAINTENANCE_STEPS = ("received", "diagnosis", "waiting_parts", "repairing", "ready", "delivered")


class SiteMaintenanceRequest(TenantScoped, Base):
    """One repair/device tracking record (maintenance tracking, Functions blocks;
    docs/studio-maintenance-tracking-design.md).

    Website-side per G11: written by the merchant from the Website tab, read by
    visitors only through the code+phone lookup, which returns the public minimum.
    tracking_code is the capability (D2): MNT- + 8 Crockford-base32 characters from
    a cryptographic RNG - never sequential. stage is one of the workspace's repair
    ticket stages (app/framework/stages.py); cancelled_at marks a cancelled request,
    which the visitor sees as a plain cancellation without a step. internal_note
    never leaves the back office."""

    __tablename__ = "site_maintenance_requests"
    __table_args__ = (UniqueConstraint("tenant_id", "tracking_code", name="uq_site_maintenance_code"),)
    # updated_at is set by the database on every UPDATE (onupdate=now()). Without this the
    # flush expires it, and the Website tab's answer after a step change or a cancel reads it
    # after the commit: a lazy load an async session refuses (MissingGreenlet, a 500 although
    # the change was saved). eager_defaults brings it back in the UPDATE's own RETURNING.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tracking_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    customer_name: Mapped[str] = mapped_column(String(128), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    device_label: Mapped[str] = mapped_column(String(255), nullable=False)
    fault: Mapped[str] = mapped_column(Text, nullable=False, default="")
    step: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="received",
                                       server_default=text("'received'"))
    public_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    internal_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Values of the fields variants and the workspace add (app/framework/fields.py).
    extra: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())


class SiteMaintenanceLookup(TenantScoped, Base):
    """One one-time visitor result token for the maintenance lookup (design D4).

    Written by the public track endpoint after a correct code+phone pair; spent by
    the block renderer through a conditional UPDATE. Only the SHA-256 of the token is
    stored. Expired and spent rows are inert and only ever read by token hash."""

    __tablename__ = "site_maintenance_lookups"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("site_maintenance_requests.id", ondelete="CASCADE"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class SiteCustomer(TenantScoped, Base):
    """One visitor account for this merchant site (storefront accounts D1/D2,
    docs/storefront-accounts-design.md).

    The phone number in E.164 is the identity: one row per (tenant, phone), no
    password column and no email-only account. verified_at marks the first
    successful code verification, last_seen_at the latest one. Nothing here is
    shared between merchants - the same phone at two sites is two rows - and
    the public endpoints never answer whether a phone has a row."""

    __tablename__ = "site_customers"
    __table_args__ = (UniqueConstraint("tenant_id", "phone_e164", name="uq_site_customers_phone"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    phone_e164: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Values of the fields variants and the workspace add (app/framework/fields.py).
    extra: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())


class SiteCustomerAddress(TenantScoped, Base):
    """One saved address on a storefront account (storefront accounts D8).

    Up to ten per customer, one of them the default. The label is the visitor's
    own word for it (home, work), the recipient and phone are what a courier
    needs, and address_text is the free-form address itself. Checkout may prefill
    from the default, but the posted address is copied onto the order, so editing
    or deleting an address never changes an order that already exists."""

    __tablename__ = "site_customer_addresses"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("site_customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    recipient_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone_e164: Mapped[str] = mapped_column(String(32), nullable=False)
    address_text: Mapped[str] = mapped_column(String(500), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())


class SiteCustomerWishlistItem(TenantScoped, Base):
    """One product a signed-in visitor saved for later (storefront accounts D9).

    A reference and nothing more: it never affects price, stock or checkout, and
    it is unique per (customer, product) so a second save is a no-op. The row
    stays when a product stops being exposable on the site; the wishlist view
    filters those out through the same consent-checked reader the cart uses, so
    the product simply disappears until it is exposable again."""

    __tablename__ = "site_customer_wishlist_items"
    __table_args__ = (UniqueConstraint("tenant_id", "customer_id", "product_id",
                                       name="ux_site_customer_wishlist_unique"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("site_customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SiteCustomerCode(TenantScoped, Base):
    """One one-time sign-in code request (storefront accounts D3).

    Verification always uses code_hash, a salted SHA-256. code_plain is the
    merchant-visible sender's documented exception: while that sender is active
    the merchant has to read the code to the visitor, so a reversible copy is
    kept for the code's five-minute life and cleared when it is used, when the
    expiry sweep reaches it and when a newer code replaces it. It stays NULL for
    any sender that delivers the code itself.

    attempts counts wrong submissions; at the cap the row is burned (used_at
    set) rather than deleted, so a burst leaves a trace. sent_via names the
    sender that carried it, which is what the merchant panel filters on."""

    __tablename__ = "site_customer_codes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    phone_e164: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    code_salt: Mapped[str] = mapped_column(String(32), nullable=False)
    code_plain: Mapped[str | None] = mapped_column(String(8), nullable=True)
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    sent_via: Mapped[str] = mapped_column(String(24), nullable=False, default="merchant_visible")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SiteCustomerSession(TenantScoped, Base):
    """One signed-in visitor session (storefront accounts D4).

    The browser holds a 256-bit token in an HttpOnly, SameSite=Lax, Secure cookie
    scoped to the site path; this row holds only its SHA-256 hash, plus the
    timestamps the design names. Expiry is thirty days and slides on use, sign-out
    deletes the row, and a phone change revokes every session for the customer.
    The token itself is never stored, logged or shown."""

    __tablename__ = "site_customer_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("site_customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SiteMedia(TenantScoped, Base):
    """What the media pipeline knows about one uploaded photo (PLAN M1-08a, site/images.py): its
    size as a browser draws it, its focal point (where a crop keeps it) and its widths. One row
    per library file (`workspace_files` of kind site_image); each width is a workspace file of its
    own (kind <the photo's>_width, owned by the original's id), so it is deleted with the original;
    the storage quota leaves it out. `widths`: [{w, h, type, url, size}], AVIF and WebP."""

    __tablename__ = "site_media"
    __table_args__ = (
        UniqueConstraint("tenant_id", "file_id", name="uq_site_media_file"),
        CheckConstraint("width > 0 AND height > 0", name="ck_site_media_size"),
        CheckConstraint("focal_x >= 0 AND focal_x <= 1 AND focal_y >= 0 AND focal_y <= 1", name="ck_site_media_focal"),
        Index("ix_site_media_url", "tenant_id", "url"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspace_files.id", ondelete="CASCADE"), nullable=False)
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    focal_x: Mapped[float] = mapped_column(Float, nullable=False, default=0.5, server_default=text("0.5"))
    focal_y: Mapped[float] = mapped_column(Float, nullable=False, default=0.5, server_default=text("0.5"))
    widths: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SiteMediaRef(TenantScoped, Base):
    """Where a stored document names an uploaded file: one row per file URL in a page's draft or
    published tree, or in the site settings. The database writes them whenever one of those is
    saved (the trigger of v172, whichever code saves), so a file still in use is found by its URL
    instead of a scan over every document (SYSTEM-REVIEW R14). Revisions and draft snapshots are
    not counted, as before."""

    __tablename__ = "site_media_refs"
    __table_args__ = (
        CheckConstraint("(page_id IS NULL) <> (settings_id IS NULL)", name="ck_site_media_refs_source"),
        CheckConstraint("place IN ('draft', 'published', 'settings')", name="ck_site_media_refs_place"),
        Index("ix_site_media_refs_url", "tenant_id", "url"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("site_pages.id", ondelete="CASCADE"), nullable=True, index=True)
    settings_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("site_settings.id", ondelete="CASCADE"), nullable=True, index=True)
    place: Mapped[str] = mapped_column(String(16), nullable=False)
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
