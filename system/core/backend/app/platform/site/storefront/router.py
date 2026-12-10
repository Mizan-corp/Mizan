"""Authenticated Studio data discovery/resolution, not a public catalog endpoint."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.activation import get_active_modules
from app.framework.storefront_runtime import SourceContext, SourceUnavailable, ProjectionInvalid
from app.platform.tenancy.context import current_tenant_id
from .registry import scalar_registry, collection_registry, item_resolver

router = APIRouter(prefix='/site/data', tags=['Site data'])


class ResolveIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    binding: dict
    # Native target key, not an arbitrary client-supplied semantic descriptor.
    target: str
    language: str = 'en'


async def context(db: AsyncSession, language: str) -> SourceContext:
    try:
        return SourceContext(current_tenant_id.get(), language, frozenset(await get_active_modules(db)))
    except SourceUnavailable:
        raise HTTPException(422, 'Explicit workspace and supported language required.') from None


@router.get('')
async def discover(db: AsyncSession = Depends(get_db), _=Depends(require_perm('site.manage'))):
    ctx=await context(db, 'en')
    runtime=collection_registry(db)
    return {'schema':'mizan.storefront.experimental.v0','modules':scalar_registry(db).discover(ctx),
            'collections':runtime.discover(ctx)}


@router.post('/resolve')
async def resolve(data: ResolveIn, db: AsyncSession = Depends(get_db), _=Depends(require_perm('site.manage'))):
    if data.target != 'heading.text':
        raise HTTPException(422, 'Only native heading text is supported by this runtime slice.')
    ctx=await context(db, data.language)
    target={'type':'text','semantic':'plain_text','cardinality':'one','element':'heading'}
    try:
        value=await scalar_registry(db).resolve(ctx,data.binding,target)
    except SourceUnavailable:
        raise HTTPException(422,'Source unavailable or incompatible.') from None
    except ProjectionInvalid:
        raise HTTPException(503,'Source projection could not be verified.') from None
    return {'value':value,'hidden':value is None}


class PreviewIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    tree: dict
    language: str = 'en'
    device: str = 'desktop'
    # A listing-mode card column renders one page of the catalogue at a time. The
    # canvas asks for page one; on the public site the visitor's request decides.
    page: int = 1


@router.post('/preview')
async def preview(data: PreviewIn, db: AsyncSession = Depends(get_db), _=Depends(require_perm('site.manage'))):
    from app.platform.site import service
    from app.platform.site.render import render_page
    from app.framework.manifest import page_problems
    from .bindings import resolve_tree
    if data.device not in ('desktop','tablet','mobile'):
        raise HTTPException(422,'Unsupported preview device.')
    if type(data.page) is not int or not 1 <= data.page <= 10000:
        raise HTTPException(422,'Unsupported listing page.')
    await service.check_bound_tree(db,data.tree)
    ctx=await context(db,data.language)
    try:
        from .repeats import has_repeat
        from .card_runtime import has_card, resolve_cards
        listing=None
        if has_card(data.tree):
            tree, listing = await resolve_cards(db,data.tree,ctx,page=data.page)
        elif has_repeat(data.tree):
            from .composition import resolve_composition
            tree=await resolve_composition(data.tree,scalar_registry(db),collection_registry(db),ctx,item_resolver(db))
        else:
            tree=await resolve_tree(data.tree,scalar_registry(db),ctx,lambda t:page_problems(t,('en','ar')),item_resolver(db))
        return {'html':render_page(tree,lang=data.language,device=data.device),'tree':tree,'listing':listing}
    except SourceUnavailable:
        raise HTTPException(422,'Page data source unavailable.') from None
    except ProjectionInvalid:
        raise HTTPException(503,'Page data projection could not be verified.') from None
