"""Reviewed opt-in catalog text, local-only. No implicit is_active publication.

The module owns its website allowlist in tenant StoreSetting, default empty. No public
endpoint, settings writer or automatic migration is installed by this source file.
"""
import json
from uuid import UUID
from sqlalchemy import select
from app.framework.storefront_collections import CollectionProvider
from app.framework.storefront_runtime import SourceContext,SourceUnavailable
from app.platform.tenancy.context import current_tenant_id
from app.platform.settings.models import StoreSetting
from app.activities.general.modules.inventory.models.product import Product,Category

SETTING_KEY='inventory_website_publication_v0'
SCHEMA='mizan.inventory-website.experimental.v0'

def publication_ids(raw):
    if raw is None:return {'products':(), 'categories':()}
    try:value=json.loads(raw)
    except (TypeError,ValueError):raise SourceUnavailable('Invalid website catalog selection.') from None
    if not isinstance(value,dict) or set(value)!={'schema','products','categories'} or value['schema']!=SCHEMA:
        raise SourceUnavailable('Invalid website catalog selection.')
    result={}
    for kind in ('products','categories'):
        ids=value[kind]
        if not isinstance(ids,list) or len(ids)>200 or any(not isinstance(x,str) for x in ids):
            raise SourceUnavailable('Invalid bounded website selection.')
        try:parsed=tuple(UUID(x) for x in ids)
        except (ValueError,TypeError):raise SourceUnavailable('Invalid catalog record identity.') from None
        if len(set(parsed))!=len(parsed):raise SourceUnavailable('Duplicate website selection.')
        result[kind]=parsed
    return result

def text_contract(source):
    fields={'name':{'type':'text','semantic':'plain_text','nullable':False,'max_length':200}}
    if source=='products':
        # Optional typed display fields. Declaring them supplies no value:
        # read() fills them only from a v1 display consent (cards.py), which
        # nothing writes until the consent-scope wording change ships.
        fields['price']={'type':'money','semantic':'display_money','nullable':True}
        fields['image']={'type':'media','semantic':'display_media','nullable':True}
    return {'schema':'mizan.collection.experimental.v0','module':'inventory','source':source,'key':'item_key',
            'fields':fields,'max_items':24}

def inventory_providers(db):
    def make(kind,model):
        async def read(context:SourceContext,limit:int,only=None):
            if current_tenant_id.get()!=context.tenant_id or 'inventory' not in context.active_modules:
                raise SourceUnavailable('Inventory website source unavailable.')
            raw=await db.scalar(select(StoreSetting.value).where(StoreSetting.tenant_id==context.tenant_id,StoreSetting.key==SETTING_KEY))
            selected=publication_ids(raw)[kind]
            if only is not None:selected=[i for i in selected if str(i) in only]
            if not selected:return []
            consent=None
            if kind=='products':
                # Absolute import: this module is also loaded standalone by the
                # integration checks (no package context), where a relative
                # import fails. Registered sys.modules entries resolve first.
                from app.activities.general.modules.inventory.storefront.cards import display_consent
                consent=await display_consent(db,context)
            # Do not even select optional fields before explicit v1 opt-in.
            # The name prints in the page language: its other language travels
            # with the name, not with the display opt-ins
            # (docs/studio-consent-scope-v4-name-languages.md); categories too (E1-06).
            columns=[model.id,model.name,model.name_en]
            if consent is not None and consent['show_price']:columns.append(Product.retail_price)
            if consent is not None and consent['show_image']:columns.append(Product.image_url)
            query=select(*columns).where(model.tenant_id==context.tenant_id,model.id.in_(selected))
            if kind=='products':
                from .medicines import on_site
                query=query.where(on_site())
            # Stable UUID ordering, no result joins or raw/private row serialization.
            rows=(await db.execute(query.order_by(model.id).limit(limit))).all()
            result=[]
            for row in rows:
                key,name=row[0],row[1]
                if not isinstance(name,str) or not name.strip() or len(name)>200:
                    raise SourceUnavailable('Selected catalog text exceeds reviewed bound.')
                extra=list(row[2:])
                from app.framework.storefront_values import product_name_for_language
                name=product_name_for_language(name,extra.pop(0),context.language)
                item={'item_key':str(key),'name':name}
                if kind=='products':
                    item['price']=None
                    item['image']=None
                    if consent is not None and str(key) in {str(p) for p in consent['products']}:
                        optional=list(extra)
                        if consent['show_price']:
                            from app.framework.storefront_values import price_value
                            item['price']=price_value(optional.pop(0),consent['currency'])
                        if consent['show_image']:
                            url=optional.pop(0)
                            if url:
                                from app.framework.files import WorkspaceFile
                                record=await db.scalar(select(WorkspaceFile.id).where(
                                    WorkspaceFile.tenant_id==context.tenant_id,
                                    WorkspaceFile.kind=='product_image',
                                    WorkspaceFile.owner_id==str(key),
                                    WorkspaceFile.url==url,
                                    WorkspaceFile.content_type.in_(['image/png','image/jpeg','image/gif','image/webp'])))
                                if record is None:
                                    raise SourceUnavailable('Product image provenance unavailable.')
                                from app.framework.storefront_values import media_value
                                item['image']=media_value(url,name,context.tenant_id)
                result.append(item)
            return result
        async def pick(context:SourceContext,keys):return await read(context,len(keys),frozenset(keys))
        async def find(context:SourceContext,words,limit):
            return await find_products(db,context,words,limit)
        return CollectionProvider(text_contract(kind),read,pick=pick,find=find if kind=='products' else None,says=
                                  {'name':PRODUCTS,'first':{'ar':'منتجات من الموقع','en':'Products on the site'},'link':{'ar':'منتج','en':'A product'}} if kind=='products' else None)
    from app.activities.general.modules.inventory.storefront.rows import PRODUCTS,find_products,row_providers
    return (make('products',Product),make('categories',Category),category_products_provider(db),shop_categories_provider(db),*row_providers(db))


# Route-selected category contents (Phase 3 category templates). The category
# identity is SourceContext.route_item, server-set from the validated visitor
# URL segment only. read_category_products owns the consent gate: a recorded
# v4 policy is required for EVERY audience and the category must be in the
# workspace's publication allowlist; otherwise the list is empty.
_CATEGORY_PRODUCTS_CONTRACT = {'schema': 'mizan.collection.experimental.v0', 'module': 'inventory',
                               'source': 'category_products', 'key': 'item_key',
                               'fields': {'name': {'type': 'text', 'semantic': 'plain_text', 'nullable': False, 'max_length': 200},
                                          'price': {'type': 'money', 'semantic': 'display_money', 'nullable': True},
                                          'image': {'type': 'media', 'semantic': 'display_media', 'nullable': True}},
                               'max_items': 24}


def category_products_provider(db):
    async def read(context: SourceContext, limit: int):
        if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
            raise SourceUnavailable('Inventory website source unavailable.')
        if context.route_item is None:
            return []
        from app.activities.general.modules.inventory.storefront.cards import read_category_products
        return await read_category_products(db, context, context.route_item, limit)
    return CollectionProvider(_CATEGORY_PRODUCTS_CONTRACT, read)


# The categories a visitor can browse, for the site's own bars and menus (ADR-021, PLAN M1-20): on the
# site, holding something it shows, in the owner's order (cards.site_categories, which today's header
# reads). `categories` above is every selected one by identity, for the pages that repeat over it.
_SHOP_CATEGORIES_CONTRACT = {'schema': 'mizan.collection.experimental.v0', 'module': 'inventory',
                             'source': 'shop_categories', 'key': 'item_key',
                             'fields': {'name': {'type': 'text', 'semantic': 'plain_text', 'nullable': False, 'max_length': 200}},
                             'max_items': 24}


def shop_categories_provider(db):
    async def read(context: SourceContext, limit: int):
        if current_tenant_id.get() != context.tenant_id or 'inventory' not in context.active_modules:
            raise SourceUnavailable('Inventory website source unavailable.')
        from app.activities.general.modules.inventory.storefront.cards import site_categories
        from app.framework.storefront_values import product_name_for_language
        return [{'item_key': r['id'], 'name': product_name_for_language(r['name'], r['name_en'], context.language)}
                for r in await site_categories(db, context, limit)]
    from app.activities.general.modules.inventory.storefront.rows import CATEGORIES_SAID
    return CollectionProvider(_SHOP_CATEGORIES_CONTRACT, read, says={'name': CATEGORIES_SAID, 'first': {'ar': 'كل الفئات', 'en': 'Every category'},
                                                                     'link': {'ar': 'فئة منتجات', 'en': 'A product category'}})
