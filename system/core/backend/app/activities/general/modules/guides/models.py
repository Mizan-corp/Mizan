"""Guides: database models."""
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class Guide(TenantScoped, Base):
    """A guide. `published_at` set: it is on the website; null: a draft. The Arabic is in `title` and `body`,
    the English in `title_en` and `body_en`; which of the two a guide needs is the website's main language."""

    __tablename__ = "guides"
    __table_args__ = (
        Index("uq_guides_slug", "tenant_id", "slug", unique=True),
        Index("ix_guides_changed", "tenant_id", "changed_at"),
        CheckConstraint("published_at IS NULL OR slug IS NOT NULL", name="guides_published_has_address"),
        CheckConstraint("(record_source IS NULL) = (record_id IS NULL)", name="guides_record_whole"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    slug: Mapped[str | None] = mapped_column(String(120))  # made at the first publish, then kept
    title: Mapped[str] = mapped_column(String(120), default="", server_default="")
    title_en: Mapped[str] = mapped_column(String(120), default="", server_default="")
    body: Mapped[str] = mapped_column(Text, default="", server_default="")
    body_en: Mapped[str] = mapped_column(Text, default="", server_default="")
    photo_url: Mapped[str | None] = mapped_column(Text)
    # What it leads to, as framework/site_records.py names it: "<module>.<records>" and the record's id.
    record_source: Mapped[str | None] = mapped_column(String(64))
    record_id: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))  # one more at each save
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    changed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
