"""What «مين عمل إيه» answers (activity.py)."""
import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ValueOut(BaseModel):
    text: str
    money: bool = False
    bad: bool = Field(False, description="A shortage")


class ChangeOut(BaseModel):
    """What the list shows of a row: a value, or what it was and what it is."""
    name: str | None = None
    was: ValueOut | None = None
    now: ValueOut


class DetailOut(BaseModel):
    name: str
    was: ValueOut | None = None
    now: ValueOut | None = None
    hidden: bool = Field(False, description="It changed, and its value is private")


class OpenOut(BaseModel):
    to: str
    name: str


class ActionOut(BaseModel):
    id: uuid.UUID
    at: datetime
    who: str | None = Field(None, description="None: it isn't known who")
    role: str | None = None
    what: str
    change: ChangeOut | None = None
    branch: str | None = None
    details: list[DetailOut] = []
    old: bool = Field(False, description="Saved before old values were kept")
    reason: str | None = None
    open: OpenOut | None = None


class ActivityOut(BaseModel):
    items: list[ActionOut]
    total: int
    in_file: int  # how many of them its Excel file holds
    page: int
    page_size: int


class KindOut(BaseModel):
    id: str
    name: str


class NamedOut(BaseModel):
    id: uuid.UUID
    name: str


class FiltersOut(BaseModel):
    kinds: list[KindOut]
    look: list[str] = Field(description="What «محتاج مراجعة» lists, in words")
    people: list[NamedOut]
    branches: list[NamedOut]
