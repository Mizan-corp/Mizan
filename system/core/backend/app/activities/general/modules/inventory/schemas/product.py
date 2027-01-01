import uuid
from datetime import datetime
from decimal import Decimal

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, model_validator

from app.framework import rich_text

# VAT codes (ADR-014 D6); the rates are in app/platform/settings/vat.py.
TaxCode = Literal["standard", "zero", "exempt"]

# The columns' limits (models/product.py): longer input is a 422, never a database error.
PRICE_MAX = Decimal("9999999999")  # Numeric(12, 2)
QTY_MAX = Decimal("999999999")  # Numeric(12, 3)
_TRIM = {"str_strip_whitespace": True}

LEAD_DAYS_MAX = 90
LEAD_DAYS_ORDER = "مدة التجهيز: «من» لازم تكون أقل من «إلى» أو زيها."


class _LeadDays(BaseModel):
    """How long the product takes to get ready when it is sold without stock, in days (from-to);
    one of the two alone means that many days."""
    lead_days_min: int | None = Field(None, ge=0, le=LEAD_DAYS_MAX)
    lead_days_max: int | None = Field(None, ge=0, le=LEAD_DAYS_MAX)

    @model_validator(mode="after")
    def _one_range(self):
        if self.lead_days_min is None and self.lead_days_max is not None:
            self.lead_days_min = self.lead_days_max
        elif self.lead_days_max is None and self.lead_days_min is not None:
            self.lead_days_max = self.lead_days_min
        if self.lead_days_min is not None and self.lead_days_max < self.lead_days_min:
            raise ValueError(LEAD_DAYS_ORDER)
        return self


def _rich(value: str | None) -> str | None:
    """A description (E1-06): the limit counts what a visitor reads, and markup is sanitized."""
    if value is not None and rich_text.visible_length(value) > rich_text.MAX_TEXT:
        raise ValueError(f"الوصف أطول من {rich_text.MAX_TEXT} حرف")
    return rich_text.clean(value)


# Plain text or the ERP editor's HTML (app/framework/rich_text.py).
RichText = Annotated[str | None, Field(max_length=rich_text.MAX_MARKUP), AfterValidator(_rich)]


class CategoryCreate(BaseModel):
    model_config = _TRIM
    name: str = Field(..., min_length=1, max_length=128)
    # The English page's name (E1-06). Not sent: an edit keeps it; "" clears it.
    name_en: str | None = Field(None, max_length=128)
    code: str | None = Field(None, max_length=32)
    image_url: str | None = Field(None, max_length=512)


class CategoryOut(BaseModel):
    id: uuid.UUID
    is_demo: bool = False  # sample data (framework/samples.py)
    name: str
    name_en: str | None = None
    code: str | None = None
    image_url: str | None = None
    model_config = {"from_attributes": True}


class SubcategoryCreate(BaseModel):
    model_config = _TRIM
    category_id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=128)
    name_en: str | None = Field(None, max_length=128)
    code: str | None = Field(None, max_length=32)


class SubcategoryOut(BaseModel):
    id: uuid.UUID
    is_demo: bool = False  # sample data (framework/samples.py)
    category_id: uuid.UUID
    name: str
    name_en: str | None = None
    code: str | None = None
    model_config = {"from_attributes": True}


ProductKind = Literal["stocked", "service"]


class ProductCreate(_LeadDays):
    model_config = _TRIM
    # Optional (INV-9): a workspace that hasn't made categories yet can still add products.
    # The category is the filing; the subcategory, when given, refines it and must belong to it
    # (v145 - a plain-category catalogue files products with category_id alone).
    category_id: uuid.UUID | None = None
    subcategory_id: uuid.UUID | None = None
    name: str = Field(..., min_length=1, max_length=256)
    name_en: str | None = Field(None, max_length=256)
    code: str | None = Field(None, max_length=32)
    # Public product address segment (/product/<slug>); normalized in the service.
    slug: str | None = Field(None, max_length=120)
    barcode: str | None = Field(None, max_length=64)
    unit: str = Field("عدد", min_length=1, max_length=32)
    retail_price: Decimal = Field(default=Decimal("0"), ge=0, le=PRICE_MAX)
    wholesale_price: Decimal = Field(default=Decimal("0"), ge=0, le=PRICE_MAX)
    cost_price: Decimal = Field(default=Decimal("0"), ge=0, le=PRICE_MAX)
    company: str | None = Field(None, max_length=128)
    size: str | None = Field(None, max_length=64)
    product_type: str | None = Field(None, max_length=64)
    material: str | None = Field(None, max_length=64)
    image_url: str | None = Field(None, max_length=512)
    description: RichText = None
    description_en: RichText = None
    shelf_number: str | None = Field(None, max_length=32)
    reorder_point: Decimal = Field(default=Decimal("0"), ge=0, le=QTY_MAX)
    reorder_qty: Decimal = Field(default=Decimal("0"), ge=0, le=QTY_MAX)
    reorder_level: int = Field(default=5, ge=0, le=1_000_000_000)
    tax_code: TaxCode = "standard"
    # The shop may sell this product past zero on purpose; the storefront guard reads it.
    allow_backorder: bool = False
    kind: ProductKind = "stocked"
    # The owner won't count it: never asked for, and it sells like any product not counted yet.
    never_count: bool = False
    # How many are on the shelf in this branch now (its first count): empty, not counted yet; 0, none.
    # The branch may be left out in a workspace that has only one.
    opening_qty: Decimal | None = Field(None, ge=0, le=QTY_MAX)
    opening_warehouse_id: uuid.UUID | None = None
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header
    # "tracked" without a quantity: counted at zero in every branch.
    stock_status: str = Field(default="untracked", pattern="^(tracked|untracked)$")
    # The brand and the shop's own previous price (ADR-020 P2-D1).
    brand_id: uuid.UUID | None = None
    compare_at_price: Decimal | None = Field(None, gt=0, le=PRICE_MAX)
    # The product's own warranty line on its website page, over the shop's.
    warranty: str | None = Field(None, max_length=160)
    warranty_en: str | None = Field(None, max_length=160)
    # Values of the fields the activity's variants and the workspace add (framework/fields.py).
    extra: dict = Field(default_factory=dict)


class ProductUpdate(_LeadDays):
    model_config = _TRIM
    name: str | None = Field(None, min_length=1, max_length=256)
    name_en: str | None = Field(None, max_length=256)
    code: str | None = Field(None, max_length=32)
    slug: str | None = Field(None, max_length=120)
    barcode: str | None = Field(None, max_length=64)
    unit: str | None = Field(None, min_length=1, max_length=32)
    retail_price: Decimal | None = Field(None, ge=0, le=PRICE_MAX)
    wholesale_price: Decimal | None = Field(None, ge=0, le=PRICE_MAX)
    cost_price: Decimal | None = Field(None, ge=0, le=PRICE_MAX)
    category_id: uuid.UUID | None = None
    subcategory_id: uuid.UUID | None = None
    # subcategory_id null keeps it; this takes the product out of its category.
    clear_subcategory: bool = False
    # category_id null keeps it; this unfiles the product (and its subcategory, which cannot
    # outlive the category it belongs to).
    clear_category: bool = False
    company: str | None = Field(None, max_length=128)
    size: str | None = Field(None, max_length=64)
    product_type: str | None = Field(None, max_length=64)
    material: str | None = Field(None, max_length=64)
    shelf_number: str | None = Field(None, max_length=32)
    is_active: bool | None = None
    reorder_point: Decimal | None = Field(None, ge=0, le=QTY_MAX)
    reorder_qty: Decimal | None = Field(None, ge=0, le=QTY_MAX)
    reorder_level: int | None = Field(default=None, ge=0, le=1_000_000_000)
    # "tracked": counted at zero in every branch that hasn't counted it; "untracked": counted nowhere.
    stock_status: str | None = Field(default=None, pattern="^(tracked|untracked)$")
    kind: ProductKind | None = None
    never_count: bool | None = None
    # The shop may sell this product past zero on purpose; the storefront guard reads it.
    allow_backorder: bool | None = None
    # The brand and the shop's own previous price (ADR-020 P2-D1); null keeps them, the clear_*
    # flags take them off.
    brand_id: uuid.UUID | None = None
    clear_brand: bool = False
    compare_at_price: Decimal | None = Field(None, gt=0, le=PRICE_MAX)
    clear_compare_at: bool = False
    # The product's own warranty line on its website page; "" clears it.
    warranty: str | None = Field(None, max_length=160)
    warranty_en: str | None = Field(None, max_length=160)
    # lead_days_* null keep the preparation time; this takes it off.
    clear_lead_days: bool = False
    description: RichText = None
    description_en: RichText = None
    tax_code: TaxCode | None = None
    # Values of the fields the activity's variants and the workspace add (framework/fields.py).
    extra: dict | None = None


class ProductOut(BaseModel):
    id: uuid.UUID
    is_demo: bool = False  # sample data (framework/samples.py)
    category_id: uuid.UUID | None = None
    subcategory_id: uuid.UUID | None = None
    name: str
    name_en: str | None = None
    code: str | None = None
    slug: str | None = None
    barcode: str | None
    unit: str
    retail_price: Decimal
    wholesale_price: Decimal
    # Costs: null for a user who sells or moves stock but may not see costs (INV-8, see
    # services/products.COST_PERMISSIONS).
    cost_price: Decimal | None = None
    # The workspace's weighted average cost (ADR-014 D5); 0 until the first costed receipt.
    avg_cost: Decimal | None = Decimal("0")
    company: str | None
    size: str | None
    product_type: str | None
    material: str | None
    shelf_number: str | None
    is_active: bool
    image_url: str | None = None
    description: str | None = None
    description_en: str | None = None
    reorder_point: Decimal
    reorder_qty: Decimal
    reorder_level: int = 5
    stock_status: str = "untracked"
    kind: ProductKind = "stocked"
    offering_id: uuid.UUID | None = None  # the service it is sold for, whose name and price it has
    price_from: bool = False  # `retail_price` is where it starts from
    never_count: bool = False
    allow_backorder: bool = False
    tax_code: str = "standard"
    brand_id: uuid.UUID | None = None
    compare_at_price: Decimal | None = None
    warranty: str | None = None
    warranty_en: str | None = None
    lead_days_min: int | None = None
    lead_days_max: int | None = None
    created_at: datetime
    updated_at: datetime
    extra: dict = Field(default_factory=dict)
    model_config = {"from_attributes": True}


class ProductWithStock(ProductOut):
    current_qty: Decimal = Decimal("0")


class ProductOutWithBalance(ProductOut):
    model_config = {"from_attributes": True, "extra": "allow"}


class ProductBarcodeCreate(BaseModel):
    model_config = _TRIM
    barcode: str = Field(..., min_length=1, max_length=64)
    is_primary: bool = False


class ProductBarcodeOut(BaseModel):
    id: uuid.UUID
    barcode: str
    is_primary: bool
    created_at: datetime
    model_config = {"from_attributes": True}


class ProductWithBarcodes(ProductOut):
    barcodes: list[ProductBarcodeOut] = []


class MoveProduct(BaseModel):
    subcategory_id: uuid.UUID


class BulkReorderLevelIn(BaseModel):
    product_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=500)
    reorder_level: int = Field(5, ge=0, le=1_000_000_000)


# ── Brands, specs and photos for the website (ADR-020 P2-D1) ─────────────────

class BrandIn(BaseModel):
    model_config = _TRIM
    name: str = Field(..., min_length=1, max_length=128)
    name_en: str | None = Field(None, max_length=128)


class BrandOut(BaseModel):
    id: uuid.UUID
    name: str
    name_en: str | None = None
    products: int = 0
    model_config = {"from_attributes": True}


class AttributeDefIn(BaseModel):
    model_config = _TRIM
    name: str = Field(..., min_length=1, max_length=64)
    name_en: str | None = Field(None, max_length=64)
    unit: str | None = Field(None, max_length=16)
    on_card: bool = False
    # Optional on create (made from the English or Arabic name); never changed after.
    key: str | None = Field(None, max_length=40)


class AttributeDefOut(BaseModel):
    id: uuid.UUID
    key: str
    name: str
    name_en: str | None = None
    unit: str | None = None
    on_card: bool = False
    position: int = 0
    products: int = 0
    model_config = {"from_attributes": True}


class AttributeOrderIn(BaseModel):
    ids: list[uuid.UUID] = Field(..., max_length=200)


class SpecValueIn(BaseModel):
    model_config = _TRIM
    attribute_id: uuid.UUID
    value: str = Field("", max_length=120)
    value_en: str | None = Field(None, max_length=120)


class SpecsIn(BaseModel):
    values: list[SpecValueIn] = Field(default_factory=list, max_length=60)


class SpecValueOut(BaseModel):
    attribute_id: uuid.UUID
    key: str
    name: str
    name_en: str | None = None
    unit: str | None = None
    value: str
    value_en: str | None = None


class ProductImageOut(BaseModel):
    id: uuid.UUID
    image_url: str
    position: int
    model_config = {"from_attributes": True}


class ImageOrderIn(BaseModel):
    ids: list[uuid.UUID] = Field(..., max_length=20)
