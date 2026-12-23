"""Reviewed native product-card expansion, editable native card template expansion.

The column and its children are ordinary editable native blocks. Data can replace
only mapped name, typed display price and product-owned media in the render copy.
"""
from copy import deepcopy
import hashlib
import html
import json
import re
from app.framework.manifest import (page_problems, page_card_grid_columns, PAGE_MAX_NODES, PAGE_NODE_ID,
                                    PAGE_CARD_LIST_PER_PAGE, PAGE_CARD_LIST_EMPTY_MAX)
from app.framework.storefront_runtime import SourceUnavailable, ProjectionInvalid
from app.framework.storefront_values import check_money, money_display, check_media

# Listing mode is a mode of the same card connection, not a second block: the author's
# card column becomes the template for one page of the whole catalogue. `per_page` is
# the page size; the page number is a request parameter, never stored, so the page the
# visitor asks for is the only thing that changes between renders.
LIST_MODE = 'list'
# A card whose product comes from the page link: one card, the record the visitor URL names, read
# through the same consent gate the element-level route binding uses. Without it a storefront could
# not have a product detail page at all - a listing cannot read /p/<id>.
ROUTE_MODE = 'route'
# A product's public address segment (/product/<slug>): lowercase letters and digits, one
# dash between words, Arabic kept - the same key the inventory address resolver matches.
PRODUCT_SLUG = re.compile(r'^[0-9a-z\u0621-\u064a]+(?:-[0-9a-z\u0621-\u064a]+)*$')

def is_list_plan(plan) -> bool:
    return isinstance(plan, dict) and plan.get('mode') == LIST_MODE

def is_route_plan(plan) -> bool:
    return isinstance(plan, dict) and plan.get('mode') == ROUTE_MODE

def plan_bound(plan) -> int:
    """The most cards one render of this plan may lay out."""
    if is_list_plan(plan):
        return plan['per_page']
    return 1 if is_route_plan(plan) else plan['limit']


def checked_card_template(tree, plan):
    if not isinstance(plan, dict):
        raise SourceUnavailable('Exact reviewed card plan required.')
    if is_list_plan(plan):
        if set(plan) not in ({'template_id', 'module', 'source', 'mode', 'per_page', 'targets'},
                             {'template_id', 'module', 'source', 'mode', 'per_page', 'targets', 'empty'}):
            raise SourceUnavailable('Exact reviewed card plan required.')
        if (plan['module'] != 'inventory' or plan['source'] != 'website_cards'
                or type(plan['per_page']) is not int or plan['per_page'] not in PAGE_CARD_LIST_PER_PAGE):
            raise SourceUnavailable('Unsupported listing source or page size.')
        if 'empty' in plan:
            empty = plan['empty']
            if not isinstance(empty, str) or not empty.strip() or len(empty) > PAGE_CARD_LIST_EMPTY_MAX:
                raise SourceUnavailable('Bounded listing empty text required.')
    elif is_route_plan(plan):
        if set(plan) != {'template_id', 'module', 'source', 'mode', 'targets'}:
            raise SourceUnavailable('Exact reviewed card plan required.')
        if plan['module'] != 'inventory' or plan['source'] != 'website_cards':
            raise SourceUnavailable('Unsupported card source or bound.')
    elif set(plan) not in ({'template_id', 'module', 'source', 'limit', 'targets'}, {'template_id', 'module', 'source', 'limit', 'targets', 'products'}):
        raise SourceUnavailable('Exact reviewed card plan required.')
    if not is_list_plan(plan) and not is_route_plan(plan) and (plan['module'] != 'inventory' or plan['source'] != 'website_cards' or type(plan['limit']) is not int or not 1 <= plan['limit'] <= 6):
        raise SourceUnavailable('Unsupported card source or bound.')
    bound = plan_bound(plan)
    if 'products' in plan:
        from uuid import UUID
        products=plan['products']
        try:
            if not isinstance(products,list) or len(products)>6 or any(not isinstance(x,str) or str(UUID(x))!=x for x in products) or len(set(products))!=len(products):
                raise SourceUnavailable('Exact bounded section products required.')
        except (TypeError,ValueError):
            raise SourceUnavailable('Invalid section products.') from None
    targets = plan['targets']
    if not isinstance(targets, dict) or set(targets) != {'name', 'price', 'image'}:
        raise SourceUnavailable('Exact reviewed card targets required.')
    if any(not isinstance(v, str) or not PAGE_NODE_ID.fullmatch(v) for v in [plan['template_id'], *targets.values()]):
        raise SourceUnavailable('Invalid native card target identity.')
    if len(set(targets.values())) != 3:
        raise SourceUnavailable('Card fields require distinct targets.')
    try:
        if len(json.dumps(tree, allow_nan=False).encode()) > 200000 or page_problems(tree, ('en', 'ar')):
            raise SourceUnavailable('Invalid bounded native card page.')
        static = deepcopy(tree)
    except (TypeError, ValueError, RecursionError):
        raise SourceUnavailable('Finite bounded card page required.') from None
    nodes = {}; parents = {}

    def visit(node, parent=None):
        if 'bindings' in node or 'repeat' in node or 'card' in node:
            raise SourceUnavailable('Card projection cannot contain unresolved bindings.')
        nodes[node['id']] = node
        parents[node['id']] = parent
        for child in node.get('children', []):
            visit(child, node)

    visit(static)
    template = nodes.get(plan['template_id'])
    parent = parents.get(plan['template_id'])
    if template is None or template['type'] != 'column' or parent is None or parent['type'] != 'columns' or len(parent['children']) != 1:
        raise SourceUnavailable('One column in its own native row is required as card template.')
    direct = {node['id']: node for node in template.get('children', [])}
    for field, kind in [('name', 'heading'), ('price', 'text'), ('image', 'image')]:
        if targets[field] not in direct or direct[targets[field]]['type'] != kind:
            raise SourceUnavailable('Card targets must be direct native heading, text and image children.')
    def count(node):
        return 1 + sum(count(child) for child in node.get('children', []))
    subtree_count = count(template)
    if len(nodes) + (bound - 1) * subtree_count > PAGE_MAX_NODES:
        raise SourceUnavailable('Expanded cards exceed native node bound.')
    return static, parent, template


def empty_listing(tree, plan, context, query=None):
    """The author's empty state for a listing whose catalogue has nothing to show.

    The row and its column stay (a native row cannot be empty), and the column's own
    children are replaced by one heading carrying the empty text the author wrote, or
    the plain sentence this platform ships when they wrote none. The document keeps
    its chrome and the visitor is told why there are no products, instead of being
    handed a blank page.
    """
    static, parent, template = checked_card_template(tree, plan)
    if query:
        # A search with no match says so, with the search to try another word (ADR-020 D7).
        from app.platform.site.storefront.collection_projection import no_results_node
        template['children'] = [no_results_node(['inventory', 'website_cards', template['id'], 'search-empty', query], query)]
        parent['children'] = [template]
        parent.setdefault('settings', {}).setdefault('desktop', {})['columns'] = 1
        if page_problems(static, ('en', 'ar')) or len(json.dumps(static, allow_nan=False).encode()) > 200000:
            raise ProjectionInvalid('Listing empty state violates bounded native page contract.')
        return static
    text = plan.get('empty')
    if not isinstance(text, str) or not text.strip():
        text = ('مفيش منتجات معروضة دلوقتي.' if context.language == 'ar'
                else 'No products are listed right now.')
    identity = json.dumps(['inventory', 'website_cards', template['id'], 'listing-empty', context.language],
                          separators=(',', ':'))
    template['children'] = [{
        'id': 'n_' + hashlib.sha256(identity.encode()).hexdigest()[:16],
        'type': 'heading',
        'content': {context.language: {'text': text}},
    }]
    parent['children'] = [template]
    # One column in the row: the studio's own layout step settles a one-column row on
    # one track, and the resolved copy has to agree with it.
    parent.setdefault('settings', {}).setdefault('desktop', {})['columns'] = 1
    if page_problems(static, ('en', 'ar')) or len(json.dumps(static, allow_nan=False).encode()) > 200000:
        raise ProjectionInvalid('Listing empty state violates bounded native page contract.')
    return static


def project_cards(tree, plan, rows, context):
    static, parent, template = checked_card_template(tree, plan)
    if not isinstance(rows, list) or len(rows) > plan_bound(plan):
        raise ProjectionInvalid('Card result exceeds reviewed bound.')
    seen = set(); result = []
    for row in rows:
        if not isinstance(row, dict) or set(row) not in ({'item_key', 'name', 'price', 'image'},
                                                        {'item_key', 'name', 'price', 'image', 'slug'}):
            raise ProjectionInvalid('Exact card fields required.')
        key = row['item_key']
        if not isinstance(key, str) or not 1 <= len(key) <= 80 or key in seen:
            raise ProjectionInvalid('Unique stable product identities required.')
        seen.add(key)
        if not isinstance(row['name'], str) or not row['name'].strip() or len(row['name']) > 200:
            raise ProjectionInvalid('Invalid product name.')
        if row['price'] is not None:
            check_money(row['price'])
        if row['image'] is not None:
            check_media(row['image'], context.tenant_id)
        # A card whose product has a public address links its own name and picture to it, so
        # the storefront is navigable without a control nobody asked for. The reader supplies
        # the address only for a record that resolves back to itself, and only when the
        # workspace publishes that page, so a card never links into a 404.
        slug = row.get('slug')
        if slug is not None and (not isinstance(slug, str) or len(slug) > 120 or not PRODUCT_SLUG.fullmatch(slug)):
            raise ProjectionInvalid('Invalid product address.')
        clone = deepcopy(template)
        target_ids = plan['targets']; hidden = set()

        def fill(node):
            original_id = node['id']
            identity = json.dumps(['inventory', 'website_cards', template['id'], key, original_id], separators=(',', ':'))
            node['id'] = 'n_' + hashlib.sha256(identity.encode()).hexdigest()[:16]
            content = node.setdefault('content', {}).setdefault(context.language, {})
            if original_id == target_ids['name']:
                content['text'] = row['name']
                if slug is not None:
                    content['href'] = '/product/' + slug
            elif original_id == target_ids['price']:
                if row['price'] is None:
                    hidden.add(node['id'])
                else:
                    content['html'] = '<p>' + html.escape(money_display(row['price'], context.language)) + '</p>'
            elif original_id == target_ids['image']:
                if row['image'] is None:
                    hidden.add(node['id'])
                else:
                    content['src'] = row['image']['src']; content['alt'] = row['image']['alt']
                    if slug is not None:
                        content['href'] = '/product/' + slug
            for child in node.get('children', []):
                fill(child)
            if 'children' in node:
                node['children'] = [child for child in node['children'] if child['id'] not in hidden]

        fill(clone)
        # Every rendered product card carries its own add-to-cart entry: a plain
        # POST form on the visitor runtime (zero-JS), an inert button in previews.
        # The product id is the consent-checked row's item key; the endpoint
        # re-checks exposability on every post, so identity here is not authority.
        add_identity = json.dumps(['inventory', 'website_cards', template['id'], key, 'add_to_cart'], separators=(',', ':'))
        clone.setdefault('children', []).append({
            'id': 'n_' + hashlib.sha256(add_identity.encode()).hexdigest()[:16],
            'type': 'add_to_cart',
            'settings': {},
            'content': {'en': {'label': 'Add to cart', 'product': key},
                        'ar': {'label': 'أضف إلى السلة', 'product': key}},
        })
        # Save-for-later entry (design D9): inert until the visitor is signed in,
        # because the account dict is what makes it a live form.
        wish_identity = json.dumps(['inventory', 'website_cards', template['id'], key, 'wishlist'], separators=(',', ':'))
        clone['children'].append({
            'id': 'n_' + hashlib.sha256(wish_identity.encode()).hexdigest()[:16],
            'type': 'wishlist_toggle',
            'settings': {},
            'content': {'en': {'label': 'Save for later', 'product': key},
                        'ar': {'label': 'احفظ للاحقاً', 'product': key}},
        })
        result.append(clone)
    # Native columns cannot be empty: hide the entire rendered row on zero records.
    if not result:
        def remove(node):
            if 'children' in node:
                node['children'] = [child for child in node['children'] if child['id'] != parent['id']]
                for child in node['children']:
                    remove(child)
        remove(static)
    else:
        parent['children'] = result
        # The row keeps the author's designed column count as a cap: more cards wrap to
        # further rows instead of squeezing onto one, fewer cards take only their own tracks.
        designed = (parent.get('settings') or {}).get('desktop', {}).get('columns')
        # A count of 2..6 is the author's own choice and stays a cap on the row.
        # Anything else is the card template's one-column shape, so the row is
        # the product grid (manifest.page_card_grid_columns) rather than one card per row.
        explicit = isinstance(designed, int) and not isinstance(designed, bool) and 2 <= designed <= 6
        count = min(len(result), designed) if explicit else page_card_grid_columns(designed, len(result))
        parent.setdefault('settings', {}).setdefault('desktop', {})['columns'] = count
    if page_problems(static, ('en', 'ar')) or len(json.dumps(static, allow_nan=False).encode()) > 200000:
        raise ProjectionInvalid('Projected cards violate bounded native page contract.')
    return static
