"""The menu: what it adds to a product, and the sizes and additions a dish is ordered with."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class RestaurantDish(TenantScoped, Base):
    """A product that is on the menu. Its name, price and section are the product's own."""
    __tablename__ = "restaurant_dishes"

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class RestaurantOptionGroup(TenantScoped, Base):
    """«الأحجام», «إضافات», «السكر». `at_most` None: as many as they like. `sizes`: it belongs to one dish, and the screens
    show each size with the dish's full price."""
    __tablename__ = "restaurant_option_groups"
    __table_args__ = (CheckConstraint("at_least >= 0 AND (at_most IS NULL OR (at_most >= 1 AND at_most >= at_least))", name="ck_restaurant_option_groups_picks"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sizes: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    at_least: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default=text("0"))
    at_most: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)


class RestaurantOption(TenantScoped, Base):
    """One choice of a group. `price` is what it adds to the dish's price. Archived, never deleted: orders name it."""
    __tablename__ = "restaurant_options"
    __table_args__ = (CheckConstraint("price >= 0", name="ck_restaurant_options_price"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("restaurant_option_groups.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(64), nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0, server_default=text("0"))
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class RestaurantDishOption(TenantScoped, Base):
    """A group offered on a dish."""
    __tablename__ = "restaurant_dish_options"

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("restaurant_dishes.product_id", ondelete="CASCADE"), primary_key=True)
    group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("restaurant_option_groups.id", ondelete="CASCADE"),
                                                primary_key=True, index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class RestaurantSoldOut(TenantScoped, Base):
    """A dish that ran out in a branch, until someone says it's back."""
    __tablename__ = "restaurant_sold_out"

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("restaurant_dishes.product_id", ondelete="CASCADE"), primary_key=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), primary_key=True)
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    said_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
