"""Batches and expiry (FEFO): request and response schemas (Pydantic). Routes accept and return these, never
models."""
import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints


class LotDate(BaseModel):
    """`qty`: how many of them are of this batch, all when left out. `seen`: how many the screen showed."""
    batch_number: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    expiry_date: date
    qty: Decimal | None = Field(None, gt=0, max_digits=14, decimal_places=3)
    seen: Decimal


class DatedLot(BaseModel):
    """The batch the goods went into, and how many are left without a date."""
    id: uuid.UUID
    batch_number: str
    expiry_date: date
    left: Decimal


class UndatedLot(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    product_name_en: str | None
    barcode: str | None
    unit: str | None
    warehouse_id: uuid.UUID
    warehouse_name: str
    batch_number: str | None
    qty: Decimal
    status: Literal["active", "quarantined"]
    is_controlled: bool


class UndatedPage(BaseModel):
    """`total` medicines and their `pieces`, whatever is searched for; `found`: the rows the search finds."""
    items: list[UndatedLot]
    found: int
    page: int
    pages: int
    total: int
    pieces: Decimal
