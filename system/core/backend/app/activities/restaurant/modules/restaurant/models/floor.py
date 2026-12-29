"""Halls and their tables, in a branch."""
import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, SmallInteger, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class RestaurantHall(TenantScoped, Base):
    """A place with tables: the hall, the terrace, the roof."""
    __tablename__ = "restaurant_halls"
    __table_args__ = (Index("uq_restaurant_halls_name", "tenant_id", "branch_id", text("lower(name)"), unique=True,
                            postgresql_where=text("NOT archived")),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class RestaurantHallTable(TenantScoped, Base):
    """A table. Its name is unique in the branch, not in the hall: the kitchen reads only «ترابيزة 14». One that is
    removed is archived, for its past orders still say which table they were."""
    __tablename__ = "restaurant_hall_tables"
    __table_args__ = (
        Index("uq_restaurant_hall_tables_name", "tenant_id", "branch_id", text("lower(name)"), unique=True,
              postgresql_where=text("NOT archived")),
        CheckConstraint("seats BETWEEN 1 AND 99", name="ck_restaurant_hall_tables_seats"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"))
    hall_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("restaurant_halls.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    seats: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=4, server_default=text("4"))
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
