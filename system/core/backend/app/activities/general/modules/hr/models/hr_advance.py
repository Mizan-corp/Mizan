"""HR Advances model."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Index, Numeric, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.platform.tenancy.context import TenantScoped
from app.db.base import Base


class HrAdvance(TenantScoped, Base):
    """Maps to hr_advances table: an advance, deduction or bonus of one employee in a month."""
    __tablename__ = "hr_advances"
    __table_args__ = (Index("ix_hr_advances_shift_id", "shift_id", postgresql_where=text("shift_id IS NOT NULL")),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    employee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hr_employees.id"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False, server_default=func.current_date())
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    record_type: Mapped[str | None] = mapped_column(String(16), default="سلفة", server_default="سلفة")  # سلفة (advance) / خصم (deduction) / مكافأة (bonus)
    # An advance's cash leaves this safe or wallet; deductions and bonuses move no cash.
    safe_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("safes.id"), nullable=True)
    wallet_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("payment_wallets.id"), nullable=True)
    # active, or cancelled (an advance's cash returned to its safe or wallet, its entry reversed).
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # An advance a month's pay couldn't cover, carried from that month's payroll period (HR-9): no
    # cash moved; it is cancelled only by reopening that month.
    carried_from_period_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hr_payroll_periods.id"), nullable=True)
    # The month that counted this record, set when it is approved and emptied when it is reopened. Until then the
    # next month approved takes it (payroll.load_records).
    collected_in_period_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hr_payroll_periods.id"), nullable=True)
    # Settled outside the payroll (deducted from a salary paid elsewhere, say): no month collects it. Marked while
    # this month was being prepared, and undone only while it still is.
    settled_in_period_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("hr_payroll_periods.id"), nullable=True)
    # The shift whose shortage or surplus this is (pos.service._record_payroll_variance).
    shift_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("shifts.id", ondelete="SET NULL"), nullable=True)
    settled_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
