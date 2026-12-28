"""Explicit trusted module registrations. Never imports a path from client metadata."""
from app.framework.storefront_runtime import ProviderRegistry
from app.framework.storefront_collections import CollectionRuntime
from app.platform.core.storefront.provider import core_provider
from app.activities.general.modules.inventory.storefront.provider import inventory_providers
from app.activities.general.modules.helpdesk.storefront.provider import helpdesk_providers
from .provider import site_provider
from .collections import navigation_labels_provider

def scalar_registry(db):return ProviderRegistry((site_provider(db),core_provider(db)))
def collection_registry(db,link_products=False):return CollectionRuntime((navigation_labels_provider(db),*inventory_providers(db),*helpdesk_providers(db)),item_links=product_links(db,link_products))


def product_links(db, link_products=False):
    """Consented product ids -> public address segments (/product/<slug>) for the cards a
    category repeat lays out. Only when the workspace publishes its product page, so a card
    never links into a 404; the same rule and reader as card sections (card_runtime).
    Explicit trusted registration, never client metadata. `link_products`: for sections (ADR-021),
    which link the products an owner chose too, by their whole address; today's repeats over them
    carry no links and stay so."""
    async def links(context, module, source, keys):
        if module == 'inventory' and source in ('shop_categories', 'category_photos') and keys:
            addresses = await category_addresses(db)(context)
            return {k: addresses.path(k) for k in keys}
        linked = {'category_products'} | ({'products', 'shop_products', 'category_rows'} if link_products else set())
        if module != 'inventory' or source not in linked or not keys:
            return {}
        from .card_runtime import product_page_published
        if not await product_page_published(db, context):
            return {}
        from app.activities.general.modules.inventory.storefront import cards as inventory_cards
        slugs = await inventory_cards._public_slugs(db, context, list(keys))
        return {k: f'/product/{slug}' for k, slug in slugs.items()} if link_products else slugs
    return links
def item_resolver(db):
    from .item_bindings import ScopedItems
    return ScopedItems(db)

def route_probe(db):
    """Approval dry-run probe sampler for route-parameterized sources.

    (context, kind, module, source) -> real record identities the approval
    re-resolves the published tree against. kind 'p' is the URL item segment
    (v2 route item bindings), 'c' the URL category segment (v2 category
    card-repeat). An empty list means nothing is currently exposable: the
    visitor render is then empty/hidden by design and the probe is skipped.
    Explicit trusted registrations, never client metadata."""
    from app.activities.general.modules.inventory.storefront import cards as inventory_cards
    async def sample(context, kind, module, source):
        if kind == 'p' and (module, source) == ('inventory', 'products'):
            return await inventory_cards.probe_route_items(db, context)
        if kind == 'c' and (module, source) == ('inventory', 'category_products'):
            return await inventory_cards.probe_route_categories(db, context)
        return []
    return sample

def route_item_by_slug(db):
    """Public product address (/product/<slug>) -> the same consented record
    identity the /p/<id> route takes. Explicit trusted registration, never
    client metadata."""
    from app.activities.general.modules.inventory.storefront import cards as inventory_cards
    async def resolve(context, slug):
        return await inventory_cards.resolve_route_item_slug(db, context, slug)
    return resolve


def public_slug_for_item(db):
    """Consented record id -> its public product address segment (/product/<slug>).
    Explicit trusted registration, never client metadata."""
    from app.activities.general.modules.inventory.storefront import cards as inventory_cards
    async def resolve(context, item_key):
        return await inventory_cards.public_slug_for_item(db, context, item_key)
    return resolve


def moved_product_slug(db):
    """An address a consented product used to answer on -> the address it answers on
    now (/product/<old> -> /product/<new>). Explicit trusted registration, never client
    metadata."""
    from app.activities.general.modules.inventory.storefront import cards as inventory_cards
    async def resolve(context, slug):
        return await inventory_cards.moved_route_item_slug(db, context, slug)
    return resolve


def hidden_product_category(db):
    """A product address that answers nothing -> the published category its product is
    filed under, for the not-available notice's way on. Explicit trusted registration,
    never client metadata."""
    from app.activities.general.modules.inventory.storefront import cards as inventory_cards
    async def resolve(context, slug):
        if 'inventory' not in context.active_modules:
            return None
        return await inventory_cards.hidden_route_item_category(db, context, slug)
    return resolve


def public_segment(value: str) -> str:
    """An address segment as records answer on it: lowercase words with one dash between them."""
    from app.activities.general.modules.inventory.storefront.cards import _public_slug_key
    return _public_slug_key(value)


def category_addresses(db):
    """The published categories' public addresses (/category/<segment>), both ways, with those they
    answered on before (inventory cards.category_addresses). Explicit trusted registration."""
    from app.activities.general.modules.inventory.storefront import cards as inventory_cards

    async def read(context):
        return await inventory_cards.category_addresses(db, context)
    return read


def route_availability(db):
    """Visitor-notice gate for dynamic template routes (/site/.../{p|c}/<id>).

    (context, kind, route_item) -> bool: may the URL-selected record drive the
    template render? Goes through the same consent-checked readers as the
    render itself, so the answer can never diverge from what the page would
    show. False is one answer for nonexistent, unconsented, revoked and
    unpublished records alike; the router turns it into a single generic
    visitor notice. Explicit trusted registrations, never client metadata."""
    from app.activities.general.modules.inventory.storefront import cards as inventory_cards
    async def check(context, kind, route_item):
        if kind == 'p':
            return await inventory_cards.read_route_item(db, context, route_item, ('name',)) is not None
        if kind == 'c':
            return await inventory_cards.route_category_available(db, context, route_item)
        return False
    return check
