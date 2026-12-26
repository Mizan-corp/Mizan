import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.platform.tenancy.context import TenantScoped
from app.db.base import Base


class Notification(TenantScoped, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("idx_notifications_tenant_created", "tenant_id", "created_at"),
        Index("idx_notifications_user_read", "user_id", "is_read"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    type: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    # types: storefront_order, low_stock, invoice_overdue, shift_alert, billing_alert, system
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="info")
    # severity: info, warning, error, success
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    # The English (v170), written beside the Arabic by app/platform/notifications/write.py; None on
    # the rows from before, which show their Arabic.
    title_en: Mapped[str | None] = mapped_column(String(256), nullable=True)
    body_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    link: Mapped[str | None] = mapped_column(String(256), nullable=True)
    data_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # One's own notification (user_id set): read here. A shared one (user_id NULL) is read and hidden
    # per user in NotificationUserState; here is_read only says it was read for everyone before that.
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class NotificationUserState(TenantScoped, Base):
    """One user's state of a shared notification: when they read it, and whether they removed it
    from their own list. Other users' view of it doesn't change."""
    __tablename__ = "notification_user_states"

    notification_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("notifications.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
