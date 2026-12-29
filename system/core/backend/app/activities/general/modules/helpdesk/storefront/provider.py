"""Helpdesk-owned explicit website opt-in for service offerings. No offering chosen by default.

The module owns its website allowlist in tenant StoreSetting, default empty. Names only:
no description, starting amount, currency, internal notes or work data is ever a website
field in this schema. Typed display fields need their own reviewed consent wording first,
the same path the inventory cards consent took.
"""
import json
from uuid import UUID
from sqlalchemy import select
from app.framework.storefront_collections import CollectionProvider
from app.framework.storefront_runtime import ProjectionInvalid, SourceContext, SourceUnavailable
from app.framework.storefront_values import money_display, money_value
from app.platform.tenancy.context import current_tenant_id
from app.platform.settings.models import StoreSetting
from app.activities.general.modules.helpdesk.models import HelpdeskOffering

SETTING_KEY = 'helpdesk_website_publication_v0'
SCHEMA = 'mizan.helpdesk-website-services.experimental.v0'
# v1 names the checked display fields: service description, and starting price
# (amount + currency, always together). v0 rows keep their exact 2-key shape.
SCHEMA_V1 = 'mizan.helpdesk-website-services.experimental.v1'
FIELD_KEYS = ('show_description', 'show_starting_price')


def publication_ids(raw):
    return service_policy(raw)['offerings']


def service_policy(raw, schema=None):
    if raw is None:
        return {'schema': schema or SCHEMA, 'offerings': (), 'show_description': False, 'show_starting_price': False}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website services selection.') from None
    if not isinstance(value, dict):
        raise SourceUnavailable('Invalid website services selection.')
    if value.get('schema') == SCHEMA:
        if set(value) != {'schema', 'offerings'}:
            raise SourceUnavailable('Invalid website services selection.')
        fields = {key: False for key in FIELD_KEYS}
    elif value.get('schema') == SCHEMA_V1:
        if set(value) != {'schema', 'offerings', *FIELD_KEYS}:
            raise SourceUnavailable('Invalid website services selection.')
        fields = {key: value[key] for key in FIELD_KEYS}
        if any(not isinstance(flag, bool) for flag in fields.values()):
            raise SourceUnavailable('Invalid website services field selection.')
    else:
        raise SourceUnavailable('Invalid website services selection.')
    ids = value['offerings']
    if not isinstance(ids, list) or len(ids) > 200 or any(not isinstance(x, str) for x in ids):
        raise SourceUnavailable('Invalid bounded website services selection.')
    try:
        parsed = tuple(UUID(x) for x in ids)
    except (ValueError, TypeError):
        raise SourceUnavailable('Invalid service record identity.') from None
    if len(set(parsed)) != len(parsed):
        raise SourceUnavailable('Duplicate website services selection.')
    return {'schema': value['schema'], 'offerings': parsed, **fields}


CONTRACT = {'schema': 'mizan.collection.experimental.v0', 'module': 'helpdesk', 'source': 'services',
            'key': 'item_key',
            'fields': {'name': {'type': 'text', 'semantic': 'plain_text', 'nullable': False, 'max_length': 200}},
            'max_items': 24}

CONTRACT_V1 = {'schema': 'mizan.collection.experimental.v0', 'module': 'helpdesk', 'source': 'services',
               'key': 'item_key',
               'fields': {'name': {'type': 'text', 'semantic': 'plain_text', 'nullable': False, 'max_length': 200},
                          'description': {'type': 'text', 'semantic': 'plain_text', 'nullable': True, 'max_length': 200},
                          'starting_price': {'type': 'text', 'semantic': 'plain_text', 'nullable': True, 'max_length': 40},
                          'price_kind': {'type': 'text', 'semantic': 'plain_text', 'nullable': True, 'max_length': 16}},
               'max_items': 24}


def shown_kind(kind, amount):
    """How a price is said: from `amount`, exactly `amount`, or `quote`. A price nobody typed isn't "from 0"."""
    return 'quote' if kind == 'starting_at' and not amount else kind


def price_text(amount, currency, language):
    """A starting price the way the page writes money (storefront_values.money_display): "50 ج.م"
    on an Arabic page, "1,500 EGP" on an English one. An amount or currency outside the reviewed
    money bound keeps the plain text rather than failing the page."""
    plain = f'{amount} {currency.upper()}'
    try:
        return money_display(money_value(amount, currency.upper()), language)
    except ProjectionInvalid:
        return plain


async def offered(db, context: SourceContext):
    """What the owner agreed to show: the chosen services and which of their fields."""
    if current_tenant_id.get() != context.tenant_id or 'helpdesk' not in context.active_modules:
        raise SourceUnavailable('Helpdesk website source unavailable.')
    return service_policy(await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY)))


def helpdesk_providers(db):
    from .prices import price_provider  # it reads this file's consent

    async def read(context: SourceContext, limit: int, only=None):
        policy = await offered(db, context)
        selected = policy['offerings']
        if only is not None:
            selected = [i for i in selected if str(i) in only]
        if not selected:
            return []
        # Under v0 wording only the name column is ever selected. Description and
        # starting amount/currency are selected only on a recorded v1 row whose
        # explicit field flags are set.
        columns = [HelpdeskOffering.id, HelpdeskOffering.name, HelpdeskOffering.name_en]
        if policy['show_description']:
            columns += [HelpdeskOffering.description, HelpdeskOffering.description_en]
        if policy['show_starting_price']:
            columns += [HelpdeskOffering.starting_amount, HelpdeskOffering.currency, HelpdeskOffering.price_kind]
        rows = (await db.execute(
            select(*columns)
            .where(HelpdeskOffering.tenant_id == context.tenant_id,
                   HelpdeskOffering.id.in_(selected),
                   HelpdeskOffering.is_active.is_(True))
            .order_by(HelpdeskOffering.id).limit(limit))).all()
        result = []
        for row in rows:
            key, name, name_en = row[0], row[1], row[2]
            # The contract carries one name field; a bilingual site gets the name in the
            # page's own language, and an offering with no English name keeps its own.
            if context.language == 'en' and isinstance(name_en, str) and name_en.strip():
                name = name_en
            if not isinstance(name, str) or not name.strip() or len(name) > 200:
                raise SourceUnavailable('Selected service text exceeds reviewed bound.')
            item = {'item_key': str(key), 'name': name, 'description': None, 'starting_price': None, 'price_kind': None}
            pos = 3
            if policy['show_description']:
                description, description_en = row[pos], row[pos + 1]; pos += 2
                # The page's own language, like the name (E1-06); no English shows the Arabic.
                if context.language == 'en' and isinstance(description_en, str) and description_en.strip():
                    description = description_en
                if description is not None and (not isinstance(description, str) or len(description) > 200):
                    raise SourceUnavailable('Selected service description exceeds reviewed bound.')
                item['description'] = description
            if policy['show_starting_price']:
                amount, currency, kind = row[pos:pos + 3]
                if amount is None or not isinstance(currency, str) or len(currency) != 3 or not currency.isalpha():
                    raise SourceUnavailable('Selected service price exceeds reviewed bound.')
                item['price_kind'] = kind = shown_kind(kind, amount)
                if kind == 'fixed' and not amount:
                    item['starting_price'] = 'Free' if context.language == 'en' else 'مجانًا'
                elif kind != 'quote':
                    item['starting_price'] = price_text(amount, currency, context.language)
            result.append(item)
        return result

    async def pick(context: SourceContext, keys):
        return await read(context, len(keys), frozenset(keys))
    return (CollectionProvider(CONTRACT_V1, read, pick=pick), price_provider(db))
