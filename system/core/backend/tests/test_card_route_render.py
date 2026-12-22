"""The product route page: a card column that reads the product the visitor's address names.

The storefront's product detail page is the page whose slug is product, served at
/product/<slug>. Its card column declares mode 'route' and reads one record through
read_route_item - the same consent and publication gate the element-level route binding uses -
instead of repeating a listing or a fixed selection.
"""
import copy
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models  # noqa: E402

load_all_models()
from app.framework.manifest import page_problems  # noqa: E402
from app.framework.storefront_runtime import ProviderRegistry, SourceContext, SourceUnavailable  # noqa: E402
from app.framework.storefront_values import money_value  # noqa: E402
from app.platform.site.render import render_document  # noqa: E402
from app.platform.site.storefront import card_runtime as c  # noqa: E402

A = UUID('00000000-0000-4000-8000-000000000001')
PRODUCT = 'b2c075bd-43bd-5924-a645-d53079717d60'
ROUTE = {'module': 'inventory', 'source': 'website_cards', 'mode': 'route',
         'targets': {'name': 'n_name00', 'price': 'n_price0', 'image': 'n_image0'}}


def node(i, t, children=None, content=None):
    return {'id': i, 'type': t, 'settings': {}, 'content': content or {},
            **({'children': children} if children is not None else {})}


def tree(plan=None):
    card = node('n_card00', 'column', [
        node('n_name00', 'heading', content={'en': {'text': 'NEVER NAME'}}),
        node('n_price0', 'text', content={'en': {'html': '<p>NEVER PRICE</p>'}}),
        node('n_image0', 'image', content={'en': {'src': '/never-image.png', 'alt': 'NEVER IMAGE'}}),
    ])
    card['card'] = {'schema': 'mizan.page-card.experimental.v0',
                    'content': {'en': copy.deepcopy(plan or ROUTE)}}
    row = node('n_row000', 'columns', [card])
    row['settings'] = {'mobile': {'stack': True}}
    return node('n_root00', 'section', [row])


def ctx(route_item=PRODUCT, language='en'):
    return SourceContext(A, language, frozenset({'inventory'}), route_item=route_item)


class RouteCardRenderTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_card_lays_out_the_product_the_address_names(self):
        read = AsyncMock(return_value={'name': 'MSI Modern 15', 'price': money_value('37495.00', 'EGP'),
                                       'image': None})
        with patch.object(c, 'scalar_registry', return_value=ProviderRegistry(())), \
                patch.object(c, 'read_route_item', read):
            out, _ = await c.resolve_cards(None, tree(), ctx())
        self.assertEqual(page_problems(out, ('en', 'ar')), [])
        html = render_document(out, {}, lang='en')
        self.assertIn('MSI Modern 15', html)
        self.assertIn('37495.00 EGP', html)
        # The authored placeholder copy is replaced, never shown next to the record.
        for value in ['NEVER', 'never-image']:
            self.assertNotIn(value, html)
        read.assert_awaited_once()

    async def test_no_address_item_lays_out_no_card(self):
        read = AsyncMock()
        with patch.object(c, 'scalar_registry', return_value=ProviderRegistry(())), \
                patch.object(c, 'read_route_item', read):
            out, _ = await c.resolve_cards(None, tree(), ctx(route_item=None))
        self.assertEqual(out['children'], [])
        read.assert_not_awaited()

    async def test_a_refused_record_lays_out_no_card(self):
        # The gate answered "not available" (unconsented, inactive, or outside the allowlist).
        read = AsyncMock(return_value=None)
        with patch.object(c, 'scalar_registry', return_value=ProviderRegistry(())), \
                patch.object(c, 'read_route_item', read):
            out, _ = await c.resolve_cards(None, tree(), ctx())
        self.assertEqual(out['children'], [])

    async def test_a_loose_route_plan_is_refused_before_any_read(self):
        loose = dict(ROUTE, limit=3)
        read = AsyncMock()
        with patch.object(c, 'scalar_registry', return_value=ProviderRegistry(())), \
                patch.object(c, 'read_route_item', read):
            with self.assertRaises(SourceUnavailable):
                await c.resolve_cards(None, tree(loose), ctx())
        read.assert_not_awaited()
