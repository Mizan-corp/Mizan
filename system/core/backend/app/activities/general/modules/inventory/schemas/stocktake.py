import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

MAX_QTY = Decimal("999999999")
A_LOT = 500  # entries a phone sends at a time, at most


class StocktakeStart(BaseModel):
    warehouse_id: uuid.UUID
    scope: Literal["all", "category", "shelf", "uncounted"]
    category_id: uuid.UUID | None = None
    shelf: str | None = Field(None, max_length=32)
    show_recorded: bool = False

    @model_validator(mode="after")
    def _names_its_part(self):
        if self.scope == "category" and self.category_id is None:
            raise ValueError("اختار التصنيف اللي هيتعدّ")
        if self.scope == "shelf" and not (self.shelf or "").strip():
            raise ValueError("اختار الرف اللي هيتعدّ")
        self.category_id = self.category_id if self.scope == "category" else None
        self.shelf = self.shelf.strip() if self.scope == "shelf" else None
        return self


class EntryIn(BaseModel):
    """A scan (`add`; -1 takes one back) or a typed number (`set`). `round` is the one the device knew."""
    id: uuid.UUID
    product_id: uuid.UUID
    op: Literal["add", "set"]
    qty: Decimal = Field(..., ge=-MAX_QTY, le=MAX_QTY, max_digits=12, decimal_places=3)
    round: int = Field(0, ge=0, le=1000)
    counted_at: AwareDatetime  # by the device's clock
    # What places it when that clock has changed since (stocktake/clock.py): the seconds since it by a timer that
    # clock doesn't touch, gone once the page is reloaded; and the last time the server said, with the device's then.
    age: float | None = Field(None, ge=0, le=366 * 86_400, allow_inf_nan=False)
    heard_at: AwareDatetime | None = None
    heard_by: AwareDatetime | None = None
    # Of a typed number: how much of this person's own number the screen showed from their other phones. It
    # replaces the rest. None: a page that didn't know of them; it replaces all of the person's.
    elsewhere: Decimal | None = Field(None, ge=-MAX_QTY, le=MAX_QTY, max_digits=12, decimal_places=3)

    @model_validator(mode="after")
    def _a_typed_number_is_a_count(self):
        if self.op == "set" and self.qty < 0:
            raise ValueError("العدد ما ينفعش يبقى أقل من صفر")
        return self


class NewProductIn(BaseModel):
    """A product named while counting, under an id the device made; its entries use that id. `same_as`:
    it is this product the shop has, and the barcode is another of its barcodes."""
    model_config = ConfigDict(str_strip_whitespace=True)

    id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=256)
    barcode: str | None = Field(None, max_length=64)
    same_as: uuid.UUID | None = None

    @model_validator(mode="after")
    def _a_name_is_not_a_barcode(self):
        self.barcode = self.barcode or None
        if self.name.isdigit() and len(self.name) >= 8:
            raise ValueError("ده باركود مش اسم. اكتب اسم الصنف.")
        return self


DeviceKind = Literal["iphone", "ipad", "android", "android_tablet", "computer", "unknown"]


class PhoneIn(BaseModel):
    """The browser he counts on, by an id it made and keeps."""
    device_id: uuid.UUID | None = None
    device_kind: DeviceKind | None = None
    waiting: int = Field(0, ge=0, le=1_000_000)  # how many counts it still holds after this


class OthersIn(BaseModel):
    user_id: uuid.UUID
    waiting: int = Field(..., ge=0, le=1_000_000)


class HereIn(PhoneIn):
    device_id: uuid.UUID
    opened: bool = False  # the count was just opened on it
    others: list[OthersIn] = Field(default_factory=list, max_length=50)  # what it holds of who was signed in before


class DoneIn(BaseModel):
    device_id: uuid.UUID | None = None


class EntriesIn(PhoneIn):
    sent_at: AwareDatetime  # the device's clock now: what its entries' times are corrected by
    products: list[NewProductIn] = Field(default_factory=list, max_length=500)
    entries: list[EntryIn] = Field(..., min_length=1, max_length=A_LOT)


class StocktakeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: int
    warehouse_id: uuid.UUID
    scope: str
    category_id: uuid.UUID | None
    shelf: str | None
    show_recorded: bool
    status: str
    started_by: uuid.UUID | None
    started_at: datetime
    closed_by: uuid.UUID | None
    closed_at: datetime | None


class PersonOut(BaseModel):
    user_id: uuid.UUID
    full_name: str
    last_entry_at: datetime | None
    done_at: datetime | None


class PastStocktake(StocktakeOut):
    category_name: str | None
    category_name_en: str | None
    warehouse_name: str
    closed_by_name: str | None
    counted_by: list[str]
    products: int  # posted, once approved; until then, counted
    net: Decimal | None  # what the approved differences are worth; None: only first counts, or not shown to this person
    late: int  # products counts of which arrived after it was closed, still to decide


class PhoneOut(BaseModel):
    """A phone that hasn't said «خلّصت»: what it may still hold isn't in the numbers."""
    user_id: uuid.UUID
    full_name: str
    device_id: uuid.UUID
    kind: str
    opened_at: datetime
    last_seen_at: datetime
    last_entry_at: datetime | None  # None: nothing it counted has arrived
    waiting: int  # how many counts it said it held, when last heard from


class StocktakeDetail(PastStocktake):
    people: list[PersonOut]
    phones: list[PhoneOut]  # still counting


class OpenStocktake(PastStocktake):
    planned: int  # what it set out to count, and what joined in


class CountedProduct(BaseModel):
    """A product on the counting screen. Never a cost or a value."""
    id: uuid.UUID
    name: str
    name_en: str | None
    code: str | None
    barcode: str | None
    barcodes: list[str]
    unit: str | None
    shelf_number: str | None
    category_id: uuid.UUID | None
    round: int
    planned: bool  # false: not in what this stocktake set out to count; it joins in once counted
    counted: dict[uuid.UUID, Decimal]  # by the person who counted
    elsewhere: dict[uuid.UUID, Decimal]  # of the number of whoever asks: what their other phones counted
    last_at: datetime | None  # the last count of it
    recorded: Decimal | None  # None: hidden (`shows_recorded` is false), or never counted in this branch


class CountedProducts(BaseModel):
    now: datetime  # the server's: what the device's counts are placed by
    shows_recorded: bool
    has: list[uuid.UUID]  # the last entries of the phone that asks which are in these numbers
    products: list[CountedProduct]


class RefusedEntry(BaseModel):
    id: uuid.UUID
    reason: str


class MadeProduct(BaseModel):
    id: uuid.UUID  # the device's
    product_id: uuid.UUID


class EntriesOut(BaseModel):
    products: list[MadeProduct]
    saved: list[uuid.UUID]
    refused: list[RefusedEntry]
    late: bool
    now: datetime  # the server's: what the device's next counts are placed by


class RecountOut(BaseModel):
    round: int


class CountedShelf(BaseModel):
    shelf_number: str | None
    products: int
    counted: int
    last_counted_at: datetime | None


class CountedGroup(CountedShelf):
    category_id: uuid.UUID | None  # None: products in no category
    name: str | None
    name_en: str | None


class OverviewOut(BaseModel):
    products: int
    counted: int
    unfinished: int
    groups: list[CountedGroup]
    shelves: list[CountedShelf]
    open: OpenStocktake | None


class UnfinishedProduct(BaseModel):
    product_id: uuid.UUID
    name: str
    name_en: str | None
    unit: str
    qty: Decimal | None  # None until its count is approved
    retail_price: Decimal
    cost: Decimal


class UnfinishedOut(BaseModel):
    products: list[UnfinishedProduct]


class CountedPart(BaseModel):
    user_id: uuid.UUID
    kind: str | None  # the phone; None: not known, or all of the person's phones together
    qty: Decimal


class ComingGoods(BaseModel):
    """Goods of a transfer to this branch that its balance doesn't have. `received`: someone received them since and said
    they were in this count."""
    transfer_id: uuid.UUID
    number: str
    qty: Decimal
    received: bool


class ReviewLine(BaseModel):
    """`expected` and `difference` are None on a first count: there was nothing to compare with."""
    product_id: uuid.UUID
    name: str
    name_en: str | None
    code: str | None
    unit: str
    shelf_number: str | None
    status: Literal["first", "difference", "same", "none_left", "look", "skipped"]
    ask: Literal["slip", "two_people", "sold_while_counting", "sold_more_than_counted", "none_left_phones_out"] | None
    first: bool
    counted: Decimal
    expected: Decimal | None
    difference: Decimal | None
    to_opening: Decimal  # how much of the difference puts right opening stock nobody had counted: no loss, no gain
    on_hand: Decimal
    unit_cost: Decimal
    value: Decimal
    needs_price: bool
    needs_cost: bool
    sold_soon_after: bool
    by_person: dict[uuid.UUID, Decimal]
    parts: list[CountedPart]  # where it was counted apart, for «two_people»
    last_at: datetime | None
    coming: list[ComingGoods]  # what may explain a count above the record


class LeftProduct(BaseModel):
    product_id: uuid.UUID
    name: str
    name_en: str | None
    unit: str
    shelf_number: str | None
    recorded: Decimal | None  # None: never counted in this branch
    none_left: bool


class ReviewGroup(BaseModel):
    products: int
    value: Decimal


class ReviewTotals(BaseModel):
    first: ReviewGroup
    short: ReviewGroup
    over: ReviewGroup
    same: int
    left_out: int


class LateLine(BaseModel):
    """A product counts of which arrived after the approval: they change nothing until he says so."""
    product_id: uuid.UUID
    name: str
    name_en: str | None
    unit: str
    shelf_number: str | None
    approved: Decimal | None  # what was counted when it was approved, or with what he added since; None: nobody had counted it
    counted: Decimal  # with what came after
    by_person: dict[uuid.UUID, Decimal]  # what came after
    last_at: datetime
    entries: int  # how many counts came after: what he decides about
    balance: Decimal | None  # in the branch now; None: never counted there
    would_be: Decimal  # the balance if they are added
    blocked: Literal["counted_since", "sold_more"] | None  # why they can't be added
    decision: Literal["added", "left"] | None  # None: still to decide
    decided_by: str | None
    decided_at: datetime | None
    difference: Decimal | None  # what adding them changed


class ReviewOut(BaseModel):
    id: uuid.UUID
    number: int
    status: str
    version: str
    first_time: bool
    lines: list[ReviewLine]
    left: list[LeftProduct]
    totals: ReviewTotals
    people: list[PersonOut]
    phones_known: bool  # false: started before phones were known, so others than `phones` may hold counts
    phones: list[PhoneOut]  # open: those not finished, but for the one that asks; approved: those it was approved without
    not_counted: int
    closed_by_name: str | None  # who approved or cancelled it, and when: the approval's own answer is its record
    closed_at: datetime | None
    late: int  # of late_lines, those still to decide
    late_lines: list[LateLine]


class Decision(BaseModel):
    product_id: uuid.UUID
    decision: Literal["keep", "skip", "none", "gone"] | None
    counted: Decimal | None = None  # the number he saw; another now answers 409


class DecisionsIn(BaseModel):
    items: list[Decision] = Field(..., min_length=1, max_length=5000)


class LateDecisionIn(BaseModel):
    decision: Literal["added", "left"]
    entries: int = Field(..., ge=1)  # LateLine.entries as he saw it


class ApproveIn(BaseModel):
    version: str = Field(..., max_length=64)  # of the review he looked at
    device_id: uuid.UUID | None = None  # the phone he approves from
    without_phones: bool = False  # «هوافق من غير اللي عليه»: some phones haven't finished, or can't be known, and he knows


class HistoryEvent(BaseModel):
    at: datetime
    what: str  # typed, scanned, or the movement's type
    qty: Decimal
    who: str | None
    ref: str | None


class HistoryOut(BaseModel):
    events: list[HistoryEvent]
