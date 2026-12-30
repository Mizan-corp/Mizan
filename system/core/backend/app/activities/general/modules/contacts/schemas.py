from __future__ import annotations

import uuid as _uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

# Money that fits the Numeric(14, 2) columns.
Amount = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
Balance = Annotated[Decimal, Field(max_digits=14, decimal_places=2)]
Limit = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
# How a receipt was paid; where the money went is the safe or wallet (or the cashier's drawer).
PaymentMethod = Literal["cash", "bank", "cheque", "card", "wallet"]


EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class CustomerCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    phone: str | None = Field(None, max_length=32)
    email: str | None = Field(None, max_length=254, pattern=EMAIL_PATTERN)
    tax_id: str | None = Field(None, max_length=64)
    address: str | None = Field(None, max_length=500)
    is_cash: bool = False
    credit_limit: Limit | None = None
    extra: dict = Field(default_factory=dict)  # custom fields (app/framework/fields.py)


class CustomerUpdate(BaseModel):
    """Only the fields sent change; the name and the cash flag can't be emptied."""
    name: str | None = Field(None, min_length=1, max_length=128)
    phone: str | None = Field(None, max_length=32)
    email: str | None = Field(None, max_length=254, pattern=EMAIL_PATTERN)
    tax_id: str | None = Field(None, max_length=64)
    address: str | None = Field(None, max_length=500)
    is_cash: bool | None = None
    credit_limit: Limit | None = None
    extra: dict | None = None

    @field_validator("name", "is_cash")
    @classmethod
    def not_null(cls, v):
        if v is None:
            raise ValueError("لا يمكن أن تكون القيمة فارغة")
        return v


class KnownCustomer(BaseModel):
    id: _uuid.UUID
    name: str
    phone: str | None
    balance: Decimal
    credit_limit: Decimal | None
    is_active: bool


class KnownCustomers(BaseModel):
    """Who the shop has already. `phone`: the number as it is kept, or `wrong`: why nobody could call it."""
    phone: str | None = None
    wrong: dict[str, str] | None = None
    customers: list[KnownCustomer] = []


class CustomerPaymentCreate(BaseModel):
    # customer_payments.amount is Numeric(12, 2).
    amount: Amount
    note: str | None = Field(None, max_length=500)
    sale_id: _uuid.UUID | None = None
    # Where the money went: a safe (bank accounts are safes of type bank) or a wallet. Cash with
    # neither goes into the receiving cashier's open drawer in `warehouse_id`, the branch he works in.
    method: PaymentMethod | None = None
    safe_id: _uuid.UUID | None = None
    wallet_id: _uuid.UUID | None = None
    warehouse_id: _uuid.UUID | None = None
    # The attempt's id: sending the same one again returns the first receipt (or Idempotency-Key).
    client_id: _uuid.UUID | None = None


class OpenInvoice(BaseModel):
    """A credit invoice with something still owed on it."""
    id: _uuid.UUID
    invoice_number: str
    created_at: datetime
    total: Decimal
    due: Decimal


class PaymentReverse(BaseModel):
    """`safe_id` or `shift_id` (an open drawer): where the money leaves from, for a payment into a drawer that was closed since.
    `never_taken`: nobody took that payment's money, so none leaves (GET .../never-taken says what it changes)."""
    reason: str = Field(..., min_length=3, max_length=500)
    safe_id: _uuid.UUID | None = None
    shift_id: _uuid.UUID | None = None
    never_taken: bool = False


class NeverTaken(BaseModel):
    """What cancelling a payment nobody took would do (pos/never_taken.py)."""
    shortage: Decimal  # what is left of the shift's
    corrected_before: bool  # another payment of that shift was found never taken before
    over: Decimal  # more than the shortage: a surplus in the drawer
    pays_back: Decimal  # to the cashier
    left: bool  # he left: it is a draft expense, not in a salary
    asks_again: Decimal  # deducted for it in a month not approved yet: taken off, until whoever prepares the payroll decides again
    refusal: str | None


class SafeToGiveFrom(BaseModel):
    id: _uuid.UUID
    name: str
    balance: Decimal


class DrawerToGiveFrom(BaseModel):
    """An open drawer: `id` is its shift, `cash` what it should hold."""
    id: _uuid.UUID
    branch: str | None
    cashier: str | None
    cash: Decimal


class GiveBackFrom(BaseModel):
    strict: bool
    safes: list[SafeToGiveFrom]
    drawers: list[DrawerToGiveFrom]


class SetBalanceRequest(BaseModel):
    """The balance the customer should have; the difference is recorded as an adjustment."""
    balance: Balance = Field(default=Decimal("0"))
    note: str | None = Field(None, max_length=500)
