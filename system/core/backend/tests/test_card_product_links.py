"""A product card's own link: the name and the picture lead to that product's page.

The storefront is only navigable if a card leads somewhere. The card surface itself cannot be
the link (it holds add-to-cart, and a link inside a link is not valid HTML), so the two things
a visitor reaches for - the product's name and its picture - carry the product's public address
instead. The address is written only when the workspace publishes a product page, so a card
never links into a 404, and a route card is already on that product's page and gets no self-link.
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
from app.framework.storefront_runtime import ProviderRegistry, SourceContext  # noqa: E402
from app.framework.storefront_values import media_value, money_value  # noqa: E402
from app.platform.site.render import render_document  # noqa: E402
from app.platform.site.storefront import card_projection as p  # noqa: E402
from app.platform.site.storefront import card_runtime as c  # noqa: E402

A = UUID('00000000-0000-4000-8000-000000000001')
PRODUCT = 'b2c075bd-43bd-5924-a645-d53079717d60'
SLUG = 'msi-modern-15'
IMAGE = media_value('/uploads/t/00000000-0000-4000-8000-000000000001/product_image/msi.png',
                    'MSI Modern 15', A)
LIST = {'module': 'inventory', 'source': 'website_cards', 'mode': 'list', 'per_page': 12,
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
                    'content': {'en': copy.deepcopy(plan or LIST)}}
    row = node('n_row000', 'columns', [card])
    row['settings'] = {'mobile': {'stack': True}}
    return node('n_root00', 'section', [row])


def bare(page):
    """The same page as the card planner leaves it: the card envelope is popped before the
    projection ever sees the tree, so a direct projection call takes the tree without it."""
    out = copy.deepcopy(page)

    def strip(node):
        node.pop('card', None)
        for child in node.get('children', []):
            strip(child)

    strip(out)
    return out


def row(**extra):
    out = {'item_key': PRODUCT, 'name': 'MSI Modern 15',
           'price': money_value('37495.00', 'EGP'), 'image': dict(IMAGE)}
    out.update(extra)
    return out


def ctx(language='en'):
    return SourceContext(A, language, frozenset({'inventory'}))


class CardLinkTests(unittest.TestCase):
    def test_the_name_and_the_picture_lead_to_the_product_page(self):
        out = p.project_cards(bare(tree()), {'template_id': 'n_card00', **LIST}, [row(slug=SLUG)], ctx())
        self.assertEqual(page_problems(out, ('en', 'ar')), [])
        html = render_document(out, {}, lang='en', link_base='/site/allwirya')
        # Both targets carry the site-prefixed canonical address, and the card still sells.
        self.assertEqual(html.count('href="/site/allwirya/product/msi-modern-15"'), 2)
        self.assertIn('MSI Modern 15', html)
        self.assertIn('37495.00 EGP', html)
        self.assertIn('Add to cart', html)

    def test_no_published_product_page_means_no_link(self):
        # The reader attaches no address when the workspace has no public product page, and a
        # card without one renders exactly as it did before: no anchor, nothing to click.
        out = p.project_cards(bare(tree()), {'template_id': 'n_card00', **LIST}, [row()], ctx())
        html = render_document(out, {}, lang='en', link_base='/site/allwirya')
        self.assertNotIn('/product/', html)
        self.assertIn('MSI Modern 15', html)

    def test_a_route_card_does_not_link_to_itself(self):
        route = {'module': 'inventory', 'source': 'website_cards', 'mode': 'route',
                 'targets': dict(LIST['targets'])}
        out = p.project_cards(bare(tree(route)), {'template_id': 'n_card00', **route}, [row()], ctx())
        html = render_document(out, {}, lang='en', link_base='/site/allwirya')
        self.assertNotIn('/product/', html)
        self.assertIn('MSI Modern 15', html)

    def test_a_malformed_address_is_refused_before_it_is_rendered(self):
        for slug in ('MSI Modern', '/product/x', 'a/b', 'x?y=1', 'a' * 121, 7):
            with self.assertRaises(p.ProjectionInvalid):
                p.project_cards(bare(tree()), {'template_id': 'n_card00', **LIST}, [row(slug=slug)], ctx())

    def test_a_hidden_picture_carries_no_link(self):
        out = p.project_cards(bare(tree()), {'template_id': 'n_card00', **LIST},
                              [row(slug=SLUG, image=None)], ctx())
        html = render_document(out, {}, lang='en', link_base='/site/allwirya')
        # The picture is not laid out at all, so only the name is a target.
        self.assertEqual(html.count('href="/site/allwirya/product/msi-modern-15"'), 1)


class LinkGateTests(unittest.IsolatedAsyncioTestCase):
    async def resolve(self, published):
        read = AsyncMock(return_value=[row(slug=SLUG)])
        page = AsyncMock(return_value=([row(slug=SLUG)], 1, 1))
        with patch.object(c, 'scalar_registry', return_value=ProviderRegistry(())), \
                patch.object(c, 'read_catalogue_page', page), \
                patch.object(c, 'product_page_published', AsyncMock(return_value=published)):
            await c.resolve_cards(AsyncMock(), tree(), ctx())
        return page

    async def test_the_reader_is_told_to_link_only_when_the_page_is_public(self):
        self.assertEqual((await self.resolve(True)).await_args.kwargs.get('link_page'), True)
        self.assertEqual((await self.resolve(False)).await_args.kwargs.get('link_page'), False)

    async def test_a_signed_out_render_asks_the_tenant_once(self):
        # No database handle means no answer, and no answer means no link: fail closed.
        self.assertFalse(await c.product_page_published(None, ctx()))
