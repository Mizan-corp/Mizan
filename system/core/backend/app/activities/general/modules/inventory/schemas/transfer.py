import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.activities.general.modules.inventory.schemas.stocktake import MAX_QTY

# archived_documents.amount (Numeric(12, 2)) holds a transfer's total quantity.
MAX_TOTAL_QTY = Decimal("9999999999")
Qty = Annotated[Decimal, Field(gt=0, le=MAX_QTY, max_digits=12, decimal_places=3)]


class _In(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class SendLine(_In):
    product_id: uuid.UUID
    qty: Qty
    note: str | None = Field(None, max_length=500)


class SendIn(_In):
    """`arrived`: the goods are there already, sent and received in one step by someone who works in both."""
    from_warehouse_id: uuid.UUID
    to_warehouse_id: uuid.UUID
    items: list[SendLine] = Field(..., min_length=1, max_length=500)
    carrier: str | None = Field(None, max_length=120)
    note: str | None = Field(None, max_length=1000)
    arrived: bool = False
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header

    @model_validator(mode="after")
    def _two_places(self):
        if self.from_warehouse_id == self.to_warehouse_id:
            raise ValueError("اختار مكانين مختلفين")
        if sum((x.qty for x in self.items), Decimal("0")) > MAX_TOTAL_QTY:
            raise ValueError("إجمالي الكميات أكبر من المسموح")
        return self


class _Change(_In):
    version: int  # the one he saw: 409 when the transfer changed since
    client_id: uuid.UUID | None = None


class ReceiveLine(_In):
    """`in_count`: whether the branch's count, made after these goods were sent, had them in it."""
    line_id: uuid.UUID
    qty: Decimal = Field(..., ge=0, le=MAX_QTY, max_digits=12, decimal_places=3)
    in_count: bool | None = None


class ReceiveIn(_Change):
    """What arrived, for every line still on the way. `more_coming`: the rest stays on the way; otherwise this
    is all there is, and what is missing waits for a manager."""
    lines: list[ReceiveLine] = Field(..., min_length=1, max_length=5000)
    more_coming: bool = False


class CountAnswer(_In):
    line_id: uuid.UUID
    in_count: bool


class TakeBackIn(_Change):
    """Cancels what hasn't arrived. `counted`: the answer for each product the source counted since."""
    counted: list[CountAnswer] = Field(default_factory=list, max_length=5000)
    note: str | None = Field(None, max_length=500)


class DecideIn(_Change):
    line_id: uuid.UUID
    decision: Literal["found", "stayed", "lost", "sent_more", "miscounted"]
    responsible: Literal["carrier", "sender", "receiver", "nobody"] | None = None
    in_count: bool | None = None
    note: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _a_loss_names_someone(self):
        if self.decision == "lost" and self.responsible is None:
            raise ValueError("اختار مين المسؤول، أو «محدش»")
        return self


class Place(BaseModel):
    id: uuid.UUID
    name: str


class BranchOut(Place):
    """`mine`: this person works there. `others_receive`: someone else there confirms what arrives."""
    mine: bool
    others_receive: bool


class LineOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    name: str
    name_en: str | None
    unit: str
    batch_number: str | None
    expiry_date: str | None
    sent: Decimal
    arrived: Decimal
    back: Decimal
    lost: Decimal
    extra: Decimal
    on_the_way: Decimal
    # When that branch last counted the product, if after it was sent: ask whether these goods were in it.
    counted_there_at: datetime | None
    known_there: bool  # that branch knows its quantity of the product; where it doesn't, goods join its value only
    counted_at_source_at: datetime | None
    value: Decimal | None  # of what is on the way, at cost; for who decides


class EventOut(BaseModel):
    kind: str
    at: datetime
    by: str | None
    quantities: dict[uuid.UUID, Decimal]
    responsible: str | None
    note: str | None


class May(BaseModel):
    receive: bool
    take_back: bool
    decide: bool


class Gap(BaseModel):
    """A product that didn't arrive as sent: so much missing, or `extra`."""
    name: str
    name_en: str | None
    unit: str
    qty: Decimal
    extra: bool


class TransferRow(BaseModel):
    id: uuid.UUID
    number: str
    status: Literal["sent", "partly", "short", "received", "less", "cancelled"]
    from_place: Place
    to_place: Place
    sent_by: str | None
    sent_at: datetime
    carrier: str | None
    request_number: str | None
    products: int
    missing: int  # lines on the way, or waiting for a decision
    value: Decimal | None  # not arrived yet, at cost; for who decides
    gap: Gap | None  # the first difference waiting for a decision
    may: May


class TransferOut(TransferRow):
    version: int
    ended: bool
    note: str | None
    lines: list[LineOut]
    events: list[EventOut]


class StockIn(BaseModel):
    warehouse_id: uuid.UUID
    product_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=500)


class StockOut(BaseModel):
    """What a branch can send of a product: `free`, and whether it has `counted` it."""
    product_id: uuid.UUID
    counted: bool
    free: Decimal


class PlaceStock(Place):
    qty: Decimal | None  # None: never counted there


class WhereOut(BaseModel):
    """Where a product is, in the branches this person reads. `total`: all the company has, for who reads them all."""
    places: list[PlaceStock]
    on_the_way: Decimal
    total: Decimal | None


class TransferPage(BaseModel):
    items: list[TransferRow]
    total: int
    page: int
    pages: int
    value: Decimal | None  # of everything on the way that this person may see, at cost
