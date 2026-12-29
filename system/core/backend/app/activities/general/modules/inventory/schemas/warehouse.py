from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class WarehouseCreate(BaseModel):
    """Without a `code` it is given the next free one."""
    code: str | None = Field(None, min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=128)
    warehouse_type: str = Field(default="warehouse", pattern="^(showroom|warehouse)$")
    address: str = Field(default="", max_length=300)
    phone: str = Field(default="", max_length=40)


class WarehouseUpdate(BaseModel):
    code: str | None = Field(None, min_length=1, max_length=32)
    name: str | None = Field(None, min_length=1, max_length=128)
    warehouse_type: str | None = Field(None, pattern="^(showroom|warehouse)$")
    address: str | None = Field(None, max_length=300)
    phone: str | None = Field(None, max_length=40)
    is_active: bool | None = None


class WarehouseOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    warehouse_type: str
    is_active: bool


class BranchOut(WarehouseOut):
    """A branch as the settings show it. `people`: who works there, by name. `stock` (how many items it still
    has a balance of) and `open_shift` are what keeps it from being stopped."""
    address: str
    phone: str
    people: list[str]
    stock: int
    open_shift: bool
    is_demo: bool


class BranchesOut(BaseModel):
    """`limit`: how many the plan has; null when it has no end."""
    branches: list[BranchOut]
    limit: int | None
