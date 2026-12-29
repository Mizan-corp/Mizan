"""Goods moving between two branches (transfers/): sent, on the way, received."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped

SENT, PARTLY, SHORT = "sent", "partly", "short"  # something is on the way, or waits for a decision
RECEIVED, LESS, CANCELLED = "received", "less", "cancelled"  # nothing is left to do
OPEN = (SENT, PARTLY, SHORT)


class StockTransfer(TenantScoped, Base):
    """One sending. Its id is the `ref_id` of its movements and of its archived document (DSP-…)."""

    __tablename__ = "stock_transfers"
    __table_args__ = (
        CheckConstraint("status IN ('sent', 'partly', 'short', 'received', 'less', 'cancelled')", name="stock_transfers_status_check"),
        CheckConstraint("from_warehouse_id <> to_warehouse_id", name="stock_transfers_two_places_check"),
        Index("uq_stock_transfers_number", "tenant_id", "number", unique=True),
        Index("ix_stock_transfers_from", "from_warehouse_id", "sent_at"),
        Index("ix_stock_transfers_to", "to_warehouse_id", "sent_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    number: Mapped[str] = mapped_column(String(32))
    from_warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"))
    to_warehouse_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"))
    # Worked out from the lines at every step, under the row's lock (transfers/service.py _settle).
    status: Mapped[str] = mapped_column(String(16), default=SENT, server_default=SENT)
    # The receiver said that nothing more is coming: what is missing waits for a decision.
    ended: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Goes up with every change: whoever acts sends the one he saw.
    version: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    sent_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    carrier: Mapped[str | None] = mapped_column(String(120))  # who took the goods; left out, whoever sent them
    request_number: Mapped[str | None] = mapped_column(String(32))  # the stock request it answers
    note: Mapped[str | None] = mapped_column(String(1000))


class StockTransferLine(TenantScoped, Base):
    """A product of a transfer, a line for each batch where batches are kept. On the way (services/stock.py
    ON_THE_WAY) is what was sent and neither arrived, came back nor was written off."""

    __tablename__ = "stock_transfer_lines"
    __table_args__ = (
        CheckConstraint("sent > 0 AND arrived >= 0 AND back >= 0 AND lost >= 0 AND extra >= 0 AND arrived + back + lost <= sent",
                        name="stock_transfer_lines_quantities_check"),
        Index("ix_stock_transfer_lines_transfer", "transfer_id"),
        Index("ix_stock_transfer_lines_on_the_way", "tenant_id", "product_id", postgresql_where=text("sent > arrived + back + lost")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    transfer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stock_transfers.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(SmallInteger)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), index=True)
    lot: Mapped[dict | None] = mapped_column(JSONB)  # the batch it left: batch_number, expiry_date, unit_cost
    sent: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    arrived: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0"), server_default=text("0"))
    back: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0"), server_default=text("0"))
    lost: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0"), server_default=text("0"))
    extra: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0"), server_default=text("0"))  # beyond what was sent, undecided

    @property
    def on_the_way(self) -> Decimal:
        return self.sent - self.arrived - self.back - self.lost


class StockTransferEvent(TenantScoped, Base):
    """Who did what, and when. Added to and never changed."""

    __tablename__ = "stock_transfer_events"
    __table_args__ = (Index("ix_stock_transfer_events_transfer", "transfer_id", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    transfer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stock_transfers.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))  # transfers/service.py names them
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    quantities: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))  # per line id
    responsible: Mapped[str | None] = mapped_column(String(120))  # for goods written off; none when nobody is
    note: Mapped[str | None] = mapped_column(String(500))
