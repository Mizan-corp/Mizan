import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.platform.tenancy.context import TenantScoped
from app.db.base import Base


def category_photo_owner(category_id) -> str:
    """The file owner (workspace_files.owner_id) of a category's own photo; a product's is the product's id."""
    return f"category-{category_id}"


class Category(TenantScoped, Base):
    __tablename__ = "categories"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    # The English page's name (E1-06); empty means it shows `name`.
    name_en: Mapped[str | None] = mapped_column(String(128), nullable=True)
    code: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    image_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # Its address on the shop's site (/category/<slug>, v173); empty means its name's. `previous_slugs`:
    # the addresses it answered on before, newest first, so links already out there still arrive.
    slug: Mapped[str | None] = mapped_column(String(120), nullable=True)
    previous_slugs: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    subcategories: Mapped[list["Subcategory"]] = relationship(back_populates="category", cascade="all, delete-orphan")
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_categories_name"),
        Index("uq_categories_tenant_slug", "tenant_id", text("lower(slug)"), unique=True,
              postgresql_where=text("slug IS NOT NULL")),
    )

class Subcategory(TenantScoped, Base):
    __tablename__ = "subcategories"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    category_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("categories.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(128), nullable=True)
    code: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    # As a category's (v173).
    slug: Mapped[str | None] = mapped_column(String(120), nullable=True)
    previous_slugs: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    category: Mapped["Category"] = relationship(back_populates="subcategories")
    products: Mapped[list["Product"]] = relationship(back_populates="subcategory")
    # One name per category (v101; the same name may sit under two categories).
    __table_args__ = (
        UniqueConstraint("tenant_id", "category_id", "name", name="uq_subcategories_category_name"),
        Index("uq_subcategories_tenant_slug", "tenant_id", text("lower(slug)"), unique=True,
              postgresql_where=text("slug IS NOT NULL")),
    )


class Product(TenantScoped, Base):
    __tablename__ = "products"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Values of the fields variants and the workspace add (app/framework/fields.py).
    extra: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    # The service this is sold for (services/service_items.py): its name and price are the service's, and change there.
    offering_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # `retail_price` is where it starts from: whoever sells it types what it costs this time, from that up.
    price_from: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    # The category the product is filed under (v145). The subcategory, when set, is a refinement of
    # it and always belongs to it, so the category is the one column every category read can use.
    category_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True)
    subcategory_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("subcategories.id", ondelete="RESTRICT"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    # Secondary-language name. The record's own name stays the Arabic one; a bilingual
    # storefront falls back to it whenever this is empty.
    name_en: Mapped[str | None] = mapped_column(String(256), nullable=True)
    code: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    # Public product address segment (/product/<slug>). Optional: a product without one
    # simply has no public page. Unique per workspace, case-insensitively (v113).
    slug: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    # Addresses the product's page answered on before (newest first, at most five), so an
    # old link redirects to the current address instead of answering 404 (v146).
    previous_slugs: Mapped[list] = mapped_column(JSONB, nullable=False, default=list,
                                                 server_default=text("'[]'::jsonb"))
    barcode: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    unit: Mapped[str] = mapped_column(String(32), nullable=False, default="عدد")
    # Also sold by a smaller unit («العلبة فيها 3 شرايط»), and its stock is then kept in that (services/small_unit.py). A price of
    # its own, or empty: the box's shared out.
    small_unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    per_unit: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    small_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    retail_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    wholesale_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    cost_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    # Weighted moving average cost for the whole workspace (ADR-014 D5), kept by apply_movement.
    # cost_price stays the last purchase price.
    avg_cost: Mapped[Decimal] = mapped_column(Numeric, default=0, server_default=text("0"))
    reorder_point: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=0)
    reorder_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=0)
    reorder_level: Mapped[int] = mapped_column(Integer, default=5, server_default=text("5"))
    # 'tracked' once a branch has counted it (services/stock.mark_known); per branch, see
    # WarehouseProductStatus.
    stock_status: Mapped[str] = mapped_column(String(32), default="untracked")
    # 'stocked' or 'service': a service has no stock at all (v177). Not `product_type`, the garment's cut.
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="stocked", server_default=text("'stocked'"))
    # The owner won't count it: it sells like any product not counted yet and is never asked for.
    never_count: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    # A shop may sell this product past zero on purpose (made to order, dropship).
    # Read by the storefront stock guard (storefront/stock.py); a real column, not an
    # extra key, so every workspace has it whatever activity variant it runs.
    allow_backorder: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False,
                                                  server_default=text("false"))
    # VAT code (ADR-014 D6): standard (14 %), zero (0 %, still reported) or exempt; the rates are in
    # app/platform/settings/vat.py. Documents copy it onto their lines at the time of the document.
    tax_code: Mapped[str] = mapped_column(String(16), nullable=False, default="standard", server_default=text("'standard'"))
    # The product's brand (ADR-020 P2-D1): the line above its name on the website card and a
    # filter of the shop listing. `company` below is the older free-text field, left as it is.
    brand_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("brands.id", ondelete="SET NULL"),
                                                       nullable=True, index=True)
    # The shop's own previous price (ADR-020 P2-D1), shown struck through next to the price only
    # while it is above it. Never another shop's price.
    compare_at_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    # This product's warranty as its website page says it ("ضمان سنتين من الوكيل"), over the
    # shop's own warranty line; empty: the shop's line, if any.
    warranty: Mapped[str | None] = mapped_column(String(160), nullable=True)
    warranty_en: Mapped[str | None] = mapped_column(String(160), nullable=True)
    # How long it takes to get ready when sold without stock, in days (from-to): its delivery
    # window on the site is this plus the zone's days. Both None: no day is promised for it.
    lead_days_min: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    lead_days_max: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    # Extra descriptive fields from the original system
    company: Mapped[str | None] = mapped_column(String(128), nullable=True)
    size: Mapped[str | None] = mapped_column(String(64), nullable=True)
    product_type: Mapped[str | None] = mapped_column("type", String(64), nullable=True)
    material: Mapped[str | None] = mapped_column(String(64), nullable=True)
    shelf_number: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    image_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # Plain text or sanitized HTML (app/framework/rich_text.py), in Arabic and English (E1-06).
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    subcategory: Mapped["Subcategory"] = relationship(back_populates="products")
    barcodes: Mapped[list["ProductBarcode"]] = relationship(back_populates="product", cascade="all, delete-orphan")
    images: Mapped[list["ProductImage"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="ProductImage.position"
    )
    # A barcode belongs to one active product of the workspace (v101; a scan finds one product).
    __table_args__ = (
        Index("uq_products_tenant_slug", "tenant_id", text("lower(slug)"), unique=True,
              postgresql_where=text("slug IS NOT NULL")),
        Index("uq_products_tenant_barcode_active", "tenant_id", "barcode", unique=True,
              postgresql_where=text("is_active AND barcode IS NOT NULL AND barcode <> ''")),
        Index("uq_products_offering", "tenant_id", "offering_id", unique=True, postgresql_where=text("offering_id IS NOT NULL")),
    )


class Brand(TenantScoped, Base):
    """A brand the shop sells (ADR-020 P2-D1). One name per workspace, case-insensitively."""
    __tablename__ = "brands"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (Index("uq_brands_tenant_name", "tenant_id", text("lower(name)"), unique=True),)


class AttributeDef(TenantScoped, Base):
    """A spec the shop describes its products by (RAM, screen size…), ADR-020 P2-D1. `on_card`:
    the first three such specs make the website card's specs line."""
    __tablename__ = "attribute_defs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(64), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    on_card: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("tenant_id", "key", name="uq_attribute_defs_key"),)


class ProductAttribute(TenantScoped, Base):
    """One product's value of one spec, per language (the Arabic value is the record's own)."""
    __tablename__ = "product_attributes"

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"),
                                                  primary_key=True)
    attribute_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("attribute_defs.id", ondelete="CASCADE"),
                                                    primary_key=True, index=True)
    value: Mapped[str] = mapped_column(String(120), nullable=False)
    value_en: Mapped[str | None] = mapped_column(String(120), nullable=True)


class ProductImage(TenantScoped, Base):
    __tablename__ = "product_images"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), index=True)
    image_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    position: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    product: Mapped["Product"] = relationship(back_populates="images")


class ProductBarcode(TenantScoped, Base):
    __tablename__ = "product_barcodes"
    __table_args__ = (UniqueConstraint("tenant_id", "barcode", name="uq_product_barcodes_tenant_barcode"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"))
    barcode: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    product: Mapped["Product"] = relationship(back_populates="barcodes")
