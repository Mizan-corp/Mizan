"""Messaging: what the API takes and answers."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.platform.messaging.consent import ConsentOut


class MessageText(BaseModel):
    id: str  # framework/messages.py: Message.id
    name: str
    name_en: str
    text: str
    text_en: str


class ReadyMessages(BaseModel):
    """The messages ready to send about a record. `whatsapp`: the digits of the customer's number for
    wa.me, or null when it can't be one, or the record is a sample (`sample`); `lang`: the language they wrote in, null when they wrote no
    letters; `consent`: what they answered to being messaged, null when nobody asked."""
    whatsapp: str | None
    sample: bool = False
    lang: Literal["ar", "en"] | None
    suggested: str | None
    items: list[MessageText]
    consent: ConsentOut | None


class WaitingMessage(BaseModel):
    """A message waiting for one tap, written from its record as it is now."""
    id: uuid.UUID
    record: str
    record_id: uuid.UUID
    message: str
    name: str
    name_en: str
    text: str
    text_en: str
    whatsapp: str
    lang: Literal["ar", "en"] | None
    customer: str
    ref: str
    link: str
    since: datetime


class WaitingOut(BaseModel):
    items: list[WaitingMessage]


class WaitingCount(BaseModel):
    n: int


class OpenedIn(BaseModel):
    """The message someone opened in WhatsApp, and in which language."""
    record: str = Field(max_length=32)
    record_id: uuid.UUID
    message: str = Field(max_length=64)
    lang: Literal["ar", "en"]


class Said(BaseModel):
    ar: str
    en: str


class SwitchOut(BaseModel):
    id: str
    record: str
    group: str
    group_en: str
    name: str
    name_en: str
    on: bool
    says: Said  # with made-up values of a customer and their order or device


class SwitchesOut(BaseModel):
    items: list[SwitchOut]


class SwitchIn(BaseModel):
    on: bool
