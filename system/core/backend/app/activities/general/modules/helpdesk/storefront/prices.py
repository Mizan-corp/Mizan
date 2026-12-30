"""The shop's services with their prices, for a page built from sections (ADR-021): the ones the owner put on the site,
in the order they stand there. Read under the same consent as the services block (`provider.py`)."""
from sqlalchemy import select

from app.activities.general.modules.helpdesk.models import HelpdeskOffering
from app.framework.storefront_collections import CollectionProvider
from app.framework.storefront_values import money_value

from .left_out import left_out
from .provider import offered, shown_kind

CONTRACT = {"schema": "mizan.collection.experimental.v0", "module": "helpdesk", "source": "service_prices", "key": "item_key",
            "fields": {"name": {"type": "text", "semantic": "plain_text", "nullable": False, "max_length": 200},
                       "icon": {"type": "text", "semantic": "plain_text", "nullable": True, "max_length": 40},
                       "price_kind": {"type": "text", "semantic": "plain_text", "nullable": True, "max_length": 16},
                       "price": {"type": "money", "semantic": "display_money", "nullable": True}},
            "max_items": 24}


def price_provider(db) -> CollectionProvider:
    async def read(context, limit, only=None):
        policy = await offered(db, context)
        ids = [i for i in policy["offerings"] if only is None or str(i) in only]
        if not ids:
            return []
        rows = {r.id: r for r in (await db.execute(
            select(HelpdeskOffering).where(HelpdeskOffering.tenant_id == context.tenant_id, HelpdeskOffering.id.in_(ids),
                                           HelpdeskOffering.is_active.is_(True)))).scalars()}
        return [_drawn(rows[i], policy, context) for i in ids if i in rows][:limit]

    async def pick(context, keys):
        return await read(context, len(keys), frozenset(keys))

    return CollectionProvider(CONTRACT, read, pick=pick, says={"name": {"ar": "الخدمات", "en": "Services"},
                                                              "first": {"ar": "كل الخدمات", "en": "Every service"}}, left_out=left_out(db))


def _drawn(row, policy, context) -> dict:
    """`price_kind` says how the price reads (`provider.shown_kind`); None when the owner keeps prices off the site."""
    name = (row.name_en or "").strip() if context.language == "en" else ""
    kind = shown_kind(row.price_kind, row.starting_amount) if policy["show_starting_price"] else None
    return {"item_key": str(row.id), "name": (name or row.name)[:200], "icon": row.icon or None, "price_kind": kind,
            "price": money_value(row.starting_amount, row.currency) if kind in ("starting_at", "fixed") else None}
