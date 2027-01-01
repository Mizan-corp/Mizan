"""Guides: request and response schemas. Routes accept and return these, never models."""
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Title = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
MAX_BODY = 100_000  # as sent, markup included; service.py limits what a visitor reads

Missing = Literal["title", "body", "record"]
Filter = Literal["all", "published", "drafts"]


class RecordRef(BaseModel):
    source: str = Field(max_length=64)
    id: str = Field(max_length=64)


class GuideIn(BaseModel):
    """The whole guide as the form holds it."""
    title: Title = ""
    title_en: Title = ""
    body: str = Field(default="", max_length=MAX_BODY)
    body_en: str = Field(default="", max_length=MAX_BODY)
    photo_url: str | None = Field(default=None, max_length=2048)
    record: RecordRef | None = None
    # True: put it on the website (or keep it there). False: a draft.
    published: bool = False
    # The version the form was opened with. Another one there now: someone saved since, and this save is refused.
    version: int | None = None


class PreviewIn(BaseModel):
    """The form as it stands, to see it as a visitor would."""
    language: Literal["ar", "en"]
    title: str = Field(default="", max_length=120)
    title_en: str = Field(default="", max_length=120)
    body: str = Field(default="", max_length=MAX_BODY)
    body_en: str = Field(default="", max_length=MAX_BODY)
    photo_url: str | None = Field(default=None, max_length=2048)
    record: RecordRef | None = None
    published_at: datetime | None = None  # when it went on the website; not there yet: the page says today
    id: uuid.UUID | None = None  # the saved guide's, so it isn't offered under itself


class PreviewOut(BaseModel):
    html: str


class RecordOut(RecordRef):
    kind: str
    name: str
    name_en: str
    price: str | None = None
    price_en: str | None = None
    photo: str | None = None
    on_site: bool


class GuideCard(BaseModel):
    id: uuid.UUID
    title: str
    title_en: str
    photo_url: str | None
    published: bool
    changed_at: datetime
    record: RecordOut | None


class GuideOut(GuideCard):
    version: int
    body: str
    body_en: str
    published_at: datetime | None
    address: str | None  # its page on the website, while it is there


class SourceOut(BaseModel):
    id: str
    kind: str
    name: str
    name_en: str


class Counts(BaseModel):
    all: int
    published: int
    drafts: int


class SiteOut(BaseModel):
    """What the form needs to know of the website: its languages, the main one first, and what it shows that a
    guide can lead to (nothing when the shop has none)."""
    languages: list[Literal["ar", "en"]]
    services_have_button: bool  # false on a live website with no request form, WhatsApp or phone
    sources: list[SourceOut]


class GuidesOut(BaseModel):
    items: list[GuideCard]
    counts: Counts
    address: str | None  # the page of them all, once one is published


class RecordsOut(BaseModel):
    items: list[RecordOut]


class PhotoOut(BaseModel):
    url: str
