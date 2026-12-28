"""Messaging: database models (platform tables). See README.md."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, Numeric, SmallInteger, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped

# queued: a provider that sends by itself has it. waiting: for one tap from the team. sent, then
# delivered and read when the provider says so. failed: it didn't go. skipped: dropped before it went.
STATUSES = ("queued", "waiting", "sent", "delivered", "read", "failed", "skipped")
OPEN = ("queued", "waiting")


class MessageConsent(TenantScoped, Base):
    """One answer a customer gave to being messaged about their orders and devices. Never edited."""

    __tablename__ = "message_consents"
    __table_args__ = (Index("ix_message_consents_phone", "tenant_id", "phone", text("created_at DESC")),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    phone: Mapped[str] = mapped_column(String(32), nullable=False)  # international, "+201012345678"
    agreed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # consent.SOURCES
    # The order or ticket the question was asked on.
    record: Mapped[str] = mapped_column(String(32), nullable=False)
    record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    # Who of the team wrote it down; null when the customer answered on the site.
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    user_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CustomerMessage(TenantScoped, Base):
    """One message about an order or a device: the queue, and what became of it (queue.py). It keeps no
    name, number or text."""

    __tablename__ = "customer_messages"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'waiting', 'sent', 'delivered', 'read', 'failed', 'skipped')",
                        name="customer_messages_status_check"),
        CheckConstraint("(cost IS NULL) = (currency IS NULL)", name="customer_messages_cost_check"),
        Index("uq_customer_messages_once", "tenant_id", "once", unique=True),
        Index("ix_customer_messages_open", "tenant_id", "status", "created_at"),
        Index("ix_customer_messages_record", "tenant_id", "record", "record_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    record: Mapped[str] = mapped_column(String(32), nullable=False)
    record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    message: Mapped[str] = mapped_column(String(64), nullable=False)  # framework/messages.py: Message.id
    version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    once: Mapped[str] = mapped_column(String(160), nullable=False)  # what makes it one message (queue._once)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)  # why it was skipped or failed
    lang: Mapped[str | None] = mapped_column(String(2), nullable=True)  # the language it went in
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # What it cost the shop; null: nothing (one tap), or not known yet.
    cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    # Who of the team sent it or dropped it; null when a provider sent it by itself.
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    user_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)  # not worth sending after
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
