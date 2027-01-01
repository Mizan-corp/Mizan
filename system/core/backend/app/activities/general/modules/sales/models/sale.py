import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, Text, UniqueConstraint, func, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.platform.tenancy.context import TenantScoped
from app.db.base import Base


class SaleMode(enum.StrEnum):
    retail = "retail"
    wholesale = "wholesale"


class SaleStatus(enum.StrEnum):
    draft = "draft"
    quotation = "quotation"   # عرض سعر — لم يُخصم من المخزون بعد
    confirmed = "confirmed"
    returned = "returned"
    cancelled = "cancelled"


class SaleSource(enum.StrEnum):
    till = "till"         # sold in the shop, at the till or from the sales screen
    website = "website"
    phone = "phone"


class Sale(TenantScoped, Base):
    __tablename__ = "sales"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Values of the fields variants and the workspace add (app/framework/fields.py).
    extra: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    invoice_number: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False, index=True)
    cashier_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # The manager who sent it from the till of a cashier whose access had been stopped (pos/stopped_till.py).
    sent_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    shift_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("shifts.id", ondelete="SET NULL"), nullable=True, index=True)
    sale_mode: Mapped[SaleMode] = mapped_column(SAEnum(SaleMode, name="sale_mode_enum"), default=SaleMode.retail)
    status: Mapped[SaleStatus] = mapped_column(SAEnum(SaleStatus, name="sale_status_enum"), default=SaleStatus.confirmed, index=True)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    # How much of discount_amount is the piastres a cashier let go (services/sales.py, _accept_gap).
    rounding_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0, server_default=text("0"))
    net_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    # What the customer pays for delivery, VAT included, and the VAT in it. Both are part of net_total and
    # tax_amount, and are no line: the goods are net_total - delivery_fee (M2-20).
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0, server_default=text("0"))
    delivery_tax: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0, server_default=text("0"))
    # The VAT in net_total (ADR-014 D6): the sum of the lines' tax_amount; net_total - tax_amount is
    # the value before VAT. 0 when the workspace isn't VAT-registered.
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0, server_default=text("0"))
    paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True, default=0)
    is_credit: Mapped[bool] = mapped_column(Boolean, default=False)
    payment_method: Mapped[str] = mapped_column(String(32), default="cash")
    wallet_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("payment_wallets.id", ondelete="SET NULL"), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    returns_total: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True, default=0)
    # A return is its own document (status 'returned') pointing to the sale it returns (ADR-014 D4).
    return_of: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales.id"), nullable=True)
    # The id the POS gave the sale on the device (offline queue, retries): a sale sent twice with
    # the same local_id is recorded once in the shop, whoever sends it (SAL-2). On a module's sale: its request.
    local_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    last_paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Where it was sold (ADR-022 D4): SaleSource. A return carries the source of the sale it returns.
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="till", server_default=text("'till'"))
    # The website order this invoice came from (services/orders.py). An order has one live invoice at most.
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("storefront_orders.id", ondelete="SET NULL"), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # When it was made. A sale made at the till without a connection reaches the server later, at
    # `received_at` (services/sold_at.py); returns, quotations and drafts have none.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # When it was written, for a sale that began as a quotation or a draft: it was sold when it was confirmed.
    drafted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The module's record this is the invoice of, and which part of it (services/record.py). Such a record has one
    # live sale at most: one cancelled or returned in full is no longer live, so a corrected one can take its place.
    from_module: Mapped[str | None] = mapped_column(String(64), nullable=True)
    from_record: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    from_part: Mapped[str | None] = mapped_column(String(64), nullable=True)
    from_live: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    # Who bought, when he isn't one of the shop's customers.
    buyer_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    buyer_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    buyer_national_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # How far it took the customer past his credit limit, when the work was already done and couldn't be refused.
    over_credit_limit: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)

    @property
    def sold_offline_at(self) -> datetime | None:
        """When it was made, for a sale that reached the server later: the rows made with it carry this time.
        None for the others."""
        return self.created_at if self.received_at and self.received_at != self.created_at else None

    @hybrid_property
    def nothing_paid(self):
        """Work a module billed at zero (a repair for free): an invoice that keeps its costs, and no sale to count."""
        return (self.from_module != None) & (self.net_total == 0)  # noqa: E711  (SQL and Python alike)

    items: Mapped[list["SaleItem"]] = relationship(back_populates="sale", cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("tenant_id", "invoice_number", name="uq_sales_invoice_number"),
                      Index("uq_sales_device_id", "tenant_id", "local_id", unique=True,
                            postgresql_where=text("local_id IS NOT NULL")),
                      CheckConstraint("num_nonnulls(from_module, from_record, from_part) IN (0, 3)", name="ck_sales_from"),
                      Index("uq_sales_from", "tenant_id", "from_module", "from_record", "from_part", unique=True,
                            postgresql_where=text("from_module IS NOT NULL AND from_live")),
                      Index("ix_sales_order_id", "order_id", postgresql_where=text("order_id IS NOT NULL")),
                      Index("uq_sales_order", "tenant_id", "order_id", unique=True,
                            postgresql_where=text("order_id IS NOT NULL AND status <> 'cancelled'")))

class SaleItem(TenantScoped, Base):
    __tablename__ = "sale_items"
    __table_args__ = (Index("ix_sale_items_return_of_item_id", "return_of_item_id",
                            postgresql_where=text("return_of_item_id IS NOT NULL")),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Values of the fields variants and the workspace add (app/framework/fields.py).
    extra: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    sale_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sales.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), index=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    # Sold in the product's smaller unit (inventory/services/small_unit.py): the quantity and the price are of that.
    small: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    discount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    # VAT at the time of the document (ADR-014 D6): the product's code then (NULL: no VAT, the
    # workspace isn't registered, or a line from before v94), its rate, the tax, and the line's
    # value after every discount without VAT (net_amount + tax_amount is what the line costs).
    tax_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0, server_default=text("0"))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0, server_default=text("0"))
    net_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # A few words a module adds under the name, and the price this one stands beside: the one before it was lowered, or where
    # a service's price starts from. The server writes both; a till or a screen can't send them.
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    list_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    # On a return: the line it takes back. NULL on returns from before it was kept, which name only the product.
    return_of_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sale_items.id", ondelete="SET NULL"), nullable=True)

    sale: Mapped["Sale"] = relationship(back_populates="items")
