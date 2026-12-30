"""Creating a workspace: one path for website signup, the admin panel and the
owner panel, so every new workspace gets the same modules, settings and owner."""
from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import canonical_activity, canonical_modules
from app.framework.activation import SECTOR_TO_PRESET, set_active_modules
from app.platform.billing.plans import PLANS_CONFIG, get_plan_limits
from app.catalog.plans import TRIAL_DAYS
from app.catalog.sectors import PALETTE_HUES, SECTORS
from app.platform.tenancy.context import bind_tenant
from app.platform.auth.models.owner import OwnerAccount
from app.platform.tenancy.addresses import is_taken
from app.platform.tenancy.models import Tenant
from app.platform.auth.models.user import User
from app.framework.demo import seed_workspace


# A workspace's URL name is also its subdomain (<slug>.allmizan.live, ADR-008): a DNS label that
# isn't one of the platform's own names. For new names and renames only: a workspace that has one
# keeps it, so what opens an address (the ERP's lib/tenant.tsx) doesn't follow this list. The words
# of the ERP's own pages ("gym", "sales") are free: after /c/ a name is always a workspace's.
RESERVED_SLUGS = frozenset({
    "www", "dev", "api", "owner-api", "web-api", "admin-api", "app", "admin", "owner", "mail", "docs", "status", "help", "support", "blog",
    "static", "assets", "cdn", "c", "login", "signup", "store", "storefront", "billing", "account",
    # Looked for by mail programs, mail servers and name servers.
    "autodiscover", "autoconfig", "mta-sts", "smtp", "imap", "webmail", "postmaster", "ns1", "ns2",
    # Kept for hosts of ours, or would pass for Mizan itself.
    "control", "sandbox", "sites", "mizan", "allmizan", "panel", "auth", "security", "accounts", "pay", "payments",
})
SLUG_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])$")

# (English, Arabic): the admin panel shows English, the owner panel Arabic.
SLUG_INVALID = ("The URL name must be 3–48 lowercase letters, digits or hyphens, not starting or ending with a hyphen",
                "الرابط من 3 إلى 48 حرفًا إنجليزيًا صغيرًا أو رقمًا أو شرطة (-)، ولا يبدأ أو ينتهي بشرطة.")
SLUG_RESERVED = ("That name is reserved. Choose another.", "الاسم ده محجوز. اختار اسم تاني.")
SLUG_TAKEN = ("Another workspace already uses this URL name", "هذا الرابط مستخدم لمساحة عمل أخرى. اختر غيره.")
SLUG_SITE_HOST = ("This URL name is reserved for shop sites; choose another",
                  "هذا الاسم محجوز لمواقع المتاجر؛ اختر غيره.")


def _shop_label_shape() -> tuple[str, str] | tuple[str, str, str] | None:
    """How the first label of a shop site's host is made, from PUBLIC_SITE_HOST read the way the
    hosts read it (the visitor route's `_public_host_pattern`; deploy/server/asgi.py and the web
    image's storefront block take the same shape): one literal host, or a pattern with `{slug}`,
    where `.x` and `*.x` stand for `{slug}.x`.

    ("fixed", label): every shop host starts with that label (a literal host, `shop.{slug}.x`).
    ("slug", before, rest): the label is before + <workspace slug> + rest (`{slug}-c.allmizan.live`:
    "", "-c"). None: no shop host is one label like a workspace's subdomain (`{slug}.c.x`), it is
    the workspace's own subdomain (`{slug}.x`), or there are no shop hosts."""
    from app.core.config import settings
    from app.platform.site.service import _public_host_pattern

    value = (settings.PUBLIC_SITE_HOST or "").strip().lower()
    if not value:
        return None
    pattern = _public_host_pattern()
    if pattern is None:
        return ("fixed", value.split(".", 1)[0])
    before, after = pattern
    if "." in before:
        return ("fixed", before.split(".", 1)[0])
    rest = after.split(".", 1)[0]  # what follows {slug} in the first label
    if not before and not rest:
        return None
    return ("slug", before, rest)


def site_host_label(slug: str) -> bool:
    """Whether `slug` as a workspace's subdomain (<slug>.allmizan.live, ADR-008) would be a shop
    site's host instead: with `{slug}-c.allmizan.live`, every name ending in `-c` (`shop-c` would
    be the shop site of `shop`); with a literal host, its own first label."""
    shape = _shop_label_shape()
    if shape is None:
        return False
    if shape[0] == "fixed":
        return slug == shape[1]
    _, before, rest = shape
    return len(slug) > len(before) + len(rest) and slug.startswith(before) and slug.endswith(rest)


def shop_host_label(slug: str) -> str | None:
    """The subdomain label `slug`'s own shop site would take, when that is made from the slug:
    `shop-c` for `shop` with `{slug}-c.allmizan.live`. None for a literal host, a fixed first label,
    `{slug}.x` shapes or no PUBLIC_SITE_HOST: then no shop site can take a workspace's subdomain."""
    shape = _shop_label_shape()
    if shape is None or shape[0] != "slug":
        return None
    _, before, rest = shape
    return before + slug + rest


async def shop_host_taken(db: AsyncSession, slug: str, exclude: uuid.UUID | None = None) -> bool:
    """Whether `slug`'s shop site would take another workspace's subdomain: a workspace `shop` while
    `shop-c` exists (created before this rule). `exclude`: the workspace being renamed, whose own
    name is the one it leaves."""
    label = shop_host_label(slug)
    if label is None:
        return False
    return await is_taken(db, label, by_other_than=exclude)


def slug_problem(slug: str) -> tuple[str, str] | None:
    """Why a workspace may not take `slug` as its URL name, (English, Arabic); None if it may."""
    if not SLUG_LABEL.match(slug or ""):
        return SLUG_INVALID
    if slug in RESERVED_SLUGS:
        return SLUG_RESERVED
    if site_host_label(slug):
        return SLUG_SITE_HOST
    return None


def check_slug(slug: str, lang: str = "en") -> str:
    """A URL name a workspace may take (422 otherwise, in English or `lang="ar"`). The checks that
    need the database are in `check_new_slug`."""
    problem = slug_problem(slug)
    if problem:
        raise HTTPException(422, problem[1] if lang == "ar" else problem[0])
    return slug


async def check_new_slug(db: AsyncSession, slug: str, lang: str = "en", exclude: uuid.UUID | None = None) -> str:
    """`check_slug`, and the shop site of `slug` must not be another workspace's subdomain (422, the
    same message). `exclude`: the workspace being renamed. Whether the name is free is the caller's
    (409, in its own words)."""
    check_slug(slug, lang)
    if await shop_host_taken(db, slug, exclude):
        raise HTTPException(422, SLUG_SITE_HOST[1] if lang == "ar" else SLUG_SITE_HOST[0])
    return slug


def slugify(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:40]
    return slug if len(slug) >= 3 else f"workspace-{uuid.uuid4().hex[:6]}"


async def change_slug(db: AsyncSession, tenant: Tenant, slug: str, lang: str = "en") -> None:
    """Give a workspace the URL name `slug` and take its site along; the caller commits. 422 for a name
    no workspace may take, 409 for one another workspace has or had. The old one leads to it from now on."""
    from app.platform.site.service import move_site

    await check_new_slug(db, slug, lang, exclude=tenant.id)
    taken = HTTPException(409, SLUG_TAKEN[1] if lang == "ar" else SLUG_TAKEN[0])
    if await is_taken(db, slug, by_other_than=tenant.id):
        raise taken
    old, tenant.slug = tenant.slug, slug
    try:
        await db.flush()
    except IntegrityError:  # someone took it since the line above
        await db.rollback()
        raise taken from None
    await move_site(db, tenant.id, old, slug)


def _derived(base: str):
    yield base
    for n in range(2, 100):
        yield f"{base}-{n}"
    for _ in range(20):  # a shop-host prefix (site-{slug}) refuses every number above
        yield f"workspace-{uuid.uuid4().hex[:8]}"


async def unique_slug(db: AsyncSession, wanted: str | None, name: str) -> str:
    """`wanted` must be a URL name a workspace may take (422) and free (409). Without it, the first
    free one derived from the name that a workspace may take: never a reserved name, a shop site's
    host, or a name whose shop site is another workspace's subdomain ("Shop C" gets `shop-c-2`, not
    `shop-c`; "Shop" while `shop-c` exists gets `shop-2`)."""
    wanted = (wanted or "").strip("-")
    if wanted:
        await check_new_slug(db, wanted)
        if await is_taken(db, wanted):
            raise HTTPException(status_code=409, detail=SLUG_TAKEN[0])
        return wanted
    base = slugify(name)
    if base in RESERVED_SLUGS:
        base = f"{base}-workspace"
    for slug in _derived(base):
        if (slug_problem(slug) is None and not await shop_host_taken(db, slug)
                and not await is_taken(db, slug)):
            return slug
    raise HTTPException(status_code=409, detail="Choose a URL name for this workspace")


async def create_workspace(
    db: AsyncSession,
    *,
    name: str,
    sector: str,
    scale: str,
    admin_username: str | None,
    admin_full_name: str | None,
    admin_password_hash: str | None,
    owner: OwnerAccount | None = None,
    deployment_mode: str = "cloud_saas",
    plan: str = "trial",
    trial_days: int = TRIAL_DAYS,
    slug: str | None = None,
    palette: str = "mizan",
    colors: str | None = None,
    fonts: dict | None = None,
    features: list[str] | None = None,
    demo_data: bool = False,
    size: str | None = None,
) -> tuple[Tenant, User | None]:
    """Create a workspace and its first admin. With `owner`, the workspace and
    admin are linked to that owner account. Leaves the session bound to the new
    workspace; the caller commits. It starts empty, with one branch and one safe, unless
    `demo_data` asks for sample records. `size`: one of the activity's (framework/sizes.py), else its first.

    Single-device and LAN workspaces (`deployment_mode` desktop/lan) are only
    registered here, with their licence: no users and no data, because the
    workspace itself is created on the customer's machine by the installer."""
    from app.platform.licensing.services.licences import MODES, ON_PREMISE, ensure_licence

    if deployment_mode not in MODES:
        raise HTTPException(status_code=422, detail="Unknown deployment mode")
    sector = canonical_activity(sector)
    if sector not in SECTORS:
        raise HTTPException(status_code=422, detail="نشاط غير معروف")
    if plan not in PLANS_CONFIG:
        raise HTTPException(status_code=422, detail="Unknown plan")

    from app.framework import sizes

    try:
        size = sizes.pick(sector, size)
    except LookupError:
        raise HTTPException(status_code=422, detail="الاختيار ده مش موجود للنشاط ده.") from None

    features = features or []
    # general's defaults + the activity's, plus chosen extras the activity allows (ADR-006 D2).
    from app.framework.composition import base_modules, installable

    wanted = features + [name for name, on in sizes.effect(sector, size) if on and "." not in name]
    modules = canonical_modules(base_modules(sector) + [f for f in canonical_modules(wanted) if installable(f, sector)[0]])
    # The theme (ADR-010 D3): the one chosen at signup, else the activity's default, else Mizan's.
    from app.framework.variants import activity as activity_def
    from app.platform.themes.service import file_themes

    if palette not in file_themes():
        palette = activity_def(sector).get("theme") if activity_def(sector).get("theme") in file_themes() else "mizan"
    from app.platform.themes.service import check_font_choice, check_palette_choice
    _font_choice = check_font_choice(fonts) if isinstance(fonts, dict) else {}
    _palette_choice = check_palette_choice(colors)
    tenant = Tenant(
        id=uuid.uuid4(),
        name=name.strip(),
        slug=await unique_slug(db, slug, name),
        sector=sector,
        business_type=sector,
        scale=scale,
        size=size,
        palette={"name": palette, "hue": PALETTE_HUES.get(palette, PALETTE_HUES["mizan"]),
                 **({"palette": _palette_choice} if _palette_choice else {}),
                 **({"fonts": _font_choice} if _font_choice else {})},
        features=features,
        active_modules=modules,
        status="active",
        deployment_mode=deployment_mode,
        plan=plan,
        limits=get_plan_limits(plan),
        trial_ends_at=datetime.now(UTC) + timedelta(days=trial_days) if plan == "trial" else None,
        owner_account_id=owner.id if owner else None,
    )
    db.add(tenant)
    await db.flush()

    if deployment_mode in ON_PREMISE:
        await ensure_licence(db, tenant)
        return tenant, None

    await bind_tenant(db, tenant.id)
    from app.platform.site.models import SiteSettings
    # New workspaces follow the workspace theme and logo on their site by default;
    # any explicit site setting later wins over the inherited value. Existing sites
    # (no such row) keep their stored settings untouched.
    db.add(SiteSettings(value={"follow_workspace": True}))
    from app.platform.site.simple_flag import opt_in_new_workspace

    opt_in_new_workspace(db, tenant.id)
    from app.framework.loader import registry

    registry.start_settings(db, sector, modules)
    admin = User(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        username=admin_username,
        full_name=admin_full_name.strip(),
        role="admin",
        is_manager=True,
        all_branches=True,
        password_hash=admin_password_hash,
        owner_account_id=owner.id if owner else None,
    )
    db.add(admin)
    await db.flush()
    from app.platform.permissions.access import set_access

    await set_access(db, admin, "admin")  # the admin role: every permission, explicitly

    from app.activities.general.modules.inventory.services.warehouses import ensure_main_branch

    await ensure_main_branch(db)
    await sizes.start(db, tenant, size)
    if demo_data:
        await seed_workspace(db, tenant.id, admin.id, sector, scale, modules,
                             max_branches=get_plan_limits(plan)["max_branches"])
    from app.activities.general.modules.finance.services.safes import ensure_default_safe

    await ensure_default_safe(db, tenant.id)  # expenses and receipts need a safe from the first day
    await set_active_modules(db, modules, preset_id=SECTOR_TO_PRESET.get(sector))
    return tenant, admin
