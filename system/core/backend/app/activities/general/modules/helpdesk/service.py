"""Help Desk: what the rest of the shop is told of its services.

A service is written once, here. Whoever sells hears "service.saved" and keeps the item it is sold as (inventory); a
repair's price reads the priced ones (`priced`). None of them is imported here.
"""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.helpdesk.models import HelpdeskOffering
from app.framework import samples
from app.framework.events import notify
from app.framework.questions import ask
from app.platform.settings.countries import money, workspace_country
from app.platform.tenancy.context import bound_tenant_id


def price_of(row: HelpdeskOffering, currency: str) -> Decimal | None:
    """What it is sold at, or from, in the shop's own currency; None when it has no price to sell it at."""
    on_sale = row.is_active and row.price_kind != "quote" and row.starting_amount > 0 and row.currency == currency
    return row.starting_amount if on_sale else None


async def _currency(db: AsyncSession) -> str:
    return money.default_currency(await workspace_country(db))


async def told(db: AsyncSession, row: HelpdeskOffering, user, *, answered: bool = False, same_as: uuid.UUID | None = None) -> None:
    """In the transaction that changed the service. `answered`: a person said which item it is already, or that it is none."""
    await notify("service.saved", db, offering_id=row.id, name=row.name, name_en=row.name_en, price=price_of(row, await _currency(db)),
                 price_from=row.price_kind == "starting_at", user=user, answered=answered, same_as=same_as)


async def _priced_rows(db: AsyncSession) -> list[tuple[HelpdeskOffering, Decimal]]:
    currency = await _currency(db)
    rows = (await db.execute(select(HelpdeskOffering).where(HelpdeskOffering.tenant_id == bound_tenant_id(), HelpdeskOffering.is_active)
                             .order_by(HelpdeskOffering.created_at, HelpdeskOffering.id))).scalars()
    return [(row, price) for row in rows if (price := price_of(row, currency)) is not None]


async def priced(db: AsyncSession) -> list[dict]:
    """The services that have a price, as a repair's price window offers them."""
    from app.framework.loader import registry

    if (await registry.get_settings(db, "helpdesk"))["values"].get("service_catalog") is not True:
        return []
    return [{"id": row.id, "name": row.name, "name_en": row.name_en or None, "price": price, "price_from": row.price_kind == "starting_at"}
            for row, price in await _priced_rows(db)]


async def unsold(db: AsyncSession) -> list[dict]:
    """The services with a price that nothing sells yet, each with the items that may be it already, for a person to say. Not
    the sample ones: sold, they would stay with the shop when its samples go."""
    rows = await _priced_rows(db)
    made_up = await samples.among(db, [row.id for row, _ in rows])
    rows = [(row, price) for row, price in rows if str(row.id) not in made_up]
    known = await ask(db, "services.items", services=[(row.id, row.name, row.name_en) for row, _ in rows]) if rows else None
    return [{"id": row.id, "name": row.name, "name_en": row.name_en or None, "price": price, "price_from": row.price_kind == "starting_at",
             "alike": known[row.id]["alike"]} for row, price in rows if not known[row.id]["has"]] if known else []
