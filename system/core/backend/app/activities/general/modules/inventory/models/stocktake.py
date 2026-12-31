"""A stocktake: who counted what, when, and what the owner decided (stocktake/)."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped

OPEN, APPROVED, CANCELLED = "open", "approved", "cancelled"


class Stocktake(TenantScoped, Base):
    """One count of a branch, or of part of it. A branch has one open at a time; everyone joins it."""

    __tablename__ = "stocktakes"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'approved', 'cancelled')", name="stocktakes_status_check"),
        CheckConstraint("scope IN ('all', 'category', 'shelf', 'uncounted')", name="stocktakes_scope_check"),
        Index("uq_stocktakes_number", "tenant_id", "number", unique=True),
        Index("uq_stocktakes_open", "tenant_id", "warehouse_id", unique=True, postgresql_where=text("status = 'open'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    number: Mapped[int] = mapped_column(Integer)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"))
    scope: Mapped[str] = mapped_column(String(16))
    category_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("categories.id", ondelete="SET NULL"))
    shelf: Mapped[str | None] = mapped_column(String(32))
    # Whether the people counting see the system's number (off: they count what is there, not what is written).
    show_recorded: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    status: Mapped[str] = mapped_column(String(16), default=OPEN, server_default=OPEN)
    started_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Whether every phone that opened it said so (StocktakeDevice). Not so for one from before phones were known.
    phones_known: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    not_counted: Mapped[int | None] = mapped_column(Integer)  # how many of what it set out to count nobody had, when approved


class StocktakeEntry(TenantScoped, Base):
    """One scan or one typed number. Added to and never changed. The device makes the id, so an entry
    sent twice is kept once."""

    __tablename__ = "stocktake_entries"
    __table_args__ = (
        CheckConstraint("op IN ('add', 'set')", name="stocktake_entries_op_check"),
        Index("ix_stocktake_entries_product", "stocktake_id", "product_id"),
    )

    stocktake_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stocktakes.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    op: Mapped[str] = mapped_column(String(3))
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    round: Mapped[int] = mapped_column(SmallInteger, default=0, server_default=text("0"))
    counted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # by the server's clock (stocktake/clock.py)
    # The earliest it can have been, when the device's clock changed and `counted_at` is only the latest.
    counted_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    late: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))  # after the approval: kept, changes nothing
    device_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the phone it was counted on (StocktakeDevice)
    elsewhere: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))  # of a typed number: what the person's other phones showed then


class StocktakeLine(TenantScoped, Base):
    """What the owner decided about a product and, once approved, the result as it was then."""

    __tablename__ = "stocktake_lines"
    __table_args__ = (
        CheckConstraint("decision IN ('keep', 'skip', 'none', 'gone')", name="stocktake_lines_decision_check"),
        # A first count has nothing to compare with.
        CheckConstraint("first IS NOT TRUE OR (expected IS NULL AND difference IS NULL)", name="stocktake_lines_first_check"),
    )

    stocktake_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stocktakes.id", ondelete="CASCADE"), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    round: Mapped[int] = mapped_column(SmallInteger, default=0, server_default=text("0"))
    decision: Mapped[str | None] = mapped_column(String(8))
    first: Mapped[bool | None] = mapped_column(Boolean)
    counted: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    expected: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    difference: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    on_hand: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))


class StocktakePerson(TenantScoped, Base):
    __tablename__ = "stocktake_people"

    stocktake_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stocktakes.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_entry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # not written any more: StocktakeDevice.done_at


class StocktakeDevice(TenantScoped, Base):
    """A phone the stocktake was opened on, for each person signed in on it (stocktake/devices.py)."""

    __tablename__ = "stocktake_devices"

    stocktake_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stocktakes.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)  # made by the browser, kept in it
    kind: Mapped[str] = mapped_column(String(16), default="unknown", server_default="unknown")
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_entry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    waiting: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))  # counts still on it when last heard from
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    left_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # the owner approved without it


class StocktakeProduct(TenantScoped, Base):
    """A product added while counting: the device named it by its own id before the server knew it."""

    __tablename__ = "stocktake_products"

    stocktake_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stocktakes.id", ondelete="CASCADE"), primary_key=True)
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class StocktakeLateDecision(TenantScoped, Base):
    """The manager's word on a product whose counts arrived after the approval (stocktake/late.py). Added to and never
    changed: what arrives after it is asked about again."""

    __tablename__ = "stocktake_late_decisions"
    __table_args__ = (
        CheckConstraint("decision IN ('added', 'left')", name="stocktake_late_decisions_decision_check"),
        Index("ix_stocktake_late_decisions_product", "stocktake_id", "product_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    stocktake_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stocktakes.id", ondelete="CASCADE"))
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"))
    decision: Mapped[str] = mapped_column(String(8))
    entries: Mapped[int] = mapped_column(Integer)  # how many late counts of it he had in front of him
    counted: Mapped[Decimal] = mapped_column(Numeric(12, 3))  # what the count came to with them
    by_person: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))  # of that, when added
    difference: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal(0), server_default=text("0"))  # what it changed in the stock
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
