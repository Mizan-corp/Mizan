"""Experimental persisted heading repeat adapter. Internal authenticated preview only."""
from copy import deepcopy
import json
from app.framework.manifest import page_problems, page_repeat_problems, PAGE_REPEAT_CARD_SCHEMA, PAGE_REPEAT_CATEGORY_SCHEMA
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.framework.storefront_collections import CollectionRuntime
from .collection_projection import checked_template, expand_heading_collection, checked_card_template, expand_card_collection


def separate_repeat(tree: dict):
    try:
        if len(json.dumps(tree,allow_nan=False).encode())>200000:
            raise SourceUnavailable('Repeat page exceeds byte limit.')
        static=deepcopy(tree)
    except (ValueError,TypeError,RecursionError):
        raise SourceUnavailable('Repeat page must be bounded finite JSON.') from None
    if page_problems(static,('en','ar')):
        raise SourceUnavailable('Invalid native repeat page.')
    declarations=[];has_scalar=False
    def visit(node):
        nonlocal has_scalar
        if 'bindings' in node:has_scalar=True
        repeat=node.pop('repeat',None)
        if repeat is not None:
            if page_repeat_problems(repeat,node['type'],('en','ar')):
                raise SourceUnavailable('Invalid repeat declaration.')
            declarations.append((node['id'],repeat))
        for child in node.get('children',[]):visit(child)
    visit(static)
    if len(declarations)!=1 or has_scalar:
        raise SourceUnavailable('First repeat slice requires one template and no scalar bindings.')
    return static,declarations[0]


def validate_repeat(tree:dict,runtime:CollectionRuntime,context:SourceContext):
    static,(node_id,repeat)=separate_repeat(tree)
    card=repeat['schema'] in (PAGE_REPEAT_CARD_SCHEMA, PAGE_REPEAT_CATEGORY_SCHEMA)
    # Validate every language before any collection read, including inactive languages.
    for language,plan in repeat['content'].items():
        ctx=SourceContext(context.tenant_id,language,context.active_modules,audience=context.audience)
        if card:checked_card_template(static,{'template_id':node_id,**plan},repeat['slots'],runtime,ctx)
        else:checked_template(static,{'template_id':node_id,**plan},runtime,ctx)
    return static,node_id,repeat


def _drop_node(tree:dict,node_id:str)->dict:
    stack=[tree]
    while stack:
        node=stack.pop()
        children=node.get('children') or []
        kept=[c for c in children if c.get('id')!=node_id]
        if len(kept)!=len(children):
            node['children']=kept
            return tree
        stack.extend(children)
    return tree


def _plan_for(repeat:dict,language:str):
    """A repeat plan names records, not words, so one plan serves every language.

    Prefer the plan stored for the served language, then the single plan the block
    was authored with, so a page authored in one language repeats in all of them.
    """
    plan=repeat['content'].get(language)
    if plan is not None:return plan
    plans=list(repeat['content'].values())
    return plans[0] if len(plans)==1 else None


async def resolve_repeat(tree:dict,runtime:CollectionRuntime,context:SourceContext,query:str|None=None)->dict:
    static,node_id,repeat=validate_repeat(tree,runtime,context)
    plan=_plan_for(repeat,context.language)
    # An unexpanded repeat hides: block-template copy never reaches a served page.
    if plan is None:return _drop_node(static,node_id)
    query=(query or '').strip()[:100] or None
    if repeat['schema'] in (PAGE_REPEAT_CARD_SCHEMA, PAGE_REPEAT_CATEGORY_SCHEMA):
        return await expand_card_collection(static,{'template_id':node_id,**plan},repeat['slots'],runtime,context,query=query)
    return await expand_heading_collection(static,{'template_id':node_id,**plan},runtime,context,query=query)


def has_repeat(tree:dict)->bool:
    return 'repeat' in tree or any(has_repeat(c) for c in tree.get('children',[]))
