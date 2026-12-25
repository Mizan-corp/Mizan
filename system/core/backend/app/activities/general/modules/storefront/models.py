"""Database Models for Tenant Storefront Module.

Money is numeric(14,2) and quantities numeric(12,3), never floats (E1-01, v156); website orders and
their lines are workspace rows under RLS, each order with a code unique in its workspace
(service.next_order_code) and a secret token for its public links."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text,
                        UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped

MONEY = Numeric(14, 2)
QUANTITY = Numeric(12, 3)
# The database's own token for rows inserted without one: md5 over two random UUIDs (244 random
# bits from pg_strong_random) gives 128 bits as 32 hex characters, like new_access_token().
ACCESS_TOKEN_DEFAULT = text("md5(gen_random_uuid()::text || gen_random_uuid()::text)")


def _new_access_token() -> str:
    from app.activities.general.modules.storefront.service import new_access_token

    return new_access_token()


class StorefrontConfig(Base):
    __tablename__ = "storefront_configs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    store_title: Mapped[str] = mapped_column(String(128), default="متجرنا الإلكتروني")
    tagline: Mapped[str | None] = mapped_column(String(255), default="تسوق أفضل المنتجات مع خدمة التوصيل السريع")
    logo_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    banner_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    brand_color: Mapped[str] = mapped_column(String(32), default="#0f766e")
    announcement: Mapped[str | None] = mapped_column(
        String(255),
        default="🚚 توصيل مجاني للطلبات بقيمة 500 ج.م أو أكثر • ادفع عند الاستلام أو عبر فوري وإنستاباي",
    )
    whatsapp_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    delivery_fee: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("30"))
    free_delivery_above: Mapped[Decimal | None] = mapped_column(MONEY, default=Decimal("500"), nullable=True)
    min_order_amount: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("50"))
    allow_delivery: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_pickup: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_dine_in: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    social_instagram: Mapped[str | None] = mapped_column(String(255), nullable=True)
    social_facebook: Mapped[str | None] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())


class StorefrontOrder(TenantScoped, Base):
    __tablename__ = "storefront_orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "order_number", name="uq_storefront_orders_tenant_code"),
        CheckConstraint("payment_status IN ('unpaid', 'awaiting_payment', 'paid', 'refunded')",
                        name="ck_storefront_orders_payment_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # The workspace's code (service.next_order_code; older orders keep their random ORD-YYYYMM-NNNN).
    order_number: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    # The secret of the order's public links (ADR-021 D15): 128 bits, 32 hex characters.
    access_token: Mapped[str] = mapped_column(String(64), nullable=False, default=_new_access_token,
                                              server_default=ACCESS_TOKEN_DEFAULT)
    customer_name: Mapped[str] = mapped_column(String(128), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_email: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # The storefront account this order belongs to (docs/storefront-accounts-design.md
    # D7), or NULL for a guest order. Set at checkout when the visitor is signed in,
    # and by the claim a sign-in runs over past guest orders with the same verified
    # phone. No foreign key on purpose: archiving a customer keeps the orders.
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )

    # delivery | pickup | dine_in
    delivery_type: Mapped[str] = mapped_column(String(32), default="delivery")
    delivery_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The delivery zone the visitor chose (ADR-020 P2-D4) and its name then; no foreign key, so
    # deleting a zone later keeps the order as it was placed.
    zone_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    zone_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    zone_name_en: Mapped[str | None] = mapped_column(String(128), nullable=True)
    table_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    subtotal: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"), server_default=text("0"))
    delivery_fee: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"), server_default=text("0"))
    discount_amount: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"), server_default=text("0"))
    coupon_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    total_amount: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"), server_default=text("0"))

    # pending | confirmed | preparing | out_for_delivery | completed | cancelled
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)

    # cod | fawry | instapay | card
    payment_method: Mapped[str] = mapped_column(String(32), default="cod")
    # service.PAYMENT_STATES: unpaid | awaiting_payment | paid | refunded
    payment_status: Mapped[str] = mapped_column(String(32), default="unpaid", server_default=text("'unpaid'"))
    fawry_ref: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Values of the fields variants and the workspace add (app/framework/fields.py).
    extra: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))

    items: Mapped[list[StorefrontOrderItem]] = relationship(
        "StorefrontOrderItem", back_populates="order", cascade="all, delete-orphan", lazy="selectin"
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())

    @validates("items")
    def _line_in_this_workspace(self, _key, item):
        """A line belongs to its order's workspace (RLS checks it on insert)."""
        if item.tenant_id is None:
            item.tenant_id = self.tenant_id
        return item


class StorefrontOrderItem(TenantScoped, Base):
    __tablename__ = "storefront_order_items"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("storefront_orders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    # The product's name and its English name when the order was placed (E1-06), like the order's
    # zone_name/zone_name_en: each page or screen shows its own language's. Lines from before keep
    # the name in the language the shopper bought in, and no English.
    product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    product_name_en: Mapped[str | None] = mapped_column(String(255), nullable=True)
    unit_price: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    # The average cost the line left stock at when the merchant confirmed the order
    # (D5). NULL before confirm and after a cancel restores it; a cancel restores
    # exactly the lines carrying a cost, at that cost.
    unit_cost: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, default=Decimal("1"))
    total_price: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    order: Mapped[StorefrontOrder] = relationship("StorefrontOrder", back_populates="items")


class StorefrontCoupon(Base):
    __tablename__ = "storefront_coupons"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    discount_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    discount_amount: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    min_order_amount: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    max_uses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
