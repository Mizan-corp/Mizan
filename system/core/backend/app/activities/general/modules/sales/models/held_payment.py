"""Money taken for a record that has no sale yet (services/held.py)."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, SmallInteger, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


def _ref(target: str, *, required: bool = False, index: bool = False, ondelete: str | None = None):
    return mapped_column(UUID(as_uuid=True), ForeignKey(target, ondelete=ondelete), nullable=not required, index=index)


class HeldPayment(TenantScoped, Base):
    """One payment, for a module's record. `request` is the press of the button that took it: the same one twice is
    recorded once. It is never edited: a correction cancels it, and the payment that takes its place points at it."""
    __tablename__ = "held_payments"
    __table_args__ = (
        Index("uq_held_payments_request", "tenant_id", "request", "line", unique=True),
        Index("ix_held_payments_record", "tenant_id", "module", "record"),
        CheckConstraint("amount > 0", name="ck_held_payments_amount"),
        CheckConstraint("(method = 'wallet') = (wallet_id IS NOT NULL)", name="ck_held_payments_wallet"),
        CheckConstraint("method <> 'wallet' OR safe_id IS NULL", name="ck_held_payments_one_place"),
        CheckConstraint("(method = 'before') = (shift_id IS NULL AND safe_id IS NULL AND wallet_id IS NULL)", name="ck_held_payments_somewhere"),
        CheckConstraint("(method = 'before') = (paid_on IS NOT NULL)", name="ck_held_payments_paid_on"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    module: Mapped[str] = mapped_column(String(64), nullable=False)
    record: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    request: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    line: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default=text("0"))  # its place in that press
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)  # `before`: paid before the shop had Mizan, into nothing here
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)  # the day that was
    wallet_id: Mapped[uuid.UUID | None] = _ref("payment_wallets.id")
    # The safe that took the cash, or the bank account that took the rest. Cash with none is in the shift's drawer.
    safe_id: Mapped[uuid.UUID | None] = _ref("safes.id")
    warehouse_id: Mapped[uuid.UUID] = _ref("warehouses.id", required=True)
    # None: taken into a named account with no shift open, or paid before Mizan.
    shift_id: Mapped[uuid.UUID | None] = _ref("shifts.id", index=True)
    customer_id: Mapped[uuid.UUID | None] = _ref("customers.id", index=True, ondelete="SET NULL")
    # Who paid, when there is no customer record.
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    replaces_id: Mapped[uuid.UUID | None] = _ref("held_payments.id")
    created_by: Mapped[uuid.UUID | None] = _ref("users.id")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by: Mapped[uuid.UUID | None] = _ref("users.id")
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class HeldUse(TenantScoped, Base):
    """What became of part of a payment: 'back' to who paid it, 'account' (his balance), or 'sale'. Rows are only
    added: a sale returned adds its opposite, and that money is held again."""
    __tablename__ = "held_uses"
    __table_args__ = (
        Index("uq_held_uses_request", "tenant_id", "payment_id", "request", unique=True, postgresql_where=text("request IS NOT NULL")),
        CheckConstraint("kind IN ('back', 'account', 'sale')", name="ck_held_uses_kind"),
        CheckConstraint("amount > 0 OR (kind = 'sale' AND amount < 0)", name="ck_held_uses_amount"),
        CheckConstraint("method IS NULL AND wallet_id IS NULL AND safe_id IS NULL OR kind = 'back' AND method IS NOT NULL",
                        name="ck_held_uses_elsewhere"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    payment_id: Mapped[uuid.UUID] = _ref("held_payments.id", required=True, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    request: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    sale_id: Mapped[uuid.UUID | None] = _ref("sales.id", index=True)
    customer_payment_id: Mapped[uuid.UUID | None] = _ref("customer_payments.id")
    # Given back from another place than the one it went into, by choice: how, and which wallet or safe. None: the same way.
    method: Mapped[str | None] = mapped_column(String(16), nullable=True)
    wallet_id: Mapped[uuid.UUID | None] = _ref("payment_wallets.id")
    safe_id: Mapped[uuid.UUID | None] = _ref("safes.id")
    warehouse_id: Mapped[uuid.UUID | None] = _ref("warehouses.id")
    shift_id: Mapped[uuid.UUID | None] = _ref("shifts.id", index=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = _ref("users.id")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
