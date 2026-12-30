"""What the printing station's routes take and answer."""
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

Width = Literal["80mm", "58mm"]
PlaceIds = Annotated[list[Annotated[str, Field(max_length=80)]], Field(min_length=1, max_length=20)]


class PlaceOut(BaseModel):
    branch_id: uuid.UUID
    branch: str
    id: str
    name: str
    on: bool  # a device prints it now
    device: uuid.UUID | None  # which one, to know one's own
    works: bool  # somebody saw its test paper come out


class PlacesOut(BaseModel):
    places: list[PlaceOut]
    width: Width


class At(BaseModel):
    branch_id: uuid.UUID
    places: PlaceIds


class Printed(BaseModel):
    id: uuid.UUID
    times: int


class TurnIn(At):
    device: uuid.UUID  # kept in the browser
    page: uuid.UUID  # new each time the page is opened
    start: bool = False  # the page's first question
    take: bool = False  # «اطبع من هنا»
    printed: list[Printed] = Field(default=[], max_length=50)
    width: Width | None = None


class PaperOut(BaseModel):
    id: uuid.UUID
    times: int
    title: str
    place: str
    test: bool
    html: str


class TurnOut(BaseModel):
    paper: PaperOut | None
    waiting: int  # with this one
    old: int  # waited too long to print without asking
    old_since: datetime | None  # the first of them
    elsewhere: list[str]  # places another device prints


class LeaveIn(BaseModel):
    page: uuid.UUID


class TryIn(At):
    lang: Literal["ar", "en"] = "ar"


class WorksIn(At):
    works: bool


class OldIn(At):
    print: bool


class LastPaper(BaseModel):
    id: uuid.UUID
    title: str
    place: str
    printed_at: datetime
    times: int


class LatePaper(BaseModel):
    id: uuid.UUID
    title: str
    place: str
    sent_at: datetime
    station: Literal["on", "off", "none"]  # none: no device ever printed there


class LateOut(BaseModel):
    papers: list[LatePaper]
    coming: bool  # others may still be late: ask again
    watch: bool  # somebody else's may be told to this user later, so ask now and then


class KnownIn(BaseModel):
    papers: list[uuid.UUID] = Field(min_length=1, max_length=50)
