"""Repairs: database models."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, SmallInteger, String, Text, func, text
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
        Index("ix_repair_tickets_extra_serial", "tenant_id", text("(extra ->> 'serial')")),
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
    # Values of the fields variants and the workspace add (app/framework/fields.py).
    extra: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
