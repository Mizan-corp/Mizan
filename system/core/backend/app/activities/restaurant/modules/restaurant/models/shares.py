"""A table's bill paid by several people. The money itself is held for the order (sales/models/held_payment.py) until the last one pays."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, SmallInteger, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.activities.restaurant.modules.restaurant.models.orders import _id, _when
from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class RestaurantShare(TenantScoped, Base):
    """What one person paid of a bill that isn't finished. Given back (`back_at`), the table owes it again."""
    __tablename__ = "restaurant_shares"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_restaurant_shares_amount"),
        Index("ix_restaurant_shares_order_id", "order_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)  # made on the device; the `request` of its held payments
    order_id: Mapped[uuid.UUID] = _id("restaurant_orders.id", "CASCADE")
    number: Mapped[int] = mapped_column(SmallInteger, nullable=False)  # the first, the second… of those that count
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    taken_at: Mapped[datetime] = _when(nullable=False, server_default=func.now())
    taken_by: Mapped[uuid.UUID | None] = _id("users.id", "SET NULL", nullable=True)
    back_at: Mapped[datetime | None] = _when(nullable=True)
    back_by: Mapped[uuid.UUID | None] = _id("users.id", "SET NULL", nullable=True)
    back_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)


class RestaurantShareLine(TenantScoped, Base):
    """How much of a dish that share was for, when he paid by dish: nobody is asked for it again."""
    __tablename__ = "restaurant_share_lines"
    __table_args__ = (CheckConstraint("qty > 0", name="ck_restaurant_share_lines_qty"),)

    share_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurant_shares.id", ondelete="CASCADE"), primary_key=True)
    line_id: Mapped[uuid.UUID] = _id("restaurant_order_lines.id", "CASCADE", primary_key=True, index=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
