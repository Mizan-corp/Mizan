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


class StepOut(BaseModel):
    id: Literal["tax_number", "profile", "branches", "tills", "connection"]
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


class SetupOut(BaseModel):
    environment: str
    sending: bool
    ready: bool
    steps: list[StepOut]
    tax_number: str | None
    profile: ProfileOut
    branches: list[BranchOut]
    tills: list[TillOut]
    connection: ConnectionOut
