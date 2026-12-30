"""Appointments: who or what can be booked, when, and every booking. Nothing here knows whose module uses it: no patient,
no ticket. That module keeps the booking's id on its own record."""
import uuid
from datetime import date, datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSTZRANGE, UUID, Range
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped

HELD, REQUESTED, BOOKED, ARRIVED, STARTED = "held", "requested", "booked", "arrived", "started"
DONE, CANCELLED, NO_SHOW = "done", "cancelled", "no_show"
LIVE = (HELD, REQUESTED, BOOKED, ARRIVED, STARTED)


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))


class SchedulingResource(TenantScoped, Base):
    """A person, a room, a chair or a device. A person is one row in the whole workspace, so two branches can't book him
    for the same time: his branch is on his hours."""

    __tablename__ = "scheduling_resources"
    __table_args__ = (
        CheckConstraint("kind IN ('person', 'room', 'chair', 'device')", name="scheduling_resources_kind_check"),
        Index("uq_scheduling_resources_user", "tenant_id", "user_id", unique=True, postgresql_where=text("user_id IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = _id()
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(160))
    # Where a room, a chair or a device stands.
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SchedulingHours(TenantScoped, Base):
    """One stretch of a resource's week, by time or by turn."""

    __tablename__ = "scheduling_hours"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="scheduling_hours_weekday_check"),
        CheckConstraint("slot_minutes BETWEEN 1 AND 1440", name="scheduling_hours_slot_check"),
        CheckConstraint("most > 0", name="scheduling_hours_most_check"),
        Index("ix_scheduling_hours_resource", "resource_id"),
    )

    id: Mapped[uuid.UUID] = _id()
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("scheduling_resources.id", ondelete="CASCADE"))
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id"))
    # The room or chair he works in then; a booking in this stretch takes it too.
    place_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("scheduling_resources.id", ondelete="SET NULL"))
    weekday: Mapped[int] = mapped_column(SmallInteger)  # 0 = Monday, as Python's weekday()
    starts: Mapped[time] = mapped_column(Time)
    ends: Mapped[time] = mapped_column(Time)  # not after `starts`: on the next day (20:00 to 01:00)
    by_turn: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # By time: a booking can start every so many minutes. None: every length of the service.
    slot_minutes: Mapped[int | None] = mapped_column(SmallInteger)
    # By turn: how many people at most. None: no limit.
    most: Mapped[int | None] = mapped_column(SmallInteger)
    # By turn: the last number given on each day from today on ({"2027-01-05": 12}), so a number someone was told is
    # never given to another, even after he moves to a different day.
    given: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SchedulingClosure(TenantScoped, Base):
    """Time off: of a resource, of a branch, or of the whole business when it names neither."""

    __tablename__ = "scheduling_closures"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="scheduling_closures_order_check"),
        CheckConstraint("resource_id IS NULL OR warehouse_id IS NULL", name="scheduling_closures_whose_check"),
        Index("ix_scheduling_closures_ends", "tenant_id", "ends_at"),
    )

    id: Mapped[uuid.UUID] = _id()
    resource_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("scheduling_resources.id", ondelete="CASCADE"))
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(160))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SchedulingService(TenantScoped, Base):
    """How long a service takes. Its name and its price are the product's."""

    __tablename__ = "scheduling_services"
    __table_args__ = (
        CheckConstraint("minutes BETWEEN 1 AND 1440", name="scheduling_services_minutes_check"),
        Index("uq_scheduling_services_product", "tenant_id", "product_id", unique=True),
    )

    id: Mapped[uuid.UUID] = _id()
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"))
    minutes: Mapped[int] = mapped_column(SmallInteger)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SchedulingServiceResource(TenantScoped, Base):
    """Who can do a service."""

    __tablename__ = "scheduling_service_resources"

    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("scheduling_services.id", ondelete="CASCADE"), primary_key=True)
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("scheduling_resources.id", ondelete="CASCADE"), primary_key=True)


class SchedulingBooking(TenantScoped, Base):
    """One person's booking: at a time, by turn on a day, or on a day only (a walk-in, or a day asked for on the site)."""

    __tablename__ = "scheduling_bookings"
    __table_args__ = (
        CheckConstraint("status IN ('held', 'requested', 'booked', 'arrived', 'started', 'done', 'cancelled', 'no_show')",
                        name="scheduling_bookings_status_check"),
        CheckConstraint("source IN ('desk', 'phone', 'site')", name="scheduling_bookings_source_check"),
        CheckConstraint("(starts_at IS NULL AND ends_at IS NULL) OR ends_at > starts_at", name="scheduling_bookings_time_check"),
        CheckConstraint("turn IS NULL OR (hours_id IS NOT NULL AND starts_at IS NULL)", name="scheduling_bookings_turn_check"),
        CheckConstraint("CASE WHEN status = 'held' THEN hold_key IS NOT NULL AND hold_until IS NOT NULL ELSE name <> '' END",
                        name="scheduling_bookings_hold_check"),
        Index("ix_scheduling_bookings_day", "tenant_id", "day"),
        Index("ix_scheduling_bookings_customer", "customer_id"),
        Index("ix_scheduling_bookings_resource", "resource_id"),
        Index("uq_scheduling_bookings_turn", "tenant_id", "hours_id", "day", "turn", unique=True, postgresql_where=text("turn IS NOT NULL")),
        Index("uq_scheduling_bookings_request", "tenant_id", "request_key", unique=True, postgresql_where=text("request_key IS NOT NULL")),
        Index("uq_scheduling_bookings_hold", "tenant_id", "hold_key", unique=True, postgresql_where=text("hold_key IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = _id()
    status: Mapped[str] = mapped_column(String(16))
    # Empty while the person is still writing it.
    name: Mapped[str] = mapped_column(String(160), default="", server_default=text("''"))
    phone: Mapped[str | None] = mapped_column(String(32))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="SET NULL"))
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id"))
    # Who it is with. None: whoever is free, or not chosen yet.
    resource_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("scheduling_resources.id"))
    service_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("scheduling_services.id"))
    # The day it belongs to. A booking at 00:30 in hours that began the evening before is that evening's.
    day: Mapped[date] = mapped_column(Date)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hours_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("scheduling_hours.id"))
    turn: Mapped[int | None] = mapped_column(Integer)
    # Put on top of another booking on purpose: it takes no time of its own.
    squeezed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    source: Mapped[str | None] = mapped_column(String(16))  # None: not recorded
    note: Mapped[str | None] = mapped_column(Text)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Every step and move: {"at", "by", "status", "reason"} or {"at", "by", "moved": {what it was}}.
    history: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    # The device's own id for the request: the same one twice is one booking.
    request_key: Mapped[str | None] = mapped_column(String(64))
    # The hash of the visitor's own secret. It stays after he books, so sending the form twice is one booking.
    hold_key: Mapped[str | None] = mapped_column(String(64))
    hold_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SchedulingBookingResource(TenantScoped, Base):
    """The time a booking takes from a person or a place. The database refuses two that overlap: that rule is in the
    migration only (`scheduling_no_double_booking`), because it needs an extension a model can't ask for."""

    __tablename__ = "scheduling_booking_resources"
    __table_args__ = (
        CheckConstraint("NOT isempty(during)", name="scheduling_booking_resources_during_check"),
        Index("ix_scheduling_booking_resources_resource", "resource_id"),
    )

    booking_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("scheduling_bookings.id", ondelete="CASCADE"), primary_key=True)
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("scheduling_resources.id"), primary_key=True)
    during: Mapped[Range[datetime]] = mapped_column(TSTZRANGE)  # its start in, its end out
    # Off once the booking is over, and for one squeezed in.
    takes_time: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
