"""Brands, specs and extra photos: what the shop sells online with (ADR-020 P2-D1).

Inventory owns these records. The website reads them through the storefront provider under the
products consent (v5); nothing here decides what a visitor sees.

- A brand is a name per workspace (one spelling, case-insensitively), optionally with an English
  name. Products point to it; deleting a brand leaves its products without one.
- A spec («مواصفة») is defined once (name, unit, «على الكارت») and each product holds one value of
  it per language. The order of the specs is the order of the specs table and of the card's specs
  line (its first three `on_card` specs).
- Extra photos sit after the product's main picture (`image_url`). Each is a `product_image`
  workspace file owned by "<product id>/<image id, 12 hex>", so it counts towards the storage quota,
  replacing the main picture never deletes it, and the storefront's media rule applies as is.
"""
from __future__ import annotations

import hashlib
import os
import re
import uuid

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.product import (
    AttributeDef,
    Brand,
    Category,
    Product,
    ProductAttribute,
    ProductImage,
)
from app.platform.audit.service import changed, log as audit_log

MAX_EXTRA_IMAGES = 11
MAX_SPECS = 60
BRAND_TAKEN = "فيه ماركة بنفس الاسم «{name}»."
SPEC_TAKEN = "فيه مواصفة بنفس الاسم «{name}»."
NO_BRAND = "الماركة مش موجودة."
NO_SPEC = "المواصفة مش موجودة."
NO_PRODUCT = "الصنف مش موجود."
NO_IMAGE = "الصورة مش موجودة."
TOO_MANY_IMAGES = f"الصنف ياخد لحد {MAX_EXTRA_IMAGES + 1} صورة: الصورة الأساسية و{MAX_EXTRA_IMAGES} صورة زيادة."
_KEY = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


# ── Brands ────────────────────────────────────────────────────────────────

async def list_brands(db: AsyncSession) -> list[dict]:
    counts = dict((await db.execute(select(Product.brand_id, func.count()).where(
        Product.brand_id.is_not(None), Product.is_active).group_by(Product.brand_id))).all())
    rows = (await db.execute(select(Brand).order_by(func.lower(Brand.name)))).scalars().all()
    return [{"id": b.id, "name": b.name, "name_en": b.name_en, "products": int(counts.get(b.id, 0))} for b in rows]


async def _brand_name_free(db: AsyncSession, name: str, own: uuid.UUID | None = None) -> None:
    q = select(Brand.id).where(func.lower(Brand.name) == name.lower())
    if own is not None:
        q = q.where(Brand.id != own)
    if await db.scalar(q) is not None:
        raise HTTPException(409, BRAND_TAKEN.format(name=name))


async def create_brand(db: AsyncSession, name: str, name_en: str | None, user) -> Brand:
    await _brand_name_free(db, name)
    brand = Brand(name=name, name_en=name_en or None)
    db.add(brand)
    await db.flush()
    await audit_log(db, "brand", "create", user.id, user.full_name, brand.id, {"name": name}, f"إضافة ماركة {name}")
    return brand


async def find_or_create_brand(db: AsyncSession, name: str) -> tuple[uuid.UUID, bool]:
    """The brand called `name` (case-insensitively), made when missing: (id, created)."""
    found = await db.scalar(select(Brand.id).where(func.lower(Brand.name) == name.lower()))
    if found is not None:
        return found, False
    brand = Brand(name=name)
    db.add(brand)
    await db.flush()
    return brand.id, True


async def find_or_create_category(db: AsyncSession, name: str) -> tuple[uuid.UUID, bool]:
    """The same for a category."""
    found = await db.scalar(select(Category.id).where(func.lower(Category.name) == name.lower()))
    if found is not None:
        return found, False
    category = Category(name=name)
    db.add(category)
    await db.flush()
    return category.id, True


async def update_brand(db: AsyncSession, brand_id: uuid.UUID, name: str, name_en: str | None, user) -> Brand:
    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(404, NO_BRAND)
    await _brand_name_free(db, name, brand_id)
    before = {"name": brand.name, "name_en": brand.name_en}
    brand.name, brand.name_en = name, name_en or None
    if changes := changed(before, {k: getattr(brand, k) for k in before}):
        await audit_log(db, "brand", "update", user.id, user.full_name, brand.id, changes, f"تعديل ماركة {name}")
    return brand


async def delete_brand(db: AsyncSession, brand_id: uuid.UUID, user) -> None:
    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(404, NO_BRAND)
    await audit_log(db, "brand", "delete", user.id, user.full_name, brand.id, {"name": brand.name},
                    f"حذف ماركة {brand.name}")
    await db.delete(brand)


# ── Specs ─────────────────────────────────────────────────────────────────

def spec_key(name: str, name_en: str | None, taken: set[str]) -> str:
    """A stable key for a new spec: from the English name, else from the Arabic one's hash."""
    base = re.sub(r"[^a-z0-9]+", "-", (name_en or "").lower()).strip("-")[:32]
    if not base:
        base = "spec-" + hashlib.sha256(name.encode()).hexdigest()[:6]
    key, n = base, 2
    while key in taken:
        key, n = f"{base}-{n}", n + 1
    return key


async def list_specs(db: AsyncSession) -> list[dict]:
    counts = dict((await db.execute(select(ProductAttribute.attribute_id, func.count())
                                    .group_by(ProductAttribute.attribute_id))).all())
    rows = (await db.execute(select(AttributeDef).order_by(AttributeDef.position, AttributeDef.created_at))).scalars().all()
    return [{"id": a.id, "key": a.key, "name": a.name, "name_en": a.name_en, "unit": a.unit, "on_card": a.on_card,
             "position": a.position, "products": int(counts.get(a.id, 0))} for a in rows]


async def _spec_name_free(db: AsyncSession, name: str, own: uuid.UUID | None = None) -> None:
    q = select(AttributeDef.id).where(func.lower(AttributeDef.name) == name.lower())
    if own is not None:
        q = q.where(AttributeDef.id != own)
    if await db.scalar(q) is not None:
        raise HTTPException(409, SPEC_TAKEN.format(name=name))


async def create_spec(db: AsyncSession, data, user) -> AttributeDef:
    await _spec_name_free(db, data.name)
    taken = set((await db.execute(select(AttributeDef.key))).scalars().all())
    if data.key:
        if not _KEY.fullmatch(data.key) or data.key in taken:
            raise HTTPException(422, "مفتاح المواصفة لازم يكون حروف إنجليزي صغيرة وأرقام وشرطة، ومش متكرر.")
        key = data.key
    else:
        key = spec_key(data.name, data.name_en, taken)
    last = await db.scalar(select(func.max(AttributeDef.position)))
    spec = AttributeDef(key=key, name=data.name, name_en=data.name_en or None, unit=data.unit or None,
                        on_card=data.on_card, position=(last or 0) + 1)
    db.add(spec)
    await db.flush()
    await audit_log(db, "product_spec", "create", user.id, user.full_name, spec.id, {"name": data.name},
                    f"إضافة مواصفة {data.name}")
    return spec


async def update_spec(db: AsyncSession, spec_id: uuid.UUID, data, user) -> AttributeDef:
    spec = await db.get(AttributeDef, spec_id)
    if spec is None:
        raise HTTPException(404, NO_SPEC)
    await _spec_name_free(db, data.name, spec_id)
    before = {k: getattr(spec, k) for k in ("name", "name_en", "unit", "on_card")}
    spec.name, spec.name_en, spec.unit, spec.on_card = data.name, data.name_en or None, data.unit or None, data.on_card
    if changes := changed(before, {k: getattr(spec, k) for k in before}):
        await audit_log(db, "product_spec", "update", user.id, user.full_name, spec.id, changes, f"تعديل مواصفة {data.name}")
    return spec


async def delete_spec(db: AsyncSession, spec_id: uuid.UUID, user) -> None:
    spec = await db.get(AttributeDef, spec_id)
    if spec is None:
        raise HTTPException(404, NO_SPEC)
    await audit_log(db, "product_spec", "delete", user.id, user.full_name, spec.id, {"name": spec.name},
                    f"حذف مواصفة {spec.name}")
    await db.delete(spec)


async def order_specs(db: AsyncSession, ids: list[uuid.UUID]) -> None:
    specs = {a.id: a for a in (await db.execute(select(AttributeDef))).scalars().all()}
    if set(ids) != set(specs) or len(ids) != len(specs):
        raise HTTPException(422, "رتّب كل المواصفات مرة واحدة.")
    for i, spec_id in enumerate(ids):
        specs[spec_id].position = i + 1


async def _product(db: AsyncSession, product_id: uuid.UUID) -> Product:
    product = await db.get(Product, product_id)
    if product is None:
        raise HTTPException(404, NO_PRODUCT)
    return product


async def product_specs(db: AsyncSession, product_id: uuid.UUID) -> list[dict]:
    await _product(db, product_id)
    rows = (await db.execute(
        select(ProductAttribute, AttributeDef).join(AttributeDef, AttributeDef.id == ProductAttribute.attribute_id)
        .where(ProductAttribute.product_id == product_id).order_by(AttributeDef.position, AttributeDef.created_at))).all()
    return [{"attribute_id": a.id, "key": a.key, "name": a.name, "name_en": a.name_en, "unit": a.unit,
             "value": v.value, "value_en": v.value_en} for v, a in rows]


async def set_product_specs(db: AsyncSession, product_id: uuid.UUID, values: list, user) -> list[dict]:
    """The product's spec values, all at once: a spec left out or written empty is taken off."""
    product = await _product(db, product_id)
    known = set((await db.execute(select(AttributeDef.id))).scalars().all())
    seen: set[uuid.UUID] = set()
    keep = []
    for v in values:
        if v.attribute_id not in known:
            raise HTTPException(422, NO_SPEC)
        if v.attribute_id in seen:
            raise HTTPException(422, "كل مواصفة ليها قيمة واحدة.")
        seen.add(v.attribute_id)
        if v.value.strip():
            keep.append(v)
    if len(keep) > MAX_SPECS:
        raise HTTPException(422, f"الصنف ياخد لحد {MAX_SPECS} مواصفة.")
    await db.execute(delete(ProductAttribute).where(ProductAttribute.product_id == product_id))
    for v in keep:
        db.add(ProductAttribute(product_id=product_id, attribute_id=v.attribute_id, value=v.value.strip(),
                                value_en=(v.value_en or "").strip() or None))
    await db.flush()
    await audit_log(db, "product", "specs", user.id, user.full_name, product_id,
                    {"specs": len(keep)}, f"مواصفات الصنف {product.name}")
    return await product_specs(db, product_id)


async def set_spec_value(db: AsyncSession, product_id: uuid.UUID, attribute_id: uuid.UUID, value: str | None) -> None:
    """One spec of one product (the Excel import): empty takes it off."""
    row = await db.get(ProductAttribute, (product_id, attribute_id))
    if not value:
        if row is not None:
            await db.delete(row)
        return
    if row is None:
        db.add(ProductAttribute(product_id=product_id, attribute_id=attribute_id, value=value))
    else:
        row.value = value


# ── Extra photos ──────────────────────────────────────────────────────────

def image_owner(product_id: uuid.UUID, image_id: uuid.UUID) -> str:
    """The file owner of an extra photo: the product, then the photo (workspace_files.owner_id is
    64 characters, so the photo's id is cut to its first 12 hex digits, unique per product)."""
    return f"{product_id}/{image_id.hex[:12]}"


async def product_images(db: AsyncSession, product_id: uuid.UUID) -> list[ProductImage]:
    await _product(db, product_id)
    return list((await db.execute(select(ProductImage).where(ProductImage.product_id == product_id)
                                  .order_by(ProductImage.position, ProductImage.created_at))).scalars().all())


async def add_product_image(db: AsyncSession, product_id: uuid.UUID, content: bytes, filename: str,
                            content_type: str, user) -> ProductImage:
    from app.activities.general.modules.inventory.services.products import IMAGE_EXTENSIONS
    from app.framework import files

    product = await _product(db, product_id)
    images = await product_images(db, product_id)
    if len(images) >= MAX_EXTRA_IMAGES:
        raise HTTPException(422, TOO_MANY_IMAGES)
    image = ProductImage(id=uuid.uuid4(), product_id=product_id, image_url="",
                         position=(max((i.position for i in images), default=0) + 1))
    stem = os.path.splitext((filename or "").replace("\\", "/").split("/")[-1])[0] or "img"
    image.image_url = await files.store(db, content, kind="product_image", owner_id=image_owner(product_id, image.id),
                                        filename=stem + IMAGE_EXTENSIONS[content_type], content_type=content_type)
    from app.platform.site.photos import widths_for_upload

    await widths_for_upload(db, image.image_url, content, filename)  # the widths the site's pages offer
    db.add(image)
    await db.flush()
    await audit_log(db, "product", "image_add", user.id, user.full_name, product_id, None,
                    f"إضافة صورة للصنف {product.name}")
    return image


async def remove_product_image(db: AsyncSession, product_id: uuid.UUID, image_id: uuid.UUID, user) -> None:
    from app.framework import files

    product = await _product(db, product_id)
    image = await db.scalar(select(ProductImage).where(ProductImage.id == image_id, ProductImage.product_id == product_id))
    if image is None:
        raise HTTPException(404, NO_IMAGE)
    await files.remove(db, kind="product_image", owner_id=image_owner(product_id, image_id))
    await db.delete(image)
    await audit_log(db, "product", "image_remove", user.id, user.full_name, product_id, None,
                    f"حذف صورة من صور الصنف {product.name}")


async def order_product_images(db: AsyncSession, product_id: uuid.UUID, ids: list[uuid.UUID]) -> list[ProductImage]:
    images = {i.id: i for i in await product_images(db, product_id)}
    if set(ids) != set(images) or len(ids) != len(images):
        raise HTTPException(422, "رتّب كل الصور مرة واحدة.")
    for i, image_id in enumerate(ids):
        images[image_id].position = i + 1
    await db.flush()
    return await product_images(db, product_id)


async def commit_or_conflict(db: AsyncSession, message: str) -> None:
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, message) from None
