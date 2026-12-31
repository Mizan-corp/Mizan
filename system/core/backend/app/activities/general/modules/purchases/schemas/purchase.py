from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator


class PurchaseItemCreate(BaseModel):
    product_id: uuid.UUID
    qty: Decimal = Field(..., gt=0, le=Decimal("999999999"))
    unit_cost: Decimal | None = Field(None, ge=0, le=Decimal("9999999999"))  # None: nobody knows it yet; 0: free
    notes: str | None = Field(None, max_length=1000)


class PurchaseCreate(BaseModel):
    warehouse_id: uuid.UUID
    supplier_id: uuid.UUID | None = None
    notes: str | None = Field(None, max_length=2000)
    amount_paid: Decimal | None = Field(None, ge=0, le=Decimal("9999999999"))
    # Where amount_paid comes from: a safe (or bank account) or a payment wallet.
    safe_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None
    received_by_name: str | None = Field(None, max_length=128)
    # Whether the unit costs include VAT (ADR-014 D6); omitted: the workspace's setting at receipt.
    prices_include_vat: bool | None = None
    items: list[PurchaseItemCreate] = Field(default_factory=list, max_length=500)


class PurchaseUpdate(BaseModel):
    """A draft's changes; omitted fields stay as they are. `supplier_id` null keeps the supplier
    (`clear_supplier` makes it a cash purchase)."""
    supplier_id: uuid.UUID | None = None
    clear_supplier: bool = False
    warehouse_id: uuid.UUID | None = None
    notes: str | None = Field(None, max_length=2000)
    items: list[PurchaseItemCreate] | None = Field(None, min_length=1, max_length=500)


class ReceiveItemOverride(BaseModel):
    """What arrived of one line of the order: the line by its id (`item_id`) or by its product.
    `qty_received` 0 means nothing of it this time; a line not listed arrives in full (what is left
    of it)."""
    item_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    qty_received: Decimal | None = Field(None, ge=0, le=Decimal("999999999"))
    unit_cost: Decimal | None = Field(None, ge=0, le=Decimal("9999999999"))
    # Nobody knows the price yet, whatever the order says: the goods come in at what the product costs today (pricing.py).
    price_later: bool = False
    # Batch tracking (pharmacies, ADR-006 phase 4): which batch the stock comes in as.
    batch_number: str | None = Field(None, max_length=64)
    expiry_date: date | None = None

    @model_validator(mode="after")
    def names_a_line(self):
        if self.item_id is None and self.product_id is None:
            raise ValueError("حدد سطر أمر الشراء (item_id) أو الصنف (product_id)")
        return self


class PurchaseReceive(BaseModel):
    items: list[ReceiveItemOverride] = Field(default_factory=list, max_length=500)
    # What is paid on receipt and from where; when omitted, the order's own values are used (on its
    # first receipt only).
    amount_paid: Decimal | None = Field(None, ge=0, le=Decimal("9999999999"))
    # All of it is paid now, whatever `amount_paid` says: the value is known here, with its VAT.
    pay_all: bool = False
    safe_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None
    # The supplier of an order that has none.
    supplier_id: uuid.UUID | None = None
    # Whether the unit costs include VAT (ADR-014 D6); omitted: what the order says, else the setting.
    prices_include_vat: bool | None = None
    notes: str | None = Field(None, max_length=1000)
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header


class PurchasePrice(BaseModel):
    item_id: uuid.UUID  # the receipt's line
    unit_cost: Decimal = Field(..., ge=0, le=Decimal("9999999999"))


class PurchasePrices(BaseModel):
    """The prices of goods that arrived without one; what isn't listed still waits."""
    items: list[PurchasePrice] = Field(..., min_length=1, max_length=500)
    prices_include_vat: bool | None = None  # as in PurchaseReceive
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header


class PurchasePricesOut(BaseModel):
    receipt_number: str
    receipt_id: uuid.UUID
    total: Decimal
    waiting: int  # lines of the order that still have no price


class WaitingReceipt(BaseModel):
    """A receipt with goods whose price isn't known yet, and what they are counted at until it is."""
    receipt_id: uuid.UUID
    purchase_id: uuid.UUID
    receipt_number: str
    created_at: datetime
    po_number: str
    supplier_name: str | None
    warehouse_name: str | None
    products: int
    worth: Decimal


class WaitingReceipts(BaseModel):
    receipts: int
    worth: Decimal
    items: list[WaitingReceipt]


class PurchaseSupplier(BaseModel):
    supplier_id: uuid.UUID


class PurchaseSupplierOut(BaseModel):
    supplier_id: uuid.UUID
    supplier_name: str
    added: Decimal  # what went on their account


class PurchaseCancel(BaseModel):
    reason: str | None = Field(None, max_length=500)


class QuickProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    unit: str = Field("عدد", max_length=32)
    cost_price: Decimal = Field(Decimal("0"), ge=0, le=Decimal("9999999999"))
    retail_price: Decimal = Field(Decimal("0"), ge=0, le=Decimal("9999999999"))
    wholesale_price: Decimal = Field(Decimal("0"), ge=0, le=Decimal("9999999999"))
    company: str | None = Field(None, max_length=128)
    subcategory_id: uuid.UUID | None = None


class PurchaseReturnItemIn(BaseModel):
    product_id: uuid.UUID
    qty: Decimal = Field(..., gt=0, le=Decimal("999999999"))


class PurchaseReturnCreate(BaseModel):
    """Goods sent back to the supplier from a received order. `refund_amount` is what the supplier
    paid back now, into a safe or wallet; the rest lowers what we owe them."""
    items: list[PurchaseReturnItemIn] = Field(..., min_length=1, max_length=500)
    refund_amount: Decimal | None = Field(None, ge=0, le=Decimal("9999999999"))
    safe_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None
    notes: str | None = Field(None, max_length=2000)
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header
