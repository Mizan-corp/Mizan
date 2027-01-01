"""Product service — business logic for products, categories, subcategories, barcodes."""
import os
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import HTTPException
from sqlalchemy import String, cast, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import BusinessError, ConflictError, NotFoundError
from app.core.pagination import Page
from app.activities.general.modules.inventory.models.product import (
    Category,
    Product,
    ProductBarcode,
    Subcategory,
    category_photo_owner,
)
from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.framework import idempotency
from app.platform.auth.models.user import User
from app.activities.general.modules.inventory.schemas.product import (
    CategoryCreate,
    CategoryOut,
    MoveProduct,
    ProductBarcodeCreate,
    ProductBarcodeOut,
    ProductCreate,
    ProductOut,
    ProductUpdate,
    SubcategoryCreate,
    SubcategoryOut,
)
from app.activities.general.modules.inventory.services import service_items, stock
from app.activities.general.modules.inventory.services.address_key import address_key, split_key, without_marks
from app.platform.audit.service import changed, log as audit_log, with_names
from app.platform.permissions.access import can
from app.platform.permissions.branches import Branches, readable
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

# Who reads the catalogue (INV-8): whoever sells, buys, moves stock or reports on it, so a cashier
# still finds what to sell. Costs (the last purchase price and the average cost) only to those who
# value stock; the others get them as null.
READ_PERMISSIONS = ("inventory", "purchases", "operations", "pos", "sales", "quotations", "reports")
COST_PERMISSIONS = ("inventory", "purchases", "reports")

PRODUCT_NOT_FOUND = "الصنف غير موجود"
CATEGORY_NOT_FOUND = "التصنيف غير موجود"
SUBCATEGORY_NOT_FOUND = "التصنيف الفرعي غير موجود"
BARCODE_NOT_FOUND = "الباركود غير موجود"
NO_ACTIVE_PRODUCT_FOR_BARCODE = "لا يوجد صنف نشط بهذا الباركود"


def sees_costs(user: User | None) -> bool:
    return user is not None and can(user, *COST_PERMISSIONS)


def for_viewer(out, user: User | None, mask=None):
    """A product schema as `user` may see it: without costs unless they hold a cost permission, and
    with sensitive fields masked by `mask` (framework.fields.masker)."""
    if not sees_costs(user):
        out.cost_price = None
        out.avg_cost = None
    if mask is not None:
        out.extra = mask(out.extra)
    return out


async def _commit_or_conflict(db: AsyncSession, message: str, record=None) -> None:
    """Commit, with what `record()` writes in the audit trail once the row is in; a unique index refusing
    the row (two requests at once) is a 409, not a 500."""
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ConflictError(message) from None
    if record is not None:
        await record()
    await db.commit()


# What a product's ids name, for its audit rows.
FILED_IN = {"category_id": "categories", "subcategory_id": "subcategories", "brand_id": "brands"}


# ── Categories ──────────────────────────────────────────────────────────────

def _category_taken(name: str) -> str:
    return f"يوجد تصنيف باسم «{name}» بالفعل"


def _subcategory_taken(name: str) -> str:
    return f"يوجد تصنيف فرعي باسم «{name}» في هذا التصنيف بالفعل"


async def _ensure_category_name_free(db: AsyncSession, name: str, own_id: uuid.UUID | None = None) -> None:
    q = select(Category.id).where(Category.name == name)
    if own_id:
        q = q.where(Category.id != own_id)
    if await db.scalar(q.limit(1)):
        raise ConflictError(_category_taken(name))


def _keep_address(row: Category | Subcategory, new_name: str) -> None:
    """Before a rename: remember the address the category's page leaves (/category/<address>)."""
    previous = previous_addresses(row.slug, row.name, row.previous_slugs, row.slug, new_name)
    if previous is not None:
        row.previous_slugs = previous


async def list_categories(db: AsyncSession) -> list[CategoryOut]:
    return (await db.execute(
        select(Category).order_by(func.nullif(Category.code, '').asc().nullslast(), Category.name)
    )).scalars().all()


async def create_category(db: AsyncSession, data: CategoryCreate, current_user_id: uuid.UUID) -> CategoryOut:
    await _ensure_category_name_free(db, data.name)
    cat = Category(name=data.name, name_en=data.name_en or None, code=data.code or None,
                   image_url=data.image_url or None)
    db.add(cat)
    await _commit_or_conflict(db, _category_taken(data.name), lambda: audit_log(
        db, "category", "create", current_user_id, None, cat.id, {"name": cat.name}))
    await db.refresh(cat)
    return cat


async def update_category(db: AsyncSession, cat_id: uuid.UUID, data: CategoryCreate, current_user_id: uuid.UUID) -> CategoryOut:
    result = await db.execute(select(Category).where(Category.id == cat_id))
    cat = result.scalar_one_or_none()
    if not cat:
        raise NotFoundError(CATEGORY_NOT_FOUND)
    await _ensure_category_name_free(db, data.name, cat_id)
    _keep_address(cat, data.name)
    before = {"name": cat.name, "name_en": cat.name_en, "code": cat.code}
    cat.name = data.name
    cat.code = data.code or None
    if "name_en" in data.model_fields_set:  # not sent: a screen that doesn't show it keeps it
        cat.name_en = data.name_en or None
    changes = changed(before, {k: getattr(cat, k) for k in before})
    await _commit_or_conflict(db, _category_taken(data.name), (lambda: audit_log(
        db, "category", "update", current_user_id, None, cat_id, {"category": before["name"], **changes})) if changes else None)
    await db.refresh(cat)
    return cat


async def delete_category(db: AsyncSession, cat_id: uuid.UUID, user_id: uuid.UUID) -> None:
    from sqlalchemy import text as sqlt

    result = await db.execute(select(Category).where(Category.id == cat_id))
    cat = result.scalar_one_or_none()
    if not cat:
        raise NotFoundError(CATEGORY_NOT_FOUND)
    # A product counts whether it is filed under the category itself or under one of its
    # subcategories (v145): the category is the product's own column now, and the subcategory
    # join is kept so a row written before that column existed still blocks the delete.
    count = await db.scalar(sqlt(
        "SELECT COUNT(*) FROM products p LEFT JOIN subcategories s ON s.id = p.subcategory_id "
        "WHERE p.tenant_id = :tid AND (p.category_id = :id OR s.category_id = :id) AND p.is_active = true"
    ), {"tid": bound_tenant_id(), "id": cat_id})
    if count and count > 0:
        raise BusinessError(f"لا يمكن حذف التصنيف — يوجد {count} منتج نشط مرتبط به")
    # Detach soft-deleted (inactive) products so FK RESTRICT doesn't block deletion: first their
    # subcategory (it goes with the category), then the category itself.
    await db.execute(sqlt(
        "UPDATE products SET subcategory_id = NULL FROM subcategories s WHERE products.tenant_id = :tid"
        " AND s.category_id = :id AND products.subcategory_id = s.id AND products.is_active = false"
    ), {"tid": bound_tenant_id(), "id": cat_id})
    await db.execute(sqlt(
        "UPDATE products SET category_id = NULL WHERE tenant_id = :tid AND category_id = :id AND is_active = false"
    ), {"tid": bound_tenant_id(), "id": cat_id})
    await audit_log(db, "category", "delete", user_id, None, cat_id, {"name": cat.name})
    from app.framework import files

    await files.remove(db, kind="product_image", owner_id=category_photo_owner(cat_id))
    await db.delete(cat)
    await db.commit()


async def _category(db: AsyncSession, cat_id: uuid.UUID) -> Category:
    cat = (await db.execute(select(Category).where(Category.id == cat_id))).scalar_one_or_none()
    if not cat:
        raise NotFoundError(CATEGORY_NOT_FOUND)
    return cat


async def _bring_to_site(db: AsyncSession, **which) -> None:
    """A product on the site brings its category there (storefront/simple.py)."""
    from app.activities.general.modules.inventory.storefront.simple import bring_categories

    await db.flush()
    await bring_categories(db, bound_tenant_id(), **which)


async def upload_category_image(db: AsyncSession, cat_id: uuid.UUID, content: bytes, filename: str,
                                content_type: str) -> Category:
    """The photo a category shows on the site, in place of one of its products' (storefront/rows.py)."""
    cat = await _category(db, cat_id)
    cat.image_url = await _store_photo(db, content, category_photo_owner(cat_id), filename, content_type)
    await _bring_to_site(db, categories={cat_id})
    await db.commit()
    await db.refresh(cat)
    return cat


async def remove_category_image(db: AsyncSession, cat_id: uuid.UUID) -> None:
    from app.framework import files

    cat = await _category(db, cat_id)
    await files.remove(db, kind="product_image", owner_id=category_photo_owner(cat_id))
    cat.image_url = None
    await db.commit()


# ── Subcategories ────────────────────────────────────────────────────────────

async def list_subcategories(db: AsyncSession, category_id: uuid.UUID | None = None) -> list[SubcategoryOut]:
    q = select(Subcategory)
    if category_id:
        q = q.where(Subcategory.category_id == category_id)
    q = q.order_by(func.nullif(Subcategory.code, '').asc().nullslast(), Subcategory.name)
    return (await db.execute(q)).scalars().all()


async def _check_subcategory(db: AsyncSession, data: SubcategoryCreate, own_id: uuid.UUID | None = None) -> None:
    """The category is the workspace's (an id from elsewhere is a 404, not a foreign-key error), and
    no other subcategory of it has the name (the same name may sit under two categories)."""
    if not await db.scalar(select(Category.id).where(Category.id == data.category_id)):
        raise NotFoundError(CATEGORY_NOT_FOUND)
    q = select(Subcategory.id).where(Subcategory.category_id == data.category_id, Subcategory.name == data.name)
    if own_id:
        q = q.where(Subcategory.id != own_id)
    if await db.scalar(q.limit(1)):
        raise ConflictError(_subcategory_taken(data.name))


async def create_subcategory(db: AsyncSession, data: SubcategoryCreate, user_id: uuid.UUID) -> SubcategoryOut:
    await _check_subcategory(db, data)
    sub = Subcategory(category_id=data.category_id, name=data.name, name_en=data.name_en or None,
                      code=data.code or None)
    db.add(sub)
    await _commit_or_conflict(db, _subcategory_taken(data.name), lambda: audit_log(
        db, "category", "create", user_id, None, sub.id, {"name": sub.name}))
    await db.refresh(sub)
    return sub


async def update_subcategory(db: AsyncSession, sub_id: uuid.UUID, data: SubcategoryCreate, user_id: uuid.UUID) -> SubcategoryOut:
    result = await db.execute(select(Subcategory).where(Subcategory.id == sub_id))
    sub = result.scalar_one_or_none()
    if not sub:
        raise NotFoundError(SUBCATEGORY_NOT_FOUND)
    await _check_subcategory(db, data, sub_id)
    _keep_address(sub, data.name)
    before = {"name": sub.name, "name_en": sub.name_en, "code": sub.code, "category_id": sub.category_id}
    sub.name = data.name
    sub.category_id = data.category_id
    sub.code = data.code or None
    if "name_en" in data.model_fields_set:
        sub.name_en = data.name_en or None
    changes = await with_names(db, changed(before, {k: getattr(sub, k) for k in before}), {"category_id": "categories"})
    await _commit_or_conflict(db, _subcategory_taken(data.name), (lambda: audit_log(
        db, "category", "update", user_id, None, sub_id, {"category": before["name"], **changes})) if changes else None)
    await db.refresh(sub)
    return sub


async def delete_subcategory(db: AsyncSession, sub_id: uuid.UUID, user_id: uuid.UUID) -> None:
    from sqlalchemy import text as sqlt

    result = await db.execute(select(Subcategory).where(Subcategory.id == sub_id))
    sub = result.scalar_one_or_none()
    if not sub:
        raise NotFoundError(SUBCATEGORY_NOT_FOUND)
    count = await db.scalar(sqlt(
        "SELECT COUNT(*) FROM products WHERE tenant_id = :tid AND subcategory_id = :id AND is_active = true"
    ), {"tid": bound_tenant_id(), "id": sub_id})
    if count and count > 0:
        raise BusinessError(f"لا يمكن حذف التصنيف الفرعي — يوجد {count} منتج نشط مرتبط به")
    # Detach soft-deleted (inactive) products so FK RESTRICT doesn't block deletion
    await db.execute(sqlt("UPDATE products SET subcategory_id = NULL WHERE tenant_id = :tid AND subcategory_id = :id"
                          " AND is_active = false"), {"tid": bound_tenant_id(), "id": sub_id})
    await audit_log(db, "category", "delete", user_id, None, sub_id, {"name": sub.name})
    await db.delete(sub)
    await db.commit()


# ── Products ─────────────────────────────────────────────────────────────────

def product_filters(search: str | None = None, subcategory_id: uuid.UUID | None = None,
                    category_id: uuid.UUID | None = None, status: str = "active", ids: list[uuid.UUID] | None = None,
                    kind: str | None = None) -> list:
    """The WHERE clauses of a product list: the page's and its Excel download's."""
    where = {"active": [Product.is_active], "inactive": [Product.is_active.is_(False)], "all": []}[status][:]
    if ids:
        where.append(Product.id.in_(ids))
    if kind:
        where.append(Product.kind == kind)
    if search:
        like = f"%{search}%"
        # Either name, code, barcode, or any of the activity's fields (a drug's scientific name…).
        where.append(or_(Product.name.ilike(like), Product.name_en.ilike(like), Product.code.ilike(like), Product.barcode.ilike(like),
                         cast(Product.extra, String).ilike(like)))
    if subcategory_id:
        where.append(Product.subcategory_id == subcategory_id)
    if category_id:
        # The product's own category (v145), or - for a row written before that column - the
        # category of the subcategory it sits in. A product filed under a child belongs to the
        # parent too, which is what makes the catalogue's category filter work for both shapes.
        where.append(or_(
            Product.category_id == category_id,
            Product.subcategory_id.in_(select(Subcategory.id).where(Subcategory.category_id == category_id)),
        ))
    return where


StockState = Literal["in_stock", "low_stock", "out_of_stock", "out_here", "low_here", "uncounted"]


async def in_stock_state(db: AsyncSession, warehouse_id: uuid.UUID, state: StockState) -> list:
    """The WHERE clauses that keep the products in one state in a branch, as its stock screen marks them
    (`stockStatus`, the inventory module's lib.ts): the page's and its Excel download's."""
    from app.activities.general.modules.inventory.models.warehouse_product_status import WarehouseProductStatus

    counted = Product.id.in_(select(WarehouseProductStatus.product_id).where(
        WarehouseProductStatus.warehouse_id == warehouse_id, WarehouseProductStatus.status == "tracked"))
    if state == "uncounted":
        return [Product.kind != stock.SERVICE, Product.never_count.is_(False), ~counted]
    named = {r.id: r.state if r.state != "low" else "out_of_stock" if r.qty <= 0 else "low_stock"
             for r in await stock.branch_low_stock(db, warehouse_id)}
    of_state = Product.id.not_in(named) if state == "in_stock" else Product.id.in_([i for i, s in named.items() if s == state])
    return [Product.kind != stock.SERVICE, counted, of_state]


async def list_products(
    db: AsyncSession,
    search: str | None = None,
    subcategory_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 50,
    current_user: User | None = None,
    status: str = "active",
    ids: list[uuid.UUID] | None = None,
    for_sale: bool = False,
    stock_state: StockState | None = None,
    kind: str | None = None,
) -> Page:
    """One page of the products with their stock (the branch's, or the company's) and the total:
    the active ones, or (`status` inactive / all) the stopped ones too. Costs are null unless the
    user may see them. `for_sale`: the branch's stock is what can be sold of it, the rest beside it.
    `stock_state` keeps to one state in the branch, before the page is cut."""
    from app.activities.general.modules.inventory.models.stock_balance import StockBalance
    from app.activities.general.modules.inventory.models.warehouse_product_status import WarehouseProductStatus
    if current_user and warehouse_id:
        await readable(db, current_user, warehouse_id)
    where = product_filters(search, subcategory_id, category_id, status, ids, kind)
    if stock_state and warehouse_id:
        where += await in_stock_state(db, warehouse_id, stock_state)
    base_q = select(Product).where(*where)
    count_q = select(func.count(Product.id)).where(*where)

    base_q = base_q.order_by(func.nullif(Product.code, '').asc().nullslast(), Product.name)

    total = (await db.execute(count_q)).scalar_one() or 0
    pages = max(1, (total + page_size - 1) // page_size)
    offset = (page - 1) * page_size
    products = (await db.execute(base_q.offset(offset).limit(page_size))).scalars().all()

    from app.activities.general.modules.inventory.schemas.product import ProductOutWithBalance

    from app.framework.fields import masker

    mask = await masker(db, "product", current_user)
    items_out: list[ProductOutWithBalance] = []
    for p in products:
        items_out.append(for_viewer(ProductOutWithBalance.model_validate(p), current_user, mask))

    product_ids = [p.id for p in products]
    if product_ids:
        # The maintained balances (the sum of the movements, services/stock.apply_movement).
        # Only where a branch has counted them: null elsewhere, never zero (services/stock.py).
        bal_q = select(WarehouseProductStatus.product_id, func.coalesce(func.sum(StockBalance.qty), 0)) \
            .outerjoin(StockBalance, (StockBalance.product_id == WarehouseProductStatus.product_id)
                       & (StockBalance.warehouse_id == WarehouseProductStatus.warehouse_id)) \
            .where(WarehouseProductStatus.product_id.in_(product_ids), WarehouseProductStatus.status == "tracked")
        if warehouse_id:
            bal_q = bal_q.where(WarehouseProductStatus.warehouse_id == warehouse_id)
        bal_rows = (await db.execute(bal_q.group_by(WarehouseProductStatus.product_id))).all()
        balances = {str(r[0]): Decimal(str(r[1])) for r in bal_rows}
        for po in items_out:
            po.current_qty = balances.get(str(po.id))
            if warehouse_id:
                po.stock_status = "tracked" if str(po.id) in balances else "untracked"
        if warehouse_id and for_sale:
            unsold = await stock.not_for_sale(db, product_ids, warehouse_id) or {}
            undated = await stock.sold_undated(db, product_ids, warehouse_id)
            for po in items_out:
                cut = unsold.get((po.id, warehouse_id))
                if cut and po.current_qty is not None:
                    po.expired_qty, po.held_qty, po.needs_date_qty = cut["expired"], cut["held"], cut["needs_date"]
                    po.current_qty -= sum(cut.values())
                if n := undated.get((po.id, warehouse_id)):
                    po.undated_qty = n

    return Page(items=items_out, total=total, page=page, size=page_size, pages=pages)


async def _clean_extra(db: AsyncSession, extra: dict | None, current: dict | None = None) -> dict:
    """A product's extra values, checked against the workspace's product fields (ADR-006 phase 4)."""
    from app.framework.fields import clean_extra
    from app.framework.hooks import workspace_activity

    return await clean_extra(db, "product", extra, await workspace_activity(db), current=current)


def _barcode_taken(barcode: str, name: str) -> str:
    return f"الباركود «{barcode}» مستخدم للصنف «{name}»"


def _barcode_in_use(barcode: str | None) -> str:
    """What a unique index refusing a product's barcode (two saves at once) says."""
    return f"الباركود «{barcode}» مستخدم لصنف آخر" if barcode else "تعذّر حفظ الصنف: يتعارض مع صنف آخر"


async def ensure_barcode_free(db: AsyncSession, barcode: str | None, product_id: uuid.UUID | None = None) -> None:
    """A barcode identifies one active product of the workspace, as its main barcode or one of its
    extra ones (a scan must find one product). `product_id`: the product it is for (its own
    barcodes don't count). Inactive products' main barcodes may be reused."""
    if not barcode:
        return
    others = [Product.is_active]
    if product_id:
        others.append(Product.id != product_id)
    name = await db.scalar(select(Product.name).where(Product.barcode == barcode, *others).limit(1))
    if name is None:
        name = await db.scalar(select(Product.name).join(ProductBarcode, ProductBarcode.product_id == Product.id)
                               .where(ProductBarcode.barcode == barcode, *others).limit(1))
    if name is not None:
        raise ConflictError(_barcode_taken(barcode, name))


def clean_slug(value: str) -> str | None:
    """A public address segment: lowercase, one dash between words, letters and
    digits only (Arabic kept). An empty result means the product has no public
    address yet; it is never an error."""
    return address_key(str(value)) or None


SLUG_NEEDS_TEXT = "عنوان الصفحة يحتاج حروفًا أو أرقامًا (مثل dell-latitude-5490)"


def _slug_taken(slug: str, name: str) -> str:
    return f"عنوان الصفحة «{slug}» مستخدم للصنف «{name}»"


PREVIOUS_ADDRESSES_KEPT = 5


def previous_addresses(slug: str | None, name: str | None, kept: list | None,
                       new_slug: str | None, new_name: str | None) -> list[str] | None:
    """The addresses a product's page used to answer on, newest first, after a save that
    moves it; None when the save leaves the address where it is.

    The page answers on the product's own address, or on its name's address while it has
    none, so setting a first address, changing it, clearing it, or renaming a product
    that has none all move the page. The address it leaves is kept so links already out
    there (shared, bookmarked, indexed) redirect to the new one instead of answering 404
    (website storefront: moved_route_item_slug). Kept addresses never block another
    product from taking one: an address a product answers on now always wins."""
    before = clean_slug(slug or name or "")
    after = clean_slug(new_slug or new_name or "")
    if not before or before == after:
        return None
    # Until its name's marks were dropped, a product without an address answered on the split name.
    split = [] if slug else [split_key(name)]
    older = [s for s in [*split, *(kept or [])] if isinstance(s, str) and s and s not in (before, after)]
    return [before, *dict.fromkeys(older)][:PREVIOUS_ADDRESSES_KEPT]


def typed_slug(value: str | None) -> str | None:
    """The address the owner typed, normalized; None when nothing was typed.

    Something typed that has no letter or digit left once normalized ("---", "!!") is
    refused rather than dropped: the owner asked for an address and must not be left
    believing the product has one."""
    if value is None or not str(value).strip():
        return None
    slug = clean_slug(value)
    if slug is None:
        raise HTTPException(422, SLUG_NEEDS_TEXT)
    return slug


async def ensure_slug_free(db: AsyncSession, slug: str, exclude_id: uuid.UUID | None = None) -> None:
    """Two products must never answer the same public address. The unique index
    is the backstop for a race; this is the message that names the problem.

    A product without an address of its own answers on its name's address, and a
    stored address wins over a name (storefront/cards.resolve_route_item_slug), so
    taking another active product's name address would silently move that product's
    page to this one. That is refused too."""
    others = [Product.id != exclude_id] if exclude_id is not None else []
    name = await db.scalar(select(Product.name).where(func.lower(Product.slug) == slug, *others).limit(1))
    if name is None:
        # Narrow in SQL on every word of the address, then compare the exact key.
        words = [w for w in slug.split("-") if w][:6]
        rows = (await db.execute(select(Product.name).where(
            Product.slug.is_(None), Product.is_active.is_(True), *others,
            *[func.lower(without_marks(Product.name)).contains(w, autoescape=True) for w in words]).limit(50))).scalars().all()
        name = next((n for n in rows if clean_slug(n) == slug), None)
    if name is not None:
        raise ConflictError(_slug_taken(slug, name))


async def public_address(db: AsyncSession, slug: str | None, name: str | None,
                         product_id: uuid.UUID | None) -> dict:
    """What the product form shows under «عنوان الصفحة»: the full public address the
    product page answers on, the address as it will be saved, and why it can't be,
    with the same rules the save applies. Without a typed address the product's page
    is addressed by its name (`from_name`), which follows the name if it changes."""
    from app.platform.site.service import public_product_base

    out = {"base": await public_product_base(db), "slug": None, "from_name": False, "error": None}
    try:
        out["slug"] = typed_slug(slug)
    except HTTPException as exc:
        return {**out, "error": exc.detail}
    if out["slug"] is None:
        return {**out, "slug": clean_slug(name or ""), "from_name": True}
    try:
        await ensure_slug_free(db, out["slug"], product_id)
    except ConflictError as exc:
        out["error"] = exc.detail
    return out


async def _check_brand_exists(db: AsyncSession, brand_id: uuid.UUID | None) -> None:
    from app.activities.general.modules.inventory.models.product import Brand

    if brand_id is not None and await db.scalar(select(Brand.id).where(Brand.id == brand_id)) is None:
        raise HTTPException(422, "الماركة دي مش موجودة. اختار ماركة من القايمة أو ضيفها.")


async def _check_subcategory_exists(db: AsyncSession, subcategory_id: uuid.UUID | None) -> None:
    if subcategory_id and not await db.scalar(select(Subcategory.id).where(Subcategory.id == subcategory_id)):
        raise NotFoundError(SUBCATEGORY_NOT_FOUND)


async def _check_category_exists(db: AsyncSession, category_id: uuid.UUID | None) -> None:
    if category_id and not await db.scalar(select(Category.id).where(Category.id == category_id)):
        raise NotFoundError(CATEGORY_NOT_FOUND)


async def _filing_category(db: AsyncSession, subcategory_id: uuid.UUID | None,
                           category_id: uuid.UUID | None) -> uuid.UUID | None:
    """The category a product is filed under: the subcategory's own category when a subcategory is
    given (so the two can never disagree), otherwise the category as given. Both are checked to be
    this workspace's, so an id from elsewhere is a 404 rather than a foreign-key error."""
    if subcategory_id:
        sub = await db.scalar(select(Subcategory).where(Subcategory.id == subcategory_id))
        if not sub:
            raise NotFoundError(SUBCATEGORY_NOT_FOUND)
        return sub.category_id
    await _check_category_exists(db, category_id)
    return category_id


async def _all_branches(db: AsyncSession) -> list[uuid.UUID]:
    return list((await db.execute(select(Warehouse.id))).scalars().all())


async def _set_stock_kind(db: AsyncSession, p: Product, payload: dict) -> None:
    """The changes to what the product is to the stock, taken out of `payload`: a service has none, one the
    owner won't count claims no quantity, and tracking switched by hand counts it at zero, or nowhere."""
    kind, tracked, never = payload.pop("kind", None), payload.pop("stock_status", None), payload.pop("never_count", None)
    if kind is not None and kind != p.kind:
        if kind == stock.SERVICE:
            if await db.scalar(text("SELECT 1 FROM stock_balances WHERE tenant_id = :t AND product_id = :p AND qty <> 0 LIMIT 1"),
                               {"t": bound_tenant_id(), "p": p.id}):
                raise HTTPException(409, f"«{p.name}» ليه رصيد في المخزن، والخدمة مالهاش مخزون. صفّر رصيده بالجرد الأول.")
            if await db.scalar(text(f"SELECT 1 FROM {stock.ON_THE_WAY} w WHERE tenant_id = :tid AND product_id = :p LIMIT 1"), {"tid": bound_tenant_id(), "p": p.id}):
                raise HTTPException(409, f"«{p.name}» منه بضاعة في الطريق بين فروعك. استلمها الأول.")
        elif await db.scalar(text("SELECT 1 WHERE EXISTS (SELECT 1 FROM sale_items WHERE tenant_id = :t AND product_id = :p) "
                                  "OR EXISTS (SELECT 1 FROM storefront_order_items WHERE tenant_id = :t AND product_id = :p)"),
                             {"t": bound_tenant_id(), "p": p.id}):
            raise HTTPException(409, f"«{p.name}» اتباعت كخدمة قبل كده. ضيف صنف جديد للبضاعة.")
        p.kind = kind
        await db.flush()
        await stock.forget(db, p.id)
    if p.kind == stock.SERVICE:
        p.never_count = False
        return
    if never and not p.never_count:
        await stock.forget(db, p.id)
        tracked = None
    if never is not None:
        p.never_count = never
        await db.flush()
    if tracked is not None and tracked != p.stock_status:
        if tracked == "tracked":
            await stock.mark_known(db, p.id, await _all_branches(db))
        else:
            await stock.forget(db, p.id)


async def _open_stock(db: AsyncSession, p: Product, qty: Decimal, warehouse_id: uuid.UUID | None, user: User) -> None:
    """A new product's first count, given while adding it."""
    from app.activities.general.modules.inventory.schemas.stock import CountIn
    from app.activities.general.modules.inventory.services import counting
    from app.dependencies import require_open_period, verify_warehouse_access

    await require_open_period(db, user)
    if warehouse_id is None:
        branches = (await db.execute(select(Warehouse.id).where(Warehouse.is_active).limit(2))).scalars().all()
        if len(branches) != 1:
            raise HTTPException(422, "اختار الكمية دي في أنهي فرع." if branches else "ضيف فرع أو مخزن الأول، وبعدين اكتب الكمية.")
        warehouse_id = branches[0]
    await verify_warehouse_access(db, user, warehouse_id)
    await counting.count(db, CountIn(warehouse_id=warehouse_id, items=[{"product_id": p.id, "qty": qty, "unit_cost": p.cost_price or None}]), user)


async def add_product(db: AsyncSession, data: ProductCreate, user: User, *, by_itself: bool = False) -> Product:
    """A new product, with its first count when a quantity is given. The caller commits. `by_itself`: a module makes it for its
    own use, as repairs does the item labour is sold as; nobody added it, so the activity log leaves it out of «المهم»."""
    payload = data.model_dump(exclude={"kind", "stock_status", "never_count", "opening_qty", "opening_warehouse_id", "client_id"})
    if data.opening_qty is not None and (data.kind == stock.SERVICE or data.never_count):
        raise HTTPException(422, "الخدمة مالهاش كمية." if data.kind == stock.SERVICE else "صنف ما بيتعدّش ومكتوب له كمية: اختار واحدة منهم.")
    for key in ("code", "barcode", "name_en", "warranty", "warranty_en", "description", "description_en"):
        if not (payload.get(key) or "").strip():
            payload[key] = None
    payload["category_id"] = await _filing_category(db, data.subcategory_id, data.category_id)
    await _check_brand_exists(db, data.brand_id)
    await ensure_barcode_free(db, payload["barcode"])
    payload["extra"] = await _clean_extra(db, payload.get("extra"))
    payload["slug"] = typed_slug(payload.get("slug"))
    if payload["slug"]:
        await ensure_slug_free(db, payload["slug"])
    p = Product(**payload, kind=data.kind, never_count=data.never_count and data.kind != stock.SERVICE, stock_status="untracked")
    db.add(p)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ConflictError(_barcode_in_use(payload["barcode"])) from None
    await audit_log(db, "product", "create", user.id, user.full_name, p.id,
                    {"product": p.name, "retail_price": str(p.retail_price), "cost_price": str(p.cost_price),
                     **({"by_itself": True} if by_itself else {})})
    if data.opening_qty is not None:
        await _open_stock(db, p, data.opening_qty, data.opening_warehouse_id, user)
    elif data.stock_status == "tracked" and data.kind != stock.SERVICE:
        await stock.mark_known(db, p.id, await _all_branches(db))
    return p


async def create_product(db: AsyncSession, data: ProductCreate, user: User, key: str | None = None) -> ProductOut | dict:
    """`key` is the attempt's (app/framework/idempotency.py): sent again, it gets the first answer."""
    if (first := await idempotency.claim(db, "product.create", key, data.model_dump(exclude={"client_id"}), user.id)) is not None:
        return first
    p = await add_product(db, data, user)

    async def keep() -> None:
        if key:
            await db.refresh(p)
            await idempotency.remember(db, "product.create", key, ProductOut.model_validate(p))

    await _commit_or_conflict(db, _barcode_in_use(p.barcode), keep)
    await db.refresh(p)
    return p


async def get_product_by_barcode(db: AsyncSession, barcode: str) -> Product:
    """The active product a scanned code belongs to: its main barcode first, then its extra ones.
    Inactive products are never found; should old data hold one code twice, the first is taken."""
    p = (await db.execute(select(Product).where(Product.barcode == barcode, Product.is_active)
                          .order_by(Product.created_at, Product.id).limit(1))).scalars().first()
    if p:
        return p
    p = (await db.execute(
        select(Product)
        .join(ProductBarcode, ProductBarcode.product_id == Product.id)
        .where(ProductBarcode.barcode == barcode, Product.is_active)
        .order_by(Product.created_at, Product.id).limit(1)
    )).scalars().first()
    if not p:
        raise NotFoundError(NO_ACTIVE_PRODUCT_FOR_BARCODE)
    return p


async def get_product(db: AsyncSession, product_id: uuid.UUID) -> Product:
    result = await db.execute(
        select(Product)
        .options(selectinload(Product.barcodes))
        .where(Product.id == product_id)
    )
    p = result.scalar_one_or_none()
    if not p:
        raise NotFoundError(PRODUCT_NOT_FOUND)
    return p


async def update_product(
    db: AsyncSession,
    product_id: uuid.UUID,
    data: ProductUpdate,
    current_user: User,
) -> ProductOut:
    result = await db.execute(select(Product).where(Product.id == product_id))
    p = result.scalar_one_or_none()
    if not p:
        raise NotFoundError(PRODUCT_NOT_FOUND)
    payload = data.model_dump(exclude_none=True)
    if payload.pop("clear_subcategory", False) and "subcategory_id" not in payload:
        payload["subcategory_id"] = None
    if payload.pop("clear_category", False) and "category_id" not in payload:
        # Unfiling the product unfiles its subcategory too: a subcategory cannot outlive the
        # category it belongs to.
        payload["category_id"] = None
        payload["subcategory_id"] = None
    for key in ("code", "barcode", "name_en", "warranty", "warranty_en", "description", "description_en"):
        if key in payload and not (payload[key] or "").strip():
            payload[key] = None  # "" clears it
    # The brand and the previous price (ADR-020 P2-D1): null keeps them, clear_* takes them off.
    if payload.pop("clear_brand", False) and "brand_id" not in payload:
        payload["brand_id"] = None
    elif "brand_id" in payload:
        await _check_brand_exists(db, payload["brand_id"])
    if payload.pop("clear_compare_at", False) and "compare_at_price" not in payload:
        payload["compare_at_price"] = None
    if payload.pop("clear_lead_days", False) and "lead_days_min" not in payload:
        payload["lead_days_min"] = payload["lead_days_max"] = None
    if payload.get("subcategory_id"):
        # The subcategory decides the category; the two are always consistent.
        payload["category_id"] = await _filing_category(db, payload["subcategory_id"], None)
    elif "category_id" in payload:
        await _check_category_exists(db, payload["category_id"])
        current_sub = payload.get("subcategory_id", p.subcategory_id)
        if current_sub and payload["category_id"] is not None:
            owner = await db.scalar(select(Subcategory.category_id).where(Subcategory.id == current_sub))
            if owner != payload["category_id"]:
                # The refinement no longer belongs to the category it is being filed under.
                payload["subcategory_id"] = None
    if "slug" in payload:
        # Only a sent address changes it ("" clears it, back to the name's address): a
        # rename alone never moves a product's page.
        payload["slug"] = typed_slug(payload["slug"])
        if payload["slug"] and payload["slug"] != p.slug:
            await ensure_slug_free(db, payload["slug"], p.id)
    barcode = payload.get("barcode", p.barcode)
    if payload.get("is_active", p.is_active) and barcode and (barcode != p.barcode or not p.is_active):
        await ensure_barcode_free(db, barcode, p.id)
    if "extra" in payload:
        payload["extra"] = await _clean_extra(db, payload["extra"], current=p.extra)
    previous = previous_addresses(p.slug, p.name, getattr(p, "previous_slugs", None),
                                  payload.get("slug", p.slug), payload.get("name", p.name))
    if previous is not None:
        payload["previous_slugs"] = previous
    sent = {k: v for k, v in payload.items() if k != "previous_slugs"}
    service_items.refuse_changed(p, sent)
    changes = changed({k: getattr(p, k) for k in sent}, sent)
    named = p.name
    await _set_stock_kind(db, p, payload)
    if (cost := payload.pop("cost_price", None)) is not None and cost != p.cost_price:
        await stock.type_costs(db, {p.id: cost}, current_user.id)
        await db.refresh(p, ["cost_price", "avg_cost"])
    filed = (p.category_id, p.subcategory_id)
    for k, v in payload.items():
        setattr(p, k, v)
    if (p.category_id, p.subcategory_id) != filed:
        await _bring_to_site(db, products={p.id})
    if changes:
        await audit_log(db, "product", "update", current_user.id, current_user.full_name, product_id,
                        {"product": named, **await with_names(db, changes, FILED_IN)}, "تعديل المنتج")
    from app.platform.community.events import deliver_soon, publish

    hooks = await publish(db, "product.updated", {"id": str(p.id), "code": p.code, "name": p.name,
                                                  "retail_price": str(p.retail_price), "is_active": p.is_active})
    await _commit_or_conflict(db, _barcode_in_use(barcode))
    deliver_soon(hooks)
    await db.refresh(p)
    return p


async def delete_product(db: AsyncSession, product_id: uuid.UUID, user: User | None = None) -> None:
    """Stop a product (soft delete): it leaves the catalogue, the till and the pickers; its movements,
    documents and balances stay, and it can be brought back (`PUT is_active`). Audited."""
    result = await db.execute(select(Product).where(Product.id == product_id))
    p = result.scalar_one_or_none()
    if not p:
        raise NotFoundError(PRODUCT_NOT_FOUND)
    service_items.refuse_changed(p, {"is_active": False})
    p.is_active = False  # soft delete — preserves stock movement history
    if user is not None:
        await audit_log(db, "product", "deactivate", user.id, user.full_name, product_id, {"name": p.name},
                        f"إيقاف الصنف {p.name}")
    await db.commit()


# ── Product Movements ────────────────────────────────────────────────────────

async def product_movements(
    db: AsyncSession,
    product_id: uuid.UUID,
    from_date: date | None = None,
    to_date: date | None = None,
    page: int = 1,
    page_size: int = 100,
    *,
    branches: Branches,
) -> dict[str, Any]:
    """Per-product movement log in these branches — used in product analytics. `to_date` is included whole."""
    from math import ceil

    if not await db.scalar(select(Product.id).where(Product.id == product_id)):
        raise NotFoundError(PRODUCT_NOT_FOUND)
    if from_date and to_date and from_date > to_date:
        raise HTTPException(400, "تاريخ البداية بعد تاريخ النهاية")
    conditions = ["sm.product_id = :product_id"]
    params: dict = {"tid": bound_tenant_id(), "product_id": product_id}
    if from_date:
        params["from_date"] = clock.day_start(from_date)
        conditions.append("sm.created_at >= :from_date")
    if to_date:
        params["to_date"] = clock.day_start(to_date + timedelta(days=1))
        conditions.append("sm.created_at < :to_date")
    where_sql = " AND ".join(conditions) + branches.sql("sm.warehouse_id", params)
    total = (await db.execute(text(f"SELECT COUNT(*) FROM stock_movements sm WHERE sm.tenant_id = :tid AND {where_sql}"), params)).scalar() or 0
    pages = max(1, ceil(total / page_size))
    params["limit"] = page_size
    params["offset"] = (page - 1) * page_size
    rows = await db.execute(text(f"""
        SELECT sm.*, p.name as product_name, w.name as warehouse_name,
               u.full_name as created_by_name, {stock.STOCKTAKE_NUMBER}, {stock.TRANSFER_NUMBER}
        FROM stock_movements sm
        LEFT JOIN products p ON p.id = sm.product_id
        LEFT JOIN warehouses w ON w.id = sm.warehouse_id
        LEFT JOIN users u ON u.id = sm.created_by
        WHERE sm.tenant_id = :tid AND {where_sql}
        ORDER BY sm.created_at DESC, sm.id LIMIT :limit OFFSET :offset
    """), params)
    items = [dict(r._mapping) for r in rows.fetchall()]
    return {"items": items, "total": total, "page": page, "size": page_size, "pages": pages}


# ── Product Barcodes ─────────────────────────────────────────────────────────

async def _ensure_extra_barcode_free(db: AsyncSession, barcode: str, product_id: uuid.UUID) -> None:
    """An extra barcode is unique in the workspace's barcode table (any product, inactive ones too)
    and no other active product uses it as its main barcode."""
    if await db.scalar(select(ProductBarcode.id).where(ProductBarcode.barcode == barcode).limit(1)):
        raise ConflictError(f"الباركود «{barcode}» مسجَّل بالفعل")
    await ensure_barcode_free(db, barcode, product_id)


async def add_barcode(
    db: AsyncSession,
    product_id: uuid.UUID,
    data: ProductBarcodeCreate,
    current_user: User,
) -> ProductBarcodeOut:
    """Add a barcode to a product."""
    result = await db.execute(select(Product).where(Product.id == product_id))
    p = result.scalar_one_or_none()
    if not p:
        raise NotFoundError(PRODUCT_NOT_FOUND)
    await _ensure_extra_barcode_free(db, data.barcode, product_id)

    # If marking as primary, unmark all other barcodes for this product
    if data.is_primary:
        for other in (
            await db.execute(
                select(ProductBarcode)
                .where(ProductBarcode.product_id == product_id)
                .where(ProductBarcode.is_primary)
            )
        ).scalars().all():
            other.is_primary = False

    bc = ProductBarcode(product_id=product_id, barcode=data.barcode, is_primary=data.is_primary)
    db.add(bc)
    await audit_log(db, "product", "barcode_add", current_user.id, current_user.full_name, product_id, {"barcode": data.barcode}, "إضافة رمز شريطي")
    await _commit_or_conflict(db, f"الباركود «{data.barcode}» مسجَّل بالفعل")
    await db.refresh(bc)
    return bc


async def update_barcode(
    db: AsyncSession,
    barcode_id: uuid.UUID,
    data: ProductBarcodeCreate,
    current_user: User,
) -> ProductBarcodeOut:
    """Update a barcode (change barcode string or mark as primary)."""
    result = await db.execute(select(ProductBarcode).where(ProductBarcode.id == barcode_id))
    bc = result.scalar_one_or_none()
    if not bc:
        raise NotFoundError(BARCODE_NOT_FOUND)

    if data.barcode != bc.barcode:
        await _ensure_extra_barcode_free(db, data.barcode, bc.product_id)

    # If marking as primary, unmark all other barcodes for this product
    if data.is_primary and not bc.is_primary:
        for other_bc in (await db.execute(
            select(ProductBarcode)
            .where(ProductBarcode.product_id == bc.product_id)
            .where(ProductBarcode.is_primary)
        )).scalars().all():
            other_bc.is_primary = False

    old_barcode = bc.barcode
    bc.barcode = data.barcode
    bc.is_primary = data.is_primary
    await audit_log(db, "product", "barcode_update", current_user.id, current_user.full_name, bc.product_id, {"from": old_barcode, "to": data.barcode}, "تعديل رمز شريطي")
    await _commit_or_conflict(db, f"الباركود «{data.barcode}» مسجَّل بالفعل")
    await db.refresh(bc)
    return bc


async def delete_barcode(
    db: AsyncSession,
    barcode_id: uuid.UUID,
    current_user: User,
) -> None:
    """Delete a barcode."""
    result = await db.execute(select(ProductBarcode).where(ProductBarcode.id == barcode_id))
    bc = result.scalar_one_or_none()
    if not bc:
        raise NotFoundError(BARCODE_NOT_FOUND)

    product_id = bc.product_id
    barcode_str = bc.barcode
    await db.delete(bc)
    await audit_log(db, "product", "barcode_delete", current_user.id, current_user.full_name, product_id, {"barcode": barcode_str}, "حذف رمز شريطي")
    await db.commit()


# ── Move Product ─────────────────────────────────────────────────────────────

async def move_product(
    db: AsyncSession,
    product_id: uuid.UUID,
    data: MoveProduct,
    current_user: User,
) -> dict[str, str]:
    """Move product to a different subcategory."""
    result = await db.execute(select(Product).where(Product.id == product_id))
    p = result.scalar_one_or_none()
    if not p:
        raise NotFoundError(PRODUCT_NOT_FOUND)

    new_subcategory_id = data.subcategory_id

    # Validate new subcategory exists
    sub_result = await db.execute(select(Subcategory).where(Subcategory.id == new_subcategory_id))
    new_sub = sub_result.scalar_one_or_none()
    if not new_sub:
        raise NotFoundError("التصنيف الفرعي الجديد غير موجود")

    before = {"category_id": p.category_id, "subcategory_id": p.subcategory_id}
    p.subcategory_id = new_subcategory_id
    p.category_id = new_sub.category_id
    await _bring_to_site(db, products={p.id})
    await audit_log(db, "product", "move", current_user.id, current_user.full_name, product_id,
                    {"product": p.name, **await with_names(db, changed(before, {k: getattr(p, k) for k in before}), FILED_IN)},
                    "نقل منتج بين الفئات")
    await db.commit()
    return {"detail": "Moved"}


# ── Product Image ────────────────────────────────────────────────────────────

IMAGE_EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp"}
ALLOWED_IMAGE_TYPES = set(IMAGE_EXTENSIONS)
MAX_UPLOAD_SIZE = 5 * 1024 * 1024


async def _store_photo(db: AsyncSession, content: bytes, owner: str, filename: str, content_type: str) -> str:
    """Store a product's or a category's photo and the widths the site's pages offer; returns its address."""
    from app.framework import files
    from app.platform.site.photos import widths_for_upload

    # The stored address ends in the extension of the file's type, not of its name: the website
    # card only serves product images whose address ends in an image extension, and phones and
    # browsers name files as they like ("camera", "photo.jfif").
    stem = os.path.splitext((filename or "").replace("\\", "/").split("/")[-1])[0] or "img"
    url = await files.store(db, content, kind="product_image", owner_id=owner,
                            filename=stem + IMAGE_EXTENSIONS[content_type], content_type=content_type)
    await widths_for_upload(db, url, content, filename)
    return url


async def upload_product_image(
    db: AsyncSession,
    product_id: uuid.UUID,
    file_content: bytes,
    filename: str,
    content_type: str,
    user: User | None = None,
) -> str:
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(400, "نوع الملف غير مدعوم. الأنواع المسموحة: JPEG, PNG, GIF, WebP")
    if len(file_content) > MAX_UPLOAD_SIZE:
        raise HTTPException(400, "حجم الملف يتجاوز 5 ميجابايت")

    result = await db.execute(select(Product).where(Product.id == product_id))
    p = result.scalar_one_or_none()
    if not p:
        raise NotFoundError(PRODUCT_NOT_FOUND)

    p.image_url = await _store_photo(db, file_content, str(product_id), filename, content_type)
    if user is not None:
        await audit_log(db, "product", "image_add", user.id, user.full_name, product_id, None, f"إضافة صورة للصنف {p.name}")
    await db.commit()
    return p.image_url


async def remove_product_image(db: AsyncSession, product_id: uuid.UUID, user: User) -> None:
    """Take the product's picture off (the stored file is deleted too). Audited."""
    p = (await db.execute(select(Product).where(Product.id == product_id))).scalar_one_or_none()
    if not p:
        raise NotFoundError(PRODUCT_NOT_FOUND)
    from app.framework import files

    await files.remove(db, kind="product_image", owner_id=str(product_id))
    p.image_url = None
    await audit_log(db, "product", "image_remove", user.id, user.full_name, product_id, None, f"حذف صورة الصنف {p.name}")
    await db.commit()


async def set_reorder_level(db, product_ids, level, tenant_id=None) -> int:
    """Set the reorder level (and point) of several products; returns how many changed."""
    from sqlalchemy import func, update

    from app.activities.general.modules.inventory.models.product import Product

    stmt = update(Product).where(Product.id.in_(product_ids))
    if tenant_id:  # besides row-level security
        stmt = stmt.where(Product.tenant_id == tenant_id)
    result = await db.execute(stmt.values(reorder_level=level, reorder_point=level, updated_at=func.now()))
    return result.rowcount
