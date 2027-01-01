"""Reporting engine: request and response schemas (Pydantic). Routes accept and return these, never
models."""
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class StockBehind(BaseModel):
    """A stock movement behind a line of the profit report. `qty` is negative when goods went out; `value` is what it adds
    to the line, None when no cost is known. `counted_at`: the day its cost was found, when that is the day it counts on
    (its own month was closed by then). `note` is what the movement was written with."""
    id: uuid.UUID
    at: datetime
    counted_at: datetime | None
    product_id: uuid.UUID
    name: str
    name_en: str | None
    unit: str
    branch: str | None
    kind: str
    ref_type: str | None
    qty: Decimal
    value: str | None
    note: str | None
    by_name: str | None
    transfer_id: uuid.UUID | None
    transfer_number: str | None
    stocktake_id: uuid.UUID | None
    stocktake_number: int | None


class ShiftBehind(BaseModel):
    """What a shift adds to the shortage line of the profit report (`value`, below zero where it was corrected), and why
    (`kind`: closed, late_sale, never_taken, owed, held, salary). `ref`: the invoice, the customer, who is owed, who was said to have it, or the salaries' month."""
    id: uuid.UUID
    shift_id: uuid.UUID | None
    kind: str
    at: datetime
    value: str
    ref: str | None
    branch: str | None
    cashier: str | None
    started_at: datetime | None
    closed_at: datetime | None


class ShiftBehindPage(BaseModel):
    items: list[ShiftBehind]
    total: int
    total_value: str
    page: int
    pages: int


class StockBehindPage(BaseModel):
    items: list[StockBehind]
    total: int
    total_value: str
    page: int
    pages: int
