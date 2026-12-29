"""The restaurant: what its routes accept and return."""
import uuid
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.activities.general.modules.inventory.schemas.product import PRICE_MAX

_TRIM = {"str_strip_whitespace": True}
Price = Annotated[Decimal, Field(ge=0, le=PRICE_MAX, max_digits=12, decimal_places=2)]
Name = Annotated[str, Field(min_length=1, max_length=64)]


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
    """The whole dish as its page shows it. With sizes, its price is the lowest one's."""
    model_config = _TRIM
    name: str = Field(min_length=1, max_length=256)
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
    sections: list[SectionOut]
    dishes: list[DishOut]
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
