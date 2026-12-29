"""Who prepares what in a branch."""
import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class RestaurantStation(TenantScoped, Base):
    """A place that makes things. The branch's first one, `main`, makes whatever no other does, so nothing on the menu
    is ever nobody's. `how` its orders reach it: screen, paper, both, or none (whoever takes the order makes it).
    None: nobody said yet, and no default is safe, for an order sent to a screen nobody opened is lost quietly."""
    __tablename__ = "restaurant_stations"
    __table_args__ = (
        Index("uq_restaurant_stations_main", "tenant_id", "branch_id", unique=True, postgresql_where=text("main AND NOT archived")),
        Index("uq_restaurant_stations_name", "tenant_id", "branch_id", text("lower(name)"), unique=True,
              postgresql_where=text("NOT archived")),
        CheckConstraint("how IN ('screen', 'paper', 'both', 'none')", name="ck_restaurant_stations_how"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    how: Mapped[str | None] = mapped_column(String(8), nullable=True)
    main: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class RestaurantStationItem(TenantScoped, Base):
    """What a station makes: a section of the menu, or one dish against its section. What no row names is the main one's."""
    __tablename__ = "restaurant_station_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "branch_id", "category_id", name="uq_restaurant_station_items_category"),
        UniqueConstraint("tenant_id", "branch_id", "product_id", name="uq_restaurant_station_items_product"),
        CheckConstraint("(category_id IS NULL) <> (product_id IS NULL)", name="ck_restaurant_station_items_one"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"))
    station_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("restaurant_stations.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("categories.id", ondelete="CASCADE"), nullable=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("restaurant_dishes.product_id", ondelete="CASCADE"),
                                                         nullable=True)
