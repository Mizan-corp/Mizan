import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.activities.general.modules.inventory.models.stock import MovementType


class StockMovementCreate(BaseModel):
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    movement_type: MovementType
    qty: Decimal = Field(..., gt=0, le=Decimal("999999999"))
    unit_cost: Decimal | None = Field(None, ge=0, le=Decimal("9999999999"))  # 0: it came for nothing; left out: nobody said, and it takes the average
    unit_price: Decimal = Field(Decimal("0"), ge=0, le=Decimal("9999999999"))
    note: str | None = Field(None, max_length=1000)
    # Batch tracking (pharmacies, ADR-006 phase 4): which batch the stock comes in as.
    batch_number: str | None = Field(None, max_length=64)
    expiry_date: date | None = None
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header

    @field_validator('note')
    def note_required_for_damage(cls, v, info):
        movement_type = info.data.get('movement_type') if hasattr(info, 'data') else None
        if movement_type in ('damage', 'adjustment_out') and not v:
            raise ValueError('اكتب سبب التالف أو التسوية بالنقص في الملاحظات')
        return v


class CountLine(BaseModel):
    product_id: uuid.UUID
    qty: Decimal = Field(..., ge=0, le=Decimal("999999999"))  # what is on the shelf now
    # What the units found beyond the record cost each; left out: the product's average or listed cost.
    unit_cost: Decimal | None = Field(None, ge=0, le=Decimal("9999999999"))
    batch_number: str | None = Field(None, max_length=64)
    expiry_date: date | None = None


class CountIn(BaseModel):
    warehouse_id: uuid.UUID
    items: list[CountLine] = Field(..., min_length=1, max_length=5000)
    note: str | None = Field(None, max_length=1000)
    # Only products this branch hasn't counted: one counted meanwhile is left as it is. For zeroing
    # several at once («مفيش منهم هنا»).
    first_only: bool = False


class CountedLine(BaseModel):
    product_id: uuid.UUID
    status: Literal["saved", "needs_approval", "already_counted"]
    first: bool
    counted: Decimal
    # The balance before and what the count changes. Null on a first count: none was known, so none is claimed.
    before: Decimal | None
    difference: Decimal | None


class CountOut(BaseModel):
    items: list[CountedLine]


class UncountedProduct(BaseModel):
    product_id: uuid.UUID
    name: str
    name_en: str | None
    is_demo: bool
    code: str | None
    barcode: str | None
    unit: str
    sold: Decimal  # what the branch sold of it without a count


class UncountedPage(BaseModel):
    items: list[UncountedProduct]
    total: int
    page: int
    pages: int


class StockMovementOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    movement_type: MovementType
    qty: Decimal
    unit_cost: Decimal
    unit_price: Decimal
    ref_id: uuid.UUID | None
    ref_type: str | None
    sale_id: uuid.UUID | None = None
    purchase_id: uuid.UUID | None = None
    operation_id: uuid.UUID | None = None
    note: str | None
    created_by: uuid.UUID | None
    created_at: datetime
    model_config = {"from_attributes": True}


class StockBalance(BaseModel):
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    current_qty: Decimal


class TransferRequest(BaseModel):
    product_id: uuid.UUID
    from_warehouse_id: uuid.UUID
    to_warehouse_id: uuid.UUID
    qty: Decimal = Field(..., gt=0, le=Decimal("999999999"))
    note: str | None = Field(None, max_length=1000)
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header
