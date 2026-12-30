import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Numeric, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class ShiftShortage(TenantScoped, Base):
    """One answer about a shift's shortage (services/shortages.py): what it was about, and how much of it is deducted."""
    __tablename__ = "hr_shift_shortages"
    __table_args__ = (Index("ix_hr_shift_shortages_shift_id", "shift_id"),
                      Index("ix_hr_shift_shortages_advance_id", "advance_id", postgresql_where=text("advance_id IS NOT NULL")),
                      Index("uq_hr_shift_shortages_period", "tenant_id", "shift_id", "period_id", unique=True, postgresql_where=text("period_id IS NOT NULL")))

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    shift_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("shifts.id", ondelete="CASCADE"), nullable=False)
    employee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False)
    # The month it was decided in. None: money given back since, which the next month approved takes.
    period_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("hr_payroll_periods.id", ondelete="CASCADE"), nullable=True)
    advance_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("hr_advances.id", ondelete="SET NULL"), nullable=True)
    # Both below zero for money given back.
    shortage: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    deducted: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # What the pay didn't cover of what was to be deducted: taken out of both when the month was approved, and asked about in the next.
    uncovered: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0"), server_default=text("0"))
    # The shift's difference changed while its month was open: this is what had been decided, and nothing of it is deducted.
    asks_again: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    # As the slip says it: the day it was opened; at what time, when the cashier had two that day; the branch, in a shop with several.
    shift_on: Mapped[date] = mapped_column(Date, nullable=False)
    shift_at: Mapped[str | None] = mapped_column(String(5), nullable=True)
    branch: Mapped[str | None] = mapped_column(String(128), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
