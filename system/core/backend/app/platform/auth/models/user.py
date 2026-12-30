import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, String, Table, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.platform.tenancy.context import TenantScoped, primary_tenant_id  # noqa: F401 (used by deps)
from app.db.base import Base

if TYPE_CHECKING:
    from app.activities.general.modules.inventory.models.warehouse import Warehouse
    from app.platform.permissions.models import (
        UserPosition, UserRoleAssignment,
        UserPermissionOverride, PatientAccessAssignment
    )


user_warehouses = Table(
    "user_warehouses", Base.metadata,
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("warehouse_id", UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base, TenantScoped):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "username", name="uq_users_tenant_username"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="cashier")
    account_type: Mapped[str] = mapped_column(String(32), nullable=False, default="employee", server_default=text("'employee'"))
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_manager: Mapped[bool] = mapped_column(Boolean, default=False)
    # «كل الفروع»: what they manage, they manage in every branch, and what is the whole company's with it (permissions/branches.py).
    all_branches: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    # The role the user acts as now, one of their assigned roles (ADR-006 phase 3).
    active_role_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sys_roles.id", ondelete="SET NULL"), nullable=True)
    # Tokens issued before this are refused (password change or reset ends every session, #77).
    tokens_valid_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Unread since v174: platform staff have their own table (models/staff.py). Goes one release later.
    is_superadmin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    permissions: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    settings: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    # Set on the ERP user an owner account signs in as from the owner panel.
    owner_account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("owner_accounts.id", ondelete="SET NULL"), nullable=True)
    default_warehouse_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    warehouses: Mapped[list["Warehouse"]] = relationship(secondary=user_warehouses, back_populates="users", lazy="selectin")
    positions: Mapped[list["UserPosition"]] = relationship("UserPosition", back_populates="user", cascade="all, delete-orphan", lazy="select")
    role_assignments: Mapped[list["UserRoleAssignment"]] = relationship("UserRoleAssignment", back_populates="user", cascade="all, delete-orphan", lazy="select")
    permission_overrides: Mapped[list["UserPermissionOverride"]] = relationship("UserPermissionOverride", foreign_keys="UserPermissionOverride.user_id", back_populates="user", cascade="all, delete-orphan", lazy="select")
    patient_assignments: Mapped[list["PatientAccessAssignment"]] = relationship("PatientAccessAssignment", back_populates="user", cascade="all, delete-orphan", lazy="select")
