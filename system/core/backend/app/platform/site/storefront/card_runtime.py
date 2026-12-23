"""Bounded independent native card sections plus scalar headings, preview only."""
from copy import deepcopy
import json
from app.framework.manifest import page_problems, page_card_problems
from app.framework.storefront_runtime import SourceUnavailable
from .card_projection import (checked_card_template, project_cards, empty_listing, is_list_plan,
                              is_route_plan, plan_bound)
from .bindings import validate_tree_bindings, resolve_tree
from .registry import scalar_registry, item_resolver
from app.activities.general.modules.inventory.storefront.cards import read_cards, read_catalogue_page, read_route_item


def len_nodes(tree):
    return 1+sum(len_nodes(child) for child in tree.get('children',[]))

def has_card(tree):
    return 'card' in tree or any(has_card(child) for child in tree.get('children', []))


def card_plan(tree, registry, context, items=None):
    try:
        if len(json.dumps(tree, allow_nan=False).encode()) > 200000 or page_problems(tree, ('en', 'ar')):
            raise SourceUnavailable('Invalid bounded native card page.')
        static = deepcopy(tree)
    except (TypeError, ValueError, RecursionError):
        raise SourceUnavailable('Finite card page required.') from None
    declarations = []; scalars = {}

    def visit(node, inside=False):
        if 'repeat' in node:
            raise SourceUnavailable('Card and heading repeats cannot be mixed yet.')
        card = node.pop('card', None)
        if card is not None:
            if inside or page_card_problems(card, node['type'], ('en', 'ar')):
                raise SourceUnavailable('Invalid native card declaration.')
            declarations.append((node['id'], card['content']))
            inside = True
        envelope = node.pop('bindings', None)
        if envelope is not None:
            if inside:
                raise SourceUnavailable('Scalar sources cannot be embedded in repeated item scope.')
            scalars[node['id']] = envelope
        for child in node.get('children', []):
            visit(child, inside)

    visit(static)
    if not 1 <= len(declarations) <= 4 or 'inventory' not in context.active_modules:
        raise SourceUnavailable('One to four active inventory card sections required.')
    totals={language:len_nodes(static) for language in ('en','ar')}
    counts={language:0 for language in ('en','ar')}
    for node_id,content in declarations:
        for language,plan in content.items():
            _,_,template=checked_card_template(static, {'template_id':node_id,**plan})
            totals[language]+=(plan_bound(plan)-1)*len_nodes(template)
            # A listing renders one page at a time, so its page size is what the
            # per-render card bound has to hold; the 12-card section total is about
            # fixed sections, which the author can see all at once.
            counts[language]+=0 if is_list_plan(plan) else plan_bound(plan)
    if max(totals.values())>500 or max(counts.values())>12:
        raise SourceUnavailable('Aggregate card section expansion exceeds page bound.')
    scalar_tree = deepcopy(static)

    def restore(node):
        if node['id'] in scalars:
            node['bindings'] = deepcopy(scalars[node['id']])
        for child in node.get('children', []):
            restore(child)

    restore(scalar_tree)
    validate_tree_bindings(scalar_tree, registry, context, lambda value: page_problems(value, ('en', 'ar')), items)
    return static, declarations, scalars


async def product_page_published(db, context):
    """Whether this workspace publishes a product route page (/product/<slug>).

    A card links its product's own page only when that page exists and is public, so a
    card never sends a visitor to a 404. One read per render covers every card on the page,
    and the signed-in canvas asks the same question, so the owner sees what a visitor gets.
    """
    if db is None:
        return False
    from sqlalchemy import text
    return (await db.scalar(text(
        "SELECT 1 FROM site_pages WHERE tenant_id = :t AND slug = 'product'"
        " AND status = 'published' AND published_tree IS NOT NULL LIMIT 1"),
        {'t': context.tenant_id})) == 1


def plan_for_language(content, language):
    """The plan a card section carries for the visitor's language, or the one it does carry.

    A section keeps one plan per content language. A section authored in one language only used to
    take the whole public page down with a 503 the moment a visitor asked for the other language,
    while the signed-in canvas (which renders the language being edited) looked fine. Falling back
    keeps the page up; a section with no plan at all is still refused by the caller."""
    if not isinstance(content, dict):
        return None
    return content.get(language) or next(
        (content[lang] for lang in ('en', 'ar') if content.get(lang) is not None), None)


async def resolve_cards(db, tree, context, page=None, query=None):
    """Resolve every card section, and the listing page it asked for.

    Returns (tree, listing). `listing` is None unless the page carries a listing-mode
    column, and otherwise is the page that was rendered and how many there are, which
    is what the canvas states and what the public document's paging links follow.
    `query` (the visitor's ?q=, the header search) narrows a listing to the products whose name
    holds it, in either language.
    """
    query = query.strip()[:80] if isinstance(query, str) and query.strip() else None
    registry = scalar_registry(db)
    static, declarations, scalars = card_plan(tree, registry, context, item_resolver(db))
    # A card section keeps one plan per content language. A section the owner authored in one
    # language only used to take the whole public page down with a 503 the moment a visitor asked
    # for the other language, while the signed-in canvas (which renders the language being edited)
    # looked fine. The copy falls back to a language the section does have - the requested one
    # first, then the page's other - and only a section with no plan at all is refused.
    plans=[(node_id,plan_for_language(content,context.language)) for node_id,content in declarations]
    if any(plan is None for _,plan in plans):
        raise SourceUnavailable('Every card section language must be explicitly configured.')
    listing=None
    links = await product_page_published(db, context)
    for node_id,plan in plans:
        if is_list_plan(plan):
            rows, number, pages = await read_catalogue_page(db, context, plan['per_page'], page, link_page=links, query=query)
            listing={'page':number,'pages':pages}
            if not rows:
                static = empty_listing(static, {'template_id':node_id,**plan}, context, query=query)
            else:
                static = project_cards(static, {'template_id':node_id,**plan}, rows, context)
            continue
        if is_route_plan(plan):
            # The product the visitor's URL names (/p/<id>), read through the same consent gate the
            # element-level route binding uses. No URL item means no card; the route's own
            # availability check has already decided whether the page may render at all.
            item = await read_route_item(db, context, context.route_item, ('name','price','image')) if getattr(context, 'route_item', None) else None
            rows = [{'item_key':context.route_item,'name':item.get('name'),'price':item.get('price'),'image':item.get('image')}] if item else []
            static = project_cards(static, {'template_id':node_id,**plan}, rows, context)
            continue
        rows = await read_cards(db, context, plan['limit'],
                                **({'products':plan['products']} if 'products' in plan else {}), link_page=links)
        static = project_cards(static, {'template_id':node_id,**plan}, rows, context)

    def restore(node):
        if node['id'] in scalars:
            node['bindings'] = deepcopy(scalars[node['id']])
        for child in node.get('children', []):
            restore(child)

    restore(static)
    return await resolve_tree(static, registry, context, lambda value: page_problems(value, ('en', 'ar')), item_resolver(db)), listing
