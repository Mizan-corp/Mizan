"""Inventory-owned optional website card fields, independent of name-only selection."""
import json
from dataclasses import dataclass
from uuid import UUID
from sqlalchemy import select
from app.framework import rich_text
from app.framework.storefront_runtime import SourceUnavailable
from app.framework.storefront_values import media_value, price_value, product_name_for_language
from app.platform.settings.models import StoreSetting
from app.platform.tenancy.context import current_tenant_id
from app.framework.files import WorkspaceFile
from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.services.address_key import address_key, split_key, without_marks
from app.activities.general.modules.inventory.storefront.medicines import on_site, only_controlled, prescription_only

SETTING_KEY = 'inventory_website_cards_v0'
SCHEMA = 'mizan.inventory-website-cards.experimental.v0'
# v1: identical shape, written only after the owner re-consents under wording
# that covers product LISTS/repeats as well as cards.
SCHEMA_V1 = 'mizan.inventory-website-cards.experimental.v1'
# v2: identical shape, written only after the owner re-consents under wording
# that ALSO covers individually bound elements (per-property scalar binding),
# in addition to cards and repeating lists (consent-scope change
# docs/studio-consent-scope-v2.md). v1 rows never unlock scalar fields.
SCHEMA_V2 = 'mizan.inventory-website-cards.experimental.v2'
# v3 wording is the first that names PUBLIC pages (per-page publish approval),
# not only signed-in previews. Older recorded versions keep their recorded
# preview scope: valid for previews, never authority for public reads.
SCHEMA_V3 = 'mizan.inventory-website-cards.experimental.v3'
# v4 wording is the first that names category membership linkage (a category
# page reveals which consented products belong to a published category) and
# URL-selected current-record retrieval (one template renders the product
# whose id is in the URL), and the first that may carry the description
# display field (consent-scope change docs/studio-consent-scope-v4.md). v4
# rows add one payload key: show_description. Older rows keep their exact
# five-key shape and never unlock linkage or description.
SCHEMA_V4 = 'mizan.inventory-website-cards.experimental.v4'
# v5 (ADR-020 P2-D2) keeps the v4 payload and widens the wording: the name with its brand and specs,
# all its photos when photos are on, and the shop's own previous price when prices are on. A v4 row
# keeps rendering exactly as before; brand, specs, extra photos and the previous price are read only
# under v5.
SCHEMA_V5 = 'mizan.inventory-website-cards.experimental.v5'
# The wordings that name category linkage and URL-selected records (v4 onward).
LINKED = (SCHEMA_V4, SCHEMA_V5)
_DESCRIPTION_MAX = 2000


def card_policy(raw, *, schema=SCHEMA):
    if raw is None:
        # The empty policy carries every field the settings panel reads, availability included:
        # the panel refuses a response that is missing one, and a workspace that has never saved a
        # policy is exactly the case where it used to get an incomplete one - so the panel showed
        # "Card policy response unverified", every box off, and no way to save (no edit token).
        return {'products': (), 'show_price': False, 'show_image': False, 'show_description': False,
                'show_availability': False, 'currency': None}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    expected = {'schema', 'products', 'show_price', 'show_image', 'currency'} | ({'show_description'} if schema in LINKED else set())
    # Availability is an optional v4 key: a writer that records it stays readable,
    # and any key this reader does not know still refuses the policy outright.
    optional = {'show_availability'} if schema in LINKED else set()
    if not isinstance(value, dict) or set(value) - optional != expected or value['schema'] != schema:
        raise SourceUnavailable('Exact website card policy required.')
    if type(value['show_price']) is not bool or type(value['show_image']) is not bool:
        raise SourceUnavailable('Explicit field choices required.')
    if schema in LINKED and type(value['show_description']) is not bool:
        raise SourceUnavailable('Explicit field choices required.')
    if schema in LINKED and 'show_availability' in value and type(value['show_availability']) is not bool:
        raise SourceUnavailable('Explicit field choices required.')
    ids = value['products']
    if not isinstance(ids, list) or len(ids) > 200 or any(not isinstance(x, str) for x in ids):
        raise SourceUnavailable('Bounded website product selection required.')
    try:
        parsed = tuple(UUID(x) for x in ids)
    except (ValueError, TypeError):
        raise SourceUnavailable('Invalid website product identity.') from None
    if len(set(parsed)) != len(parsed):
        raise SourceUnavailable('Duplicate product selection.')
    from app.framework.storefront_values import CURRENCIES
    currency = value['currency']
    if value['show_price']:
        if not isinstance(currency, str) or currency not in CURRENCIES:
            raise SourceUnavailable('Explicit supported website display currency required.')
    elif currency is not None:
        raise SourceUnavailable('No implicit unused currency.')
    # Older wordings never named description: it reads as refused there.
    show_description = bool(value.get('show_description')) if schema in LINKED else False
    # Availability is its own opt-in: an older policy that never named it reads as refused.
    show_availability = bool(value.get('show_availability')) if schema in LINKED else False
    return {'products': parsed, 'show_price': value['show_price'], 'show_image': value['show_image'], 'show_description': show_description, 'show_availability': show_availability, 'currency': currency}


def stale_selections(chosen, available):
    """Stored selections the writer would refuse because the catalogue no longer offers them.

    The owner still has to see them: the panel can only clear a selection it can show.
    """
    return [str(x) for x in chosen if str(x) not in available]


def stored_policy(raw):
    """Read path for the settings UI: accept either consent version.

    v0 rows stay valid for cards; v1 rows are the list-aware re-consent.
    """
    if raw is None:
        return card_policy(None)
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    schema = value.get('schema') if isinstance(value, dict) else None
    if schema not in (SCHEMA, SCHEMA_V1, SCHEMA_V2, SCHEMA_V3, SCHEMA_V4, SCHEMA_V5):
        raise SourceUnavailable('Exact website card policy required.')
    return card_policy(raw, schema=schema)


async def display_consent(db, context):
    """Field-level consent for product LISTS/repeats: requires a v1+ policy.

    A v0 (cards-worded) policy is NOT read as list consent: owners saved it
    under text that named cards only.
    """
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    # v1/v2 were recorded under previews-only wording; public reads of
    # list fields require the v3 wording that names public pages.
    accepted = (SCHEMA_V1, SCHEMA_V2, SCHEMA_V3, SCHEMA_V4, SCHEMA_V5) if context.audience != 'public' else (SCHEMA_V3, SCHEMA_V4, SCHEMA_V5)
    if not isinstance(value, dict) or value.get('schema') not in accepted:
        return None
    return card_policy(raw, schema=value['schema'])


async def _catalogue_products(db, context):
    """The catalogue selection is the one product gate for the whole site.

    A product the owner put in the site catalogue selection may appear; the card
    policy decides presentation only (price, image, description, currency), never
    a second allowlist that silently drops a product the owner already selected.
    """
    from app.activities.general.modules.inventory.storefront import provider as _provider
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == _provider.SETTING_KEY))
    return _provider.publication_ids(raw)['products']


async def element_consent(db, context):
    """Field-level consent for INDIVIDUALLY BOUND elements: requires the v2 policy.

    v0 (cards-worded) and v1 (cards+lists-worded) policies are NOT read as
    scalar element consent: owners saved them under text that never named
    individually bound elements. Only a v2+ re-consent unlocks scalar reads.
    Public scope for those elements still follows the card/public rules.
    """
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    # v2 was recorded under previews-only wording; public reads of bound
    # element fields require the v3 wording that names public pages.
    accepted = (SCHEMA_V2, SCHEMA_V3, SCHEMA_V4, SCHEMA_V5) if context.audience != 'public' else (SCHEMA_V3, SCHEMA_V4, SCHEMA_V5)
    if not isinstance(value, dict) or value.get('schema') not in accepted:
        return None
    return card_policy(raw, schema=value['schema'])


async def read_cards(db, context, limit, products=None, link_page=False):
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules or type(limit) is not int or not 1 <= limit <= 6:
        raise SourceUnavailable('Website card source unavailable.')
    raw = await db.scalar(select(StoreSetting.value).where(StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    if context.audience == 'public':
        # Public reads (visitor route and the publish-approval dry run, which
        # simulates exactly that audience) require the v3 wording: v0/v1/v2
        # were recorded under text that promised signed-in previews only, so
        # they can never be the authority for exposing fields publicly.
        try:
            recorded = json.loads(raw).get('schema') if raw is not None else None
        except (TypeError, ValueError):
            raise SourceUnavailable('Invalid website card policy.') from None
        # v3 first named public pages; v4 keeps that wording and adds category
        # linkage, URL-selected detail and the optional description field, so
        # both are authority for public reads (docs/studio-consent-scope-v4.md).
        if recorded not in (SCHEMA_V3, SCHEMA_V4, SCHEMA_V5):
            raise SourceUnavailable('Public product display requires the current website display consent.')
    # Cards were covered by every consent wording (v0 cards, v1 +lists, v2
    # +bound elements), so the render path accepts any recorded version via the
    # same multi-version read the settings UI uses. Parsing with the v0 default
    # here refused every row saved by the current (v2-stamping) writer.
    policy = stored_policy(raw)
    catalogue=await _catalogue_products(db, context)
    selected=catalogue
    if products is not None:
        try:
            if not isinstance(products,list) or len(products)>6 or any(not isinstance(x,str) or str(UUID(x))!=x for x in products) or len(set(products))!=len(products):
                raise SourceUnavailable('Exact bounded section product selection required.')
            selected=tuple(UUID(x) for x in products)
        except (ValueError,TypeError):
            raise SourceUnavailable('Invalid section product identity.') from None
        # Revoked products drop out of the rendered rows; still-consented
        # selections and the rest of the page keep rendering. An empty
        # remainder hides the card row downstream (project_cards zero rows).
        selected=tuple(x for x in selected if x in catalogue)
    if not selected:
        return []
    # Do not even select optional fields before explicit field-level opt-in.
    columns = [Product.id, Product.name, Product.name_en]
    if policy['show_price']:
        columns.append(Product.retail_price)
    if policy['show_image']:
        columns.append(Product.image_url)
    rows = (await db.execute(select(*columns).where(Product.tenant_id == context.tenant_id, on_site(), Product.id.in_(selected)).order_by(Product.id).limit(limit if products is None else len(selected)))).all()
    if products is not None:
        # Picked products show in the order they were picked: the order the Simple Studio's
        # gallery previewed them in (owner trial round 6), not their ids' order.
        rank = {x: i for i, x in enumerate(selected)}
        rows = sorted(rows, key=lambda r: rank[r[0]])[:limit]
    out = await _row_cards(db, context, rows, policy)
    return await _with_public_slugs(db, context, out) if link_page else out


async def _row_cards(db, context, rows, policy):
    """Provider rows -> the bounded card fields the projection renders.

    Optional columns are read only after their field-level opt-in, which is why the
    selection order in every reader above has to match the pop order here.
    """
    out = []
    for row in rows:
        product_id, name, name_en, *optional = row
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            raise SourceUnavailable('Invalid bounded website product name.')
        name = product_name_for_language(name, name_en, context.language)
        price = price_value(optional.pop(0), policy['currency']) if policy['show_price'] else None
        image = None
        if policy['show_image']:
            url = optional.pop(0)
            if url:
                record = await db.scalar(select(WorkspaceFile.id).where(WorkspaceFile.tenant_id == context.tenant_id, WorkspaceFile.kind == 'product_image', WorkspaceFile.owner_id == str(product_id), WorkspaceFile.url == url, WorkspaceFile.content_type.in_(['image/png', 'image/jpeg', 'image/gif', 'image/webp'])))
                if record is None:
                    raise SourceUnavailable('Product image provenance unavailable.')
                image = media_value(url, name, context.tenant_id)
        out.append({'item_key': str(product_id), 'name': name, 'price': price, 'image': image})
    return out


# Listing mode page sizes. The allowlist is the server's, not the studio's: a stored
# plan asking for anything else is refused here rather than laid out.
LIST_PER_PAGE = (6, 12, 24)


def _public_consent_recorded(raw, context):
    """Public reads need the wording that named public pages (v3), or v4 after it."""
    if context.audience != 'public':
        return
    try:
        recorded = json.loads(raw).get('schema') if raw is not None else None
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in (SCHEMA_V3, SCHEMA_V4, SCHEMA_V5):
        raise SourceUnavailable('Public product display requires the current website display consent.')


def listing_page_bounds(total: int, per_page: int, page) -> tuple[int, int]:
    """The page a request gets, and how many pages there are.

    One page is the floor: a catalogue with nothing in it is page 1 of 1, not zero
    pages of zero. A number past the end answers the last page, and anything that is
    not a positive integer answers page one, so a visitor URL can never fail here.
    """
    pages = max(1, -(-max(0, total) // per_page))
    number = page if type(page) is int and page > 0 else 1
    return min(number, pages), pages


async def read_catalogue_page(db, context, per_page, page=None, link_page=False, query=None):
    """One page of the whole consented catalogue, for a listing-mode card column.

    A listing is not a pinned selection: the catalogue selection stays the single
    product gate, so a product the owner adds to it later appears without a new page
    approval. Returns (rows, page_number, page_count). A page number past the end
    answers the last page, and a catalogue with nothing in it answers page 1 of 1 with
    no rows, so a visitor URL can never fail on its own shape or on an empty shop.
    `query`: only products whose Arabic or English name holds it (case-insensitive; the
    header search, ADR-020).
    """
    if (current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules
            or type(per_page) is not int or per_page not in LIST_PER_PAGE):
        raise SourceUnavailable('Website catalogue listing source unavailable.')
    raw = await db.scalar(select(StoreSetting.value).where(StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    _public_consent_recorded(raw, context)
    policy = stored_policy(raw)
    catalogue = await _catalogue_products(db, context)
    if not catalogue:
        return [], 1, 1
    # Do not even select optional fields before explicit field-level opt-in.
    columns = [Product.id, Product.name, Product.name_en]
    if policy['show_price']:
        columns.append(Product.retail_price)
    if policy['show_image']:
        columns.append(Product.image_url)
    from sqlalchemy import func, or_
    where = [Product.tenant_id == context.tenant_id, on_site(), Product.id.in_(catalogue)]
    if isinstance(query, str) and query.strip():
        needle = '%' + query.strip()[:80].replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        where.append(or_(Product.name.ilike(needle, escape='\\'), Product.name_en.ilike(needle, escape='\\')))
    total = await db.scalar(select(func.count()).select_from(Product).where(*where))
    total = int(total or 0)
    number, pages = listing_page_bounds(total, per_page, page)
    if total == 0:
        return [], number, pages
    rows = (await db.execute(select(*columns).where(*where)
                             .order_by(Product.id).limit(per_page).offset((number - 1) * per_page))).all()
    out = await _row_cards(db, context, rows, policy)
    if link_page:
        out = await _with_public_slugs(db, context, out)
    return out, number, pages


async def read_category_products(db, context, category_id, limit):
    """Consented products belonging to one published category (v4 linkage consent).

    Category membership was first named by the v4 wording, so a recorded v4
    policy is required for previews AND public reads alike. The category must
    be in the workspace's publication allowlist; only consented, active
    products in it are returned (revoked products drop out, user-approved
    2026-11-24 semantics). Returns the same row shape as read_cards.
    """
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules or type(limit) is not int or not 1 <= limit <= 24:
        raise SourceUnavailable('Website category source unavailable.')
    if not isinstance(category_id, str) or len(category_id) > 64:
        raise SourceUnavailable('Invalid website category identity.')
    try:
        category_uuid = UUID(category_id)
    except (ValueError, TypeError):
        raise SourceUnavailable('Invalid website category identity.') from None
    if str(category_uuid) != category_id:
        raise SourceUnavailable('Invalid website category identity.')
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    if raw is None:
        return []
    try:
        recorded = json.loads(raw).get('schema')
    except (TypeError, ValueError, AttributeError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in LINKED:
        # Linkage is named only by the v4 wording; older consents never
        # authorized revealing category membership, for any audience.
        return []
    policy = card_policy(raw, schema=recorded)
    # Lazy import: provider imports this module's display_consent lazily too,
    # so neither file holds a module-level cycle.
    from app.activities.general.modules.inventory.storefront import provider as _provider
    publication_raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id,
        StoreSetting.key == _provider.SETTING_KEY))
    publication = _provider.publication_ids(publication_raw)
    if category_uuid not in publication['categories']:
        return []
    # One gate: the catalogue selection decides which products may appear on the
    # site. The card policy keeps deciding presentation (price, image), not a
    # second allowlist that silently drops products the owner already selected.
    consented = publication['products']
    if not consented:
        return []
    columns = [Product.id, Product.name, Product.name_en]
    if policy['show_price']:
        columns.append(Product.retail_price)
    if policy['show_image']:
        columns.append(Product.image_url)
    # The product's own category (v145), so a catalogue filed under plain categories - the shape a
    # fresh workspace starts with - populates a category page exactly as a subcategory tree does.
    # A category's page therefore also lists the products filed under its subcategories (a child's
    # products carry its parent as their category). A subcategory the owner published on its own
    # has a page of just its products. Category and subcategory ids are distinct random UUIDs, so
    # one predicate serves both without a lookup of which kind the published id is.
    filed = (Product.category_id == category_uuid) | (Product.subcategory_id == category_uuid)
    rows = (await db.execute(
        select(*columns)
        .where(Product.tenant_id == context.tenant_id, on_site(),
               Product.id.in_(consented), filed)
        .order_by(Product.id).limit(limit))).all()
    out = []
    for row in rows:
        product_id, name, name_en, *optional = row
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            raise SourceUnavailable('Invalid bounded website product name.')
        name = product_name_for_language(name, name_en, context.language)
        price = price_value(optional.pop(0), policy['currency']) if policy['show_price'] else None
        image = None
        if policy['show_image']:
            url = optional.pop(0)
            if url:
                record = await db.scalar(select(WorkspaceFile.id).where(
                    WorkspaceFile.tenant_id == context.tenant_id,
                    WorkspaceFile.kind == 'product_image',
                    WorkspaceFile.owner_id == str(product_id),
                    WorkspaceFile.url == url,
                    WorkspaceFile.content_type.in_(['image/png', 'image/jpeg', 'image/gif', 'image/webp'])))
                if record is None:
                    raise SourceUnavailable('Product image provenance unavailable.')
                image = media_value(url, name, context.tenant_id)
        out.append({'item_key': str(product_id), 'name': name, 'price': price, 'image': image})
    return out


async def read_scoped_item(db, context, item_key, fields):
    """One consented product for an individually bound element (v2 consent only).

    `fields` is a platform-chosen subset of {'name', 'price', 'image'} from the
    binding target, never client-supplied free text. Returns None when the
    record is not currently consented or active (revoked drops out, per the
    user-approved revocation semantics); malformed identities and out-of-scope
    field selections fail closed. Optional columns are selected only after the
    matching field-level opt-in.
    """
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        raise SourceUnavailable('Website element source unavailable.')
    if not isinstance(item_key, str) or len(item_key) > 64:
        raise SourceUnavailable('Invalid bound record identity.')
    try:
        product_id = UUID(item_key)
    except (ValueError, TypeError):
        raise SourceUnavailable('Invalid bound record identity.') from None
    if str(product_id) != item_key:
        raise SourceUnavailable('Invalid bound record identity.')
    if not isinstance(fields, (list, tuple)) or not fields or len(fields) > 4 or set(fields) - {'name', 'price', 'image', 'description'}:
        raise SourceUnavailable('Invalid bound field selection.')
    consent = await element_consent(db, context)
    if consent is None:
        return None
    if product_id not in await _catalogue_products(db, context):
        return None
    return await _read_item_row(db, context, product_id, fields, consent)


async def route_category_available(db, context, category_id):
    """Whether the URL-selected category may drive a category template render.

    Companion to read_category_products for the visitor notice gate: True only
    when a v4 policy is recorded AND the category sits in the workspace's
    publication allowlist. An allowlisted category with zero consented
    products is available - an empty list is a legitimate render, not a
    missing record. False is deliberately one answer for a nonexistent id, an
    unpublished category and a pre-v4 consent, so the visitor notice never
    says which case it was. Same fail-closed input validation as the readers.
    """
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        raise SourceUnavailable('Website category source unavailable.')
    if not isinstance(category_id, str) or len(category_id) > 64:
        raise SourceUnavailable('Invalid website category identity.')
    try:
        category_uuid = UUID(category_id)
    except (ValueError, TypeError):
        raise SourceUnavailable('Invalid website category identity.') from None
    if str(category_uuid) != category_id:
        raise SourceUnavailable('Invalid website category identity.')
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    if raw is None:
        return False
    try:
        recorded = json.loads(raw).get('schema')
    except (TypeError, ValueError, AttributeError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in LINKED:
        return False
    from app.activities.general.modules.inventory.storefront import provider as _provider
    publication_raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id,
        StoreSetting.key == _provider.SETTING_KEY))
    if category_uuid not in _provider.publication_ids(publication_raw)['categories']:
        return False
    from sqlalchemy import or_
    return not await db.scalar(select(or_(*(only_controlled(context.tenant_id, c, category_uuid) for c in (Product.category_id, Product.subcategory_id)))))


async def read_route_item(db, context, item_key, fields):
    """URL-selected current record ("current item", v2 route bindings).

    The record identity comes from the visitor URL, not from an owner-pinned
    binding, so the consent wording must name URL-selected retrieval: only a
    recorded v4 policy authorizes these reads, for previews AND public alike
    (v0-v3 wordings never named it). Everything else matches read_scoped_item:
    the product must be consented and active, optional columns are selected
    only after their field-level opt-in, malformed input fails closed.
    """
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        raise SourceUnavailable('Website element source unavailable.')
    if not isinstance(item_key, str) or len(item_key) > 64:
        raise SourceUnavailable('Invalid bound record identity.')
    try:
        product_id = UUID(item_key)
    except (ValueError, TypeError):
        raise SourceUnavailable('Invalid bound record identity.') from None
    if str(product_id) != item_key:
        raise SourceUnavailable('Invalid bound record identity.')
    if not isinstance(fields, (list, tuple)) or not fields or len(fields) > 6 or set(fields) - {'id', 'name', 'names', 'price', 'priced', 'image', 'description', 'availability', 'prescription'}:
        raise SourceUnavailable('Invalid bound field selection.')
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    try:
        recorded = json.loads(raw).get('schema') if raw is not None else None
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in LINKED:
        return None
    consent = card_policy(raw, schema=recorded)
    if product_id not in await _catalogue_products(db, context):
        return None
    return await _read_item_row(db, context, product_id, fields, consent)


async def names_for_cart(db, tenant_id, language, item_keys) -> dict:
    """The names of products a visitor holds in their cart that the shop stopped showing, by id, so the
    cart can say which one it can't sell. The name only, and only for ids already in that cart: they were
    on the site when they were added. A deleted product has none."""
    ids = []
    for key in item_keys:
        try:
            ids.append(UUID(key))
        except (TypeError, ValueError):
            continue
    if not ids:
        return {}
    rows = (await db.execute(select(Product.id, Product.name, Product.name_en).where(
        Product.tenant_id == tenant_id, Product.id.in_(ids)))).all()
    return {str(r.id): product_name_for_language(r.name, r.name_en, language) for r in rows}


async def _availability(db, context, product_id):
    """'available', 'on_order' or 'out_of_stock', by the shop's one rule
    (storefront.stock.availability): only stock counted above zero is 'available'."""
    from .stock import ON_ORDER, OUT_OF_STOCK, availability, stock_state
    state = availability(*await stock_state(db, context.tenant_id, product_id))
    return state if state in (ON_ORDER, OUT_OF_STOCK) else 'available'


async def _read_item_row(db, context, product_id, fields, consent):
    # The item's own name is shown in every language it is recorded in, so the
    # scoped and URL-selected readers carry the secondary name exactly as the
    # card readers do. This widened the consent-pinned column set on purpose
    # (2026-12-08, docs/studio-consent-scope-v4-name-languages.md): the name was
    # always part of what a name consent unlocks; its other language is the same
    # field, not a new one. Optional display fields stay opt-in.
    columns = [Product.id, Product.name, Product.name_en]
    if 'price' in fields and consent['show_price']:
        columns.append(Product.retail_price)
    if 'image' in fields and consent['show_image']:
        columns.append(Product.image_url)
    if 'description' in fields and consent['show_description']:
        columns += [Product.description, Product.description_en]
    row = (await db.execute(select(*columns).where(
        Product.tenant_id == context.tenant_id, on_site(),
        Product.id == product_id))).first()
    if row is None:
        return None
    product_id, name, name_en, *optional = row
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise SourceUnavailable('Invalid bounded website product name.')
    if 'names' in fields:
        # Both of the name's languages, for a record that keeps them (a site order's line, E1-06).
        names = {'name': name.strip(), 'name_en': name_en.strip() if isinstance(name_en, str) and name_en.strip() else None}
    name = product_name_for_language(name, name_en, context.language)
    item = {'name': name, 'price': None, 'image': None, 'description': None}
    if 'names' in fields:
        item['names'] = names
    if 'priced' in fields:
        # Whether it can be ordered at all, for the cart: never the price itself.
        item['priced'] = bool(await db.scalar(select(Product.retail_price > 0).where(
            Product.tenant_id == context.tenant_id, Product.id == product_id)))
    if 'prescription' in fields:
        # Shown, and never ordered (medicines.py).
        item['prescription'] = str(product_id) in await prescription_only(db, context.tenant_id, [product_id])
    if 'availability' in fields and consent.get('show_availability'):
        item['availability'] = await _availability(db, context, product_id)
    if 'id' in fields:
        # The record identity the URL selected: what an add-to-cart block posts.
        item['id'] = str(product_id)
    if 'description' in fields and consent['show_description']:
        text_en, text = optional.pop(), optional.pop()
        # The page's language, as the text a visitor reads (E1-06: descriptions may hold markup).
        if context.language == 'en' and rich_text.to_text(text_en):
            text = text_en
        text = rich_text.to_text(text) if isinstance(text, str) else text
        if text is not None and (not isinstance(text, str) or len(text) > _DESCRIPTION_MAX):
            raise SourceUnavailable('Invalid bounded website product description.')
        item['description'] = text
    if 'price' in fields and consent['show_price']:
        item['price'] = price_value(optional.pop(0), consent['currency'])
    if 'image' in fields and consent['show_image']:
        url = optional.pop(0)
        if url:
            record = await db.scalar(select(WorkspaceFile.id).where(
                WorkspaceFile.tenant_id == context.tenant_id,
                WorkspaceFile.kind == 'product_image',
                WorkspaceFile.owner_id == str(product_id),
                WorkspaceFile.url == url,
                WorkspaceFile.content_type.in_(['image/png', 'image/jpeg', 'image/gif', 'image/webp'])))
            if record is None:
                raise SourceUnavailable('Product image provenance unavailable.')
            item['image'] = media_value(url, name, context.tenant_id)
    return item


def _public_slug_key(value):
    """The public address key for a product name or a stored slug (services/address_key.py)."""
    return address_key(value)


async def resolve_route_item_slug(db, context, slug):
    """Public address -> consented product id (/product/<slug>).

    Address resolution never widens consent: the segment is matched only inside
    the recorded v4 policy's product list, so an unconsented product answers
    exactly like one that does not exist. A product's own slug wins; a product
    without one falls back to its normalized name. An ambiguous key resolves to
    nothing rather than picking one."""
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        raise SourceUnavailable('Website element source unavailable.')
    wanted = _public_slug_key(slug)
    if not wanted:
        return None
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    try:
        recorded = json.loads(raw).get('schema') if raw is not None else None
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in LINKED:
        return None
    consent = card_policy(raw, schema=recorded)
    if not consent['products']:
        return None
    rows = (await db.execute(select(Product.id, Product.name, Product.slug).where(
        Product.tenant_id == context.tenant_id, on_site(),
        Product.id.in_(consent['products'])))).all()
    return next((pid for pid, key in _segments(rows, None).items() if key == wanted), None)


async def public_slug_for_item(db, context, item_key):
    """Consented product id -> its public address segment (/product/<slug>).

    The reverse of resolve_route_item_slug, used to send the page-scoped id
    address to the canonical one. A product's own slug wins; a product without
    one uses its normalized name. Answers None when the record is not currently
    exposable, or when the key would resolve to a different or ambiguous record,
    so a redirect never lands on a 404 or on the wrong product."""
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        raise SourceUnavailable('Website element source unavailable.')
    from uuid import UUID
    try:
        product_id = UUID(item_key)
    except (TypeError, ValueError):
        return None
    if str(product_id) != item_key:
        return None
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    try:
        recorded = json.loads(raw).get('schema') if raw is not None else None
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in LINKED:
        return None
    consent = card_policy(raw, schema=recorded)
    if not consent['products']:
        return None
    rows = (await db.execute(select(Product.id, Product.name, Product.slug).where(
        Product.tenant_id == context.tenant_id, on_site(),
        Product.id.in_(consent['products'])))).all()
    return _segments(rows, [item_key]).get(item_key)


async def moved_route_item_slug(db, context, slug):
    """An address a consented product used to answer on -> the address it answers on now.

    Two kinds of old address move: the name's address of a product that has since been
    given one of its own (it answered on /product/<its name> until then) or whose marks no
    longer split it (address_key.split_key), and an address the product had before it was
    changed (products.previous_slugs). Nothing moves when a
    product answers on the address now, or when more than one product could have been
    meant: those answer exactly as resolve_route_item_slug does. Matching stays inside the
    recorded v4 policy's product list, like every other address read."""
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        raise SourceUnavailable('Website element source unavailable.')
    wanted = _public_slug_key(slug)
    if not wanted:
        return None
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    try:
        recorded = json.loads(raw).get('schema') if raw is not None else None
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in LINKED:
        return None
    consent = card_policy(raw, schema=recorded)
    if not consent['products']:
        return None
    rows = (await db.execute(select(Product.id, Product.name, Product.slug, Product.previous_slugs).where(
        Product.tenant_id == context.tenant_id, on_site(),
        Product.id.in_(consent['products'])))).all()
    if any(_public_slug_key(r.slug if r.slug else r.name) == wanted for r in rows) \
            or wanted in _segments(rows, None).values():
        return None
    holders = [r for r in rows
               if (r.slug and _public_slug_key(r.name) == wanted) or split_key(r.name) == wanted
               or any(_public_slug_key(old) == wanted for old in (r.previous_slugs or []) if isinstance(old, str))]
    if len(holders) != 1:
        return None
    current = await public_slug_for_item(db, context, str(holders[0].id))
    return current if current and current != wanted else None


async def hidden_route_item_category(db, context, slug):
    """A product address that answers nothing -> the published category to lead on to.

    When the owner switches «يظهر في الموقع» off, the product leaves the site and its
    address answers the not-available notice. That notice may offer the product's category
    page, and only that: the answer is the id of a category (the subcategory first) that the
    catalogue selection still publishes under a recorded v4 policy, the same two records a
    category page itself requires (route_category_available). The address is matched with
    the forward resolver's rules over the workspace's active products, a stored slug first
    and a name only for a product without one; an address two products could mean, or a
    product filed under no published category, answers None. Nothing else about the product
    is read or returned."""
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        raise SourceUnavailable('Website element source unavailable.')
    wanted = _public_slug_key(slug)
    if not wanted:
        return None
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    try:
        recorded = json.loads(raw).get('schema') if raw is not None else None
    except (TypeError, ValueError, AttributeError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in LINKED:
        return None
    from app.activities.general.modules.inventory.storefront import provider as _provider
    publication_raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == _provider.SETTING_KEY))
    published = set(_provider.publication_ids(publication_raw)['categories'])
    if not published:
        return None
    from sqlalchemy import and_, or_
    # Narrow in SQL, decide in Python with the same key the resolver uses: every word of the
    # address appears in the slug or name in order (the key keeps only letters, digits and
    # dashes, so no LIKE wildcard can come from the visitor).
    pattern = '%' + '%'.join(wanted.split('-')) + '%'
    rows = (await db.execute(select(Product.id, Product.name, Product.slug, Product.category_id,
                                    Product.subcategory_id).where(
        Product.tenant_id == context.tenant_id, Product.is_active.is_(True),
        or_(Product.slug.ilike(pattern), and_(or_(Product.slug.is_(None), Product.slug == ''), without_marks(Product.name).ilike(pattern))))
        .limit(200))).all()
    by_slug = [r for r in rows if r.slug and _public_slug_key(r.slug) == wanted]
    if by_slug:
        matches = by_slug
    else:
        matches = [r for r in rows if not r.slug and wanted in (_public_slug_key(r.name), split_key(r.name))]
    if len(matches) != 1:
        return None
    for category in (matches[0].subcategory_id, matches[0].category_id):
        if category is not None and category in published:
            return str(category)
    return None


async def _with_public_slugs(db, context, rows):
    """Attach each row's public address segment, for a card that links its own page.

    Cards are read a page at a time, so the address is resolved once for the whole row of
    them instead of once per card. A row whose address would not resolve back to itself is
    left without one: a card never links to a 404 or to the wrong product.
    """
    slugs = await _public_slugs(db, context, [row['item_key'] for row in rows])
    for row in rows:
        slug = slugs.get(row['item_key'])
        if slug:
            row['slug'] = slug
    return rows


async def _public_slugs(db, context, item_keys):
    """Consented product ids -> their public address segments, in one read.

    The same rules as public_slug_for_item, applied to a whole page of cards: a stored slug
    answers for its own key, a name only for a product that has no slug at all, and an
    ambiguous key resolves to nothing rather than picking one.
    """
    keys = [key for key in item_keys if isinstance(key, str)]
    if not keys:
        return {}
    return _segments(await _consented_rows(db, context), keys)


async def public_addresses(db, context):
    """Every product a visitor can open -> [(its public address segment, when it last changed)], in
    address order: the shop's products for the site's sitemap. Only those the catalogue selection
    names too: the card policy resolves an address, the selection decides whether its page answers.
    A product whose address another one shares is left out, as a card would leave it unlinked."""
    rows = await _consented_rows(db, context)
    if not rows:
        return []
    shown = {str(pid) for pid in await _catalogue_products(db, context)}
    segments = _segments(rows, shown)
    return sorted((segments[str(row.id)], row.updated_at) for row in rows if str(row.id) in segments)


async def _consented_rows(db, context):
    """The active products the workspace's recorded consent names, for their public addresses."""
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        return []
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    try:
        recorded = json.loads(raw).get('schema') if raw is not None else None
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in LINKED:
        return []
    consent = card_policy(raw, schema=recorded)
    if not consent['products']:
        return []
    return (await db.execute(select(Product.id, Product.name, Product.slug, Product.updated_at).where(
        Product.tenant_id == context.tenant_id, on_site(),
        Product.id.in_(consent['products'])))).all()


def _segments(rows, keys):
    """Product ids among `keys` (all of them for None) -> their address segments; `rows` are all the
    consented ones, so an address two of them share is seen.

    A stored slug answers for its own key, and a name only for a product without one. An address two
    products share is nobody's, but for one case: it is another's only once the marks in a name are
    dropped. There the one written without them has the address, and the other keeps the address its
    marks had split."""
    by_slug, by_name = {}, {}
    for row in rows:
        key = _public_slug_key(row.slug or row.name)
        if key:
            (by_slug if row.slug else by_name).setdefault(key, []).append(row)
    out = {str(same[0].id): key for key, same in by_slug.items() if len(same) == 1}
    marked = {}
    for key, same in by_name.items():
        plain = [row for row in same if len(same) == 1 or split_key(row.name) == key]
        if len(plain) == 1 and key not in by_slug:
            out[str(plain[0].id)] = key
        for row in same:
            if str(row.id) not in out and split_key(row.name) != key:
                marked.setdefault(split_key(row.name), []).append(row)
    for key, same in marked.items():
        if len(same) == 1 and key not in by_slug and key not in by_name:
            out[str(same[0].id)] = key
    return out if keys is None else {pid: out[pid] for pid in keys if pid in out}


async def probe_route_items(db, context, limit=24):
    """Currently exposable product identities for an approval dry-run probe read.

    The no-route approval dry-run resolves route-mode ("current item") reads
    empty, so record-driven failures used to surface only at visitor request
    time (gap register item 16). The approval re-resolves the tree against
    these real records instead. Empty when nothing is currently exposable
    under the recorded v4 policy: the visitor render then hides the element
    by design and there is nothing to probe. Bounded like every website
    selection; identities only, no field values.
    """
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        raise SourceUnavailable('Website element source unavailable.')
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    try:
        recorded = json.loads(raw).get('schema') if raw is not None else None
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in LINKED:
        return []
    consent = card_policy(raw, schema=recorded)
    if not consent['products']:
        return []
    rows = (await db.execute(
        select(Product.id)
        .where(Product.tenant_id == context.tenant_id, on_site(),
               Product.id.in_(consent['products']))
        .order_by(Product.id).limit(limit))).all()
    return [str(row[0]) for row in rows]


async def probe_route_categories(db, context, limit=24):
    """Currently published category identities for an approval dry-run probe read.

    Same contract as probe_route_items for the v2 category card-repeat: the
    no-route dry-run never expands the template because the category read
    returns nothing without a route item, so record-driven expansion failures
    first appeared at the visitor. Empty when no category is currently
    published or linkage is not v4-recorded: the visitor list is then empty
    by design and there is nothing to probe.
    """
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        raise SourceUnavailable('Website category source unavailable.')
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    try:
        recorded = json.loads(raw).get('schema') if raw is not None else None
    except (TypeError, ValueError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in LINKED:
        return []
    # Lazy import: provider imports this module's display_consent lazily too,
    # so neither file holds a module-level cycle.
    from app.activities.general.modules.inventory.storefront import provider as _provider
    publication_raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id,
        StoreSetting.key == _provider.SETTING_KEY))
    categories = _provider.publication_ids(publication_raw)['categories']
    return [str(c) for c in sorted(categories, key=str)[:limit]]


@dataclass(frozen=True)
class CategoryAddresses:
    """The published categories' addresses (/category/<segment>). `by_id`: category id -> segment, or None
    for one that isn't on the site after all (medicines.only_controlled): the links to it are left out,
    `by_segment`: its reverse, `moved`: a segment a category answered on before -> the one it answers
    on now."""
    by_id: dict
    by_segment: dict
    moved: dict

    def path(self, category_id: str) -> str:
        return f"/category/{self.by_id.get(category_id) or 'c/' + category_id}"


async def category_addresses(db, context):
    """The addresses of the categories and subcategories the catalogue selection publishes, under a
    recorded v4+ policy, as their pages are (route_category_available).

    As for products, a category answers on its own address, or on its name's while it has none. When
    two could answer on one, an own address wins over a name and a category over a subcategory; two
    alike (subcategories of one name under two categories) both keep /category/c/<id>."""
    none = CategoryAddresses({}, {}, {})
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        return none
    from app.activities.general.modules.inventory.models.product import Category, Subcategory
    from app.activities.general.modules.inventory.storefront import provider as _provider
    settings = dict((await db.execute(select(StoreSetting.key, StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id,
        StoreSetting.key.in_([SETTING_KEY, _provider.SETTING_KEY])))).all())
    try:
        recorded = json.loads(settings[SETTING_KEY]).get('schema') if settings.get(SETTING_KEY) else None
    except (TypeError, ValueError, AttributeError):
        raise SourceUnavailable('Invalid website card policy.') from None
    published = _provider.publication_ids(settings.get(_provider.SETTING_KEY))['categories']
    if recorded not in LINKED or not published:
        return none
    rows = []
    for rank, (model, kept_in) in enumerate(((Category, Product.category_id), (Subcategory, Product.subcategory_id))):
        rows += [(rank, r) for r in (await db.execute(select(
            model.id, model.name, model.slug, model.previous_slugs, only_controlled(context.tenant_id, kept_in, model.id).label('off')).where(
            model.tenant_id == context.tenant_id, model.id.in_(published)))).all()]
    off = {str(r.id): None for _, r in rows if r.off}
    rows = [(rank, r) for rank, r in rows if not r.off]
    claims = {}
    for rank, r in rows:
        key = _public_slug_key(r.slug or r.name)
        if key:
            claims.setdefault(key, {}).setdefault((0 if r.slug else 1, rank), []).append(str(r.id))
    by_segment = {}
    for key, holders in claims.items():
        first = holders[min(holders)]
        if len(first) == 1:
            by_segment[key] = first[0]
    by_id = {cid: key for key, cid in by_segment.items()}
    left = {}
    for _, r in rows:
        if str(r.id) in by_id:
            for old in {split_key(r.name), *(_public_slug_key(x) for x in (r.name, *(r.previous_slugs or [])) if isinstance(x, str))}:
                if old and old not in by_segment:
                    left.setdefault(old, []).append(by_id[str(r.id)])
    return CategoryAddresses({**by_id, **off}, by_segment, {old: now[0] for old, now in left.items() if len(now) == 1})


async def public_category_addresses(db, context):
    """The categories a visitor finds products in -> [(address segment, when one of its products last
    changed)], in address order, for the site's sitemap."""
    from sqlalchemy import func
    addresses = await category_addresses(db, context)
    products = await _catalogue_products(db, context) if addresses.by_id else ()
    if not products:
        return []
    changed = {}
    for ids in (Product.category_id, Product.subcategory_id):
        for cid, at in (await db.execute(select(ids, func.max(Product.updated_at)).where(
                Product.tenant_id == context.tenant_id, on_site(), Product.id.in_(products),
                ids.in_([UUID(x) for x in addresses.by_id])).group_by(ids))).all():
            changed[addresses.by_id[str(cid)]] = at
    return sorted(changed.items())


def category_links(rows) -> list:
    """site_categories() as the storefront chrome's links: the Arabic name as the label every saved
    theme carries, and both names per language (E1-06), so an English page shows the English one."""
    return [{'label': r['name'], 'labels': {'ar': r['name'], **({'en': r['name_en']} if r.get('name_en') else {})},
             'href': '/category/c/' + r['id']} for r in rows]


async def site_categories(db, context, limit=12):
    """The shop's categories a visitor can browse: published, under the v4 linkage consent, and
    holding at least one product the site shows (ADR-020 D3: the storefront header's category
    bar and the footer's shop column). [{"id", "name"}] in the categories' own order; empty when
    linkage was never recorded."""
    if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
        raise SourceUnavailable('Website category source unavailable.')
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == SETTING_KEY))
    try:
        recorded = json.loads(raw).get('schema') if raw is not None else None
    except (TypeError, ValueError, AttributeError):
        raise SourceUnavailable('Invalid website card policy.') from None
    if recorded not in LINKED:
        return []
    from app.activities.general.modules.inventory.models.product import Category
    from app.activities.general.modules.inventory.storefront import provider as _provider
    publication_raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == _provider.SETTING_KEY))
    published = _provider.publication_ids(publication_raw)['categories']
    catalogue = await _catalogue_products(db, context)
    if not published or not catalogue:
        return []
    filled = set((await db.execute(select(Product.category_id).where(
        Product.tenant_id == context.tenant_id, on_site(), Product.id.in_(catalogue),
        Product.category_id.in_(published)).distinct())).scalars().all())
    rows = (await db.execute(select(Category.id, Category.name, Category.name_en).where(
        Category.tenant_id == context.tenant_id, Category.id.in_(filled))
        .order_by(Category.code.nulls_last(), Category.created_at, Category.name))).all()
    # Both names (E1-06): the chrome picks the page's language.
    return [{'id': str(cid), 'name': name.strip()[:80],
             'name_en': name_en.strip()[:80] if isinstance(name_en, str) and name_en.strip() else None}
            for cid, name, name_en in rows[:limit] if isinstance(name, str) and name.strip()]
