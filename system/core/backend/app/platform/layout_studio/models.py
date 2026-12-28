"""The layout studio's stored overrides (step 7). One row per (activity, role): the working
draft and the published override. Both NULL means the activity's file layout is in force.
Platform-scoped: no tenant_id, and only the admin API writes it (admin_api/routers/layouts.py)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PlatformLayoutOverride(Base):
    __tablename__ = "platform_layout_overrides"
    __table_args__ = (UniqueConstraint("activity_id", "role_code", name="uq_platform_layout_overrides"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    activity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    role_code: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    draft: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    published: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
