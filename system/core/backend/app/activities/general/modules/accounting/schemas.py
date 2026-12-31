"""Accounting: request and response schemas."""
import uuid
from datetime import date as Date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class AccountCreate(BaseModel):
    parent_id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=200)
    name_en: str | None = Field(None, max_length=200)
    code: str | None = Field(None, min_length=1, max_length=32, pattern=r"^[0-9A-Za-z.\-]+$")
    is_group: bool = False


class AccountUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    name_en: str | None = Field(None, max_length=200)
    active: bool | None = None


class CategoryAccount(BaseModel):
    account_id: uuid.UUID | None = None


class OpeningCreate(BaseModel):
    date: Date | None = None  # the start date; today when omitted


class PostDay(BaseModel):
    token: str | None = Field(None, max_length=64)  # of the totals that were shown


class DaysIn(BaseModel):
    days: list[Date] = Field(..., min_length=1, max_length=400)


class SettingsUpdate(BaseModel):
    fiscal_year_start: int = Field(..., ge=1, le=12)


class DraftLineIn(BaseModel):
    account_id: uuid.UUID
    debit: Decimal = Field(Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    credit: Decimal = Field(Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    party_type: Literal["customer", "supplier", "employee"] | None = None
    party_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None


class DraftIn(BaseModel):
    """A manual journal entry (D9): saved as a draft, posted later."""
    date: Date
    memo: str | None = Field(None, max_length=500)
    warehouse_id: uuid.UUID | None = None
    lines: list[DraftLineIn] = Field(default_factory=list, max_length=200)


class ReverseIn(BaseModel):
    date: Date | None = None  # today for a manual entry, the entry's own date for the opening entry
    memo: str | None = Field(None, max_length=300)


class MissingDay(BaseModel):
    day: Date
    records: dict[str, int]  # how many of each kind
    waits_for: Date | None
    said_by: str | None
    said_at: datetime | None


class MissingDays(BaseModel):
    days: list[MissingDay]
    entries_by_hand: int


class StoppedAccount(BaseModel):
    name: str
    name_en: str | None


class DayProblem(BaseModel):
    """What stops a day: the kind of the record, why, and the stopped account when that is it."""
    kind: str | None
    why: str
    account: StoppedAccount | None


class AccountMove(BaseModel):
    code: str
    name: str
    name_en: str | None
    debit: Decimal
    credit: Decimal


class DayTotals(BaseModel):
    day: Date
    problem: DayProblem | None
    accounts: list[AccountMove]
    token: str | None


class DayPosted(BaseModel):
    day: Date
    already: bool
    records: int
