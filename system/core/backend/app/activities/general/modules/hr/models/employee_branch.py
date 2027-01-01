import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class EmployeeBranch(TenantScoped, Base):
    """The branch an employee works in from a day on, until the next one (services/employee_branches.py)."""
    __tablename__ = "hr_employee_branches"
    __table_args__ = (Index("uq_hr_employee_branches_day", "tenant_id", "employee_id", "from_day", unique=True),
                      Index("uq_hr_employee_branches_start", "tenant_id", "employee_id", unique=True, postgresql_where=text("from_day IS NULL")))

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    employee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False)
    # None: in no branch from that day on.
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="SET NULL"), nullable=True)
    # None: from the start.
    from_day: Mapped[date | None] = mapped_column(Date, nullable=True)
    set_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
