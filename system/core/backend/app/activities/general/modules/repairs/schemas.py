"""Repairs: request and response schemas (Pydantic). Routes accept and return these, never models."""
import uuid
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field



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


class CustomerIn(BaseModel):
    """The customer's name and number, put right."""
    customer_name: str = Field(min_length=1, max_length=128)
    customer_phone: str = Field(min_length=3, max_length=32)


class StageMoveIn(BaseModel):
    """The stage to move to, and the two notes: a note left out stays as it is, null clears it."""
    stage: str = Field(pattern=r"^[a-z][a-z0-9_]{1,31}$")
    public_note: str | None = Field(default=None, max_length=2000)
    internal_note: str | None = Field(default=None, max_length=2000)


class CancelIn(BaseModel):
    internal_note: str | None = Field(default=None, max_length=2000)


class PriceIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    note: str | None = Field(default=None, max_length=500)  # what it covers; the customer reads it
    # Take the ticket's note to the customer away: one written before this price may name another amount
    # right beside it, on the page that asks for this one.
    clear_public_note: bool = False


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
    note: str | None
    state: Literal["asked", "approved", "declined"]
    set_by: str | None
    set_at: str
    answered_via: Literal["counter", "phone", "site"] | None
    answered_by: str | None  # who of the team wrote it down; null when the customer answered on the site
    answered_at: str | None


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
    extra: dict[str, Any]  # a sensitive field is masked for a role without `privacy`
    price: PriceOut | None  # the one that counts: the last given
    moves: list[MoveOut]
    public_note: str | None
    internal_note: str | None
    cancelled: bool
    created_at: str | None
    updated_at: str | None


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


class TicketListOut(TicketPageOut):
    items: list[TicketOut]


class OpenTicketsOut(BaseModel):
    """The shop's open tickets, each in one of three: they add up to all of them."""
    ready: int  # the customer can come for it
    answer: int  # its price waits for the customer's answer
    workshop: int  # the others: the shop's own to move


class TicketDetailOut(TicketPageOut):
    item: TicketOut
    prices: list[PriceOut]  # every price given, the last first
    message_waiting: bool  # the message that fits it waits for someone to open WhatsApp


class TicketWriteOut(BaseModel):
    ok: bool = True
    item: TicketOut


class HistoryOut(BaseModel):
    """`since`: when this database began recording moves; `older`: the ticket is older, so its moves
    before that aren't listed; `time_zone`: the workspace's, which the screen reads `since` in."""
    items: list[dict[str, Any]]
    since: str | None
    older: bool
    time_zone: str


class ReceiptSettings(BaseModel):
    """The intake receipt: the shop's conditions, printed as written, and the paper it prints on."""
    terms: str = Field(default="", max_length=3000)
    terms_en: str = Field(default="", max_length=3000)  # empty: an English receipt prints `terms`
    paper: Literal["80mm", "58mm", "A5", "A4"] = "80mm"
