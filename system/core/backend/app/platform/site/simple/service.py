"""The Simple Studio's state, build preview and build (ADR-017 D2, D4, D6).

One snapshot of everything the kit reads, a pure plan that decides per page what a build
does, and one transaction that writes the plan. The kit-made mark lives in one StoreSetting
record (`site_simple_studio_v0`): the answers, and for every page the kit wrote, its role and
the hash of the draft it wrote. A page whose draft still has that hash is "untouched" and may
be refreshed; any other page is the owner's and is kept.
"""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass, field
from types import SimpleNamespace
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import GENERAL, canonical_activity
from app.catalog.sectors import OFFERED
from app.platform.settings.branding import upsert_setting
from app.platform.settings.countries import phone, workspace_country
from app.platform.settings.models import StoreSetting
from app.platform.site import service as site_service
from app.platform.site.models import SitePage, SiteSettings
from app.platform.site.site_document import SITE_KIND
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant

from . import kit, menu
from .site_kit import site_kit

log = logging.getLogger(__name__)

RECORD_KEY = "site_simple_studio_v0"
SERVICES_OFF_KEY = "site_services_off"  # "true": hide_services
SERVICES_PATH = "/services"
RECORD_SCHEMA = "mizan.simple-studio.experimental.v0"
# The plain-language product wording the Simple Studio shows (ADR-017 D3.1). A client that
# acknowledges any other version is refused, the same guard as the v4 card policy writer.
PRODUCTS_WORDING = "mizan.simple-studio.products.v2"
SITE_LIMIT = 200
CHROME = "chrome"

MSG_STALE = "الموقع اتغيّر من مكان تاني. افتح تاني"
MSG_MENU_FULL = "مفيش مكان في القائمة. شيل رابط منها، وبعدين رجّع صفحة «الخدمات»."
MSG_CONSENT = "صيغة الموافقة اتغيّرت. افتح الصفحة تاني قبل ما تكمّل."
MSG_TOO_MANY_PRODUCTS = "الموقع بيعرض لحد 200 منتج دلوقتي. اختار المنتجات من شاشة المنتجات."
MSG_TOO_MANY_SERVICES = "الموقع بيعرض لحد 200 خدمة دلوقتي."
MSG_NO_SERVICES = "مفيش خدمات تظهر على الموقع. ضيف خدمة من الدعم الفني الأول."
MSG_SERVICES_PERM = "محتاج صلاحية إدارة الخدمات عشان تعرضها على الموقع."
MSG_KIT_BUG = "حصلت مشكلة في تجهيز الصفحات، ومفيش حاجة اتغيّرت. جرّب تاني أو كلّم الدعم."
MSG_STORED_INVALID = "إعدادات المنتجات أو الخدمات على الموقع مش سليمة. افتحها من الوضع المتقدّم."
MSG_CURRENCY = "العملة دي مش متاحة على الموقع."
MSG_SLUG_RACE = "صفحة بنفس العنوان اتعملت في نفس الوقت. افتح تاني."


def is_enabled_for(slug: str | None, opt_in: str | None = None) -> bool:
    """The server setting names the workspace, or its own opt-in is on (ADR-017 D6); the same
    rule as simple_flag.simple_studio_enabled, from rows the snapshot already read."""
    from app.platform.site.simple_flag import opted_in, workspace_flagged
    return workspace_flagged(slug) or opted_in(opt_in)


@dataclass
class Snapshot:
    tenant_slug: str | None
    enabled: bool
    record_row: StoreSetting | None
    record: dict | None
    pages: list
    settings_row: SiteSettings | None
    settings_value: dict
    live: bool
    modules: frozenset
    activity: str | None
    store_name: str
    store_phone: str
    workspace_logo: str
    # Inventory (None when the module is not active)
    p_row: StoreSetting | None = None
    c_row: StoreSetting | None = None
    products: list = field(default_factory=list)      # [(id, category_id, subcategory_id)] active, up to 201
    product_count: int = 0
    categories: list = field(default_factory=list)    # [(id, name)] by name
    category_count: int = 0
    # Help Desk (None when the module is not active)
    h_row: StoreSetting | None = None
    offerings: list = field(default_factory=list)     # active ids, up to 201
    service_count: int = 0
    helpdesk_catalog_on: bool = False
    services_off: bool = False  # «مش عايز أعرضها» (hide_services)
    # An active module has records customers follow on the site (framework/tracking.py: repairs).
    has_tracking: bool = False
    country: str | None = None  # whose phone rule the shop's number follows

    @property
    def has_inventory(self) -> bool:
        return "inventory" in self.modules

    @property
    def has_helpdesk(self) -> bool:
        return "helpdesk" in self.modules


async def load_snapshot(db: AsyncSession, *, lock: bool = False) -> Snapshot:
    """Everything a build reads. With lock=True the workspace row, every page and the
    settings row are locked first, so the state token compared next is the state written."""
    from app.framework.activation import get_active_modules
    from app.framework.hooks import workspace_activity
    from app.framework.tracking import trackers
    from app.platform.settings.branding import get_workspace_logo
    tid = current_tenant_id.get()
    if tid is None:
        raise HTTPException(409, "Workspace context required")
    tenant = select(Tenant.slug).where(Tenant.id == tid)
    slug = (await db.execute(tenant.with_for_update() if lock else tenant)).scalar_one_or_none()
    # Pages only: the Simple Studio's kit and lists know nothing of templates and groups (ADR-021).
    pages_q = (select(SitePage).where(SitePage.kind == "page").order_by(SitePage.created_at, SitePage.id)
               .execution_options(populate_existing=True))
    pages = list((await db.execute(pages_q.with_for_update() if lock else pages_q)).scalars())
    settings_q = select(SiteSettings).limit(1).execution_options(populate_existing=True)
    settings_row = (await db.execute(settings_q.with_for_update() if lock else settings_q)).scalars().first()
    modules = frozenset(await get_active_modules(db))
    from app.activities.general.modules.inventory.storefront.cards import SETTING_KEY as C_KEY
    from app.activities.general.modules.inventory.storefront.provider import SETTING_KEY as P_KEY
    from app.activities.general.modules.helpdesk.storefront.provider import SETTING_KEY as H_KEY
    from app.platform.site.simple_flag import OPT_IN_KEY
    keys = [RECORD_KEY, "store_name", "store_phone", P_KEY, C_KEY, H_KEY, OPT_IN_KEY, SERVICES_OFF_KEY]
    rows = {row.key: row for row in (await db.execute(
        select(StoreSetting).where(StoreSetting.tenant_id == tid, StoreSetting.key.in_(keys))
        .execution_options(populate_existing=True))).scalars()}
    record_row = rows.get(RECORD_KEY)
    record = None
    if record_row is not None:
        try:
            record = json.loads(record_row.value)
        except (TypeError, ValueError):
            record = None
        if not isinstance(record, dict) or record.get("schema") != RECORD_SCHEMA or not isinstance(record.get("pages"), dict):
            # An unreadable mark marks nothing: every page then counts as the owner's.
            record = None
    live = (await db.execute(text(
        "SELECT 1 FROM site_activation WHERE tenant_id = :t AND enabled IS TRUE LIMIT 1"), {"t": tid})).first() is not None
    snap = Snapshot(
        tenant_slug=slug, enabled=is_enabled_for(slug, rows[OPT_IN_KEY].value if OPT_IN_KEY in rows else None), record_row=record_row, record=record, pages=pages,
        settings_row=settings_row, settings_value=dict(settings_row.value) if settings_row and isinstance(settings_row.value, dict) else {},
        live=live, modules=modules, activity=await workspace_activity(db),
        store_name=(rows["store_name"].value if "store_name" in rows else "") or "",
        store_phone=(rows["store_phone"].value if "store_phone" in rows else "") or "",
        workspace_logo=await get_workspace_logo(db) or "", has_tracking=bool(await trackers(db)),
        country=await workspace_country(db), services_off=SERVICES_OFF_KEY in rows and rows[SERVICES_OFF_KEY].value == "true")
    if snap.has_inventory:
        from app.activities.general.modules.inventory.models.product import Category, Product
        from app.activities.general.modules.inventory.storefront.medicines import on_site
        snap.p_row, snap.c_row = rows.get(P_KEY), rows.get(C_KEY)
        active = (Product.tenant_id == tid, on_site())
        snap.products = [tuple(r) for r in (await db.execute(
            select(Product.id, Product.category_id, Product.subcategory_id).where(*active)
            .order_by(Product.id).limit(SITE_LIMIT + 1))).all()]
        snap.product_count = int(await db.scalar(select(func.count()).select_from(Product).where(*active)) or 0)
        snap.categories = [tuple(r) for r in (await db.execute(
            select(Category.id, Category.name).where(Category.tenant_id == tid)
            .order_by(Category.name, Category.id).limit(SITE_LIMIT))).all()]
        snap.category_count = int(await db.scalar(select(func.count()).select_from(Category)
                                                  .where(Category.tenant_id == tid)) or 0)
    if snap.has_helpdesk:
        from app.activities.general.modules.helpdesk.models import HelpdeskOffering
        snap.h_row = rows.get(H_KEY)
        active = (HelpdeskOffering.tenant_id == tid, HelpdeskOffering.is_active.is_(True))
        snap.offerings = list((await db.execute(select(HelpdeskOffering.id).where(*active)
                                                .order_by(HelpdeskOffering.id).limit(SITE_LIMIT + 1))).scalars())
        snap.service_count = int(await db.scalar(select(func.count()).select_from(HelpdeskOffering).where(*active)) or 0)
        try:
            from app.framework.loader import registry
            values = (await registry.get_settings(db, "helpdesk"))["values"]
            snap.helpdesk_catalog_on = values.get("service_catalog") is True
        except Exception:  # a missing manifest only costs the warning
            snap.helpdesk_catalog_on = False
    return snap


def state_token(snap: Snapshot) -> str:
    """A hash of the Simple state record, the settings token and every page's page_token."""
    pages = sorted((str(p.id), site_service.page_token(p)) for p in snap.pages)
    value = {"tenant": str(current_tenant_id.get()),
             "record": snap.record_row.value if snap.record_row is not None else None,
             "settings": site_service.settings_token(snap.settings_value), "pages": pages}
    return hashlib.sha256(kit.canonical(value).encode()).hexdigest()


def _marks(snap: Snapshot) -> dict:
    return dict((snap.record or {}).get("pages") or {})


def kit_state(page, marks: dict) -> str:
    if page.status == "archived":
        return "archived"
    mark = marks.get(str(page.id))
    if not isinstance(mark, dict):
        return "owner"
    return "untouched" if kit.page_hash(page.draft_tree, page.titles) == mark.get("hash") else "edited"


def _pristine(value: dict) -> bool:
    """Settings nobody designed yet: empty, or the new-workspace default («يظهر في جوجل» is not
    design)."""
    return not (set(value) - {"follow_workspace", "seo"})


def state_view(snap: Snapshot, user) -> dict:
    from app.platform.permissions.access import can
    marks = _marks(snap)
    copy = site_kit(snap.activity)
    pages = []
    for page in snap.pages:
        mark = marks.get(str(page.id))
        pages.append({"id": str(page.id), "slug": page.slug,
                      "role": mark.get("role") if isinstance(mark, dict) else None,
                      "kit_state": kit_state(page, marks), "status": page.status, "is_home": bool(page.is_home),
                      "has_draft": page.draft_tree is not None and page.draft_tree != page.published_tree})
    record = snap.record or {}
    return {
        "enabled": snap.enabled,
        "built": snap.record is not None,
        "kit_version": record.get("kit_version"),
        "answers": record.get("answers"),
        "prefill": {"name": snap.store_name, "phone": snap.store_phone, "logo": snap.workspace_logo or None,
                    "activity": snap.activity, "sells": copy["sells"],
                    "has_inventory": snap.has_inventory, "has_helpdesk": snap.has_helpdesk,
                    "has_tracking": snap.has_tracking,
                    "product_count": snap.product_count, "category_count": snap.category_count,
                    "service_count": snap.service_count},
        # Whose words the site can start from: the activities open for sign-up, and the shop's own.
        "activities": sorted({*OFFERED, GENERAL, canonical_activity(snap.activity) or GENERAL}),
        "can": {"products": can(user, "inventory"), "services": can(user, "helpdesk:manage")},
        "pages": pages,
        "live": snap.live,
        "phone_rule": {**phone.rules(snap.country), "wrong": phone.uncallable(snap.country)},
        "state_token": state_token(snap),
    }


# --- The plan -----------------------------------------------------------------------

def normalize_answers(body, country: str | None = None) -> dict:
    name = {lang: value.strip() for lang, value in (("ar", body.name.ar), ("en", body.name.en))
            if isinstance(value, str) and value.strip()}
    if not name:
        raise HTTPException(422, "اكتب اسم المحل")
    logo = {"kind": body.logo.kind}
    if body.logo.kind == "upload":
        logo["url"] = body.logo.url
    elif body.logo.kind == "name":
        logo["style"] = body.logo.style
    colors = body.colors
    whatsapp = (body.whatsapp or "").strip() or None
    if whatsapp and phone.callable_number(whatsapp, country) is None:
        raise HTTPException(422, phone.uncallable(country)["ar"])
    return {"name": name, "whatsapp": whatsapp, "logo": logo,
            "colors": {"primary": colors.primary.upper(), "dark": colors.dark.upper(),
                       "background": (colors.background or "#FFFFFF").upper(),
                       "card": (colors.card or "#FFFFFF").upper(),
                       "foreground": (colors.foreground or "#1A1A1A").upper()},
            "languages": [lang for lang in ("ar", "en") if lang in body.languages],
            "activity": body.activity,
            "sells": {"products": body.sells.products, "services": body.sells.services,
                      "track": body.sells.track, "accounts": body.sells.accounts}}


@dataclass
class Plan:
    answers: dict
    pages: list                 # [{role, slug, titles, tree}] the kit's trees for every wanted role
    entries: list               # [{role, slug, action, reason?, page}] ; page is the SitePage or None
    chrome: dict                # {action, reason?}
    settings: dict | None       # the value to write, or None
    products: dict              # summary for the response
    p_value: dict | None        # P to write, or None
    c_value: dict | None
    services: dict
    h_value: dict | None
    record: dict
    record_changed: bool
    warnings: list
    audit: dict = field(default_factory=dict)


def _check_consents(body, can_products: bool, can_services: bool, snap: Snapshot) -> None:
    from app.activities.general.modules.inventory.storefront.cards import SCHEMA_V5
    from app.activities.general.modules.helpdesk.storefront.provider import SCHEMA_V1
    if body.products is not None and can_products and snap.has_inventory:
        if body.products.consent_version != SCHEMA_V5 or body.products.wording != PRODUCTS_WORDING:
            raise HTTPException(409, MSG_CONSENT)
    if body.services is not None and can_services and snap.has_helpdesk:
        if body.services.consent_version != SCHEMA_V1:
            raise HTTPException(409, MSG_CONSENT)


def _plan_products(snap: Snapshot, request, allowed: bool, warnings: list) -> tuple[dict, dict | None, dict | None, list, list]:
    """(summary, P to write, C to write, final product ids, final category ids)."""
    from app.activities.general.modules.inventory.storefront import cards, provider
    from app.framework.storefront_runtime import SourceUnavailable
    current_p = {"products": (), "categories": ()}
    if snap.has_inventory:
        try:
            current_p = provider.publication_ids(snap.p_row.value if snap.p_row else None)
        except SourceUnavailable:
            if request is not None and allowed:
                raise HTTPException(422, MSG_STORED_INVALID) from None
    on_site = [str(x) for x in current_p["products"]]
    categories = [str(x) for x in current_p["categories"]]
    skipped = None
    if request is None:
        skipped = "not_requested"
    elif not allowed:
        skipped = "no_permission"
    elif not snap.has_inventory:
        skipped = "inventory_inactive"
    if skipped:
        return ({"action": "skipped", "reason": skipped, "on_site": len(on_site), "categories": len(categories)},
                None, None, on_site, categories)
    active = {str(pid): (cat, sub) for pid, cat, sub in snap.products}
    if request.selection == "all_active":
        if len(snap.products) > SITE_LIMIT:
            raise HTTPException(422, MSG_TOO_MANY_PRODUCTS)
        products = sorted(active)
    else:
        products = [pid for pid in on_site if pid in active]
    dropped = [pid for pid in on_site if pid not in active]
    new_categories = list(categories)
    known = set(new_categories)
    for pid in sorted(set(products) - set(on_site)):
        for cid in active[pid]:
            if cid is not None and str(cid) not in known:
                known.add(str(cid))
                new_categories.append(str(cid))
    if len(new_categories) > SITE_LIMIT:
        new_categories = new_categories[:SITE_LIMIT]
        warnings.append("categories_capped")
    if set(products) == set(on_site) and set(new_categories) == set(categories):
        p_value = None
        products = on_site
    else:
        keep = [pid for pid in on_site if pid in set(products)]
        products = keep + sorted(set(products) - set(keep))
        p_value = {"schema": provider.SCHEMA, "products": products, "categories": new_categories}
        try:
            provider.publication_ids(json.dumps(p_value))
        except SourceUnavailable:
            raise HTTPException(422, MSG_KIT_BUG) from None
    if request.show_prices:
        from app.framework.storefront_values import CURRENCIES
        currency = (request.currency or "EGP").upper()
        if currency not in CURRENCIES:
            raise HTTPException(422, MSG_CURRENCY)
    else:
        currency = None
    c_target = {"schema": cards.SCHEMA_V5, "products": list(products), "show_price": request.show_prices,
                "show_image": request.show_images, "show_description": True, "show_availability": True,
                "currency": currency}
    try:
        cards.card_policy(json.dumps(c_target), schema=cards.SCHEMA_V5)
    except SourceUnavailable:
        raise HTTPException(422, MSG_KIT_BUG) from None
    previous_schema = None
    c_value = c_target
    if snap.c_row is not None:
        try:
            previous_schema = json.loads(snap.c_row.value).get("schema")
            current = cards.stored_policy(snap.c_row.value)
        except (SourceUnavailable, TypeError, ValueError, AttributeError):
            current = None
        if (current is not None and previous_schema == cards.SCHEMA_V5
                and {str(x) for x in current["products"]} == set(products)
                and all(current[k] == c_target[k] for k in ("show_price", "show_image", "show_description",
                                                              "show_availability", "currency"))):
            c_value = None
    action = "write" if (p_value is not None or c_value is not None) else "unchanged"
    summary = {"action": action, "on_site": len(products), "categories": len(new_categories),
               "dropped_inactive": dropped, "previous_schema": previous_schema}
    return summary, p_value, c_value, list(products), new_categories


def _plan_services(snap: Snapshot, request, allowed: bool, warnings: list) -> tuple[dict, dict | None]:
    from app.activities.general.modules.helpdesk.storefront import provider
    from app.framework.storefront_runtime import SourceUnavailable
    current = None
    if snap.has_helpdesk:
        try:
            current = provider.service_policy(snap.h_row.value if snap.h_row else None)
        except SourceUnavailable:
            if request is not None and allowed:
                raise HTTPException(422, MSG_STORED_INVALID) from None
    offered = [str(x) for x in (current or {}).get("offerings", ())]
    skipped = None
    if request is None:
        skipped = "not_requested"
    elif not allowed:
        skipped = "no_permission"
    elif not snap.has_helpdesk:
        skipped = "helpdesk_inactive"
    if skipped:
        return {"action": "skipped", "reason": skipped, "offerings": len(offered)}, None
    active = {str(x) for x in snap.offerings}
    if request.selection == "all_active":
        if len(snap.offerings) > SITE_LIMIT:
            raise HTTPException(422, MSG_TOO_MANY_SERVICES)
        offerings = sorted(active)
    else:
        offerings = [x for x in offered if x in active]
    if not snap.helpdesk_catalog_on:
        warnings.append("helpdesk_catalog_off")
    value = {"schema": provider.SCHEMA_V1, "offerings": offerings, "show_description": request.show_description,
             "show_starting_price": request.show_starting_price}
    try:
        provider.service_policy(json.dumps(value))
    except SourceUnavailable:
        raise HTTPException(422, MSG_KIT_BUG) from None
    same = (current is not None and current.get("schema") == provider.SCHEMA_V1 and set(offered) == set(offerings)
            and current["show_description"] == request.show_description
            and current["show_starting_price"] == request.show_starting_price)
    if same:
        return {"action": "unchanged", "offerings": len(offerings)}, None
    return {"action": "write", "offerings": len(offerings)}, value


def _site_categories(snap: Snapshot, product_ids: list, category_ids: list) -> list[dict]:
    """Top-level categories on the site that hold at least one product on the site, by name."""
    on_site = set(product_ids)
    published = set(category_ids)
    filled = {str(cat) for pid, cat, _ in snap.products if str(pid) in on_site and cat is not None}
    return [{"id": str(cid), "name": name.strip()[:200]} for cid, name in snap.categories
            if str(cid) in published and str(cid) in filled and isinstance(name, str) and name.strip()]


def plan_build(snap: Snapshot, body, *, can_products: bool, can_services: bool, user_id=None, now=None) -> Plan:
    """Decide everything a build does. Writes nothing; raises HTTPException on a refusal."""
    _check_consents(body, can_products, can_services, snap)
    answers = normalize_answers(body, snap.country)
    copy = site_kit(answers["activity"])
    warnings: list = []
    products, p_value, c_value, product_ids, category_ids = _plan_products(snap, body.products, can_products, warnings)
    services, h_value = _plan_services(snap, body.services, can_services, warnings)
    facts = {"has_inventory": snap.has_inventory, "has_helpdesk": snap.has_helpdesk, "has_tracking": snap.has_tracking,
             "categories": _site_categories(snap, product_ids, category_ids)}
    pages, page_warnings = kit.build_pages(answers, copy, facts)
    warnings = page_warnings + warnings
    roles = [p["role"] for p in pages]
    marks = _marks(snap)
    by_id = {str(p.id): p for p in snap.pages}
    by_slug = {p.slug: p for p in snap.pages}
    replace = set(body.replace or ())
    entries = []
    new_marks = {pid: dict(m) for pid, m in marks.items() if pid in by_id and isinstance(m, dict)}
    for built in pages:
        role, slug = built["role"], built["slug"]
        new_hash = kit.page_hash(built["tree"], built["titles"])
        marked = next((by_id[pid] for pid, m in new_marks.items() if m.get("role") == role), None)
        page = marked or by_slug.get(slug)
        entry = {"role": role, "slug": page.slug if page is not None else slug, "page": page}
        if page is None:
            entry["action"] = "create"
        elif page.status == "archived":
            entry.update(action="keep", reason="archived")
        elif str(page.id) in new_marks:
            current = kit.page_hash(page.draft_tree, page.titles)
            if current != new_marks[str(page.id)].get("hash"):
                # An edited kit page is the owner's: kept, unless the owner asks for the kit's
                # page in its place (a new kit version, ADR-020 P2-D6); the edit stays in history.
                if slug in replace:
                    entry["action"] = "replace"
                else:
                    # `newer`: the kit's page moved on since the owner's edit, so there is a
                    # page to offer in its place (the refresh asks, ADR-020 P2-D6).
                    entry.update(action="keep", reason="owner_edited",
                                 newer=new_hash != new_marks[str(page.id)].get("hash"))
            elif current == new_hash:
                entry["action"] = "unchanged"
            else:
                entry["action"] = "refresh"
        elif slug in replace:
            entry["action"] = "replace"
        else:
            entry.update(action="keep", reason="owner_page",
                         newer=new_hash != kit.page_hash(page.draft_tree, page.titles))
        entry["built"] = built
        entries.append(entry)
    for pid, mark in sorted(new_marks.items()):
        if mark.get("role") not in roles:
            page = by_id[pid]
            entries.append({"role": mark.get("role"), "slug": page.slug, "page": page, "action": "keep",
                            "reason": "not_wanted"})
    for entry in entries:
        if entry["action"] in ("create", "refresh", "replace"):
            pid = str(entry["page"].id) if entry["page"] is not None else None
            entry["new_id"] = pid or str(uuid.uuid4())
            new_marks[entry["new_id"]] = {"role": entry["role"],
                                          "hash": kit.page_hash(entry["built"]["tree"], entry["built"]["titles"])}
    # Header, footer and colours: the same rule through chrome_hash. On a live site the settings
    # are what visitors get, so the kit's header and footer go into the Simple Studio's draft
    # instead and reach visitors with «انشر» (ADR-017 D5, Phase 3).
    record = snap.record or {}
    chrome_hash = record.get("chrome_hash")
    proposed = site_service.check_settings(kit.build_settings(answers, copy, roles, facts))
    # The page bottom follows the menu on the header and footer the kit writes («زي القائمة»),
    # unless the owner turned that off; an owner's own footer is only offered the switch.
    follows_flag = record.get(menu.FOLLOWS)
    if follows_flag is not False:
        proposed = site_service.check_settings(menu.follow(proposed) or proposed)
    current = menu.effective(snap)
    # «يظهر في جوجل» stays the owner's: a header and footer the kit writes again keep it.
    if "seo" in current:
        proposed = {**proposed, "seo": current["seo"]}
    settings_value = None
    draft_value = None
    if snap.live:
        if chrome_hash and kit.settings_hash(current) == chrome_hash:
            if kit.settings_hash(proposed) == chrome_hash:
                chrome = {"action": "unchanged"}
            else:
                chrome, draft_value = {"action": "refresh", "draft": True}, proposed
        elif CHROME in replace:
            chrome, draft_value = {"action": "replace", "draft": True}, proposed
        else:
            chrome = {"action": "keep", "reason": "kept_live_site"}
    elif chrome_hash and kit.settings_hash(snap.settings_value) == chrome_hash:
        if kit.settings_hash(proposed) == chrome_hash:
            chrome = {"action": "unchanged"}
        else:
            chrome, settings_value = {"action": "refresh"}, proposed
    elif _pristine(snap.settings_value):
        chrome, settings_value = {"action": "create"}, proposed
    elif CHROME in replace:
        chrome, settings_value = {"action": "replace"}, proposed
    else:
        chrome = {"action": "keep", "reason": "owner_settings"}
    kit_chrome = settings_value if settings_value is not None else draft_value
    # Pages a visitor has to be able to reach join the menu: added at its end, never moving or
    # removing what the owner has, each role offered once.
    wanted = {e["role"] for e in entries if e.get("reason") not in ("archived", "not_wanted")}
    candidates = []
    for entry in entries:
        if entry["role"] in menu.JOIN_ROLES and entry["role"] in wanted and entry.get("reason") != "archived":
            built = entry["built"]
            page = entry["page"]
            if entry["action"] in ("create", "refresh", "replace") or page is None:
                page = SimpleNamespace(slug=entry["slug"], titles=built["titles"])
            candidates.append((entry["role"], page))
    target = kit_chrome if kit_chrome is not None else current
    follows = follows_flag is True or (follows_flag is None and kit_chrome is not None)
    joined, added, full, offered = menu.join_pages(target, candidates, answers["languages"],
                                                   list(record.get(menu.OFFERED) or []),
                                                   follows=follows and menu.following(target, True))
    if full:
        warnings.append("menu_full")
    if added:
        joined = site_service.check_settings(joined)
        if settings_value is not None:
            settings_value = joined
        elif draft_value is not None:
            draft_value = joined
        elif snap.live:
            draft_value = joined
        else:
            settings_value = joined
        chrome = {**chrome, "menu_added": added}
    if kit_chrome is not None:
        chrome_hash = kit.settings_hash(settings_value if settings_value is not None else draft_value)
    new_record = {"schema": RECORD_SCHEMA, "kit": kit.KIT, "kit_version": kit.KIT_VERSION, "answers": answers,
                  "pages": new_marks, "chrome_hash": chrome_hash}
    for key in menu.KEEP_KEYS:
        if key in record:
            new_record[key] = record[key]
    if offered:
        new_record[menu.OFFERED] = offered
    if follows_flag is None and kit_chrome is not None:
        new_record[menu.FOLLOWS] = True
    if draft_value is not None:
        new_record = menu.with_draft(new_record, draft_value, snap.settings_value)
    compared = ("kit", "kit_version", "answers", "pages", "chrome_hash") + menu.KEEP_KEYS
    same_record = all(record.get(k) == new_record.get(k) for k in compared)
    writes = any(e["action"] in ("create", "refresh", "replace") for e in entries) or settings_value is not None
    record_changed = writes or not same_record or snap.record is None
    new_record["built_at"] = (now or datetime.now(timezone.utc)).isoformat()
    new_record["built_by"] = str(user_id) if user_id else None
    if not record_changed:
        new_record["built_at"], new_record["built_by"] = record.get("built_at"), record.get("built_by")
    return Plan(answers=answers, pages=pages, entries=entries, chrome=chrome, settings=settings_value,
                products=products, p_value=p_value, c_value=c_value, services=services, h_value=h_value,
                record=new_record, record_changed=record_changed, warnings=warnings)


def plan_view(plan: Plan, *, with_ids: bool) -> list[dict]:
    out = []
    for entry in plan.entries:
        item = {"role": entry["role"], "slug": entry["slug"], "action": entry["action"]}
        if "reason" in entry:
            item["reason"] = entry["reason"]
        if "newer" in entry:
            item["newer"] = bool(entry["newer"])
        if with_ids:
            item["page_id"] = entry.get("new_id") or (str(entry["page"].id) if entry["page"] is not None else None)
        out.append(item)
    return out


async def validate_pages(db: AsyncSession, plan: Plan) -> None:
    """Every kit tree through the same validators a page save uses (ADR-017 D4 build order 3).
    A kit tree that fails is a kit bug: a generic 422 for the owner, the details in the log."""
    try:
        for page in plan.pages:
            site_service.check_slug(page["slug"])
            site_service.check_titles(page["titles"])
            await site_service.check_bound_tree(db, page["tree"])
    except HTTPException as exc:
        log.error("simple studio kit tree failed validation (%s): %s", page["role"], exc.detail)
        raise HTTPException(422, MSG_KIT_BUG) from None


# --- Endpoints' bodies ----------------------------------------------------------------

async def get_state(db: AsyncSession, user) -> dict:
    from app.platform.settings.shop_name import shop_of

    view = state_view(await load_snapshot(db), user)
    # As the shop's papers name it, so a shop that typed no name in its settings starts from its workspace's.
    view["prefill"]["name"] = {lang: (await shop_of(db, lang))["name"] for lang in ("ar", "en")}
    # A site made of sections (ADR-021) has its own editor; the wizard and the older one can't open its pages.
    view["sections"] = await db.scalar(select(SitePage.id).where(SitePage.kind == SITE_KIND).limit(1)) is not None
    return view


def _perms(user) -> tuple[bool, bool]:
    from app.platform.permissions.access import can
    return can(user, "inventory"), can(user, "helpdesk:manage")


class HideServicesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state_token: str = Field(pattern=r"^[0-9a-f]{64}$")


class ServicesInMenuIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    shown: bool


class ServicesShown(BaseModel):
    shown: bool


class ShowServicesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    consent_version: str | None = Field(None, max_length=120)


async def show_services(db: AsyncSession, body: ShowServicesIn, user) -> dict:
    """Put every active service on the site's list. The build writes the list from the services there
    were: a clinic that adds its first treatment afterwards had an empty one, and no screen to change
    it. What a service shows (description, starting price) stays as the owner chose at the build; a site
    built without services never asked him, so the press carries his word that they show with both."""
    from app.activities.general.modules.helpdesk.storefront import provider
    from app.framework.storefront_runtime import SourceUnavailable
    from app.platform.audit import service as audit

    from . import publish
    snap = await load_snapshot(db, lock=True)
    if body.state_token != state_token(snap):
        await db.rollback()
        raise HTTPException(409, MSG_STALE)
    if not _perms(user)[1]:
        await db.rollback()
        raise HTTPException(403, MSG_SERVICES_PERM)
    try:
        current = provider.service_policy(snap.h_row.value if snap.h_row else None)
    except SourceUnavailable:
        current = {}  # a list nobody can read is no list: he is asked again
    agreed = current.get("schema") == provider.SCHEMA_V1
    if not agreed and body.consent_version != provider.SCHEMA_V1:
        await db.rollback()
        raise HTTPException(409, MSG_CONSENT)
    if not snap.offerings:
        await db.rollback()
        raise HTTPException(409, MSG_NO_SERVICES)
    if len(snap.offerings) > SITE_LIMIT:
        await db.rollback()
        raise HTTPException(422, MSG_TOO_MANY_SERVICES)
    offerings = sorted(str(x) for x in snap.offerings)
    value = json.dumps({"schema": provider.SCHEMA_V1, "offerings": offerings,
                        "show_description": current["show_description"] if agreed else True,
                        "show_starting_price": current["show_starting_price"] if agreed else True}, sort_keys=True)
    if snap.h_row is None:
        db.add(StoreSetting(tenant_id=current_tenant_id.get(), key=provider.SETTING_KEY, value=value))
    else:
        snap.h_row.value = value
    if snap.services_off:
        await upsert_setting(db, SERVICES_OFF_KEY, "false")
        await _services_link(db, snap, True)
    await audit.log(db, "site_simple_services", "show", user.id, getattr(user, "full_name", None),
                    changes={"offerings": len(offerings), **({} if agreed else {"services_consent_version": provider.SCHEMA_V1})})
    await db.commit()
    return await publish.publish_view(db, user)


async def hide_services(db: AsyncSession, body: HideServicesIn, user) -> ServicesShown:
    """«مش عايز أعرضها»: the owner publishes without his services. A page's services sections are then not drawn
    for visitors at all, until «اعرضها في الموقع». It says nothing of a site that already shows some."""
    from app.platform.audit import service as audit

    snap = await load_snapshot(db, lock=True)
    if body.state_token != state_token(snap):
        await db.rollback()
        raise HTTPException(409, MSG_STALE)
    if not snap.services_off:
        await upsert_setting(db, SERVICES_OFF_KEY, "true")
        await audit.log(db, "site_simple_services", "hide", user.id, getattr(user, "full_name", None), changes={"shown": False})
    await db.commit()
    return ServicesShown(shown=False)


async def _services_link(db: AsyncSession, snap: Snapshot, shown: bool) -> bool:
    """Take the links to the services page out of the menu and the page bottom, or put back the ones taken
    out here. The page itself is not touched. False: there was nothing to do, or no room for them."""
    current, record = menu.effective(snap), dict(snap.record or {})
    if shown == menu.in_menu(current, SERVICES_PATH) or (shown and not record.get(menu.TAKEN)):
        return False
    if shown:
        value = menu.put_back(current, record.pop(menu.TAKEN))
    else:
        value, record[menu.TAKEN] = menu.take_out(current, SERVICES_PATH)
    if shown != menu.in_menu(value, SERVICES_PATH):
        return False
    await menu.write_chrome(db, snap, record, site_service.check_settings(value))
    return True


async def services_in_menu(db: AsyncSession, body: ServicesInMenuIn, user) -> ServicesShown:
    """«شيلها من القائمة» and «رجّعها», for an owner who doesn't show his services. On a live site it waits
    for «انشر» like any change to the menu."""
    from app.platform.audit import service as audit

    snap = await load_snapshot(db, lock=True)
    if snap.record is None:
        await db.rollback()
        raise HTTPException(409, menu.MSG_NOT_BUILT)
    if body.state_token != state_token(snap):
        await db.rollback()
        raise HTTPException(409, MSG_STALE)
    if not await _services_link(db, snap, body.shown):
        await db.rollback()
        raise HTTPException(409, MSG_MENU_FULL if body.shown else MSG_STALE)
    await audit.log(db, "site_simple_menu", "services_page", user.id, getattr(user, "full_name", None),
                    changes={"shown": body.shown, "live": snap.live})
    await db.commit()
    return ServicesShown(shown=body.shown)


async def preview(db: AsyncSession, body, user) -> dict:
    snap = await load_snapshot(db)
    can_products, can_services = _perms(user)
    plan = plan_build(snap, body, can_products=can_products, can_services=can_services, user_id=user.id)
    await validate_pages(db, plan)
    warnings = list(plan.warnings)
    if body.state_token != state_token(snap):
        warnings.insert(0, "state_changed")
    return {"plan": plan_view(plan, with_ids=False),
            "pages": [{"role": p["role"], "slug": p["slug"], "titles": p["titles"], "tree": p["tree"]} for p in plan.pages],
            "settings": plan.settings, "chrome": plan.chrome,
            "products": plan.products, "services": plan.services, "warnings": warnings}


async def build(db: AsyncSession, body, user) -> dict:
    """Apply the plan in one transaction (ADR-017 D4 build order)."""
    from app.activities.general.modules.inventory.storefront.cards import SETTING_KEY as C_KEY, SCHEMA_V5
    from app.activities.general.modules.inventory.storefront.provider import SETTING_KEY as P_KEY
    from app.activities.general.modules.helpdesk.storefront.provider import SETTING_KEY as H_KEY, SCHEMA_V1
    from app.platform.audit import service as audit
    tid = current_tenant_id.get()
    snap = await load_snapshot(db, lock=True)
    if body.state_token != state_token(snap):
        await db.rollback()
        raise HTTPException(409, MSG_STALE)
    can_products, can_services = _perms(user)
    try:
        plan = plan_build(snap, body, can_products=can_products, can_services=can_services, user_id=user.id)
        await validate_pages(db, plan)
    except HTTPException:
        await db.rollback()
        raise
    for entry in plan.entries:
        built = entry.get("built")
        if entry["action"] == "create":
            db.add(SitePage(id=uuid.UUID(entry["new_id"]), slug=built["slug"], titles=dict(built["titles"]),
                            draft_tree=json.loads(json.dumps(built["tree"])), status="draft"))
        elif entry["action"] in ("refresh", "replace"):
            page = entry["page"]
            # The state being replaced stays recoverable, exactly as an ordinary save keeps it.
            await site_service._snapshot_draft(db, page, user.id)
            page.draft_tree = json.loads(json.dumps(built["tree"]))
            page.titles = dict(built["titles"])
    if plan.settings is not None:
        if snap.settings_row is None:
            db.add(SiteSettings(value=plan.settings))
        else:
            snap.settings_row.value = plan.settings

    def put(row, key, value):
        encoded = json.dumps(value, sort_keys=True)
        if row is None:
            db.add(StoreSetting(tenant_id=tid, key=key, value=encoded))
        else:
            row.value = encoded

    if plan.p_value is not None:
        put(snap.p_row, P_KEY, plan.p_value)
    if plan.c_value is not None:
        put(snap.c_row, C_KEY, plan.c_value)
    if plan.h_value is not None:
        put(snap.h_row, H_KEY, plan.h_value)
        if snap.services_off:
            await upsert_setting(db, SERVICES_OFF_KEY, "false")
    if plan.record_changed:
        put(snap.record_row, RECORD_KEY, plan.record)
    user_name = getattr(user, "full_name", None)
    if plan.p_value is not None:
        before = {str(x) for x in _ids(snap.p_row, "products")}
        after = set(plan.p_value["products"])
        await audit.log(db, "site_product_visibility", "simple_build", user.id, user_name, changes={
            "wording": PRODUCTS_WORDING, "consent_version": SCHEMA_V5, "added": sorted(after - before),
            "removed": sorted(before - after), "dropped_inactive": plan.products.get("dropped_inactive", []),
            "categories_added": sorted(set(plan.p_value["categories"]) - {str(x) for x in _ids(snap.p_row, "categories")})})
    if plan.c_value is not None:
        await audit.log(db, "site_product_display", "simple_build", user.id, user_name, changes={
            "wording": PRODUCTS_WORDING, "consent_version": SCHEMA_V5,
            "previous_schema": plan.products.get("previous_schema"),
            "show_price": plan.c_value["show_price"], "show_image": plan.c_value["show_image"],
            "show_description": True, "show_availability": True, "currency": plan.c_value["currency"],
            "products": len(plan.c_value["products"])})
    if plan.record_changed or plan.h_value is not None:
        await audit.log(db, "site_simple_build", "build", user.id, user_name, changes={
            "kit": kit.KIT, "kit_version": kit.KIT_VERSION, "plan": plan_view(plan, with_ids=True),
            "chrome": plan.chrome, "products": plan.products, "services": plan.services,
            **({"services_consent_version": SCHEMA_V1} if plan.h_value is not None else {}),
            "warnings": plan.warnings})
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, MSG_SLUG_RACE) from None
    fresh = await load_snapshot(db)
    value = plan.settings
    return {"plan": plan_view(plan, with_ids=True), "state_token": state_token(fresh),
            "settings": ({"value": value, "edit_token": site_service.settings_token(value)}
                         if plan.settings is not None else None),
            "chrome": plan.chrome, "products": plan.products, "services": plan.services, "warnings": plan.warnings}


def _ids(row, kind: str) -> tuple:
    from app.activities.general.modules.inventory.storefront import provider
    from app.framework.storefront_runtime import SourceUnavailable
    try:
        return provider.publication_ids(row.value if row is not None else None)[kind]
    except SourceUnavailable:
        return ()
