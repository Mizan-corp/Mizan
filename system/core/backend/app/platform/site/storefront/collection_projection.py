"""Local-only native-tree projection. No persisted page extension or API registration.

One existing heading or bounded card column is the visual template. Expansion
uses ordinary native nodes, not a parallel renderer or arbitrary expressions.
Sources never supply structure.
"""
from __future__ import annotations

import re

from copy import deepcopy
import hashlib
import html
import json
from app.framework.manifest import page_problems, page_card_grid_columns, PAGE_MAX_NODES, PAGE_NODE_ID
from app.framework.storefront_collections import CollectionRuntime, KEY
from app.framework.storefront_runtime import SourceContext, SourceUnavailable

# One category id chosen in the Studio (canonical lowercase UUID).
_CATEGORY_ID_PATTERN = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# A category page's cards sell, like every product card (card_projection.py): each one gets
# add-to-cart and save-for-later, and its name and picture link the product's own page.
_SELLING_SOURCES = {('inventory', 'category_products')}
_SELLING_EXTRA_NODES = 2
# The same product address segment card_projection.PRODUCT_SLUG accepts.
_PRODUCT_SLUG = re.compile(r'^[0-9a-z\u0621-\u064a]+(?:-[0-9a-z\u0621-\u064a]+)*$')


def _sells(plan:dict)->bool:
    return (plan.get('module'),plan.get('source')) in _SELLING_SOURCES


def checked_template(tree: dict, plan: dict, runtime: CollectionRuntime, context: SourceContext):
    if not isinstance(plan,dict) or set(plan)!={'template_id','module','source','field','limit','on_missing'}:
        raise SourceUnavailable('Exact heading collection plan required.')
    if not isinstance(plan['template_id'],str) or not PAGE_NODE_ID.fullmatch(plan['template_id']):
        raise SourceUnavailable('Invalid heading template identity.')
    for name in ('module','source','field'):
        if not isinstance(plan[name],str) or not KEY.fullmatch(plan[name]):
            raise SourceUnavailable('Invalid collection identifier.')
    c=runtime.declaration(context,plan['module'],plan['source'])
    if (plan['field'] not in c['fields'] or plan['on_missing'] not in ('hide','empty')
            or type(plan['limit']) is not int or not 1<=plan['limit']<=c['max_items']):
        raise SourceUnavailable('Incompatible bounded heading collection plan.')
    if c['fields'][plan['field']].get('type')!='text':
        # Heading expansion renders plain text only; typed money/media fields
        # are read by card/multi-field paths, never interpolated as text.
        raise SourceUnavailable('Heading collection field must be plain text.')
    try:
        if len(json.dumps(tree,allow_nan=False).encode())>200000:
            raise SourceUnavailable('Page exceeds collection runtime limit.')
        static=deepcopy(tree)
    except (TypeError,ValueError,RecursionError):
        raise SourceUnavailable('Page must be bounded finite JSON.') from None
    if page_problems(static,('en','ar')):
        raise SourceUnavailable('Native template page is invalid.')
    count=0;found=None
    def visit(node,parent=None):
        nonlocal count,found
        count+=1
        if 'bindings' in node:
            raise SourceUnavailable('Mixed scalar and collection projection is not supported yet.')
        if node['id']==plan['template_id']:
            if node['type']!='heading' or parent is None or parent['type']!='column':
                raise SourceUnavailable('First collection template must be a heading in a column.')
            found=(parent,node)
        for child in node.get('children',[]):visit(child,node)
    visit(static)
    if found is None or count+plan['limit']-1>PAGE_MAX_NODES:
        raise SourceUnavailable('Missing template or expanded page exceeds native node bound.')
    return static,found


def _filter_items(items, field, plan, runtime, context, query):
    # Public search: case-insensitive substring on the item's display text.
    # Filtering only ever narrows what consent already exposes.
    if not query:
        return items
    needle = query.casefold()
    return [it for it in items
            if needle in (runtime.text(context, it, module=plan['module'], source=plan['source'],
                                       field=field, on_missing='hide') or '').casefold()]




def no_results_node(identity: list, query: str) -> dict:
    """An empty state (ADR-020 D7) with the site search, so the visitor can try another word
    where the results would have been. The query is plain text here; the renderer escapes it.
    Shared by the collection listing and the card listing (card_runtime)."""
    nid = 'n_' + hashlib.sha256(json.dumps(identity, separators=(',', ':')).encode()).hexdigest()[:16]
    shown = query.strip()[:80]
    return {'id': nid, 'type': 'empty_state', 'settings': {'desktop': {'icon': 'Search', 'search': True}},
            'content': {
                'en': {'title': f'No results for "{shown}"'[:120], 'text': 'Try a shorter or different word.'},
                'ar': {'title': f'لا توجد نتائج عن "{shown}"'[:120], 'text': 'جرّب كلمة أقصر أو كلمة تانية.'}}}


def _empty_results_node(plan: dict, query: str) -> dict:
    # Search UX: a zero-match query must say so on the page, not silently
    # vanish the section. Only used when a query was applied; query-less
    # pages keep the existing empty/prune behavior.
    return no_results_node([plan['module'], plan['source'], 'empty-results', query], query)

async def expand_heading_collection(tree:dict, plan:dict, runtime:CollectionRuntime, context:SourceContext, query:str|None=None)->dict:
    # All plan/native/source metadata checks precede the first provider read.
    static,(parent,template)=checked_template(tree,plan,runtime,context)
    items=await runtime.items(context,plan['module'],plan['source'],plan['limit'])
    items=_filter_items(items,plan['field'],plan,runtime,context,query)
    result=[]
    for item in items:
        text=runtime.text(context,item,module=plan['module'],source=plan['source'],field=plan['field'],on_missing=plan['on_missing'])
        if text is None:continue
        node=deepcopy(template)
        identity=json.dumps([plan['module'],plan['source'],template['id'],item.key],separators=(',',':'))
        node['id']='n_'+hashlib.sha256(identity.encode()).hexdigest()[:16]
        node.setdefault('content',{}).setdefault(context.language,{})['text']=text
        result.append(node)
    if query and not result:
        result=[_empty_results_node(plan,query)]
    index=parent['children'].index(template)
    parent['children'][index:index+1]=result
    # Includes duplicate generated IDs, global node/layout limits and per-device styles.
    if page_problems(static,('en','ar')) or len(json.dumps(static,allow_nan=False).encode())>200000:
        raise SourceUnavailable('Expanded page is not a valid bounded native tree.')
    return static


# One heading slot, up to three ordered text slots (text, text2, text3) bound
# to successive text children in visual order, and one image slot.
_CARD_SLOT_TYPES={'heading':('text',),'text':('text','money'),'text2':('text','money'),'text3':('text','money'),'image':('media',)}
_SLOT_NODE_KIND={'heading':'heading','text':'text','text2':'text','text3':'text','image':'image'}

def _slot_assignment(slots:dict,children:list)->list:
    """Bind successive same-kind template children to the ordered slots of that
    kind: first text child -> text, second -> text2, third -> text3."""
    queues={kind:sorted(k for k in slots if _SLOT_NODE_KIND[k]==kind) for kind in ('heading','text','image')}
    return [slots[queues[child['type']].pop(0)] for child in children]


def checked_card_template(tree:dict, plan:dict, slots:dict, runtime:CollectionRuntime, context:SourceContext):
    """v1 bounded card template: a column whose heading/text/image children are
    filled from one collection item each. All checks precede any provider read."""
    if not isinstance(plan,dict) or set(plan) not in ({'template_id','module','source','limit','on_missing'},{'template_id','module','source','category','limit','on_missing'}):
        raise SourceUnavailable('Exact card collection plan required.')
    if ('category' in plan and plan['category']!='route'
            and not (isinstance(plan['category'],str) and _CATEGORY_ID_PATTERN.fullmatch(plan['category']))):
        raise SourceUnavailable('Exact card collection plan required.')
    if not isinstance(plan['template_id'],str) or not PAGE_NODE_ID.fullmatch(plan['template_id']):
        raise SourceUnavailable('Invalid card template identity.')
    for name in ('module','source'):
        if not isinstance(plan[name],str) or not KEY.fullmatch(plan[name]):
            raise SourceUnavailable('Invalid collection identifier.')
    if not isinstance(slots,dict) or 'heading' not in slots or not set(slots)<=set(_CARD_SLOT_TYPES):
        raise SourceUnavailable('Card slots need a heading and only heading/text/image keys.')
    for field in slots.values():
        if not isinstance(field,str) or not KEY.fullmatch(field):
            raise SourceUnavailable('Invalid collection identifier.')
    c=runtime.declaration(context,plan['module'],plan['source'])
    if plan['on_missing'] not in ('hide','empty') or type(plan['limit']) is not int or not 1<=plan['limit']<=c['max_items']:
        raise SourceUnavailable('Incompatible bounded card collection plan.')
    for kind,field in slots.items():
        spec=c['fields'].get(field)
        if spec is None or spec.get('type') not in _CARD_SLOT_TYPES[kind]:
            raise SourceUnavailable('Card slot field has an incompatible collection type.')
        if spec.get('type')=='text' and spec.get('semantic')!='plain_text':
            raise SourceUnavailable('Card text slots render plain text only.')
    try:
        if len(json.dumps(tree,allow_nan=False).encode())>200000:
            raise SourceUnavailable('Page exceeds collection runtime limit.')
        static=deepcopy(tree)
    except (TypeError,ValueError,RecursionError):
        raise SourceUnavailable('Page must be bounded finite JSON.') from None
    if page_problems(static,('en','ar')):
        raise SourceUnavailable('Native template page is invalid.')
    count=0;found=None
    def visit(node,parent=None):
        nonlocal count,found
        count+=1
        if 'bindings' in node:
            raise SourceUnavailable('Mixed scalar and collection projection is not supported yet.')
        if node['id']==plan['template_id']:
            if node['type']!='column' or parent is None or parent['type']!='columns':
                raise SourceUnavailable('Card template must be a column in a columns block.')
            found=(parent,node)
        for child in node.get('children',[]):visit(child,node)
    visit(static)
    if found is None:
        raise SourceUnavailable('Missing template or expanded page exceeds native node bound.')
    template=found[1]
    children=template.get('children',[])
    kinds=[child['type'] for child in children]
    if sorted(kinds)!=sorted(_SLOT_NODE_KIND[k] for k in slots) or any('children' in child for child in children):
        raise SourceUnavailable('Card template children must match the declared slots exactly.')
    subtree=1+len(children)
    extra=_SELLING_EXTRA_NODES*plan['limit'] if _sells(plan) else 0
    if count+(plan['limit']-1)*subtree+extra>PAGE_MAX_NODES:
        raise SourceUnavailable('Missing template or expanded page exceeds native node bound.')
    return static,found


def _read_context(context:SourceContext, plan:dict)->SourceContext:
    """The context a repeat's provider read uses. A category chosen in the Studio
    reads exactly like a /c/<id> visit: the id becomes the route item, the
    provider still owns the consent gate, and the page needs no category link."""
    fixed=plan.get('category') if isinstance(plan,dict) else None
    if isinstance(fixed,str) and fixed!='route':
        return SourceContext(context.tenant_id,context.language,context.active_modules,
                             audience=context.audience,route_item=fixed)
    return context


def _derived_id(module:str,source:str,node_id:str,item_key:str)->str:
    identity=json.dumps([module,source,node_id,item_key],separators=(',',':'))
    return 'n_'+hashlib.sha256(identity.encode()).hexdigest()[:16]


async def expand_card_collection(tree:dict, plan:dict, slots:dict, runtime:CollectionRuntime, context:SourceContext, query:str|None=None)->dict:
    # All plan/native/source metadata checks precede the first provider read.
    static,(parent,template)=checked_card_template(tree,plan,slots,runtime,context)
    contract=runtime.declaration(context,plan['module'],plan['source'])
    context=_read_context(context,plan)
    items=await runtime.items(context,plan['module'],plan['source'],plan['limit'])
    items=_filter_items(items,slots['heading'],plan,runtime,context,query)
    sells=_sells(plan)
    resolver=getattr(runtime,'item_links',None)
    links=await resolver(context,plan['module'],plan['source'],tuple(items)) if sells and items and resolver else {}
    result=[]
    for item in items:
        name=runtime.text(context,item,module=plan['module'],source=plan['source'],field=slots['heading'],on_missing=plan['on_missing'])
        if name is None:
            continue  # on_missing hide drops the whole card when its heading is absent
        slug=links.get(item.key) if sells else None
        if slug is not None and (not isinstance(slug,str) or len(slug)>120 or not _PRODUCT_SLUG.fullmatch(slug)):
            raise SourceUnavailable('Invalid product address.')
        clone=deepcopy(template)
        kept=[]
        assignment=_slot_assignment(slots,clone['children'])
        for child,field in zip(clone['children'],assignment):
            kind=child['type'];spec=contract['fields'][field]
            if kind=='heading':
                child.setdefault('content',{}).setdefault(context.language,{})['text']=name
                if slug is not None:
                    child['content'][context.language]['href']='/product/'+slug
            elif spec['type']=='media':
                value=runtime.typed_value(context,item,module=plan['module'],source=plan['source'],field=field)
                if value is None:
                    continue  # no renderable empty image; the card keeps its other slots
                child['content'][context.language]={'src':value['src'],'alt':value['alt'],
                                                    **({'href':'/product/'+slug} if slug is not None else {})}
            elif spec['type']=='money':
                value=runtime.typed_value(context,item,module=plan['module'],source=plan['source'],field=field)
                if value is None and plan['on_missing']=='hide':
                    continue
                # Written the page's way, like the cards and the bound price on the same site.
                # Imported here: the integration checks load this file standalone.
                from app.framework.storefront_values import money_display
                display='' if value is None else money_display(value,context.language)
                child.setdefault('content',{}).setdefault(context.language,{})['html']=f'<p>{html.escape(display)}</p>'
            else:
                value=runtime.text(context,item,module=plan['module'],source=plan['source'],field=field,on_missing=plan['on_missing'])
                if value is None:
                    continue
                child.setdefault('content',{}).setdefault(context.language,{})['html']=f'<p>{html.escape(value)}</p>'
            kept.append(child)
        clone['children']=kept
        for node in [clone,*kept]:
            node['id']=_derived_id(plan['module'],plan['source'],node['id'],item.key)
        if sells:
            # The same two entries card_projection appends to every product card. The product
            # id is the consent-checked item key; the cart endpoint re-checks it on every post.
            clone['children'].append({'id':_derived_id(plan['module'],plan['source'],template['id']+':add_to_cart',item.key),
                                      'type':'add_to_cart','settings':{},
                                      'content':{'en':{'label':'Add to cart','product':item.key},
                                                 'ar':{'label':'أضف إلى السلة','product':item.key}}})
            clone['children'].append({'id':_derived_id(plan['module'],plan['source'],template['id']+':wishlist',item.key),
                                      'type':'wishlist_toggle','settings':{},
                                      'content':{'en':{'label':'Save for later','product':item.key},
                                                 'ar':{'label':'احفظ للاحقاً','product':item.key}}})
        result.append(clone)
    if query and not result:
        wrapper={'id':_derived_id(plan['module'],plan['source'],template['id'],'empty-results'),
                 'type':'column','children':[_empty_results_node(plan,query)]}
        result=[wrapper]
    index=parent['children'].index(template)
    declared=(parent.get('settings') or {}).get('desktop',{}).get('columns')
    # A count of 2..6 is the author's own choice; anything else is the template
    # row's one-column shape, which must not stack every card full width.
    explicit=type(declared) is int and 2<=declared<=6
    per_row=page_card_grid_columns(declared,len(result))
    if not result:
        # Every item was hidden: an empty columns row is not a valid native
        # node, so the row itself is dropped (empty sections stay valid).
        def _prune(node):
            if parent in node.get('children',[]):
                node['children'].remove(parent)
                return True
            return any(_prune(child) for child in node.get('children',[]))
        _prune(static)
    elif len(result)<=6 and explicit:
        parent['children'][index:index+1]=result
    else:
        # A columns block holds 1..6 columns. Items are laid out in rows of the
        # grid's width (or the author's count), a row holding more items than
        # that would squeeze them, and a row of cards is a grid rather than one
        # card per row (manifest.page_card_grid_columns). A single row keeps the template
        # row's own identity; extra rows are siblings cloned from it (settings
        # carried, fresh derived identities) so split rows stay uniform.
        width=declared if explicit else per_row
        rows=[result[i:i+width] for i in range(0,len(result),width)]
        blocks=[]
        if len(rows)==1:
            # One row keeps the template row's identity, so a page's existing
            # per-node styles and ids survive the expansion unchanged.
            parent['children'][index:index+1]=rows[0]
            if not explicit and per_row>1:
                parent.setdefault('settings',{}).setdefault('desktop',{})['columns']=per_row
        else:
            for row_index,items in enumerate(rows):
                block={key:deepcopy(value) for key,value in parent.items() if key!='children'}
                block['children']=items
                block['id']=_derived_id(plan['module'],plan['source'],parent['id'],'row%d'%row_index)
                if not explicit:
                    block.setdefault('settings',{}).setdefault('desktop',{})['columns']=per_row
                blocks.append(block)
            def _replace(node):
                if parent in node.get('children',[]):
                    at=node['children'].index(parent)
                    node['children'][at:at+1]=blocks
                    return True
                return any(_replace(child) for child in node.get('children',[]))
            if not _replace(static):
                raise SourceUnavailable('Card repeat template row is unreachable.')
    # Includes duplicate generated IDs, global node/layout limits and per-device styles.
    if page_problems(static,('en','ar')) or len(json.dumps(static,allow_nan=False).encode())>200000:
        raise SourceUnavailable('Expanded page is not a valid bounded native tree.')
    return static
