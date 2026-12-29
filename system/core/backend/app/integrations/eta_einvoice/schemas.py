"""What the e-receipt's routes take and answer."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


class ProfileIn(BaseModel):
    """Only what changed."""
    trade_name: str | None = None
    activity_code: str | None = None
    start_date: date | None = None


class BranchIn(BaseModel):
    code: str = ""
    governate: str = ""
    region_city: str = ""
    street: str = ""
    building_number: str = ""


class TillIn(BaseModel):
    warehouse_id: uuid.UUID
    name: str = ""
    serial: str = ""


class TillState(BaseModel):
    active: bool


class ConnectionIn(BaseModel):
    client_id: str = ""
    client_secret: str = ""
    expires_on: date | None = None


class CodeIn(BaseModel):
    code: str | None = None
    approved: bool = False


class UnitIn(BaseModel):
    unit: str
    code: str


class StepOut(BaseModel):
    id: Literal["tax_number", "profile", "branches", "codes", "tills", "connection"]
    done: bool
    missing: list[str]  # the fields, or the ids of the branches, still to do


class ProfileOut(BaseModel):
    trade_name: str | None
    activity_code: str | None
    start_date: date | None


class BranchOut(BaseModel):
    id: uuid.UUID
    name: str
    sells: bool
    registered: BranchIn | None


class TillOut(BaseModel):
    id: uuid.UUID
    warehouse_id: uuid.UUID
    name: str
    serial: str
    active: bool


class ConnectionOut(BaseModel):
    """What may be shown of the connection: never the secret, only the end of the client ID."""
    state: Literal["none", "saved", "ended", "unreadable"]
    client_id_end: str | None
    expires_on: date | None
    days_left: int | None
    saved_at: datetime | None


class CodesLeft(BaseModel):
    """For the checklist: products in use, those with no code, units not matched, delivery with no code."""
    products: int
    without: int
    units: int
    delivery: bool


class SetupOut(BaseModel):
    environment: str
    sending: bool
    ready: bool
    steps: list[StepOut]
    tax_number: str | None
    profile: ProfileOut
    branches: list[BranchOut]
    codes: CodesLeft
    tills: list[TillOut]
    connection: ConnectionOut


class CodedOut(BaseModel):
    """A category, and the code its products use when they have none of their own."""
    id: uuid.UUID
    name: str
    name_en: str | None
    code: str | None
    products: int
    without: int  # of them, those with no code to use


class CodeCounts(BaseModel):
    """Active products: with a code of their own in use, waiting for approval, on their category's, with none."""
    all: int
    own: int
    waiting: int
    category: int
    without: int
    barcodes: int  # factory barcodes that could become codes


class DeliveryOut(BaseModel):
    code: str | None
    needed: bool


class UnitOut(BaseModel):
    unit: str
    products: int
    code: str | None


class UnitChoice(BaseModel):
    code: str
    ar: str
    en: str


class CodesOut(BaseModel):
    products: CodeCounts
    categories: list[CodedOut]
    delivery: DeliveryOut
    units: list[UnitOut]
    unit_choices: list[UnitChoice]


class ProductCodeOut(BaseModel):
    id: uuid.UUID
    name: str
    name_en: str | None
    barcode: str | None
    code: str | None
    approved: bool | None
    uses: str | None  # the code a receipt would carry


class ProductCodesPage(BaseModel):
    total: int
    page: int
    size: int
    items: list[ProductCodeOut]
