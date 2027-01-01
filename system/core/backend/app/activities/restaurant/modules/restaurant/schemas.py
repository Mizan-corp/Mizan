"""The restaurant: what its routes accept and return."""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.activities.general.modules.inventory.schemas.product import PRICE_MAX

_TRIM = {"str_strip_whitespace": True}
Price = Annotated[Decimal, Field(ge=0, le=PRICE_MAX, max_digits=12, decimal_places=2)]
Name = Annotated[str, Field(min_length=1, max_length=64)]
CallOut = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]


# ── The menu ──
class SizeIn(BaseModel):
    """A size with the full price of the dish in it."""
    model_config = _TRIM
    id: uuid.UUID | None = None
    name: Name
    name_en: Name | None = None
    price: Annotated[Price, Field(gt=0)]


class ChoiceIn(BaseModel):
    """A choice with what it adds to the price."""
    model_config = _TRIM
    id: uuid.UUID | None = None
    name: Name
    name_en: Name | None = None
    price: Price = Decimal(0)


class GroupIn(BaseModel):
    """`pick`: exactly one of them («السكر»), or any number («إضافات»). With an id, the group as it is on every dish it is on."""
    model_config = _TRIM
    id: uuid.UUID | None = None
    name: Name
    name_en: Name | None = None
    pick: Literal["one", "any"] = "any"
    choices: list[ChoiceIn] = Field(min_length=1, max_length=40)


class DishNew(BaseModel):
    """One line of the menu being written. `again`: yes, a second dish of the same name."""
    model_config = _TRIM
    name: str = Field(min_length=1, max_length=256)
    price: Price | None = None
    section: str | None = Field(None, max_length=128)
    again: bool = False


class DishRef(BaseModel):
    id: uuid.UUID


class DishStation(BaseModel):
    """Who makes this dish in a branch; without a station, whoever makes its section."""
    branch_id: uuid.UUID
    station_id: uuid.UUID | None = None


class DishIn(BaseModel):
    """The whole dish as its page shows it. With sizes, its price is the lowest one's. An English name not sent, its options' too,
    stays as it is; null takes it away."""
    model_config = _TRIM
    name: str = Field(min_length=1, max_length=256)
    name_en: Annotated[str, Field(min_length=1, max_length=256)] | None = None
    price: Price | None = None
    section: str | None = Field(None, max_length=128)
    made_here: bool = True
    sizes: list[SizeIn] = Field(default=[], max_length=12)
    groups: list[GroupIn] = Field(default=[], max_length=8)
    station: DishStation | None = None


class ChoiceOut(BaseModel):
    id: uuid.UUID
    name: str
    name_en: str | None
    price: Decimal


class GroupOut(BaseModel):
    id: uuid.UUID
    name: str
    name_en: str | None
    pick: Literal["one", "any"]
    choices: list[ChoiceOut]
    dishes: list[uuid.UUID]


class DishOut(BaseModel):
    """`price` None: nobody wrote one, so it can't be ordered. `station_id`: only when the dish goes against its section."""
    id: uuid.UUID
    name: str
    name_en: str | None
    section_id: uuid.UUID | None
    price: Decimal | None
    made_here: bool
    sizes: list[ChoiceOut]
    groups: list[uuid.UUID]
    sold_out: bool
    station_id: uuid.UUID | None
    image_url: str | None
    is_demo: bool  # from «ابدأ بمنيو مثال», and not changed since


class SectionOut(BaseModel):
    id: uuid.UUID
    name: str
    name_en: str | None


class MenuOut(BaseModel):
    """`top`: what this branch sent most in the last 30 days, most first."""
    sections: list[SectionOut]
    dishes: list[DishOut]
    top: list[uuid.UUID]
    groups: list[GroupOut]


class GroupDishesIn(BaseModel):
    dishes: list[uuid.UUID] = Field(max_length=1000)


class SoldOutIn(BaseModel):
    branch_id: uuid.UUID
    sold_out: bool


# ── Halls and tables ──
class TablesNew(BaseModel):
    """«عندك كام ترابيزة؟». Without a hall, the branch's first one is made, called `hall_name`."""
    model_config = _TRIM
    branch_id: uuid.UUID
    hall_id: uuid.UUID | None = None
    hall_name: Name = "الصالة"
    count: int = Field(ge=1, le=200)
    seats: int = Field(4, ge=1, le=99)


class HallNew(BaseModel):
    model_config = _TRIM
    branch_id: uuid.UUID
    name: Name


class HallIn(BaseModel):
    model_config = _TRIM
    name: Name


class TableIn(BaseModel):
    model_config = _TRIM
    name: str = Field(min_length=1, max_length=32)
    seats: int = Field(ge=1, le=99)
    hall_id: uuid.UUID


class TableOrderIn(BaseModel):
    tables: list[uuid.UUID] = Field(max_length=200)


class TableOut(BaseModel):
    id: uuid.UUID
    name: str
    seats: int


class HallOut(BaseModel):
    id: uuid.UUID
    name: str
    tables: list[TableOut]


class FloorOut(BaseModel):
    halls: list[HallOut]


# ── Who prepares what ──
How = Literal["screen", "paper", "both", "none"]


class MainStationIn(BaseModel):
    model_config = _TRIM
    branch_id: uuid.UUID
    name: Name
    how: How


class StationNew(BaseModel):
    """`main_name`: what to call the branch's first station when nobody saved it yet."""
    model_config = _TRIM
    branch_id: uuid.UUID
    name: Name
    how: How
    sections: list[uuid.UUID] = Field(default=[], max_length=200)
    main_name: Name = "المطبخ"


class StationIn(BaseModel):
    model_config = _TRIM
    name: Name
    how: How
    sections: list[uuid.UUID] = Field(default=[], max_length=200)


class StationOut(BaseModel):
    """`sections`: what it makes; the main one makes the rest, and says none."""
    id: uuid.UUID
    name: str
    how: How | None
    main: bool
    sections: list[uuid.UUID]


class StationsOut(BaseModel):
    """Empty: nobody saved one yet, and the kitchen makes everything."""
    stations: list[StationOut]


# ── Orders ──
class LineIn(BaseModel):
    """A dish as it was written on the device. `price`: what the screen showed for one, so a price that changed since is said
    before it is sent."""
    model_config = _TRIM
    id: uuid.UUID
    product_id: uuid.UUID
    qty: Annotated[Decimal, Field(gt=0, le=999, max_digits=6, decimal_places=3)] = Decimal(1)
    options: list[uuid.UUID] = Field(default=[], max_length=40)
    note: str | None = Field(None, max_length=200)
    price: Price | None = None


class SendIn(BaseModel):
    """What is new on an order. `id` and each line's are made on the device, so sending again adds nothing. A table that has an
    open order takes the lines on that one, unless `apart`: another party at the same table."""
    id: uuid.UUID
    branch_id: uuid.UUID
    table_id: uuid.UUID | None = None
    people: int | None = Field(None, ge=1, le=500)
    call_out: CallOut | None = None  # a new takeaway's
    lines: list[LineIn] = Field(min_length=1, max_length=100)
    apart: bool = False
    samples: bool = False  # yes, sell the example menu's dishes


class Unsent(BaseModel):
    """Why a line can't go. `price`: what one costs now."""
    id: uuid.UUID
    why: Literal["gone", "sold_out", "no_price", "price", "options", "sample"]
    name: str | None = None
    price: Decimal | None = None


class Refused(BaseModel):
    """Nothing was sent: these lines are to be put right or left out, then the rest can go."""
    detail: str
    lines: list[Unsent]


class Picked(BaseModel):
    name: str
    name_en: str | None


class OrderLineOut(BaseModel):
    """`name`, `name_en` and the options' are what the menu said when it was sent."""
    id: uuid.UUID
    product_id: uuid.UUID
    name: str
    name_en: str | None
    options: list[Picked]
    note: str | None
    qty: Decimal
    price: Decimal
    due: Decimal  # what it comes to on the bill, with its part of the discount and the VAT added on top
    covered: Decimal  # how much of it somebody has paid for, by dish
    state: Literal["sent", "ready", "handed", "cancelled"]
    sent_at: datetime
    cancel_reason: str | None
    cancelled_by: str | None


class DiscountOut(BaseModel):
    """`over`: dishes were cancelled after it, and it is more than who gave it could give. `most` is what he could."""
    kind: Literal["percent", "amount"]
    value: Decimal
    off: Decimal
    by: str
    at: datetime
    over: bool
    most: Decimal


class ShareLine(BaseModel):
    """How much of a line somebody pays for."""
    id: uuid.UUID
    qty: Annotated[Decimal, Field(gt=0, max_digits=9, decimal_places=3)]


class SharePaymentOut(BaseModel):
    method: str
    amount: Decimal
    left: Decimal
    wallet: str | None


class ShareOut(BaseModel):
    """What one person paid of a bill that isn't finished. `left`: of it, when some was given back since dishes were cancelled."""
    id: uuid.UUID
    number: int
    amount: Decimal
    left: Decimal
    taken_at: datetime
    taken_by: uuid.UUID | None
    taken_by_name: str | None
    payments: list[SharePaymentOut]
    lines: list[ShareLine]


class OrderOut(BaseModel):
    """`state`: what the hall shows. `bill` they asked for it, `ready` something waits to be carried, `made` nothing does.
    `to_carry`: «الأكل وصلهم» means something now, which on paper is as soon as it is sent."""
    id: uuid.UUID
    kind: Literal["table", "takeaway", "delivery"]
    table_id: uuid.UUID | None
    table: str | None
    number: int
    people: int | None
    call_out: str | None
    waiter: str | None
    opened_at: datetime
    state: Literal["making", "ready", "made", "bill", "cancelled"]
    to_carry: bool
    paid: bool
    handed_over: bool
    total: Decimal  # what they pay
    tax: Decimal  # the part VAT adds to the prices, when they don't include it
    before: Decimal  # the dishes, before a discount and that VAT
    discount: DiscountOut | None
    bill_old: Literal["without", "other"] | None  # the bill they have in hand was printed without the discount, or with another
    already_paid: Decimal  # by its `shares`. More than `total` when dishes were cancelled after they paid; 0 once it has its invoice
    shares: list[ShareOut]
    lines: list[OrderLineOut]


class OrdersOut(BaseModel):
    now: datetime
    orders: list[OrderOut]


class CancelIn(BaseModel):
    """`id` is made on the device. `qty`: how many of the line; all of them without it."""
    model_config = _TRIM
    id: uuid.UUID
    qty: Annotated[Decimal, Field(gt=0, max_digits=6, decimal_places=3)] | None = None
    reason: str = Field(min_length=2, max_length=200)


class CallOutIn(BaseModel):
    call_out: CallOut | None


class BillIn(BaseModel):
    asked: bool = True


# ── Paying ──
class DiscountIn(BaseModel):
    """On the whole bill, as the till's: a percentage of the dishes, or an amount off them."""
    kind: Literal["percent", "amount"]
    value: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]


class GiveIn(BaseModel):
    discount: DiscountIn | None  # null takes it off


class PriceIn(SendIn):
    discount: DiscountIn | None = None


class DueOut(BaseModel):
    """`before`: the dishes, before the discount (`off`) and before the VAT that is added on top."""
    total: Decimal
    tax: Decimal
    before: Decimal
    off: Decimal


class PaymentIn(BaseModel):
    """Money taken now, or `credit`: on the customer's account."""
    method: Literal["cash", "wallet", "bank", "cheque", "credit"]
    amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    wallet_id: uuid.UUID | None = None
    safe_id: uuid.UUID | None = None  # the bank account of a transfer or a cheque


class PayIn(BaseModel):
    """`request_id`: this bill's, the same on a second tap and on a retry. `total`: the one on the screen."""
    request_id: uuid.UUID
    total: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
    paid: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)] = Decimal(0)  # what the screen says was paid before, by shares
    payments: list[PaymentIn] = Field(default_factory=list, max_length=5)
    customer_id: uuid.UUID | None = None
    send: SendIn | None = None  # a takeaway paid as it is ordered: its lines go to the kitchen with the money
    discount: DiscountIn | None = None  # that takeaway's. An order that is there already has its own


class PaymentOut(BaseModel):
    method: str
    amount: Decimal
    wallet_id: uuid.UUID | None
    safe_id: uuid.UUID | None = None


class PaidOut(BaseModel):
    order: OrderOut
    sale_id: uuid.UUID
    invoice_number: str
    total: Decimal
    already_recorded: bool
    payments: list[PaymentOut]


class NotPaid(BaseModel):
    """`total`: what the order comes to now, and `paid` what was paid of it, when they aren't what the screen showed."""
    detail: str
    detail_en: str
    total: Decimal | None = None
    paid: Decimal | None = None


# ── Splitting a bill ──
class SharePaymentIn(BaseModel):
    """Money taken now. Neither on account nor by cheque: it goes back the way it came."""
    method: Literal["cash", "wallet", "bank"]
    amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    wallet_id: uuid.UUID | None = None
    safe_id: uuid.UUID | None = None  # the bank account that took it; cash is always in the drawer

    @model_validator(mode="after")
    def only_a_bank_names_one(self):
        if self.safe_id and self.method != "bank":
            raise ValueError("safe_id is a bank account's: only for method bank")
        return self


class ShareIn(BaseModel):
    """`request_id`: this person's, the same on a second tap and on a retry; it is the share's id. `total` and `paid`: the ones on the screen.
    `amount`: whole pounds, the last one takes the rest. `lines`: the dishes it is for, when he pays by dish."""
    request_id: uuid.UUID
    total: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    paid: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
    amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2, multiple_of=1)]
    payments: list[SharePaymentIn] = Field(min_length=1, max_length=5)
    lines: list[ShareLine] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _adds_up(self):
        if sum(p.amount for p in self.payments) != self.amount:
            raise ValueError("the payments don't come to the share")
        if len({x.id for x in self.lines}) != len(self.lines):
            raise ValueError("a line is in it twice")
        return self


class ShareBackIn(BaseModel):
    model_config = _TRIM
    request_id: uuid.UUID
    reason: str = Field(min_length=2, max_length=200)


class OverIn(BaseModel):
    """`amount`: what they paid over the bill, as the screen says. `share_id`: whose it is; none when nobody paid that much alone."""
    request_id: uuid.UUID
    amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    share_id: uuid.UUID | None = None


# ── The kitchen ──
class TicketLineOut(BaseModel):
    id: uuid.UUID
    name: str
    name_en: str | None
    options: list[Picked]
    note: str | None
    qty: Decimal
    cancelled: bool


class TicketOut(BaseModel):
    id: uuid.UUID
    station_id: uuid.UUID
    kind: Literal["table", "takeaway", "delivery"]
    table: str | None
    number: int
    call_out: str | None
    waiter: str | None
    added: bool
    sent_at: datetime
    lines: list[TicketLineOut]


class KitchenOut(BaseModel):
    """What is still to be made, oldest first. `last`: the one finished last, to call back."""
    now: datetime
    tickets: list[TicketOut]
    last: TicketOut | None
