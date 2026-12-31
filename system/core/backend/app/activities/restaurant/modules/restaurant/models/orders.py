"""An order, what is on it, and what each station was asked to make."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


def _id(target: str, ondelete: str, **more):
    return mapped_column(UUID(as_uuid=True), ForeignKey(target, ondelete=ondelete), **more)


def _when(**more):
    return mapped_column(DateTime(timezone=True), **more)


class RestaurantOrder(TenantScoped, Base):
    """A table's order, or one taken at the counter. Paid and handed over are two facts: a café takes the money first, a
    restaurant last. It is `closed_at` once both are true, or once everything on it is cancelled."""
    __tablename__ = "restaurant_orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "branch_id", "day", "number", name="uq_restaurant_orders_number"),
        CheckConstraint("kind IN ('table', 'takeaway', 'delivery')", name="ck_restaurant_orders_kind"),
        CheckConstraint("(kind = 'table') = (table_id IS NOT NULL)", name="ck_restaurant_orders_table"),
        Index("ix_restaurant_orders_open", "tenant_id", "branch_id", postgresql_where=text("closed_at IS NULL")),
        Index("ix_restaurant_orders_table_id", "table_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)  # made on the device
    branch_id: Mapped[uuid.UUID] = _id("warehouses.id", "RESTRICT")
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    table_id: Mapped[uuid.UUID | None] = _id("restaurant_hall_tables.id", "RESTRICT", nullable=True)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)  # «طلب 43»: from 1 every day, in the branch
    people: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    call_out: Mapped[str | None] = mapped_column(String(60), nullable=True)  # a takeaway's: the name or phone to call when it is ready
    waiter_id: Mapped[uuid.UUID | None] = _id("users.id", "SET NULL", nullable=True)
    opened_at: Mapped[datetime] = _when(nullable=False, server_default=func.now())
    bill_asked_at: Mapped[datetime | None] = _when(nullable=True)
    bill_printed: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    discount_kind: Mapped[str | None] = mapped_column(String(8), nullable=True)  # percent, or amount
    discount_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    discount_limit: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)  # the most he could give then, in percent
    discount_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    discount_at: Mapped[datetime | None] = _when(nullable=True)
    bill_discount: Mapped[str | None] = mapped_column(String(24), nullable=True)  # on the bill printed last, as `orders.on_paper` says it
    handed_over_at: Mapped[datetime | None] = _when(nullable=True)
    paid_at: Mapped[datetime | None] = _when(nullable=True)
    cancelled_at: Mapped[datetime | None] = _when(nullable=True)
    closed_at: Mapped[datetime | None] = _when(nullable=True)


class RestaurantOrderLine(TenantScoped, Base):
    """One dish on an order, with the names (Arabic and English) and the price it had when it was sent: tomorrow's menu doesn't change it. Lines
    are added and marked, never rewritten; cancelling two of five splits them off as a line of their own."""
    __tablename__ = "restaurant_order_lines"
    __table_args__ = (
        CheckConstraint("state IN ('sent', 'ready', 'handed', 'cancelled')", name="ck_restaurant_order_lines_state"),
        CheckConstraint("qty > 0", name="ck_restaurant_order_lines_qty"),
        CheckConstraint("(state = 'cancelled') = (cancelled_at IS NOT NULL)", name="ck_restaurant_order_lines_cancelled"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)  # made on the device: sent twice, it lands once
    order_id: Mapped[uuid.UUID] = _id("restaurant_orders.id", "CASCADE", index=True)
    product_id: Mapped[uuid.UUID] = _id("products.id", "RESTRICT", index=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(256), nullable=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)  # of one, with its options
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    state: Mapped[str] = mapped_column(String(10), nullable=False)
    sent_at: Mapped[datetime] = _when(nullable=False, server_default=func.now())
    sent_by: Mapped[uuid.UUID | None] = _id("users.id", "SET NULL", nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    cancelled_at: Mapped[datetime | None] = _when(nullable=True)
    cancelled_by: Mapped[uuid.UUID | None] = _id("users.id", "SET NULL", nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)


class RestaurantOrderLineOption(TenantScoped, Base):
    """An option picked on a line, with the names and the price it had then."""
    __tablename__ = "restaurant_order_line_options"

    line_id: Mapped[uuid.UUID] = _id("restaurant_order_lines.id", "CASCADE", primary_key=True)
    option_id: Mapped[uuid.UUID] = _id("restaurant_options.id", "RESTRICT", primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(64), nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class RestaurantTicket(TenantScoped, Base):
    """One send to one station. `added`: the order already had something, so the kitchen reads it as an addition."""
    __tablename__ = "restaurant_tickets"
    __table_args__ = (Index("ix_restaurant_tickets_open", "tenant_id", "station_id", postgresql_where=text("done_at IS NULL")),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = _id("restaurant_orders.id", "CASCADE", index=True)
    station_id: Mapped[uuid.UUID] = _id("restaurant_stations.id", "RESTRICT")
    added: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    sent_at: Mapped[datetime] = _when(nullable=False, server_default=func.now())
    done_at: Mapped[datetime | None] = _when(nullable=True)
    done_by: Mapped[uuid.UUID | None] = _id("users.id", "SET NULL", nullable=True)


class RestaurantTicketLine(TenantScoped, Base):
    """A line on a ticket."""
    __tablename__ = "restaurant_ticket_lines"

    ticket_id: Mapped[uuid.UUID] = _id("restaurant_tickets.id", "CASCADE", primary_key=True)
    line_id: Mapped[uuid.UUID] = _id("restaurant_order_lines.id", "CASCADE", primary_key=True, index=True)
