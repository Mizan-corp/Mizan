import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework import idempotency
from app.framework.fields import masker
from app.framework.pictures import checked_picture_type
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.platform.permissions.branches import readable
from app.activities.general.modules.inventory.schemas.product import (
    BulkReorderLevelIn,
    CategoryCreate,
    CategoryOut,
    MoveProduct,
    ProductBarcodeCreate,
    ProductBarcodeOut,
    ProductCreate,
    ProductKind,
    ProductOut,
    ProductUpdate,
    ProductWithBarcodes,
    SubcategoryCreate,
    SubcategoryOut,
)
from app.activities.general.modules.inventory.services import products as product_service
from app.activities.general.modules.inventory.services.products import READ_PERMISSIONS, for_viewer

router = APIRouter(tags=["products"])

# The catalogue is read by whoever sells, buys or moves stock (INV-8); costs only by those holding
# inventory, purchases or reports (null for the others).
can_read = require_perm(*READ_PERMISSIONS)


# ── Categories ──────────────────────────────────────────────────────────────
@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(db: AsyncSession = Depends(get_db), _=Depends(can_read)):
    return await product_service.list_categories(db)


@router.post("/categories", response_model=CategoryOut)
async def create_category(data: CategoryCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory"))):
    return await product_service.create_category(db, data, current_user.id)


@router.put("/categories/{cat_id}", response_model=CategoryOut)
async def update_category(cat_id: uuid.UUID, data: CategoryCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory"))):
    return await product_service.update_category(db, cat_id, data, current_user.id)


@router.delete("/categories/{cat_id}", status_code=204)
async def delete_category(cat_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("inventory"))):
    await product_service.delete_category(db, cat_id, user.id)


@router.post("/categories/{cat_id}/image", response_model=CategoryOut)
async def upload_category_image(cat_id: uuid.UUID, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), _=Depends(require_perm("inventory"))):
    contents, kind = await read_picture(db, file)
    return await product_service.upload_category_image(db, cat_id, contents, file.filename or "img.png", kind)


@router.delete("/categories/{cat_id}/image", status_code=204)
async def remove_category_image(cat_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(require_perm("inventory"))):
    await product_service.remove_category_image(db, cat_id)


# ── Subcategories ────────────────────────────────────────────────────────────
@router.get("/subcategories", response_model=list[SubcategoryOut])
async def list_subcategories(category_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), _=Depends(can_read)):
    return await product_service.list_subcategories(db, category_id)


@router.post("/subcategories", response_model=SubcategoryOut)
async def create_subcategory(data: SubcategoryCreate, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("inventory"))):
    return await product_service.create_subcategory(db, data, user.id)


@router.put("/subcategories/{sub_id}", response_model=SubcategoryOut)
async def update_subcategory(sub_id: uuid.UUID, data: SubcategoryCreate, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("inventory"))):
    return await product_service.update_subcategory(db, sub_id, data, user.id)


# ── Products ─────────────────────────────────────────────────────────────────
@router.get("/products")
async def list_products(
    search: str | None = Query(None, max_length=128),
    subcategory_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    status: Literal["active", "inactive", "all"] = "active",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    ids: list[uuid.UUID] | None = Query(None, max_length=100),
    for_sale: bool = False,
    stock_state: product_service.StockState | None = None,
    kind: ProductKind | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(can_read),
):
    """A page of the products with their stock and the total ({items, total, page, pages}): the
    active ones; stopped ones (`status` inactive or all) only for `inventory`. `ids` keeps to those named, and
    `stock_state` to those in one state in the branch (`warehouse_id`). With `for_sale`, a branch's `current_qty` is
    what the till can sell: `expired_qty`, `held_qty` and `needs_date_qty` are left out of it. `undated_qty`: how much of it
    has no expiry date."""
    if status != "active" and not can(current_user, "inventory"):
        raise HTTPException(403, "عرض الأصناف الموقوفة يتطلب صلاحية المخزون")
    if stock_state and not warehouse_id:
        raise HTTPException(422, "اختر الفرع الذي تريد حالة أصنافه")
    return await product_service.list_products(
        db, search, subcategory_id, category_id, warehouse_id, page, page_size, current_user, status, ids, for_sale, stock_state, kind
    )


@router.post("/products", response_model=ProductOut)
async def create_product(data: ProductCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory")),
                         idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    return await product_service.create_product(db, data, current_user, idempotency.key_of(idempotency_key, data.client_id))


@router.get("/products/public-address")
async def product_public_address(
    slug: str | None = Query(None, max_length=200),
    name: str | None = Query(None, max_length=200),
    product_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_perm("inventory")),
):
    """The product form's «عنوان الصفحة» hint: the full public address, the address as it
    will be saved, and the save's own normalization or uniqueness refusal ({base, slug,
    from_name, error}). Declared before /products/{product_id}, which would take the path."""
    return await product_service.public_address(db, slug, name, product_id)


@router.get("/products/barcode/{barcode}", response_model=ProductOut)
async def get_by_barcode(barcode: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(can_read)):
    """The active product with this barcode (its main one or an extra one)."""
    if len(barcode) > 64:
        raise HTTPException(404, product_service.NO_ACTIVE_PRODUCT_FOR_BARCODE)
    p = await product_service.get_product_by_barcode(db, barcode)
    return for_viewer(ProductOut.model_validate(p), current_user, await masker(db, "product", current_user))


@router.get("/products/{product_id}", response_model=ProductWithBarcodes)
async def get_product(product_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(can_read)):
    p = await product_service.get_product(db, product_id)
    return for_viewer(ProductWithBarcodes.model_validate(p), current_user, await masker(db, "product", current_user))


@router.put("/products/{product_id}", response_model=ProductOut)
async def update_product(product_id: uuid.UUID, data: ProductUpdate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory"))):
    out = ProductOut.model_validate(await product_service.update_product(db, product_id, data, current_user))
    out.extra = (await masker(db, "product", current_user))(out.extra)
    return out


@router.delete("/products/{product_id}", status_code=204)
async def delete_product(product_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory"))):
    """Stop the product (it is never erased: its movements and documents stay)."""
    await product_service.delete_product(db, product_id, current_user)


@router.get("/products/{product_id}/movements")
async def product_movements(product_id: uuid.UUID, from_date: date | None = None, to_date: date | None = None,
                            page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=1000),
                            db: AsyncSession = Depends(get_db), user=Depends(require_perm("inventory"))):
    """The product's movement log (with costs) in the branches the user reads: `inventory` only."""
    return await product_service.product_movements(db, product_id, from_date, to_date, page, page_size,
                                                   branches=await readable(db, user))


@router.delete("/subcategories/{sub_id}", status_code=204)
async def delete_subcategory(sub_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("inventory"))):
    await product_service.delete_subcategory(db, sub_id, user.id)


@router.post("/products/{product_id}/move")
async def move_product(product_id: uuid.UUID, data: MoveProduct, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory"))):
    return await product_service.move_product(db, product_id, data, current_user)


# ── Product Image ────────────────────────────────────────────────────────────
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
MAX_UPLOAD_SIZE = 5 * 1024 * 1024


async def read_picture(db: AsyncSession, file: UploadFile) -> tuple[bytes, str]:
    """An uploaded picture and the type its bytes say it is, once its size and the workspace's storage allow it."""
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(400, "نوع الملف غير مدعوم. الأنواع المسموحة: JPEG, PNG, GIF, WebP")
    contents = await file.read()
    from app.framework.storage import ensure_room

    await ensure_room(db, len(contents))  # storage quota (ADR-006 D3)
    if len(contents) > MAX_UPLOAD_SIZE:
        raise HTTPException(400, "حجم الملف يتجاوز 5 ميجابايت")
    return contents, checked_picture_type(contents)


@router.post("/products/{product_id}/image")
async def upload_product_image(product_id: uuid.UUID, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("inventory"))):
    contents, kind = await read_picture(db, file)
    image_url = await product_service.upload_product_image(db, product_id, contents, file.filename or "img.png", kind, user)
    return {"image_url": image_url}


@router.delete("/products/{product_id}/image", status_code=204)
async def remove_product_image(product_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory"))):
    await product_service.remove_product_image(db, product_id, current_user)


# ── Product Barcodes ────────────────────────────────────────────────────────
@router.post("/products/{product_id}/barcodes", response_model=ProductBarcodeOut)
async def add_barcode(
    product_id: uuid.UUID,
    data: ProductBarcodeCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("inventory"))
):
    return await product_service.add_barcode(db, product_id, data, current_user)


@router.put("/barcodes/{barcode_id}", response_model=ProductBarcodeOut)
async def update_barcode(
    barcode_id: uuid.UUID,
    data: ProductBarcodeCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("inventory"))
):
    return await product_service.update_barcode(db, barcode_id, data, current_user)


@router.delete("/barcodes/{barcode_id}", status_code=204)
async def delete_barcode(
    barcode_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("inventory"))
):
    await product_service.delete_barcode(db, barcode_id, current_user)


@router.post("/products/bulk-reorder-level")
async def bulk_set_reorder_level(
    data: BulkReorderLevelIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("inventory")),
):
    """Up to 500 products at once; ids that aren't the workspace's are not counted."""
    updated = await product_service.set_reorder_level(db, data.product_ids, data.reorder_level, current_user.tenant_id)
    if updated:
        await audit_log(db, "product", "reorder_level", current_user.id, current_user.full_name, None,
                        {"products": updated, "reorder_level": data.reorder_level})
    await db.commit()
    return {"ok": True, "updated_count": updated, "reorder_level": data.reorder_level}
