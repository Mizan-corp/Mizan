"""Warehouse product status model."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.platform.tenancy.context import TenantScoped
from app.db.base import Base


class WarehouseProductStatus(TenantScoped, Base):
    """Maps to warehouse_product_status table — whether a branch has counted a product ('tracked': its
    balance there is known). No row, or 'untracked': not counted yet."""
    __tablename__ = "warehouse_product_status"

    warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str] = mapped_column(Text, default="untracked")  # tracked/untracked
    known_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    counted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # the last count
