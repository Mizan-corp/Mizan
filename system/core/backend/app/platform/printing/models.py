"""Papers waiting for a printer, and the device that prints for each place."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class PrintPaper(TenantScoped, Base):
    """One paper a module sent to a place that prints. `key` is the module's own name for it: sent again, it is the same paper."""
    __tablename__ = "print_papers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "key", name="uq_print_papers_key"),
        Index("ix_print_papers_waiting", "tenant_id", "branch_id", "place", "asked_at",
              postgresql_where=text("printed_at IS NULL AND dropped_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"))
    place: Mapped[str] = mapped_column(String(80), nullable=False)
    place_name: Mapped[str] = mapped_column(String(80), nullable=False)
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)  # what a screen calls it: «ترابيزة 4»
    lang: Mapped[str] = mapped_column(String(2), nullable=False, default="ar", server_default="ar")
    body: Mapped[str] = mapped_column(Text, nullable=False)  # HTML the module built from receipt.py's parts
    test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    sent_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)  # when it was last asked for
    times: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))  # copies handed to a device
    page: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)  # the open page that has it
    printed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dropped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # nobody needs it any more
    told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # its sender's screen said that it is late
    known_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # somebody told the place themselves


class PrintStation(TenantScoped, Base):
    """Which device prints for a place, while its page is open."""
    __tablename__ = "print_stations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True, index=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), primary_key=True)
    place: Mapped[str] = mapped_column(String(80), primary_key=True)
    device: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    page: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)  # each opening of the page: two tabs are two
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    works_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # somebody saw its test paper come out
