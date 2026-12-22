"""A category page's cards sell, like every product card (ADR-017 D2.7.1).

A v2 category repeat used to lay out name, price and picture only: no link to the product's
page and no add-to-cart, so a category page was a dead end. Each card now carries the same two
entries card_projection appends to product cards (add to cart, save for later), and its name
and picture link /product/<slug> under the same rule as card sections: only when the workspace
publishes its product page and the product's address resolves back to it. Other repeats (the
v1 product list, Help Desk, navigation) are unchanged.
"""
import os
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models  # noqa: E402

load_all_models()
from app.framework import manifest  # noqa: E402
from app.framework.storefront_collections import CollectionProvider, CollectionRuntime  # noqa: E402
from app.framework.storefront_runtime import SourceContext, SourceUnavailable  # noqa: E402
from app.platform.site.render import render_document  # noqa: E402
from app.platform.site.storefront import registry  # noqa: E402
from app.platform.site.storefront.repeats import resolve_repeat  # noqa: E402
from app.platform.tenancy.context import current_tenant_id  # noqa: E402

A = uuid.UUID('00000000-0000-4000-8000-000000000001')
CAT = 'd4e297df-65df-7b46-c867-f75291939f82'
P1 = 'b2c075bd-43bd-5924-a645-d53079717d60'
P2 = 'c3d186ce-54ce-4a35-b756-e64180828e71'
IMG = '/uploads/t/%s/product_image/msi.png' % A


def contract(source):
    return {'schema': 'mizan.collection.experimental.v0', 'module': 'inventory', 'source': source, 'key': 'item_key',
            'fields': {'name': {'type': 'text', 'semantic': 'plain_text', 'nullable': False, 'max_length': 200},
                       'price': {'type': 'money', 'semantic': 'display_money', 'nullable': True},
                       'image': {'type': 'media', 'semantic': 'display_media', 'nullable': True}},
            'max_items': 24}


def row(key, name, image=IMG):
    return {'item_key': key, 'name': name,
            'price': {'schema': 'mizan.money.experimental.v0', 'amount': '37495.00', 'currency': 'EGP'},
            'image': {'schema': 'mizan.media.experimental.v0', 'src': image, 'alt': name} if image else None}


def runtime(source='category_products', links=None):
    async def read(context, limit):
        return [row(P1, 'MSI Modern 15'), row(P2, 'HP 15', image=None)]
    resolver = None
    if links is not None:
        async def resolver(context, module, source, keys):
            return {k: v for k, v in links.items() if k in keys}
    return CollectionRuntime((CollectionProvider(contract(source), read),), item_links=resolver)


def tree(schema=manifest.PAGE_REPEAT_CATEGORY_SCHEMA, source='category_products'):
    plan = {'module': 'inventory', 'source': source, 'limit': 24, 'on_missing': 'hide'}
    if schema == manifest.PAGE_REPEAT_CATEGORY_SCHEMA:
        plan['category'] = 'route'
    column = {'id': 'n_card00', 'type': 'column', 'settings': {}, 'content': {}, 'children': [
        {'id': 'n_image0', 'type': 'image', 'settings': {}, 'content': {'en': {'alt': 'x'}}},
        {'id': 'n_name00', 'type': 'heading', 'settings': {}, 'content': {'en': {'text': 'Name'}}},
        {'id': 'n_price0', 'type': 'text', 'settings': {}, 'content': {'en': {'html': '<p>x</p>'}}}],
        'repeat': {'schema': schema, 'slots': {'heading': 'name', 'text': 'price', 'image': 'image'},
                   'content': {'en': plan, 'ar': plan}}}
    return {'id': 'n_root00', 'type': 'section', 'settings': {}, 'content': {},
            'children': [{'id': 'n_row000', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [column]}]}


def cards_of(out):
    return [col for r in out['children'] for col in r['children']]


def ctx(language='en'):
    return SourceContext(A, language, frozenset({'inventory'}), route_item=CAT)


class CategoryCards(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.token = current_tenant_id.set(A)

    def tearDown(self):
        current_tenant_id.reset(self.token)

    async def test_every_card_carries_add_to_cart_and_save_for_later(self):
        out = await resolve_repeat(tree(), runtime(), ctx())
        self.assertEqual(manifest.page_problems(out, ('en', 'ar')), [])
        for card, key in zip(cards_of(out), (P1, P2)):
            kinds = [c['type'] for c in card['children']]
            self.assertEqual(kinds[-2:], ['add_to_cart', 'wishlist_toggle'])
            self.assertEqual(card['children'][-2]['content']['en'], {'label': 'Add to cart', 'product': key})
            self.assertEqual(card['children'][-2]['content']['ar'], {'label': 'أضف إلى السلة', 'product': key})
        ids = [n['id'] for card in cards_of(out) for n in [card, *card['children']]]
        self.assertEqual(len(ids), len(set(ids)))

    async def test_the_name_and_picture_link_the_product_page(self):
        out = await resolve_repeat(tree(), runtime(links={P1: 'msi-modern-15'}), ctx())
        first, second = cards_of(out)
        heading = next(c for c in first['children'] if c['type'] == 'heading')
        image = next(c for c in first['children'] if c['type'] == 'image')
        self.assertEqual(heading['content']['en']['href'], '/product/msi-modern-15')
        self.assertEqual(image['content']['en']['href'], '/product/msi-modern-15')
        # A product whose address would not resolve back to itself gets no link.
        self.assertNotIn('href', next(c for c in second['children'] if c['type'] == 'heading')['content']['en'])
        html = render_document(out, {}, lang='en', link_base='/site/wirya', cart_add_base='/cart/wirya/category/add')
        self.assertEqual(html.count('href="/site/wirya/product/msi-modern-15"'), 2)
        self.assertEqual(html.count('class="mz-addcart" method="post"'), 2)
        self.assertIn('value="%s"' % P1, html)

    async def test_without_a_published_product_page_there_is_no_link(self):
        out = await resolve_repeat(tree(), runtime(), ctx())
        self.assertNotIn('/product/', str(out))

    async def test_a_malformed_address_is_refused(self):
        for slug in ('MSI Modern', '/product/x', 'a' * 121):
            with self.assertRaises(SourceUnavailable):
                await resolve_repeat(tree(), runtime(links={P1: slug}), ctx())

    async def test_other_repeats_do_not_change(self):
        out = await resolve_repeat(tree(manifest.PAGE_REPEAT_CARD_SCHEMA, 'products'),
                                   runtime('products', links={P1: 'msi-modern-15'}), ctx())
        for card in cards_of(out):
            self.assertNotIn('add_to_cart', [c['type'] for c in card['children']])
        self.assertNotIn('/product/', str(out))


class TheRegistryLinksOnlyAPublishedProductPage(unittest.IsolatedAsyncioTestCase):
    async def test_the_gate(self):
        links = registry.product_links(AsyncMock())
        slugs = AsyncMock(return_value={P1: 'msi-modern-15'})
        with patch('app.platform.site.storefront.card_runtime.product_page_published', AsyncMock(return_value=False)), \
                patch('app.activities.general.modules.inventory.storefront.cards._public_slugs', slugs):
            self.assertEqual(await links(ctx(), 'inventory', 'category_products', [P1]), {})
        slugs.assert_not_awaited()
        with patch('app.platform.site.storefront.card_runtime.product_page_published', AsyncMock(return_value=True)), \
                patch('app.activities.general.modules.inventory.storefront.cards._public_slugs', slugs):
            self.assertEqual(await links(ctx(), 'inventory', 'category_products', [P1]), {P1: 'msi-modern-15'})
            self.assertEqual(await links(ctx(), 'inventory', 'products', [P1]), {})
            self.assertEqual(await links(ctx(), 'helpdesk', 'services', [P1]), {})

    def test_the_site_registry_registers_it(self):
        self.assertIsNotNone(registry.collection_registry(AsyncMock())._item_links)

    def test_a_resolver_must_be_callable(self):
        with self.assertRaises(ValueError):
            CollectionRuntime((), item_links='not callable')


if __name__ == '__main__':
    unittest.main()
