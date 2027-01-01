import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

from app.activities.general.modules.pos.models import DrawerTxType, ManualDrawerTxType, ShiftStatus
from app.activities.general.modules.pos.rest import RestTo

MAX_MONEY = Decimal("9999999999")


class ShiftOpen(BaseModel):
    initial_amount: Decimal = Field(..., ge=0, le=MAX_MONEY, description="عهدة الدرج الافتتاحية")
    warehouse_id: uuid.UUID
    supervisor_id: uuid.UUID | None = None
    # The device's own id for it: sent again, the answer is the shift opened the first time.
    local_id: uuid.UUID | None = None
    # When the till opened it without a connection.
    opened_at: AwareDatetime | None = None
    # While the till is off: the device has sales it saved before that and couldn't send, and they need a shift.
    for_saved_sales: bool = False
    # The stopped cashier it is opened for (stopped_till.py). `cashier_opened`: they did open it, on a till with no
    # connection, and it is only sent now; otherwise the one asking opens it, in their name.
    cashier_id: uuid.UUID | None = None
    cashier_opened: bool = False


class StoppedCashier(BaseModel):
    id: uuid.UUID
    full_name: str
    model_config = {"from_attributes": True}


class ShiftClose(BaseModel):
    closing_balance: Decimal = Field(..., ge=0, le=MAX_MONEY, description="الرصيد الفعلي في الدرج")
    # What stays in the drawer for the next shift: 0 to the closing balance (POS-5, checked again
    # against closing_balance in the service).
    next_day_drawer: Decimal | None = Field(None, ge=0, le=MAX_MONEY)
    rest: RestTo | None = Field(None, description="Where the counted cash that isn't left in the drawer went. None: nobody said.")
    notes: str | None = Field(None, max_length=1000)


class CloseWithManagerRequest(BaseModel):
    closing_balance: Decimal = Field(..., ge=0, le=MAX_MONEY)
    next_day_drawer: Decimal | None = Field(None, ge=0, le=MAX_MONEY)
    rest: RestTo | None = Field(None, description="Where the counted cash that isn't left in the drawer went. None: nobody said.")
    notes: str | None = Field(None, max_length=1000)
    manager_id: uuid.UUID
    manager_password: str = Field(..., min_length=1, max_length=256)


class TransferDrawerRequest(BaseModel):
    to_user_id: uuid.UUID
    amount: Decimal = Field(..., ge=0, le=MAX_MONEY, description="المبلغ المسلَّم")
    notes: str | None = Field(None, max_length=1000)


class RevenueDeliveryRequest(BaseModel):
    amount: Decimal = Field(..., gt=0, le=MAX_MONEY)
    safe_id: uuid.UUID
    manager_id: uuid.UUID
    manager_password: str = Field(..., min_length=1, max_length=256)
    notes: str | None = Field(default=None, max_length=1000)
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header


class DrawerTxCreate(BaseModel):
    # By hand only money in, an expense or money out (POS-1): sale and return rows come from
    # their documents, revenue delivery from its own route.
    type: ManualDrawerTxType
    amount: Decimal = Field(..., gt=0, le=MAX_MONEY)
    note: str | None = Field(default=None, max_length=1000)
    customer_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    # A deposit is the shop's own money (change, or from the owner) unless this, or an income category, says
    # it was earned outside the sales.
    income: bool = False
    payment_method: Literal["cash", "wallet"] = "cash"
    wallet_id: uuid.UUID | None = None
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header


class ShiftCount(BaseModel):
    """The drawer of a shift that closed without a count."""
    closing_balance: Decimal = Field(..., ge=0, le=MAX_MONEY)


class DrawerTxOut(BaseModel):
    id: uuid.UUID
    shift_id: uuid.UUID
    type: DrawerTxType
    amount: Decimal
    ref_id: uuid.UUID | None = None
    note: str | None = None
    category_id: uuid.UUID | None = None
    payment_method: str | None = "cash"
    wallet_id: uuid.UUID | None = None
    created_by: uuid.UUID | None = None
    created_at: datetime
    cancelled_at: datetime | None = None
    cancelled_by: uuid.UUID | None = None
    # Money taken before there is a bill, or given back: changed from the record it was taken for.
    held_payment_id: uuid.UUID | None = None
    model_config = {"from_attributes": True}


class HeldByMethod(BaseModel):
    method: str
    wallet_name: str | None = None
    safe_name: str | None = None  # the safe or bank account it went into, when one was named
    taken: Decimal
    back: Decimal


class HeldLine(BaseModel):
    kind: str  # taken, back, or corrected: recorded wrong and replaced by another of the lines
    method: str
    wallet_name: str | None = None
    safe_name: str | None = None
    amount: Decimal
    label: str
    reason: str | None = None
    name: str | None = None
    at: datetime


class Elsewhere(BaseModel):
    method: str
    wallet_name: str | None
    safe_name: str | None  # None for a wallet, and when no account was named
    amount: Decimal


class ShortageCorrected(BaseModel):
    """A payment of a closed shift found never taken (never_taken.py), and how much of the shortage it explained."""
    amount: Decimal
    on: date
    customer: str | None


class StillOwed(BaseModel):
    """Work of another module in the shift's branch that isn't paid (a restaurant's order)."""
    name: str
    name_en: str
    total: Decimal


class ShiftSummary(BaseModel):
    shift_id: uuid.UUID
    initial_amount: Decimal
    sales_total: Decimal
    returns_total: Decimal
    expenses_total: Decimal
    deposits_total: Decimal = Decimal("0")
    withdrawals_total: Decimal = Decimal("0")
    revenue_delivery_total: Decimal = Decimal("0")
    held_cash: Decimal | None = None  # taken before there is a bill, less what was given back; None: neither
    # Taken off the shift's sales: already out of the sales and of the cash expected.
    discounts_total: Decimal = Decimal("0")
    rounding_total: Decimal = Decimal("0")  # part of discounts_total
    # Sales made before it closed that arrived after, and their cash: already in expected_balance and variance.
    late_count: int = 0
    late_cash: Decimal = Decimal("0")
    # Refused sales deleted from the device, as it told of them (let_go.py): in none of the figures.
    rest: dict | None = None  # rest.went
    deleted_count: int = 0
    deleted_cash: Decimal = Decimal("0")
    till_away_since: datetime | None = None  # its till was last heard from then, and may hold sales not sent yet
    cashier_stopped: bool = False  # an open shift's cashier can't sign in to send them
    opened_by_name: str | None = None  # a manager, in the cashier's name
    corrections: list[ShortageCorrected] = []  # the shortage itself stays as it was closed
    expected_balance: Decimal
    cash_in_drawer: Decimal | None = None
    wallet_total: Decimal | None = None
    closing_balance: Decimal | None = None  # null in a closed shift: nobody counted it (uncounted.py)
    counted_at: datetime | None = None  # when it was counted after the closing, and by whom
    counted_by_name: str | None = None
    variance: Decimal | None = None
    transaction_count: int
    payment_breakdown: list = []
    wallet_tx_breakdown: list = []
    # Money taken before there is a bill (sales/services/held.py), in every method. Its cash is in the cash expected.
    held_taken_total: Decimal = Decimal("0")
    held_back_total: Decimal = Decimal("0")
    held_breakdown: list[HeldByMethod] = []
    held_lines: list[HeldLine] = []
    # What came in and isn't in the drawer, before a bill or with one: wallets, safes and bank accounts.
    elsewhere: list[Elsewhere] = []
    elsewhere_total: Decimal = Decimal("0")
    still_owed: list[StillOwed] = []


class LeftInDrawer(BaseModel):
    """What an earlier shift left in the drawer, whose it was and when it closed; no amount when nobody knows."""
    amount: Decimal | None = None
    cashier_name: str | None = None
    closed_at: datetime | None = None


class ShiftOut(BaseModel):
    id: uuid.UUID
    cashier_id: uuid.UUID | None = None
    cashier_name: str | None = None
    warehouse_id: uuid.UUID | None = None
    supervisor_id: uuid.UUID | None = None
    status: ShiftStatus
    initial_amount: Decimal
    closing_balance: Decimal | None = None
    expected_balance: Decimal | None = None
    difference: Decimal | None = None
    next_day_drawer: Decimal | None = None
    deposit_received_by: uuid.UUID | None = None
    deposit_amount: Decimal | None = None
    closed_by: uuid.UUID | None = None
    notes: str | None = None
    started_at: datetime
    closed_at: datetime | None = None
    till_seen_at: datetime | None = None  # when its till last synced
    model_config = {"from_attributes": True}


class UncountedDrawers(BaseModel):
    """Drawers closed without a count, and their cash that is in no total (uncounted.py)."""
    count: int = 0
    total: Decimal = Decimal("0")
    oldest: ShiftOut | None = None  # the one to count first
