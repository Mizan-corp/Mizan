"""Database models for Pharmacy & Medication Management module."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.platform.tenancy.context import TenantScoped
from app.db.base import Base


class PharmacyDrug(TenantScoped, Base):
    __tablename__ = "pharmacy_drugs"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_pharmacy_drugs_tenant_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    code: Mapped[str] = mapped_column(String(32), index=True)
    trade_name: Mapped[str] = mapped_column(String(128), index=True)
    scientific_name: Mapped[str] = mapped_column(String(128), index=True)
    dosage_form: Mapped[str] = mapped_column(String(64), default="أقراص")
    strength: Mapped[str] = mapped_column(String(64), default="")
    barcode: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    unit_price: Mapped[float] = mapped_column(Float, default=0.0)
    is_controlled: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_prescription: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # The product this drug became (v63, ADR-006 phase 4e); the table is kept read-only.
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="SET NULL"), nullable=True)

    batches = relationship("PharmacyBatch", back_populates="drug", cascade="all, delete-orphan")


class PharmacyBatch(TenantScoped, Base):
    __tablename__ = "pharmacy_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    drug_id: Mapped[str] = mapped_column(String(36), ForeignKey("pharmacy_drugs.id"), index=True)
    batch_number: Mapped[str] = mapped_column(String(64), index=True)
    expiry_date: Mapped[str] = mapped_column(String(10), index=True)  # YYYY-MM-DD
    quantity_on_hand: Mapped[int] = mapped_column(Integer, default=0)
    purchase_cost: Mapped[float] = mapped_column(Float, default=0.0)
    supplier_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active")  # active, warning, expired, quarantined
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    drug = relationship("PharmacyDrug", back_populates="batches")


class PharmacyPrescription(TenantScoped, Base):
    __tablename__ = "pharmacy_prescriptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    # The doctor's own number, from his pad: another doctor has the same one (service.py).
    rx_number: Mapped[str] = mapped_column(String(32), index=True)
    patient_name: Mapped[str] = mapped_column(String(128))
    patient_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    doctor_name: Mapped[str] = mapped_column(String(128))
    doctor_license: Mapped[str | None] = mapped_column(String(64), nullable=True)
    diagnosis: Mapped[str | None] = mapped_column(String(256), nullable=True)
    insurance_company: Mapped[str | None] = mapped_column(String(128), nullable=True)
    copay_percentage: Mapped[float] = mapped_column(Float, default=0.0)
    total_amount: Mapped[float] = mapped_column(Float, default=0.0)
    patient_paid: Mapped[float] = mapped_column(Float, default=0.0)
    insurance_covered: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(32), default="dispensed")  # dispensed, pending, cancelled
    dispensed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Dispensed through a sale (the POS pharmacy variant, ADR-006 phase 4).
    sale_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales.id", ondelete="SET NULL"), nullable=True, index=True)
    patient_national_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


class PharmacyControlledLog(TenantScoped, Base):
    __tablename__ = "pharmacy_controlled_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    drug_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("pharmacy_drugs.id"), index=True, nullable=True)
    # The drug as a product, and the sale that dispensed it (ADR-006 phase 4).
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    sale_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales.id", ondelete="SET NULL"), nullable=True, index=True)
    batch_number: Mapped[str] = mapped_column(String(64))
    patient_name: Mapped[str] = mapped_column(String(128))
    patient_national_id: Mapped[str] = mapped_column(String(32))
    prescriber_doctor: Mapped[str] = mapped_column(String(128))
    doctor_license: Mapped[str | None] = mapped_column(String(64), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    # What `quantity` counts, when it isn't the product's own unit: strips of a box (inventory/services/small_unit.py).
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    transaction_type: Mapped[str] = mapped_column(String(32), default="dispense")  # dispense, receive, discard
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PharmacyControlledReturn(TenantScoped, Base):
    """What came back of a line of the register (register.py)."""
    __tablename__ = "pharmacy_controlled_returns"
    __table_args__ = (CheckConstraint("kind IN ('return', 'cancel')", name="ck_pharmacy_controlled_returns_kind"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    log_id: Mapped[str] = mapped_column(String(36), ForeignKey("pharmacy_controlled_logs.id", ondelete="CASCADE"), index=True)
    sale_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales.id", ondelete="SET NULL"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(16))
    batch_number: Mapped[str] = mapped_column(String(64))
    quantity: Mapped[int] = mapped_column(Integer)
    done_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    done_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
