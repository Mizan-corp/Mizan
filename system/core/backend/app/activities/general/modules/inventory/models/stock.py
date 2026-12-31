import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Numeric, String, Text, func, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.platform.tenancy.context import TenantScoped
from app.db.base import Base


class MovementType(enum.StrEnum):
    opening_stock  = "opening_stock"
    purchase       = "purchase"
    return_in      = "return_in"
    adjustment_in  = "adjustment_in"
    transfer_in    = "transfer_in"
    sale           = "sale"
    damage         = "damage"
    adjustment_out = "adjustment_out"
    transfer_out   = "transfer_out"
    return_out     = "return_out"   # goods sent back to a supplier (a purchase return)

    @property
    def is_in(self) -> bool:
        return self in IN_TYPES

# Canonical tuples — import from here instead of redeclaring
IN_TYPES = ("opening_stock", "purchase", "return_in", "adjustment_in", "transfer_in")
OUT_TYPES = ("sale", "damage", "adjustment_out", "transfer_out", "return_out")


class StockMovement(TenantScoped, Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        Index("idx_stock_movements_product_warehouse", "product_id", "warehouse_id"),
        Index("idx_stock_movements_cost_found", "sale_id", postgresql_where=text("cost_found_at IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), index=True)
    movement_type: Mapped[MovementType] = mapped_column(SAEnum(MovementType, name="movement_type_enum"), nullable=False)
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    ref_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    ref_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sale_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales.id", ondelete="SET NULL"), nullable=True, index=True)
    purchase_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True, index=True)

    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # A branch's first count of the product found less than was recorded: opening stock put right, not a shortage.
    first_count: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Pieces of it that had been sold already, below zero, and the change in their cost (services/stock.py SoldBefore).
    already_sold: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    sold_cost_change: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # What rounding left between the amount the books take for it and what it changed in quantity × average (services/cost_rounding.py).
    cost_rounding: Mapped[Decimal | None] = mapped_column(Numeric(18, 7), nullable=True)
    # Recorded without a cost: when it took the first its product got. The ledger's one entry for them all has the same time.
    cost_found_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class ProductCostChange(TenantScoped, Base):
    """A cost that changed what the stock is worth, in one branch: typed on a product with no average, or its first. The pieces the branch held
    then, and the difference. Or, once and for every branch, the price of goods that had come in without one (stock.price_known). `change_id`: the one save of the one product. Added to and never changed (services/stock.py, _keep_changes)."""

    __tablename__ = "product_cost_changes"
    __table_args__ = (Index("ix_product_cost_changes_product", "product_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    change_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"))
    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"))
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    cost_before: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    cost_after: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    value_change: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    cost_rounding: Mapped[Decimal | None] = mapped_column(Numeric(18, 7), nullable=True)  # as a movement's
    changed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CostRounding(TenantScoped, Base):
    """What rounding had left in the stock's worth, moved to the cost of goods sold of that night, in one branch (services/cost_rounding.py).
    `night_id`: the one time it was done. Added to and never changed."""

    __tablename__ = "cost_roundings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    night_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
