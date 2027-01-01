"""Repairs: request and response schemas (Pydantic). Routes accept and return these, never models."""
import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]
Days = Annotated[int, Field(ge=1, le=3650)]


class TicketIn(BaseModel):
    customer_name: str = Field(min_length=1, max_length=128)
    customer_phone: str = Field(min_length=3, max_length=32)
    # Blank: built from the activity's fields (brand and model), or refused.
    device_label: str = Field(default="", max_length=255)
    fault: str = Field(default="", max_length=2000)
    public_note: str | None = Field(default=None, max_length=2000)
    internal_note: str | None = Field(default=None, max_length=2000)
    # The fields the activity and the workspace add (record "repair_ticket").
    extra: dict[str, Any] | None = None
    # May the shop message them about it? Left out: they weren't asked.
    messages_ok: bool | None = None
    # The branch taking the device in. An app from before this leaves it out.
    warehouse_id: uuid.UUID | None = None
    # The ticket it was handed over on before, when it came back. Whether it is still covered is worked out here.
    returned_from: uuid.UUID | None = None


class BranchMoveIn(BaseModel):
    warehouse_id: uuid.UUID


class CustomerIn(BaseModel):
    """The customer's name and number, put right."""
    customer_name: str = Field(min_length=1, max_length=128)
    customer_phone: str = Field(min_length=3, max_length=32)


class StageMoveIn(BaseModel):
    """The stage to move to, and the two notes: a note left out stays as it is, null clears it."""
    stage: str = Field(pattern=r"^[a-z][a-z0-9_]{1,31}$")
    public_note: str | None = Field(default=None, max_length=2000)
    internal_note: str | None = Field(default=None, max_length=2000)
    unbilled_reason: Reason | None = None  # they were asked, and it goes with no invoice (parts.check_billed)
    # The warranty on the repair, when this hands it over: null gives none. Left out, it is the shop's usual one.
    warranty_days: Days | None = None


class WarrantyIn(BaseModel):
    """The warranty put right after the handover; null: none."""
    days: Days | None


class OutOf(BaseModel):
    """Where what was paid before Mizan is given back from: it is in no drawer or account here."""
    method: Literal["cash", "wallet", "bank"]
    wallet_id: uuid.UUID | None = None
    safe_id: uuid.UUID | None = None


class CancelIn(BaseModel):
    internal_note: str | None = Field(default=None, max_length=2000)
    # What becomes of the money held for it (deposits.py): given back now, from `warehouse_id`, or still to be collected.
    held: Literal["back", "later"] | None = None
    request_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None
    before_from: OutOf | None = None

    @model_validator(mode="after")
    def says_from_where(self):
        if self.held == "back" and not (self.request_id and self.warehouse_id):
            raise ValueError("money given back says its request and its branch")
        return self


class DepositIn(BaseModel):
    """Money taken before the invoice."""
    request_id: uuid.UUID  # made by the screen for one press of the button
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    method: Literal["cash", "wallet", "bank", "card"]
    wallet_id: uuid.UUID | None = None
    safe_id: uuid.UUID | None = None  # the bank account a transfer or a card's payment went into
    warehouse_id: uuid.UUID  # where it is taken: the branch the person works in now


class PaidBeforeIn(BaseModel):
    """What the customer paid before the shop had Mizan."""
    request_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    paid_on: date = Field(ge=date(2000, 1, 1))
    warehouse_id: uuid.UUID


class DepositFixIn(BaseModel):
    request_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    method: Literal["cash", "wallet", "bank", "card"]
    wallet_id: uuid.UUID | None = None
    safe_id: uuid.UUID | None = None  # the bank account a transfer or a card's payment went into
    reason: Reason


class PaidBeforeFixIn(BaseModel):
    request_id: uuid.UUID
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)  # left out: he never paid it
    paid_on: date | None = Field(default=None, ge=date(2000, 1, 1))  # left out: the day stays
    reason: Reason


class GiveBackIn(BaseModel):
    request_id: uuid.UUID
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)  # all of it when left out
    before_from: OutOf | None = None
    warehouse_id: uuid.UUID
    reason: Reason


class AgreedInspectionIn(BaseModel):
    price_id: uuid.UUID  # the inspection's price on the screen
    off: bool  # taken off the repair; else it is paid on top of it


class PriceIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    purpose: Literal["repair", "inspection"] = "repair"  # inspection: charged though nothing is repaired
    inspection: AgreedInspectionIn | None = None  # a repair's price needs it once its customer agreed to an inspection's
    note: str | None = Field(default=None, max_length=500)  # what it covers; the customer reads it
    offering_id: uuid.UUID | None = None  # the service a repair's price was given for, which its invoice names
    # Take the ticket's note to the customer away: one written before this price may name another amount
    # right beside it, on the page that asks for this one.
    clear_public_note: bool = False


class PartIn(BaseModel):
    id: uuid.UUID  # made by the screen, so the same request again adds nothing
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    qty: Decimal = Field(gt=0, max_digits=12, decimal_places=3)


class PartPriceIn(BaseModel):
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class PaymentIn(BaseModel):
    """Money taken now, or `credit`: on the customer's account. Without an amount: the rest of the bill."""
    method: Literal["cash", "wallet", "bank", "card", "credit"]
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    wallet_id: uuid.UUID | None = None
    safe_id: uuid.UUID | None = None  # the bank account a transfer or a card's payment went into


class InvoiceIn(BaseModel):
    request_id: uuid.UUID  # made by the screen for one press of the button
    price_id: uuid.UUID | None = None  # the approved price on the screen
    inspection_only: bool = False  # the repair isn't done: `price_id` is the inspection they agreed to before it
    free_reason: Reason | None = None  # a repair nobody pays for
    warehouse_id: uuid.UUID | None = None  # when the ticket has no parts: their branch counts
    customer_id: uuid.UUID | None = None
    payments: list[PaymentIn] = Field(default_factory=list, max_length=5)
    stage: str | None = Field(default=None, max_length=32)  # hand it over too: the stage it moves to
    warranty_days: Days | None = None  # with `stage`, as in StageMoveIn
    # What the invoice leaves of the money held: given back, or on the account of `customer_id`. Left out, it stays held.
    rest: Literal["back", "account"] | None = None
    before_from: OutOf | None = None

    @model_validator(mode="after")
    def one_rest(self):
        if sum(p.amount is None for p in self.payments) > 1:
            raise ValueError("one payment at most can take the rest")
        if self.free_reason and (self.payments or self.inspection_only):
            raise ValueError("a free repair takes no payment")
        return self


class PriceAnswerIn(BaseModel):
    """What the customer said about the price on the screen: `price_id` names that exact price, so an
    answer to one that has changed since is refused."""
    price_id: uuid.UUID
    answer: Literal["approved", "declined"]
    via: Literal["counter", "phone"]


class PriceOut(BaseModel):
    id: uuid.UUID
    amount: str  # "1850.00"
    currency: str
    purpose: Literal["repair", "inspection"]
    # How much of a repair's `amount` is the inspection agreed to before it: "0.00" when it was taken off, null without one.
    inspection: str | None
    note: str | None
    offering_id: uuid.UUID | None
    state: Literal["asked", "approved", "declined"]
    set_by: str | None
    set_at: str
    answered_via: Literal["counter", "phone", "site"] | None
    answered_by: str | None  # who of the team wrote it down; null when the customer answered on the site
    answered_at: str | None


class ServiceOut(BaseModel):
    """One of the shop's services, for the price window to fill a price from."""
    id: uuid.UUID
    name: str
    name_en: str | None
    price: str
    price_from: bool


class ServicesOut(BaseModel):
    items: list[ServiceOut]


class MoveOut(BaseModel):
    id: str
    how: str  # forward, back (with a note) or cancel


class StageOut(BaseModel):
    id: str
    name: str
    name_en: str | None
    kind: str
    public: int | None
    hidden: bool
    required: bool
    notify: bool  # the customer is told when a ticket gets here
    in_use: bool = False  # hidden, yet a ticket still stands at it (the list only)


class UnbilledOut(BaseModel):
    reason: str
    by: str | None
    at: str


class BranchOut(BaseModel):
    id: uuid.UUID
    name: str


class WarrantyOut(BaseModel):
    days: int | None
    until: date | None  # the last day it covers; null: none was given
    over: bool


class ReturnedOut(BaseModel):
    """The ticket this device was handed over on before it came back."""
    id: uuid.UUID
    tracking_code: str
    covered: bool  # by its warranty, on the day it came back


class CameBackOut(ReturnedOut):
    """A ticket this one's device came back on, and the day it did."""
    on: date


class EarlierOut(BaseModel):
    """A device handed over before."""
    id: uuid.UUID
    tracking_code: str
    device_label: str
    handed_over_on: date
    warranty: WarrantyOut | None


class TicketOut(BaseModel):
    id: uuid.UUID
    tracking_code: str
    customer_name: str
    customer_phone: str
    device_label: str
    fault: str
    stage: str
    step: int
    step_key: str
    extra: dict[str, Any]  # a private value is masked whoever asks: PrivateOut
    price: PriceOut | None  # the one that counts: the last given
    branch: BranchOut | None  # where the device is; None also in a shop of one branch
    unbilled: UnbilledOut | None  # handed over with no invoice, and why
    warranty: WarrantyOut | None  # null until it is handed over repaired
    returned: ReturnedOut | None
    warranty_days: int | None  # what a handover starts from; null: the shop has no usual length, and nobody is asked
    moves: list[MoveOut]
    public_note: str | None
    internal_note: str | None
    cancelled: bool
    created_at: str | None
    updated_at: str | None


class PrivateOut(BaseModel):
    value: str | bool | list[str]


class PrivateIn(PrivateOut):
    pass


class Words(BaseModel):
    ar: str
    en: str


class PhoneRule(BaseModel):
    """The country's phone rule (settings/countries/phone.py), so the screen checks a number while it is typed."""
    cc: str
    trunk: str
    length: int
    starts: list[str]
    # What to say about a number nobody can call.
    wrong: Words


class TicketPageOut(BaseModel):
    """What the screens need to show tickets: the stages, the fields, how a device is named and what a phone is."""
    phone: PhoneRule
    stages: list[StageOut]
    fields: list[dict[str, Any]]
    label_from: list[str]
    device_fields: list[str]  # the device's own, the same when it comes back
    branches: list[BranchOut]  # to choose from; none in a shop that works in one


class ElsewhereOut(BaseModel):
    """A device another branch has, in a shop that keeps each branch to its own tickets."""
    tracking_code: str
    device_label: str
    stage: str
    branch: str


class TicketListOut(TicketPageOut):
    items: list[TicketOut]
    any_returned: bool  # one came back under its warranty, so the list may be asked for those
    elsewhere: ElsewhereOut | None  # the ticket whose whole number was searched for, when it isn't theirs to open


class OpenTicketsOut(BaseModel):
    """The shop's open tickets, each in one of three: they add up to all of them."""
    ready: int  # the customer can come for it
    answer: int  # its price waits for the customer's answer
    workshop: int  # the others: the shop's own to move


class TicketDetailOut(TicketPageOut):
    item: TicketOut
    prices: list[PriceOut]  # every price given, the last first
    message_waiting: bool  # the message that fits it waits for someone to open WhatsApp
    has_bill: bool  # its parts and invoice are there to read (parts.shown)
    handed_over_on: date | None  # what its warranty runs from; null until it is handed over repaired
    came_back: list[CameBackOut]
    # The branches whose tickets this person sees, when the shop keeps each to its own: sent to another, it closes to them.
    sees: list[uuid.UUID] | None


class TicketWriteOut(BaseModel):
    ok: bool = True
    item: TicketOut


class PartOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    name: str
    name_en: str | None
    unit: str | None
    qty: str
    list_price: str
    price: str
    total: str
    added_by: str | None
    added_at: str


class PartFoundOut(BaseModel):
    """What the shop sells that can go on the ticket: never what it cost."""
    id: uuid.UUID
    name: str
    name_en: str | None
    code: str | None  # its own code, else its barcode
    unit: str | None
    price: str
    left: str | None  # on the branch's shelf; null for a service and for what the branch hasn't counted yet
    service: bool


class BilledOut(BaseModel):
    id: uuid.UUID
    number: str
    total: str
    paid: str
    paid_before: str  # how much of it was held for the ticket before the invoice
    returned: str
    over_credit_limit: str | None  # how far it took the customer past his limit
    at: str


class HeldPaymentOut(BaseModel):
    id: uuid.UUID
    amount: str
    left: str  # what no invoice used and nobody gave back
    method: str
    place: str | None  # the wallet or bank account it went into, when one was named
    safe_id: uuid.UUID | None
    at: str
    by: str | None
    by_id: uuid.UUID | None
    paid_on: date | None  # with `before`: paid before the shop had Mizan, on this day


class HeldOut(BaseModel):
    """What was paid for the ticket before its invoice."""
    total: str  # held now
    left: str | None  # of the price, still to be paid; null with no price to count from, or once it is billed
    over: str | None  # how far `total` goes past the price
    payments: list[HeldPaymentOut]


class AgreedInspectionOut(BaseModel):
    id: uuid.UUID
    amount: str


class BillOut(BaseModel):
    """`labour` is the approved or asked price less the parts and the inspection that is part of it; `over_by`, how far the parts go past it instead."""
    parts: list[PartOut]
    parts_total: str
    labour: str | None
    inspection: str | None  # paid on top of the repair, in the same price
    over_by: str | None
    branch_id: uuid.UUID | None  # the branch its parts left from
    adds: bool  # new parts can be put on tickets: the feature is on
    bills: bool  # this ticket can have an invoice: the feature is on, or it was when these parts were put on
    can_change: bool
    can_bill: bool
    invoice: BilledOut | None
    held: HeldOut
    takes_deposit: bool
    agreed_inspection: AgreedInspectionOut | None  # can be billed alone when the repair isn't done


class DepositOut(BaseModel):
    payment_id: uuid.UUID  # its receipt is sales' own (/sales/held/{id}/receipt)
    bill: BillOut


class PaidOut(BaseModel):
    method: str
    amount: str
    wallet_id: uuid.UUID | None


class TicketBilledOut(TicketWriteOut):
    bill: BillOut
    already_recorded: bool  # this same request was answered before: `payments` are what it recorded then
    payments: list[PaidOut]


class BranchMovedOut(BaseModel):
    was: str | None  # None: the ticket had no branch until then
    now: str
    user_name: str | None
    at: str


class HistoryOut(BaseModel):
    """`since`: when this database began recording moves; `older`: the ticket is older, so its moves
    before that aren't listed; `time_zone`: the workspace's, which the screen reads `since` in."""
    items: list[dict[str, Any]]
    branches: list[BranchMovedOut]
    since: str | None
    older: bool
    time_zone: str


class ReceiptSettings(BaseModel):
    """The intake receipt: the shop's conditions, printed as written, and the paper it prints on."""
    terms: str = Field(default="", max_length=3000)
    terms_en: str = Field(default="", max_length=3000)  # empty: an English receipt prints `terms`
    paper: Literal["80mm", "58mm", "A5", "A4"] = "80mm"
