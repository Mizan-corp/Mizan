"""The Simple Studio's product switches (ADR-017 D3): «يظهر في الموقع» per product, and the
shop-wide «اعرض الأسعار» / «اعرض الصور».

There is no new record and no reader change. The switches write the two Inventory records the
site already reads, always together:

- P, the catalogue selection (provider.SETTING_KEY): which products and categories the site
  may show. It is the gate for cards, listings, category pages and the product page's reads.
- C, the display policy (cards.SETTING_KEY), recorded at v4: which fields show, and the product
  list the product address (/product/<slug>), the card links and the approval probe match.

A product is on the site when it is in P. Every write puts the same products in C (lockstep),
because a product in P but not in C is listed without a working address. Switching a product on
also adds its category and subcategory to P, so its category page lists it; switching it off
never removes a category (an empty category page shows its empty text). C is always recorded
as v4 with description and availability on, which is what the wording below says.

The functions here never commit and never take the lock: the routes (and the Simple Studio
build, which writes P and C inside its own transaction) lock the workspace row first, the same
lock the advanced panels' writers take, then plan, write, audit and commit.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import String, cast, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.product import Product
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.activation import get_active_modules
from app.framework.files import WorkspaceFile
from app.framework.storefront_runtime import SourceUnavailable
from app.framework.storefront_values import CURRENCIES
from app.platform.settings.models import StoreSetting
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant

from . import cards, medicines, provider

# The plain-language wording the switches show (ADR-017 D3.1). A client names it on every
# write, and it goes into the audit log next to the v4 consent version it is recorded under.
# v2 (ADR-020 P2-D2): the wording names the brand, the specs, all the photos and the previous price.
WORDING = "mizan.simple-studio.products.v2"
CONSENT_VERSION = cards.SCHEMA_V5
LIMIT = 200
DEFAULT_CURRENCY = "EGP"
IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")

LIMIT_TEXT = "الموقع بيعرض لحد 200 منتج دلوقتي"
CATEGORY_LIMIT_TEXT = "الموقع بيعرض لحد 200 فئة دلوقتي"
STALE_TEXT = "نص الموافقة اتغيّر. افتح الصفحة تاني قبل الحفظ."
OFF_TEXT = "الاستوديو البسيط مش متاح في مساحة العمل دي."
NO_INVENTORY_TEXT = "المخزن مش مفعّل في مساحة العمل دي."
NO_WORKSPACE_TEXT = "لازم تختار مساحة العمل الأول."
STORED_TEXT = "اختيار منتجات الموقع المتسجل مش سليم. افتحه من الوضع المتقدّم."
CURRENCY_TEXT = "العملة دي مش متاحة للموقع."
DUPLICATE_TEXT = "المنتج متكرر في نفس الطلب."


@dataclass
class Records:
    """P and C as stored now, parsed."""

    p_row: StoreSetting | None
    c_row: StoreSetting | None
    publication: dict
    policy: dict
    recorded_schema: str | None


@dataclass
class Plan:
    """What a write will store, and what it changed, for the response and the audit log."""

    p_value: dict
    c_value: dict
    on_site: list[uuid.UUID]
    changed: list[uuid.UUID] = field(default_factory=list)
    unchanged: list[uuid.UUID] = field(default_factory=list)
    dropped_inactive: list[uuid.UUID] = field(default_factory=list)
    categories_added: list[uuid.UUID] = field(default_factory=list)
    # Stored ids the write left out: inactive or deleted products in P, and C's products that
    # were not on the site (the alignment).
    cleaned: list[uuid.UUID] = field(default_factory=list)
    aligned_into_c: list[uuid.UUID] = field(default_factory=list)


def _ids(values) -> list[str]:
    return [str(x) for x in values]


async def load_records(db: AsyncSession, tid: uuid.UUID) -> Records:
    rows = {
        row.key: row
        for row in (await db.execute(select(StoreSetting).where(
            StoreSetting.tenant_id == tid,
            StoreSetting.key.in_([provider.SETTING_KEY, cards.SETTING_KEY])))).scalars()
    }
    p_row, c_row = rows.get(provider.SETTING_KEY), rows.get(cards.SETTING_KEY)
    try:
        publication = provider.publication_ids(p_row.value if p_row else None)
        policy = cards.stored_policy(c_row.value if c_row else None)
        recorded = json.loads(c_row.value)["schema"] if c_row else None
    except (SourceUnavailable, TypeError, ValueError, KeyError):
        raise HTTPException(422, STORED_TEXT) from None
    return Records(p_row, c_row, publication, policy, recorded)


async def active_filing(db: AsyncSession, tid: uuid.UUID, ids) -> dict[uuid.UUID, tuple]:
    """Active products among `ids` -> (category_id, subcategory_id)."""
    wanted = list({x for x in ids})
    if not wanted:
        return {}
    rows = (await db.execute(select(Product.id, Product.category_id, Product.subcategory_id).where(
        Product.tenant_id == tid, medicines.on_site(), Product.id.in_(wanted)))).all()
    return {row[0]: (row[1], row[2]) for row in rows}


def display_choice(records: Records, *, show_prices: bool | None = None, show_images: bool | None = None,
                   currency: str | None = None) -> tuple[bool, bool, str | None]:
    """The display fields a write records. Missing choices keep what C says; a workspace with no
    C yet starts with prices and photos off. Prices on need a currency: the one asked for, or the
    one already recorded, or EGP. Prices off record no currency."""
    policy = records.policy
    price = policy["show_price"] if show_prices is None else show_prices
    image = policy["show_image"] if show_images is None else show_images
    if not price:
        return False, bool(image), None
    chosen = currency or policy.get("currency") or DEFAULT_CURRENCY
    if chosen not in CURRENCIES:
        raise HTTPException(422, CURRENCY_TEXT)
    return True, bool(image), chosen


def lockstep_values(on_site, categories, *, show_price: bool, show_image: bool,
                    currency: str | None) -> tuple[dict, dict]:
    """The P and C payloads for one product list. Validated by the readers' own parsers, so a
    value this returns is one the site reads."""
    if len(on_site) > LIMIT:
        raise HTTPException(422, LIMIT_TEXT)
    if len(categories) > LIMIT:
        raise HTTPException(422, CATEGORY_LIMIT_TEXT)
    products = _ids(on_site)
    p_value = {"schema": provider.SCHEMA, "products": products, "categories": _ids(categories)}
    c_value = {"schema": cards.SCHEMA_V5, "products": list(products), "show_price": show_price,
               "show_image": show_image, "show_description": True, "show_availability": True,
               "currency": currency if show_price else None}
    provider.publication_ids(json.dumps(p_value))
    cards.card_policy(json.dumps(c_value), schema=cards.SCHEMA_V5)
    return p_value, c_value


async def plan_records(db: AsyncSession, tid: uuid.UUID, records: Records, *, changes=(), exact=None,
                       show_prices: bool | None = None, show_images: bool | None = None,
                       currency: str | None = None) -> Plan:
    """Plan one Simple write.

    `changes` is [(product_id, on_site)], applied in order to today's products on the site.
    `exact` (the build's "all_active") replaces that list instead: those products, in that order.
    Either way inactive or unknown ids are dropped and reported, never refused, and the display
    fields follow `display_choice`.
    """
    publication, policy = records.publication, records.policy
    requested = [pid for pid, _ in changes] if exact is None else list(exact)
    active = await active_filing(db, tid, [*publication["products"], *policy["products"], *requested])
    current = [x for x in publication["products"] if x in active]
    cleaned = [x for x in publication["products"] if x not in active]
    categories = list(publication["categories"])
    known = set(categories)
    plan_changed, plan_unchanged, dropped, added = [], [], [], []

    def add_categories(pid):
        for cid in active[pid]:
            if cid is not None and cid not in known:
                known.add(cid)
                categories.append(cid)
                added.append(cid)

    if exact is None:
        on = list(current)
        for pid, want in changes:
            if pid not in active:
                dropped.append(pid)
                continue
            if want:
                (plan_unchanged if pid in on else plan_changed).append(pid)
                if pid not in on:
                    on.append(pid)
                add_categories(pid)
            elif pid in on:
                on.remove(pid)
                plan_changed.append(pid)
            else:
                plan_unchanged.append(pid)
    else:
        on, seen = [], set()
        for pid in requested:
            if pid in seen:
                continue
            seen.add(pid)
            if pid not in active:
                dropped.append(pid)
                continue
            on.append(pid)
            add_categories(pid)
        before = set(current)
        plan_changed = [x for x in on if x not in before] + [x for x in current if x not in seen]
        plan_unchanged = [x for x in on if x in before]
    price, image, chosen = display_choice(records, show_prices=show_prices, show_images=show_images,
                                          currency=currency)
    p_value, c_value = lockstep_values(on, categories, show_price=price, show_image=image, currency=chosen)
    in_c = set(policy["products"])
    on_set = set(on)
    cleaned += [x for x in policy["products"] if x not in on_set and x not in cleaned]
    return Plan(p_value, c_value, on, plan_changed, plan_unchanged, dropped, added, cleaned,
                [x for x in on if x not in in_c])


async def _left_behind(db: AsyncSession, tid: uuid.UUID, products, categories) -> tuple[dict, list[uuid.UUID]]:
    try:
        publication = provider.publication_ids(await db.scalar(select(StoreSetting.value).where(
            StoreSetting.tenant_id == tid, StoreSetting.key == provider.SETTING_KEY)))
    except SourceUnavailable:
        return {}, []
    on_site = [x for x in publication["products"] if products is None or x in products]
    active = await active_filing(db, tid, on_site)
    known, missing = set(publication["categories"]), []
    for cid in (c for pid in on_site for c in active.get(pid, ()) if c is not None):
        if cid not in known and (categories is None or cid in categories):
            known.add(cid)
            missing.append(cid)
    return publication, missing


async def bring_categories(db: AsyncSession, tid: uuid.UUID, *, products=None, categories=None) -> list[uuid.UUID]:
    """Puts on the site the categories of products that are already there. Switching a product on does this
    (`plan_records`); a product filed elsewhere afterwards, or a category given its photo, needs it too, or the
    category's page, its photo and its place in the menu stay missing. Only among `products` or `categories`, and only
    where the Simple Studio is on: the advanced panel lets an owner leave a category out. The caller commits."""
    from app.platform.site.simple_flag import simple_studio_enabled

    if not await simple_studio_enabled(db, tid) or not (await _left_behind(db, tid, products, categories))[1]:
        return []
    await _lock(db, tid)
    publication, missing = await _left_behind(db, tid, products, categories)
    if not missing or len(publication["categories"]) + len(missing) > LIMIT:
        return []
    value = {"schema": provider.SCHEMA, "products": _ids(publication["products"]),
             "categories": _ids([*publication["categories"], *missing])}
    await db.execute(update(StoreSetting).where(
        StoreSetting.tenant_id == tid, StoreSetting.key == provider.SETTING_KEY).values(value=_encoded(value)))
    return missing


def _encoded(value: dict) -> str:
    return json.dumps(value, sort_keys=True)


async def write_records(db: AsyncSession, tid: uuid.UUID, records: Records, plan: Plan) -> None:
    """Store P and C exactly as planned. No commit. P is left untouched when the plan does not
    change it (a workspace with no catalogue selection and nothing on the site gets no row); C is
    always written: the write records the owner's consent under the v4 wording."""
    p_text, c_text = _encoded(plan.p_value), _encoded(plan.c_value)
    unchanged_p = records.p_row is not None and records.p_row.value == p_text
    empty_p = records.p_row is None and not plan.p_value["products"] and not plan.p_value["categories"]
    if not unchanged_p and not empty_p:
        if records.p_row is None:
            db.add(StoreSetting(tenant_id=tid, key=provider.SETTING_KEY, value=p_text))
        else:
            records.p_row.value = p_text
    if records.c_row is None:
        db.add(StoreSetting(tenant_id=tid, key=cards.SETTING_KEY, value=c_text))
    else:
        records.c_row.value = c_text


def audit_details(records: Records, plan: Plan, **extra) -> dict:
    """What the audit row records: the wording shown, the consent version, the previous schema
    and display fields, and the ids the write moved."""
    return {
        "wording": WORDING,
        "consent_version": CONSENT_VERSION,
        "previous_schema": records.recorded_schema,
        "previous_display": {k: records.policy[k] for k in ("show_price", "show_image", "show_description",
                                                              "show_availability", "currency")},
        "display": {k: plan.c_value[k] for k in ("show_price", "show_image", "show_description",
                                                  "show_availability", "currency")},
        "on_site_count": len(plan.on_site),
        "changed": _ids(plan.changed),
        "dropped_inactive": _ids(plan.dropped_inactive),
        "categories_added": _ids(plan.categories_added),
        "cleaned": _ids(plan.cleaned),
        "aligned_into_c": _ids(plan.aligned_into_c),
        **extra,
    }


def _has_image_record():
    """The picture the site would show: a workspace product_image file for this product, at the
    product's own image_url (cards._row_cards refuses anything else)."""
    return exists().where(
        WorkspaceFile.tenant_id == Product.tenant_id,
        WorkspaceFile.kind == "product_image",
        WorkspaceFile.owner_id == cast(Product.id, String),
        WorkspaceFile.url == Product.image_url,
        WorkspaceFile.content_type.in_(IMAGE_TYPES))


async def view(db: AsyncSession, tid: uuid.UUID, records: Records) -> dict:
    """GET …/simple: what the switches show."""
    publication, policy = records.publication, records.policy
    active = await active_filing(db, tid, [*publication["products"], *policy["products"]])
    on_site = [x for x in publication["products"] if x in active]
    in_c = {x for x in policy["products"] if x in active}
    needs_align = sorted(_ids(set(on_site) ^ in_c))
    base = (Product.tenant_id == tid, medicines.on_site())
    total = int(await db.scalar(select(func.count()).select_from(Product).where(*base)) or 0)
    no_photo = int(await db.scalar(select(func.count()).select_from(Product).where(
        *base, ~_has_image_record())) or 0)
    return {
        "consent_version": CONSENT_VERSION,
        "wording": WORDING,
        "recorded_schema": records.recorded_schema,
        "show_prices": policy["show_price"],
        "show_images": policy["show_image"],
        "currency": policy["currency"],
        "on_site": _ids(on_site),
        "counts": {"active": total, "on_site": len(on_site), "no_photo": no_photo},
        "limit": LIMIT,
        "needs_align": needs_align,
        # Lists, category pages and each product's own address all read: C is recorded at v4
        # and holds exactly the products on the site.
        "public_ready": records.recorded_schema in cards.LINKED and not needs_align,
    }


# ── Routes ──────────────────────────────────────────────────────────────────────────────────

router = APIRouter(prefix="/simple")


async def _workspace(db: AsyncSession) -> uuid.UUID:
    from app.platform.site.simple_flag import simple_studio_enabled

    tid = current_tenant_id.get()
    if tid is None:
        raise HTTPException(422, NO_WORKSPACE_TEXT)
    if not await simple_studio_enabled(db, tid):
        raise HTTPException(404, OFF_TEXT)
    if "inventory" not in await get_active_modules(db):
        raise HTTPException(422, NO_INVENTORY_TEXT)
    return tid


def _check_wording(consent_version: str, wording: str) -> None:
    # A cached client that showed an older wording must reload: it can never record consent
    # under a text the owner was not shown (the same guard as the advanced panel's writer).
    if consent_version != CONSENT_VERSION or wording != WORDING:
        raise HTTPException(409, STALE_TEXT)


async def _lock(db: AsyncSession, tid: uuid.UUID) -> None:
    await db.execute(select(Tenant.id).where(Tenant.id == tid).with_for_update())


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: uuid.UUID
    on_site: StrictBool


class VisibilityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent_version: str = Field(max_length=120)
    wording: str = Field(max_length=120)
    changes: list[Change] = Field(min_length=1, max_length=LIMIT)

    @field_validator("changes")
    @classmethod
    def unique(cls, value: list[Change]) -> list[Change]:
        if len({c.product_id for c in value}) != len(value):
            raise ValueError(DUPLICATE_TEXT)
        return value


class DisplayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent_version: str = Field(max_length=120)
    wording: str = Field(max_length=120)
    show_prices: StrictBool
    show_images: StrictBool
    currency: str | None = Field(default=None, max_length=8)


@router.get("")
async def get_simple(db: AsyncSession = Depends(get_db), _=Depends(require_perm("site.design")),
                     __=Depends(require_perm("inventory"))):
    tid = await _workspace(db)
    return await view(db, tid, await load_records(db, tid))


@router.get("/products")
async def list_products(filter: str = Query("all", pattern="^(all|on|off|no_photo)$"),
                        q: str = Query("", max_length=100), page: int = Query(1, ge=1, le=10_000),
                        per_page: int = Query(50, ge=1, le=100),
                        db: AsyncSession = Depends(get_db), _=Depends(require_perm("site.design")),
                        __=Depends(require_perm("inventory"))):
    """Active products with what the switches need: the name in both languages, the price, the
    picture and whether the site can show it, and whether the product is on the site. A service's item has no switch here:
    the site shows the service."""
    tid = await _workspace(db)
    records = await load_records(db, tid)
    on_ids = list(records.publication["products"])
    has_image = _has_image_record()
    where = [Product.tenant_id == tid, Product.is_active.is_(True), Product.offering_id.is_(None)]
    if filter == "on":
        where += [Product.id.in_(on_ids), medicines.on_site()]
    elif filter == "off" and on_ids:
        where.append(or_(Product.id.not_in(on_ids), medicines.controlled()))
    elif filter == "no_photo":
        where.append(~has_image)
    text = q.strip()
    if text:
        like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append(or_(Product.name.ilike(like, escape="\\"), Product.name_en.ilike(like, escape="\\"),
                         Product.code.ilike(like, escape="\\"), Product.barcode.ilike(like, escape="\\")))
    total = int(await db.scalar(select(func.count()).select_from(Product).where(*where)) or 0)
    number, pages = cards.listing_page_bounds(total, per_page, page)
    rows = (await db.execute(
        select(Product.id, Product.name, Product.name_en, Product.retail_price, Product.image_url,
               has_image.label("has_image_record"), Product.category_id, Product.subcategory_id,
               medicines.controlled().label("controlled"), medicines.by_prescription().label("by_prescription"))
        .where(*where).order_by(Product.name, Product.id)
        .limit(per_page).offset((number - 1) * per_page))).all()
    on_set = set(on_ids)
    items = [{
        "id": str(r[0]), "name": r[1], "name_en": r[2] or None,
        "price": format(r[3], "f") if r[3] is not None else None,
        "image_url": r[4] or None, "has_image_record": bool(r[5]), "on_site": r[0] in on_set and not r.controlled,
        "category_id": str(r[6]) if r[6] else None, "subcategory_id": str(r[7]) if r[7] else None,
        # A medicine the site never shows, or shows without a way to order it (medicines.py).
        "medicine": "controlled" if r.controlled else "prescription" if r.by_prescription else None,
    } for r in rows]
    return {"items": items, "total": total, "page": number, "pages": pages}


@router.put("/products")
async def put_products(data: VisibilityIn, db: AsyncSession = Depends(get_db),
                       user=Depends(require_perm("site.design")), __=Depends(require_perm("inventory"))):
    """«يظهر في الموقع» for one product or many. Each change is an add or a remove, so two owners
    switching different products never overwrite each other: no edit token."""
    from app.platform.audit.service import log

    tid = await _workspace(db)
    _check_wording(data.consent_version, data.wording)
    await _lock(db, tid)
    records = await load_records(db, tid)
    plan = await plan_records(db, tid, records, changes=[(c.product_id, c.on_site) for c in data.changes])
    await write_records(db, tid, records, plan)
    await log(db, "site_product_visibility", "update", user.id, getattr(user, "full_name", None), None,
              audit_details(records, plan, requested=[{"product_id": str(c.product_id), "on_site": c.on_site}
                                                      for c in data.changes]))
    await db.commit()
    return {"on_site_count": len(plan.on_site), "changed": _ids(plan.changed),
            "unchanged": _ids(plan.unchanged), "dropped_inactive": _ids(plan.dropped_inactive),
            "categories_added": _ids(plan.categories_added)}


@router.put("/display")
async def put_display(data: DisplayIn, db: AsyncSession = Depends(get_db),
                      user=Depends(require_perm("site.design")), __=Depends(require_perm("inventory"))):
    """«اعرض الأسعار» and «اعرض الصور» for the whole shop. Also aligns C to the products on the
    site, so this is the write that repairs a workspace whose two lists drifted apart."""
    from app.platform.audit.service import log

    tid = await _workspace(db)
    _check_wording(data.consent_version, data.wording)
    await _lock(db, tid)
    records = await load_records(db, tid)
    plan = await plan_records(db, tid, records, show_prices=data.show_prices, show_images=data.show_images,
                              currency=data.currency)
    await write_records(db, tid, records, plan)
    await log(db, "site_product_display", "update", user.id, getattr(user, "full_name", None), None,
              audit_details(records, plan))
    await db.commit()
    return await view(db, tid, await load_records(db, tid))


# ── Selling without stock, for the whole shop (sf3 trial) ───────────────────────────────────

class BackorderIn(BaseModel):
    """«اسمح بالبيع لو مش متوفر» for every active product, and optionally one preparation time
    for all of them (products.lead_days_*); empty days leave each product's own."""
    model_config = ConfigDict(extra="forbid")
    days_min: int | None = Field(default=None, ge=0, le=90)
    days_max: int | None = Field(default=None, ge=0, le=90)


LEAD_DAYS_ORDER_TEXT = "مدة التجهيز: «من» لازم تكون أقل من «إلى» أو زيها."


async def backorder_view(db: AsyncSession, tid: uuid.UUID) -> dict:
    where = (Product.tenant_id == tid, Product.is_active.is_(True))
    row = (await db.execute(select(
        func.count(), func.count().filter(Product.allow_backorder.is_(True)),
        func.count().filter(Product.stock_status == "tracked"),
        func.count().filter(Product.lead_days_min.is_not(None)),
    ).where(*where))).one()
    # What is set now (sf6 trial: after a save the boxes went empty, and the owner could not see
    # that 5 products differ): how many active products take each preparation time, most first.
    groups = (await db.execute(select(Product.lead_days_min, Product.lead_days_max, func.count()).where(
        *where, Product.lead_days_min.is_not(None)).group_by(Product.lead_days_min, Product.lead_days_max)
        .order_by(func.count().desc(), Product.lead_days_min, Product.lead_days_max))).all()
    return {"products": int(row[0]), "allowed": int(row[1]), "tracked": int(row[2]), "with_days": int(row[3]),
            "lead_days": [{"days_min": int(lo), "days_max": int(hi), "count": int(n)} for lo, hi, n in groups]}


@router.get("/backorder")
async def get_backorder(db: AsyncSession = Depends(get_db), _=Depends(require_perm("site.design")),
                        __=Depends(require_perm("inventory"))):
    """How many active products there are, how many may be sold without stock, how many count
    their stock (the switch only matters for those), and how many say how long they take."""
    return await backorder_view(db, await _workspace(db))


@router.put("/backorder")
async def put_backorder(data: BackorderIn, db: AsyncSession = Depends(get_db),
                        user=Depends(require_perm("site.design")), __=Depends(require_perm("inventory"))):
    """The per-product «السماح بالبيع عند نفاد المخزون» turned on for every active product at once,
    with the preparation time when given. One audit row with how many products changed."""
    from sqlalchemy import update

    from app.platform.audit.service import log

    lo = data.days_min if data.days_min is not None else data.days_max
    hi = data.days_max if data.days_max is not None else data.days_min
    if lo is not None and hi < lo:
        raise HTTPException(422, LEAD_DAYS_ORDER_TEXT)
    tid = await _workspace(db)
    where = (Product.tenant_id == tid, Product.is_active.is_(True))
    values: dict = {"allow_backorder": True}
    changed = Product.allow_backorder.is_not(True)
    if lo is not None:
        values.update(lead_days_min=lo, lead_days_max=hi)
        changed = or_(changed, Product.lead_days_min.is_distinct_from(lo), Product.lead_days_max.is_distinct_from(hi))
    result = await db.execute(update(Product).where(*where, changed).values(**values)
                              .execution_options(synchronize_session=False))
    count = int(result.rowcount or 0)
    await log(db, "product", "bulk_backorder", user.id, getattr(user, "full_name", None), None,
              {"changed": count, "days_min": lo, "days_max": hi}, "البيع لو مش متوفر لكل المنتجات")
    await db.commit()
    return {**await backorder_view(db, tid), "changed": count}
