"""Platform staff: the people who sign in to Mizan's admin panel and act on every workspace (ADR-022).

They belong to no workspace. The same person may also hold an owner account and a login in a
workspace's ERP; those are other rows, with other passwords, and nothing links them to this one.
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PlatformStaff(Base):
    __tablename__ = "platform_staff"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    # When they set their own password in the panel. NULL: a temporary one, or the one their workspace
    # login had when v174 copied it.
    own_password_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    # Sessions issued before this are refused (#77).
    tokens_valid_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (Index("uq_platform_staff_username", func.lower(username), unique=True),)
