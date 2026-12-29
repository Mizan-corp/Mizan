"""What a shop registered with the tax authority: itself, its branches and its tills."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class EtaProfile(TenantScoped, Base):
    __tablename__ = "eta_profile"
    __table_args__ = (CheckConstraint("environment IN ('preprod', 'production')", name="ck_eta_profile_environment"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    # Which of ETA's two systems the shop is connected to. No route changes it: production is opened with
    # the pilot shop (slice R8).
    environment: Mapped[str] = mapped_column(String(16), nullable=False, default="preprod", server_default=text("'preprod'"))
    trade_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    activity_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class EtaBranch(TenantScoped, Base):
    """A branch as the authority knows it: its code there and its address (the document's `branchAddress`)."""
    __tablename__ = "eta_branches"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_eta_branches_code"),)

    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"),
                                                    primary_key=True)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    governate: Mapped[str] = mapped_column(String(100), nullable=False)
    region_city: Mapped[str] = mapped_column(String(100), nullable=False)
    street: Mapped[str] = mapped_column(String(200), nullable=False)
    building_number: Mapped[str] = mapped_column(String(100), nullable=False)


class EtaTill(TenantScoped, Base):
    """A till registered with the authority. Its receipts form one chain, so it isn't a user or a computer:
    a shop with one branch may register a single one for all its cashiers."""
    __tablename__ = "eta_tills"
    __table_args__ = (UniqueConstraint("tenant_id", "serial", name="uq_eta_tills_serial"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"),
                                                    nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    serial: Mapped[str] = mapped_column(String(100), nullable=False)
    # Switched on at the authority's side, as the shop says; NULL while it is "pending" there.
    active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
