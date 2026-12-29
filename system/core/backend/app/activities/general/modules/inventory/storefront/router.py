"""Inventory-owned explicit website opt-in. No product chosen by default."""
import hashlib,json
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictBool
from sqlalchemy import select
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.activation import get_active_modules
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant
from app.platform.settings.models import StoreSetting
from app.activities.general.modules.inventory.models.product import Product,Category,Subcategory
from .medicines import on_site
from .provider import SETTING_KEY,SCHEMA,publication_ids,SourceUnavailable
router=APIRouter(prefix='/site/module-settings/inventory',tags=['Website module settings'])
class PublicationIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_token:str
    products:list[UUID]=Field(max_length=200)
    categories:list[UUID]=Field(max_length=200)

def token(raw):return hashlib.sha256(json.dumps([str(current_tenant_id.get()),raw]).encode()).hexdigest()
async def read(db):
    if current_tenant_id.get() is None or 'inventory' not in await get_active_modules(db):raise HTTPException(422,'Inventory unavailable.')
    row=await db.scalar(select(StoreSetting).where(StoreSetting.tenant_id==current_tenant_id.get(),StoreSetting.key==SETTING_KEY));return row,row.value if row else None
@router.get('')
async def get_publication(db=Depends(get_db),_=Depends(require_perm('site.design')),__=Depends(require_perm('inventory'))):
    row,raw=await read(db)
    try:value=publication_ids(raw)
    except SourceUnavailable:raise HTTPException(422,'Stored catalog selection is invalid.') from None
    return {'value':{k:[str(x) for x in v] for k,v in value.items()},'edit_token':token(raw)}
@router.put('')
async def put_publication(data:PublicationIn,db=Depends(get_db),_=Depends(require_perm('site.design')),__=Depends(require_perm('inventory'))):
    tid=current_tenant_id.get()
    if tid is None:raise HTTPException(422,'Explicit workspace required.')
    await db.execute(select(Tenant.id).where(Tenant.id==tid).with_for_update())
    row,raw=await read(db)
    if token(raw)!=data.expected_token:raise HTTPException(409,'Website catalog selection changed. Reload before saving.')
    value={'schema':SCHEMA,'products':[str(x) for x in data.products],'categories':[str(x) for x in data.categories]}
    try:ids=publication_ids(json.dumps(value))
    except SourceUnavailable:raise HTTPException(422,'Invalid bounded website selection.') from None
    # A record the catalogue no longer offers (deactivated or deleted) must not
    # block the whole save: the owner cannot even see it in the panel to uncheck
    # it. Drop those ids, keep the rest, and say what was dropped so the client
    # can show it. Same shape the card policy uses for its stale selections.
    dropped={}
    for kind,model in [('products',Product),('categories',Category)]:
        selected=ids[kind]
        if not selected:continue
        query=select(model.id).where(model.tenant_id==tid,model.id.in_(selected))
        if kind=='products':query=query.where(Product.is_active.is_(True))
        found=set((await db.execute(query)).scalars())
        if kind=='categories':
            # A subcategory is published like a category: its own page lists its products.
            found|=set((await db.execute(select(Subcategory.id).where(
                Subcategory.tenant_id==tid,Subcategory.id.in_(selected)))).scalars())
        keep=[str(x) for x in selected if x in found]
        gone=[str(x) for x in selected if x not in found]
        value[kind]=keep
        if gone:dropped[kind]=gone
    encoded=json.dumps(value,sort_keys=True)
    if row is None:db.add(StoreSetting(tenant_id=tid,key=SETTING_KEY,value=encoded))
    else:row.value=encoded
    await db.commit()
    return {'value':{k:v for k,v in value.items() if k!='schema'},'edit_token':token(encoded),'dropped':dropped}

@router.get('/choices')
async def choices(db=Depends(get_db),_=Depends(require_perm('site.design')),__=Depends(require_perm('inventory'))):
    row,raw=await read(db)
    tid=current_tenant_id.get();out={}
    for kind,model in [('products',Product),('categories',Category)]:
        if kind=='products':
            # What an author needs to pick a product for a card: the name in both
            # languages, the price the card would print, and whether it has an image.
            # This is the signed-in workspace's own catalogue; consent for the public
            # page stays a separate policy.
            query=select(Product.id,Product.name,Product.name_en,Product.retail_price,
                         Product.image_url,Product.stock_status).where(
                Product.tenant_id==tid,on_site())
        else:
            query=select(model.id,model.name,model.name_en).where(model.tenant_id==tid)
        rows=(await db.execute(query.order_by(model.name,model.id).limit(201))).all()
        if kind=='products':
            items=[{'id':str(r[0]),'name':r[1],'name_en':r[2] or None,
                    'price':format(r[3],'f') if r[3] is not None else None,
                    'image_url':r[4] or None,'stock_status':r[5] or None} for r in rows[:200]]
            truncated=len(rows)>200
        else:
            items,truncated=await category_choices(db,tid,rows)
        out[kind]={'items':items,'truncated':truncated}
    # A stored selection the catalogue no longer offers is still part of the policy, and
    # the writer refuses it. The panel can only clear what it can show, so the stored but
    # unavailable selections come back with the choices, named, instead of silently
    # riding along in every save and failing it.
    out['products']['unavailable']=await unavailable_products(db,tid,raw,out['products']['items'])
    out['products']['shown']=await visitor_products(db,tid)
    return out

async def visitor_products(db,tid):
    """What the shop's own page shows. Never counted from the stored lists here: the cards' list may
    still hold a product that was taken off the site."""
    from app.framework.storefront_runtime import SourceContext
    from .catalog import shown_products
    context=SourceContext(tid,'ar',frozenset(await get_active_modules(db)),audience='public')
    try:rows=await shown_products(db,context)
    except SourceUnavailable:return []
    return [{'id':str(r.id),'name':r.name,'name_en':r.name_en or None} for r in rows]

async def category_choices(db,tid,categories):
    """Categories with their subcategories right under them: a subcategory can be
    published on its own, so the panels that choose categories list it too, named
    after its parent ("Parent › Child") because two parents may share a child's name.
    Each carries its English name for English mode; a subcategory has one only when it and
    its parent both do. At most 200 entries, like every other choice list."""
    subs=(await db.execute(select(Subcategory.id,Subcategory.name,Subcategory.category_id,Subcategory.name_en).where(
        Subcategory.tenant_id==tid).order_by(Subcategory.name,Subcategory.id).limit(401))).all()
    children={}
    for s in subs:children.setdefault(s[2],[]).append(s)
    items=[]
    for c in categories[:200]:
        items.append({'id':str(c[0]),'name':c[1],'name_en':c[2] or None})
        items+=[{'id':str(s[0]),'name':f'{c[1]} › {s[1]}','name_en':f'{c[2]} › {s[3]}' if c[2] and s[3] else None,
                 'parent_id':str(c[0])} for s in children.get(c[0],[])]
    return items[:200],len(categories)>200 or len(subs)>400 or len(items)>200

async def unavailable_products(db,tid,raw,items):
    from .cards import stale_selections,stored_policy
    try:chosen=stored_policy(raw)['products']
    except SourceUnavailable:return []
    stale=stale_selections(chosen,{x['id'] for x in items})
    if not stale:return []
    rows=(await db.execute(select(Product.id,Product.name,Product.is_active).where(
        Product.tenant_id==tid,Product.id.in_([UUID(x) for x in stale])))).all()
    known={str(r[0]):r for r in rows}
    out=[]
    for sid in stale:
        r=known.get(sid)
        reason='inactive' if r is not None and not r[2] else ('unlisted' if r is not None else 'missing')
        out.append({'id':sid,'name':r[1] if r is not None else None,'reason':reason})
    return out

class CardPublicationIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_token:str
    # Explicit acknowledgement of the disclosure wording the client showed. The
    # writer only accepts the CURRENT wording version: a stale cached client
    # (older or missing acknowledgement) is refused, never silently upgraded.
    consent_version:str
    products:list[UUID]=Field(max_length=200)
    show_price:StrictBool
    show_image:StrictBool
    show_description:StrictBool
    # Availability is a v4 display field the settings panel has always shown as an
    # owner choice, and the reader (cards.card_policy) has always accepted it as an
    # optional v4 key. The request model used to omit it, so the panel's own save
    # body was refused with a validation 422 before this route ran: no owner could
    # record any card policy from the UI. It defaults off, so a client that never
    # sends it keeps saving exactly as before.
    show_availability:StrictBool=False
    currency:str|None

def publication_value(data:CardPublicationIn,*,schema:str)->dict:
    # One builder for the recorded policy: a field the panel shows but this builder
    # drops would be silently discarded while the save still reported success.
    return {'schema':schema,'products':[str(x) for x in data.products],'show_price':data.show_price,'show_image':data.show_image,'show_description':data.show_description,'show_availability':data.show_availability,'currency':data.currency}

async def card_read(db):
    from .cards import SETTING_KEY as key
    await read(db)
    row=await db.scalar(select(StoreSetting).where(StoreSetting.tenant_id==current_tenant_id.get(),StoreSetting.key==key))
    return row,row.value if row else None

def card_value(policy):
    return {**policy,'products':[str(x) for x in policy['products']]}

@router.get('/cards')
async def get_cards(db=Depends(get_db),_=Depends(require_perm('site.design')),__=Depends(require_perm('inventory'))):
    from .cards import stored_policy
    row,raw=await card_read(db)
    try:value=card_value(stored_policy(raw))
    except SourceUnavailable:raise HTTPException(422,'Stored website cards policy is invalid.') from None
    # Surface the recorded consent version so the settings UI can tell the owner
    # when an older wording predates individually bound elements.
    if raw is not None:
        try:value['schema']=json.loads(raw)['schema']
        except (TypeError,ValueError,KeyError):raise HTTPException(422,'Stored website cards policy is invalid.') from None
    return {'value':value,'edit_token':token(raw)}

@router.put('/cards')
async def put_cards(data:CardPublicationIn,db=Depends(get_db),_=Depends(require_perm('site.design')),__=Depends(require_perm('inventory'))):
    # New saves stamp v4: the first wording that names category membership
    # linkage and URL-selected product detail retrieval, adding the explicit
    # show_description field, on top of v3's public pages, previews, cards,
    # repeating lists and individually bound elements. Older rows keep their
    # recorded scope. The save is accepted only when the client explicitly
    # acknowledges the v4 wording; a cached older client is refused (409,
    # reload) so its save can never record consent the owner was never shown.
    # The same implicit-upgrade hole existed in the v0->v1 writer and is
    # closed by this guard.
    from .cards import card_policy,SETTING_KEY as key,SCHEMA_V4 as schema
    tid=current_tenant_id.get()
    if tid is None:raise HTTPException(422,'Explicit workspace required.')
    if data.consent_version!=schema:raise HTTPException(409,'Website consent wording changed. Reload before saving.')
    await db.execute(select(Tenant.id).where(Tenant.id==tid).with_for_update())
    row,raw=await card_read(db)
    if token(raw)!=data.expected_token:raise HTTPException(409,'Website card policy changed. Reload before saving.')
    value=publication_value(data,schema=schema)
    try:policy=card_policy(json.dumps(value),schema=schema)
    except SourceUnavailable:raise HTTPException(422,'Invalid explicit website card policy.') from None
    if policy['products']:
        found=set((await db.execute(select(Product.id).where(Product.tenant_id==tid,Product.is_active.is_(True),Product.id.in_(policy['products'])))).scalars())
        if found!=set(policy['products']):raise HTTPException(422,'Selected website products are unavailable.')
    encoded=json.dumps(value,sort_keys=True)
    if row is None:db.add(StoreSetting(tenant_id=tid,key=key,value=encoded))
    else:row.value=encoded
    await db.commit()
    return {'value':card_value(policy),'edit_token':token(encoded)}

# The Simple Studio's product switches (ADR-017 D3): the same two records, written together.
from .simple import router as simple_router
router.include_router(simple_router)
