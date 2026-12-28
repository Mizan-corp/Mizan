"""Who carries a message to the customer. One today: a person, with one tap.

A provider that sends by itself is one more class here and a choice in `provider_of`; the queue, the
texts, the consent and the switches stay as they are. It leaves its messages `queued` in `take`, which
runs in the shop's own transaction, and sends them after the commit.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.messages import Message, Ready


@dataclass(frozen=True)
class Outcome:
    """What became of a message: its status (models.STATUSES), and what the provider says of it."""
    status: str
    reason: str | None = None
    ref: str | None = None  # the provider's own id for it
    cost: Decimal | None = None
    currency: str | None = None
    next_try_at: datetime | None = None


class Provider(Protocol):
    id: str
    # Whether the customer must have agreed. Without it, only a customer who said no is left alone.
    needs_yes: bool

    async def take(self, db: AsyncSession, message: Message, ready: Ready) -> Outcome: ...


class OneTap:
    """A person of the team opens WhatsApp with the text written and sends it from the shop's own phone.
    It costs nothing, and nobody tells us whether it arrived."""
    id = "one_tap"
    needs_yes = False

    async def take(self, db: AsyncSession, message: Message, ready: Ready) -> Outcome:
        return Outcome("waiting")


ONE_TAP = OneTap()


async def provider_of(db: AsyncSession) -> Provider:
    """The bound workspace's provider."""
    return ONE_TAP
