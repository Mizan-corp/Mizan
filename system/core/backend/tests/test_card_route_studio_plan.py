"""The Studio's "Product from the page link" card, checked against the backend that serves it.

nativeRouteCard.fixture.json holds the tree the Studio writes for a route card (its vitest proves
changeCard produces exactly `source`) and the trees this backend lays out for it (`projected`,
`bound_projected`, which the Studio's own projection check accepts in the same vitest). The
Studio once refused its own route plan ("Invalid card plan.") because nothing tied the two
sides together; this test is that tie from the backend side.
"""
import copy
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.models.registry import load_all_models  # noqa: E402

load_all_models()
from app.activities.general.modules.inventory.storefront import cards as inventory_cards  # noqa: E402
from app.framework.manifest import page_card_problems, page_problems  # noqa: E402
from app.framework.storefront_runtime import ProviderRegistry, SourceContext  # noqa: E402
from app.framework.storefront_values import media_value, money_value  # noqa: E402
from app.platform.site import service  # noqa: E402
from app.platform.site.storefront import card_runtime as c  # noqa: E402
from app.platform.site.storefront import router as data_router  # noqa: E402
from app.platform.site.storefront.bindings import resolve_tree  # noqa: E402
from app.platform.site.storefront.card_projection import checked_card_template  # noqa: E402
from app.platform.site.storefront.item_bindings import ScopedItems  # noqa: E402

FIXTURE = json.loads((ROOT.parents[1] / 'erp/frontend/src/platform/site/studio/nativeRouteCard.fixture.json')
                     .read_text(encoding='utf-8'))
A = UUID('00000000-0000-4000-8000-000000000001')
PRODUCT = FIXTURE['product']
NAMES = FIXTURE['names']


def ctx(language, route_item=PRODUCT):
    return SourceContext(A, language, frozenset({'inventory'}), route_item=route_item)


def column(tree):
    return tree['children'][0]['children'][0]


def row(language, item_key=PRODUCT):
    return {'id': item_key, 'name': NAMES[language], 'price': money_value('37495.00', 'EGP'),
            'image': media_value(f'/uploads/t/{A}/product_image/msi.png', NAMES[language], A)}


class StudioRoutePlanTests(unittest.IsolatedAsyncioTestCase):
    def test_the_studio_plan_is_the_exact_route_plan(self):
        card = column(FIXTURE['source'])['card']
        self.assertEqual(page_card_problems(card, 'column', ('en', 'ar')), [])
        self.assertEqual(set(card['content']), {'en', 'ar'})
        static = copy.deepcopy(FIXTURE['source'])
        del column(static)['card']
        for plan in card['content'].values():
            self.assertEqual(plan['mode'], 'route')
            _, parent, template = checked_card_template(static, {'template_id': column(static)['id'], **plan})
            self.assertEqual(template['id'], 'n_card0001')
            self.assertEqual(len(parent['children']), 1)

    async def test_the_backend_lays_out_the_studio_plan_as_the_studio_expects(self):
        for language in ('en', 'ar'):
            sample = row(language)
            read = AsyncMock(return_value={k: sample[k] for k in ('name', 'price', 'image')})
            with patch.object(c, 'scalar_registry', return_value=ProviderRegistry(())), \
                    patch.object(c, 'read_route_item', read):
                out, _ = await c.resolve_cards(None, copy.deepcopy(FIXTURE['source']), ctx(language))
            self.assertEqual(page_problems(out, ('en', 'ar')), [])
            self.assertEqual(out, FIXTURE['projected'][language], language)
            kinds = [n['type'] for n in column(out)['children']]
            self.assertEqual(kinds, ['heading', 'text', 'image', 'add_to_cart', 'wishlist_toggle'])

    async def test_page_link_elements_resolve_as_the_studio_expects(self):
        for language in ('en', 'ar'):
            async def read(db, context, item_key, fields, language=language):
                data = row(language, item_key)
                return {f: data[f] for f in fields}
            with patch.object(inventory_cards, 'read_route_item', read):
                out = await resolve_tree(copy.deepcopy(FIXTURE['bound']), ProviderRegistry(()), ctx(language),
                                         lambda t: page_problems(t, ('en', 'ar')), ScopedItems(None))
            self.assertEqual(out, FIXTURE['bound_projected'][language], language)

    def test_a_route_card_reads_the_url_product_like_a_route_element(self):
        # The visitor's missing-record notice and the publish-approval probe both key on this.
        self.assertEqual(service.route_references(FIXTURE['source'])['p'], {('inventory', 'products')})
        self.assertEqual(service.route_references(FIXTURE['seed']), {'p': set(), 'c': set()})


class CanvasSampleProductTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_canvas_lays_out_a_real_product_for_a_route_card(self):
        sample = AsyncMock(return_value=[PRODUCT, 'c0ffee00-0000-4000-8000-000000000002'])
        with patch('app.platform.site.storefront.registry.route_probe', return_value=sample):
            out = await data_router._sample_route_item(None, ctx('ar', None), FIXTURE['source'])
        self.assertEqual(out.route_item, PRODUCT)
        self.assertEqual(out.language, 'ar')
        self.assertEqual(out.audience, 'preview')
        sample.assert_awaited_once()

    async def test_page_link_elements_get_the_sample_too(self):
        sample = AsyncMock(return_value=[PRODUCT])
        with patch('app.platform.site.storefront.registry.route_probe', return_value=sample):
            out = await data_router._sample_route_item(None, ctx('en', None), FIXTURE['bound'])
        self.assertEqual(out.route_item, PRODUCT)

    async def test_no_page_link_read_or_no_consented_product_leaves_the_canvas_as_it_was(self):
        sample = AsyncMock(return_value=[PRODUCT])
        with patch('app.platform.site.storefront.registry.route_probe', return_value=sample):
            out = await data_router._sample_route_item(None, ctx('en', None), FIXTURE['seed'])
        self.assertIsNone(out.route_item)
        sample.assert_not_awaited()
        empty = AsyncMock(return_value=[])
        with patch('app.platform.site.storefront.registry.route_probe', return_value=empty):
            out = await data_router._sample_route_item(None, ctx('en', None), FIXTURE['source'])
        self.assertIsNone(out.route_item)


if __name__ == '__main__':
    unittest.main()
