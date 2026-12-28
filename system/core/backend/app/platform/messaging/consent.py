"""A customer's consent to messages about their orders and devices (README.md)."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.messaging.models import MessageConsent
from app.platform.settings import countries
from app.platform.settings.countries.phone import wa_digits
from app.platform.tenancy.context import bound_tenant_id

# checkout: the customer, on the site. counter: asked while booking. team: changed later, by staff.
SOURCES = ("checkout", "counter", "team")
NO_NUMBER = "رقم العميل مش رقم كامل، فمش هينفع نسجّل رده."


class ConsentIn(BaseModel):
    agreed: bool


class ConsentOut(BaseModel):
    """The last answer for a phone. Nothing at all (null) means nobody asked, which is not a yes."""
    agreed: bool
    source: Literal["checkout", "counter", "team"]
    by: str | None
    at: str


def key(phone: str | None, country: str | None) -> str | None:
    """The one way a number is written here, however it was typed: "+201012345678". None for one WhatsApp can't open: a
    landline as it is dialled at home (no country code starts with its 0), or too few digits."""
    digits = wa_digits(phone, country)
    return f"+{digits}" if digits and not digits.startswith("0") and 8 <= len(digits) <= 15 else None


async def record(db: AsyncSession, phone: str | None, agreed: bool, *, source: str, on: tuple[str, uuid.UUID],
                 user=None) -> bool:
    """Write the customer's answer, in the caller's transaction. False when the phone can't be a whole
    number: there is nobody to message then."""
    number = key(phone, await countries.workspace_country(db))
    if number is None:
        return False
    db.add(MessageConsent(tenant_id=bound_tenant_id(), phone=number, agreed=agreed, source=source, record=on[0],
                          record_id=on[1], user_id=getattr(user, "id", None),
                          user_name=getattr(user, "full_name", None)))
    await db.flush()
    return True


async def renumber(db: AsyncSession, on: tuple[str, uuid.UUID], old: str | None, new: str | None) -> None:
    """The number on a record was written wrong: the answer its customer gave there goes to the right one, and the
    stranger whose number that was isn't taken to have agreed. In the caller's transaction."""
    country = await countries.workspace_country(db)
    was, now = key(old, country), key(new, country)
    if was is None or was == now:
        return
    given = (MessageConsent.tenant_id == bound_tenant_id(), MessageConsent.record == on[0], MessageConsent.record_id == on[1],
             MessageConsent.phone == was)
    await db.execute(update(MessageConsent).where(*given).values(phone=now) if now else delete(MessageConsent).where(*given))


async def of(db: AsyncSession, phones: list[str | None]) -> dict[str, dict]:
    """The last answer for each of `phones` that has one, by the phone as it was given."""
    country = await countries.workspace_country(db)
    numbers = {p: number for p in phones if p and (number := key(p, country))}
    if not numbers:
        return {}
    rows = (await db.execute(
        select(MessageConsent).distinct(MessageConsent.phone)
        .where(MessageConsent.tenant_id == bound_tenant_id(), MessageConsent.phone.in_(set(numbers.values())))
        .order_by(MessageConsent.phone, MessageConsent.created_at.desc(), MessageConsent.id)
    )).scalars().all()
    last = {r.phone: ConsentOut(agreed=r.agreed, source=r.source, by=r.user_name, at=r.created_at.isoformat()).model_dump()
            for r in rows}
    return {p: last[number] for p, number in numbers.items() if number in last}
