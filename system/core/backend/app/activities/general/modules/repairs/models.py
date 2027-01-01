"""Repairs: database models."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, SmallInteger, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class RepairTicket(TenantScoped, Base):
    """One device left for repair.

    tracking_code is the visitor's key to the ticket on the site: MNT- and 8 random Crockford
    base32 characters, never a sequence. stage is one of the workspace's repair ticket stages
    (app/framework/stages.py); cancelled_at marks a cancelled ticket. internal_note never leaves
    the back office."""

    __tablename__ = "repair_tickets"
    __table_args__ = (
        Index("ux_repair_tickets_tenant_code", "tenant_id", "tracking_code", unique=True),
        Index("ix_repair_tickets_tracking_code", "tracking_code"),
        Index("ix_repair_tickets_tenant_updated", "tenant_id", "updated_at"),
        Index("ix_repair_tickets_tenant_branch", "tenant_id", "warehouse_id"),
        Index("ix_repair_tickets_returned_from", "tenant_id", "returned_from", postgresql_where=text("returned_from IS NOT NULL")),
        Index("ix_repair_tickets_extra_serial", "tenant_id", text("(extra ->> 'serial')")),
        CheckConstraint("warranty_days BETWEEN 1 AND 3650 AND (warranty_until IS NULL OR warranty_days IS NOT NULL)", name="ck_repair_tickets_warranty"),
    )
    # updated_at is set by the database on every UPDATE (onupdate=now()). Without this the flush
    # expires it, and the answer after a stage change reads it after the commit: a lazy load an
    # async session refuses (MissingGreenlet). eager_defaults brings it back in the UPDATE itself.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    tracking_code: Mapped[str] = mapped_column(String(16), nullable=False)
    customer_name: Mapped[str] = mapped_column(String(128), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    device_label: Mapped[str] = mapped_column(String(255), nullable=False)
    fault: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    # The stage's place on the standard ladder: read by the release before v167, kept while the
    # compatibility view is (see README.md).
    step: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default=text("0"))
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="received", server_default=text("'received'"))
    public_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    internal_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The branch the device is in (branch.py). None: a ticket from before this, or one nobody was sure of.
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id"), nullable=True)
    # Handed over with no invoice of its agreed price, or with no price either: why, who said so and when (parts.gone_unbilled). Empty again
    # once it is billed, or moves from there.
    unbilled_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    unbilled_by_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    unbilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The warranty on the repair (warranty.py): its days, and the last one it covers, set at the handover. Moved back, a ticket
    # keeps the days, which the next handover starts from.
    warranty_days: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    warranty_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    # The ticket this device was handed over on before it came back, and whether that one's warranty covered it that day (returns.py).
    returned_from: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("repair_tickets.id", ondelete="SET NULL"), nullable=True)
    returned_covered: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # Values of the fields variants and the workspace add (app/framework/fields.py).
    extra: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class RepairPrice(TenantScoped, Base):
    """One total price given for a ticket, and the customer's answer to it.

    A row never changes once answered, and its amount never changes at all: the answer is to this exact
    amount. Another price (or another answer) is another row, and the last one (`number`) counts."""

    __tablename__ = "repair_prices"
    __table_args__ = (
        Index("ux_repair_prices_ticket_number", "tenant_id", "ticket_id", "number", unique=True),
        CheckConstraint("amount > 0", name="ck_repair_prices_amount"),
        CheckConstraint("purpose IN ('repair', 'inspection')", name="ck_repair_prices_purpose"),
        CheckConstraint("inspection_amount IS NULL OR (purpose = 'repair' AND inspection_amount >= 0 AND inspection_amount < amount)",
                        name="ck_repair_prices_inspection"),
        CheckConstraint("decision IN ('approved', 'declined')", name="ck_repair_prices_decision"),
        CheckConstraint("decided_via IN ('counter', 'phone', 'site')", name="ck_repair_prices_via"),
        CheckConstraint("(decision IS NULL) = (decided_at IS NULL) AND (decision IS NULL) = (decided_via IS NULL)",
                        name="ck_repair_prices_answer"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    ticket_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("repair_tickets.id", ondelete="CASCADE"),
                                                 nullable=False)
    number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    # The repair, or the inspection alone when nothing is repaired.
    purpose: Mapped[str] = mapped_column(String(12), nullable=False, default="repair", server_default="repair")
    # Of a repair's price, the inspection the customer had agreed to before it: 0 when the shop took it off, None without one.
    inspection_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    # The shop's service it was given for, and that service's own price then; None: none was chosen.
    offering_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    offering_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    # What the price covers, in the customer's sight: "تغيير الشاشة".
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    user_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    # NULL: the customer hasn't answered. `decided_by`: who of the team wrote the answer down; nobody
    # when the customer answered on the site.
    decision: Mapped[str | None] = mapped_column(String(16), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_via: Mapped[str | None] = mapped_column(String(16), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    decided_by_name: Mapped[str | None] = mapped_column(String(128), nullable=True)


class RepairPart(TenantScoped, Base):
    """Something of the shop's put on a ticket: a part, or a service it sells. A part leaves the shelf when it goes on
    (`movement_id`) and comes back when it is taken off. The row stays then, so a late copy of the same request adds
    nothing. Its names are as they were that day."""

    __tablename__ = "repair_parts"
    __table_args__ = (
        Index("ix_repair_parts_ticket", "tenant_id", "ticket_id"),
        CheckConstraint("qty > 0", name="ck_repair_parts_qty"),
        CheckConstraint("price >= 0 AND price <= list_price", name="ck_repair_parts_price"),
    )

    # Made by the screen: the same request again finds the same part.
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    ticket_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("repair_tickets.id", ondelete="CASCADE"),
                                                 nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id"), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id"), nullable=False)
    movement_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("stock_movements.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(256), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    list_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    user_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    removed_by_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
