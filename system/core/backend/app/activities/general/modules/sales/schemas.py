from __future__ import annotations

import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, BeforeValidator, Field, field_validator, model_validator


# Bounds of the columns (Numeric(12,3) quantities, Numeric(12,2) money): larger values were a 500.
MAX_QTY = Decimal("999999999")
MAX_MONEY = Decimal("9999999999")


def _aware(value: str) -> str:
    if datetime.fromisoformat(value).tzinfo is None:
        raise ValueError("a time with its offset is required")
    return value


AwareDatetimeText = Annotated[str, Field(max_length=40), AfterValidator(_aware)]


class PriceOffer(BaseModel):
    """The prices the server gave the till at its last sync, signed (pos/offline.py)."""
    at: AwareDatetimeText
    retail: Decimal = Field(..., ge=0, le=MAX_MONEY)
    wholesale: Decimal = Field(..., ge=0, le=MAX_MONEY)
    sig: str = Field(..., max_length=64)


def _to_the_gram(value: Decimal) -> Decimal:
    """Quantities are kept to three decimals: more would be rounded in stock but not in the price."""
    if value != value.quantize(Decimal("0.001")):
        raise ValueError("الكمية حتى ثلاث خانات عشرية")
    return value


Quantity = Annotated[Decimal, Field(gt=0, le=MAX_QTY), AfterValidator(_to_the_gram)]


OLD_TILL = "الصفحة دي مفتوحة على نسخة قديمة من الكاشير، ومش بتعرف تبيع بالوحدة الأصغر. حدّث الصفحة وجرّب تاني."


def _of_the_server(value):
    """The till's own id for a line in the smaller unit means nothing here: a till that doesn't know them sends it as it found
    it in a cart kept on the device, and is told so, never sold the product's own unit instead."""
    if isinstance(value, str) and "|" in value:
        raise ValueError(OLD_TILL)
    return value


ProductId = Annotated[uuid.UUID, BeforeValidator(_of_the_server)]


class SaleItemCreate(BaseModel):
    product_id: ProductId
    # Sold in the product's smaller unit («شريط»); left out, in its own («علبة»).
    small: bool = False
    qty: Quantity
    # The product's price unless the workspace allows another (checked on the server, SAL-1).
    unit_price: Decimal = Field(..., ge=0, le=MAX_MONEY)
    unit_cost: Decimal = Field(Decimal("0"), ge=0, le=MAX_MONEY)  # ignored: the cost is the average (D5)
    discount: Decimal = Field(Decimal("0"), ge=0, le=MAX_MONEY)
    # A sale made without a connection: the price of the till's last sync, if it has changed since.
    offer: PriceOffer | None = None

    @field_validator('discount')
    def discount_max(cls, v, info):
        values = info.data if hasattr(info, 'data') else {}
        unit_price = values.get('unit_price')
        qty = values.get('qty')
        # The whole line off is its price to the piastre: 89.90 for 2.335 at 38.50.
        if unit_price is not None and qty and v > (unit_price * qty).quantize(Decimal("0.01"), ROUND_HALF_UP):
            raise ValueError('الخصم أكبر من إجمالي البند')
        return v


class SaleItemUpdate(BaseModel):
    qty: Decimal = Field(..., gt=0, le=MAX_QTY)
    expected_qty: Decimal | None = None


class SplitPaymentItem(BaseModel):
    method: Literal["cash", "wallet", "credit", "bank", "cheque"]
    amount: Decimal = Field(..., gt=0, le=MAX_MONEY)
    wallet_id: uuid.UUID | None = None
    safe_id: uuid.UUID | None = None  # the bank account of a transfer or a cheque


class SaleCreate(BaseModel):
    customer_id: uuid.UUID | None = None
    shift_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID
    sale_mode: Literal["retail", "wholesale"] = "retail"
    items: list[SaleItemCreate] = Field(..., min_length=1, max_length=500)
    is_credit: bool = False
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0, le=MAX_MONEY)
    payment_method: Literal["cash", "wallet", "credit", "bank", "cheque"] = "cash"
    wallet_id: uuid.UUID | None = None
    safe_id: uuid.UUID | None = None  # the bank account of a transfer or a cheque
    paid_amount: Decimal | None = Field(default=None, ge=0, le=MAX_MONEY)
    notes: str | None = Field(default=None, max_length=2000)
    payments: list[SplitPaymentItem] | None = Field(default=None, max_length=20)
    # Values of the fields the activity's variants and the workspace add (framework/fields.py).
    extra: dict = Field(default_factory=dict)
    # The POS's own id for this sale (a UUID made on the device, kept across retries and the
    # offline queue): sending it again returns the sale already recorded (SAL-2). Whether stock
    # may go below zero is decided on the server, never by the client.
    local_id: uuid.UUID | None = None
    # The stopped cashier who sold it, when a manager sends what their till kept (pos/stopped_till.py).
    sold_by: uuid.UUID | None = None
    # Sent from the device's queue: how long ago the till saved it (pos/offline.saved_at).
    saved_seconds_ago: int | None = Field(default=None, ge=0, le=10 * 366 * 86400)
    # When the till made the sale; the server decides whether to take it (services/sold_at.py).
    created_at: AwareDatetime | None = None


class UpdateSaleItem(SaleItemCreate):
    # Left out: the product's price now (an edit never keeps a price the server wouldn't take).
    unit_price: Decimal | None = Field(None, ge=0, le=MAX_MONEY)


class UpdateSale(BaseModel):
    """A draft's or a quotation's edit; only the fields sent change."""
    items: list[UpdateSaleItem] = Field(default_factory=list, max_length=500)
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0, le=MAX_MONEY)
    notes: str | None = Field(default=None, max_length=2000)
    customer_id: uuid.UUID | None = None


class ConfirmQuotationRequest(BaseModel):
    """Where a quotation's money goes when it is confirmed: the user's open shift's drawer, a
    safe, a payment wallet, or the customer's account (credit)."""
    destination: Literal["drawer", "safe", "wallet", "credit"] = "drawer"
    safe_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None


class PartialReturnItem(BaseModel):
    """Part of one line (`line_id`), or of a product, from whichever lines sold it."""
    line_id: uuid.UUID | None = None
    product_id: ProductId | None = None
    qty: Quantity

    @model_validator(mode="after")
    def names_what(self):
        if self.line_id is None and self.product_id is None:
            raise ValueError("line_id or product_id is required")
        return self


class OutOf(BaseModel):
    """Where a return's money comes out of. Cash with no safe named: the drawer of the returner's own open shift."""
    method: Literal["cash", "wallet", "bank"]
    safe_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None


class PaidFrom(OutOf):
    """What went into `account` (a safe, a bank account or a wallet, by its id) comes out of this place instead."""
    account: uuid.UUID


class PlaceToPayFrom(BaseModel):
    id: uuid.UUID
    name: str
    kind: Literal["safe", "bank", "wallet"]
    balance: Decimal | None  # None: the reader doesn't see balances


class OwnDrawer(BaseModel):
    cash: Decimal | None  # the same


class PlacesToPayFrom(BaseModel):
    """Where a return's money can come out of; `drawer`: the reader's own open shift in the sale's branch, if he has one."""
    accounts: list[PlaceToPayFrom]
    drawer: OwnDrawer | None


class ReturnRequest(BaseModel):
    instead: list[PaidFrom] = Field(default_factory=list, max_length=20)
    out_of: OutOf | None = None  # a bill paid in shares, whose record is over: all of its return leaves from one place


class PartialReturnRequest(ReturnRequest):
    items: list[PartialReturnItem] = Field(..., min_length=1, max_length=500)
    shift_id: uuid.UUID | None = None
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header


class SaleItemOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str | None = None
    qty: Decimal
    small: bool = False
    unit_price: Decimal
    unit_cost: Decimal = Decimal("0")
    discount: Decimal = Decimal("0")
    # VAT stored at the time of the document (ADR-014 D6).
    tax_code: str | None = None
    tax_rate: Decimal = Decimal("0")
    tax_amount: Decimal = Decimal("0")
    net_amount: Decimal | None = None
    # A few words under the line's name, and the price before it was lowered or where its service started from.
    note: str | None = None
    list_price: Decimal | None = None
    extra: dict = Field(default_factory=dict)
    model_config = {"from_attributes": True}


class SaleOut(BaseModel):
    id: uuid.UUID
    is_demo: bool = False  # sample data (framework/samples.py)
    invoice_number: str
    customer_id: uuid.UUID | None
    customer_name: str | None = None
    created_by_name: str | None = None
    warehouse_id: uuid.UUID
    cashier_id: uuid.UUID
    shift_id: uuid.UUID | None
    total: Decimal
    discount_amount: Decimal
    rounding_amount: Decimal = Decimal("0")  # part of discount_amount
    net_total: Decimal
    tax_amount: Decimal = Decimal("0")
    paid_amount: Decimal | None
    is_credit: bool
    status: str
    sale_mode: str
    payment_method: str
    wallet_id: uuid.UUID | None
    notes: str | None
    extra: dict = Field(default_factory=dict)
    # Where it was sold (till, website, phone) and, for a website order's invoice, the order. The delivery
    # fee and its VAT are part of net_total and tax_amount: the goods are net_total - delivery_fee.
    source: str = "till"
    order_id: uuid.UUID | None = None
    order_number: str | None = None
    delivery_fee: Decimal = Decimal("0")
    delivery_tax: Decimal = Decimal("0")
    # The module's record it is the invoice of (services/record.py), and how far it took the customer past his
    # credit limit when the work was already done.
    from_module: str | None = None
    from_record: uuid.UUID | None = None
    from_part: str | None = None
    over_credit_limit: Decimal | None = None
    paid_before: Decimal = Decimal("0")  # part of paid_amount: money held for him before this bill (services/held.py)
    paid_in_shares: bool = False  # that money, of a record that is over: a return pays it out (held.OVER_ONCE_BILLED)
    # A return document points to the sale it returns; a sale shows how much has been returned.
    return_of: uuid.UUID | None = None
    returns_total: Decimal | None = None
    created_at: datetime
    # When it reached the server: later than created_at for a sale made without a connection.
    received_at: datetime | None = None
    # When it was written, if it was a quotation or a draft first: created_at is when it was confirmed.
    drafted_at: datetime | None = None
    items: list[SaleItemOut] = []
    model_config = {"from_attributes": True}


class PaidBy(BaseModel):
    """One of the ways a sale was paid: cash, wallet, bank, cheque, or credit (the customer's account)."""
    method: str
    amount: Decimal
    wallet_id: uuid.UUID | None = None
    safe_id: uuid.UUID | None = None


class SaleMade(SaleOut):
    """The answer to a till's sale. `already_recorded`: this same sale (`local_id`) was recorded before, and this is what
    was recorded then, whatever was sent now. `payments`: how it was paid."""
    already_recorded: bool = False
    payments: list[PaidBy] = []


class SalesPage(BaseModel):
    items: list[SaleOut]
    total: int
    page: int
    page_size: int


class HeldRecord(BaseModel):
    """What is held for one record of a module, with no bill yet."""
    module: str
    record: uuid.UUID
    held: Decimal
    payments: int
    since: datetime
    label: str
    name: str | None = None
    phone: str | None = None


class HeldPage(BaseModel):
    items: list[HeldRecord]
    total: Decimal  # money
    count: int  # records
    page: int
    page_size: int


class SalesSummary(BaseModel):
    """The sales of a filter, as the reports count them: values net of VAT, returns taken off."""
    net_sales: Decimal
    delivery_sales: Decimal  # the delivery fees in net_sales; the rest is goods
    gross_sales: Decimal
    returns_total: Decimal
    tax_total: Decimal
    outstanding: Decimal
    invoice_count: int
    returns_count: int
    cancelled_count: int
    quotation_count: int
    draft_count: int


class OrderWithoutInvoice(BaseModel):
    """A website order that was completed and has no invoice. `by_hand_*`: who said its sale is recorded already, and when."""
    id: uuid.UUID
    order_number: str
    customer_name: str
    total_amount: Decimal
    completed_at: datetime
    by_hand_by: str | None = None
    by_hand_at: datetime | None = None


class OrderInvoice(BaseModel):
    id: uuid.UUID
    invoice_number: str
