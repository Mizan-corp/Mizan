"""Brands, specs and extra product photos (ADR-020 P2-D1). Logic in services/catalog.py."""
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.schemas.product import (
    AttributeDefIn,
    AttributeDefOut,
    AttributeOrderIn,
    BrandIn,
    BrandOut,
    ImageOrderIn,
    ProductImageOut,
    SpecsIn,
    SpecValueOut,
)
from app.activities.general.modules.inventory.services import catalog
from app.activities.general.modules.inventory.services.products import (
    ALLOWED_IMAGE_TYPES,
    MAX_UPLOAD_SIZE,
    READ_PERMISSIONS,
)
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User

router = APIRouter(tags=["products"])
can_read = require_perm(*READ_PERMISSIONS)
can_edit = require_perm("inventory")


# ── Brands ────────────────────────────────────────────────────────────────
@router.get("/brands", response_model=list[BrandOut])
async def list_brands(db: AsyncSession = Depends(get_db), _=Depends(can_read)):
    return await catalog.list_brands(db)


@router.post("/brands", response_model=BrandOut)
async def create_brand(data: BrandIn, db: AsyncSession = Depends(get_db), user: User = Depends(can_edit)):
    brand = await catalog.create_brand(db, data.name, data.name_en, user)
    await catalog.commit_or_conflict(db, catalog.BRAND_TAKEN.format(name=data.name))
    return {"id": brand.id, "name": brand.name, "name_en": brand.name_en, "products": 0}


@router.put("/brands/{brand_id}", response_model=BrandOut)
async def update_brand(brand_id: uuid.UUID, data: BrandIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(can_edit)):
    brand = await catalog.update_brand(db, brand_id, data.name, data.name_en, user)
    await catalog.commit_or_conflict(db, catalog.BRAND_TAKEN.format(name=data.name))
    return next(b for b in await catalog.list_brands(db) if b["id"] == brand.id)


@router.delete("/brands/{brand_id}", status_code=204)
async def delete_brand(brand_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(can_edit)):
    await catalog.delete_brand(db, brand_id, user)
    await db.commit()


# ── Specs ─────────────────────────────────────────────────────────────────
@router.get("/product-specs", response_model=list[AttributeDefOut])
async def list_specs(db: AsyncSession = Depends(get_db), _=Depends(can_read)):
    return await catalog.list_specs(db)


@router.post("/product-specs", response_model=AttributeDefOut)
async def create_spec(data: AttributeDefIn, db: AsyncSession = Depends(get_db), user: User = Depends(can_edit)):
    spec = await catalog.create_spec(db, data, user)
    await catalog.commit_or_conflict(db, catalog.SPEC_TAKEN.format(name=data.name))
    return next(s for s in await catalog.list_specs(db) if s["id"] == spec.id)


@router.put("/product-specs/order", response_model=list[AttributeDefOut])
async def order_specs(data: AttributeOrderIn, db: AsyncSession = Depends(get_db), _: User = Depends(can_edit)):
    await catalog.order_specs(db, data.ids)
    await db.commit()
    return await catalog.list_specs(db)


@router.put("/product-specs/{spec_id}", response_model=AttributeDefOut)
async def update_spec(spec_id: uuid.UUID, data: AttributeDefIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(can_edit)):
    await catalog.update_spec(db, spec_id, data, user)
    await catalog.commit_or_conflict(db, catalog.SPEC_TAKEN.format(name=data.name))
    return next(s for s in await catalog.list_specs(db) if s["id"] == spec_id)


@router.delete("/product-specs/{spec_id}", status_code=204)
async def delete_spec(spec_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(can_edit)):
    await catalog.delete_spec(db, spec_id, user)
    await db.commit()


@router.get("/products/{product_id}/specs", response_model=list[SpecValueOut])
async def get_product_specs(product_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(can_read)):
    return await catalog.product_specs(db, product_id)


@router.put("/products/{product_id}/specs", response_model=list[SpecValueOut])
async def put_product_specs(product_id: uuid.UUID, data: SpecsIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(can_edit)):
    out = await catalog.set_product_specs(db, product_id, data.values, user)
    await db.commit()
    return out


# ── Extra photos ──────────────────────────────────────────────────────────
@router.get("/products/{product_id}/images", response_model=list[ProductImageOut])
async def list_images(product_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(can_read)):
    return await catalog.product_images(db, product_id)


@router.post("/products/{product_id}/images", response_model=ProductImageOut)
async def add_image(product_id: uuid.UUID, file: UploadFile = File(...), db: AsyncSession = Depends(get_db),
                    user: User = Depends(can_edit)):
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(400, "نوع الملف غير مدعوم. الأنواع المسموحة: JPEG, PNG, GIF, WebP")
    contents = await file.read()
    if len(contents) > MAX_UPLOAD_SIZE:
        raise HTTPException(400, "حجم الملف يتجاوز 5 ميجابايت")
    from app.framework.storage import ensure_room

    await ensure_room(db, len(contents))  # storage quota (ADR-006 D3)
    image = await catalog.add_product_image(db, product_id, contents, file.filename or "img.png", file.content_type, user)
    await db.commit()
    return image


@router.put("/products/{product_id}/images/order", response_model=list[ProductImageOut])
async def order_images(product_id: uuid.UUID, data: ImageOrderIn, db: AsyncSession = Depends(get_db),
                       _: User = Depends(can_edit)):
    out = await catalog.order_product_images(db, product_id, data.ids)
    await db.commit()
    return out


@router.delete("/products/{product_id}/images/{image_id}", status_code=204)
async def remove_image(product_id: uuid.UUID, image_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                       user: User = Depends(can_edit)):
    await catalog.remove_product_image(db, product_id, image_id, user)
    await db.commit()
