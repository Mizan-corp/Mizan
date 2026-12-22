"""A visitor's category page sells (ADR-017 D2.7.1).

A category page (the v2 category repeat), served at /site/<slug>/category/c/<id>: each product card
links the product's own page (/product/<slug>, under the site prefix) and carries a live
add-to-cart form, in Arabic and in English. The database is mocked like test_public_item_routes;
the readers behind the consent gate are patched to return the category's consented products.
"""
import os
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.platform.tenancy.context import current_tenant_id  # noqa: E402
from website_api.routers import public_pages as pp  # noqa: E402

TID = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
CAT = 'd4e297df-65df-7b46-c867-f75291939f82'
P1 = 'b2c075bd-43bd-5924-a645-d53079717d60'
P2 = 'c3d186ce-54ce-4a35-b756-e64180828e71'


def node(i, t, children=None, content=None, settings=None):
    return {'id': i, 'type': t, 'settings': settings or {}, 'content': content or {},
            **({'children': children} if children is not None else {})}


def category_page():
    """A category page as the Studio builds one: a heading, then one card template column that
    repeats the route category's products (v2 category repeat)."""
    plan = {'module': 'inventory', 'source': 'category_products', 'category': 'route', 'limit': 24,
            'on_missing': 'hide'}
    template = node('n_card00', 'column', [
        node('n_image0', 'image', content={'ar': {'alt': 'صورة المنتج'}, 'en': {'alt': 'Product photo'}},
             settings={'desktop': {'frame': 'square', 'rounded': True}}),
        node('n_name00', 'heading', content={'ar': {'text': 'اسم المنتج'}, 'en': {'text': 'Product name'}}),
        node('n_price0', 'text', content={'ar': {'html': '<p>السعر</p>'}, 'en': {'html': '<p>Price</p>'}}),
    ])
    template['repeat'] = {'schema': 'mizan.page-repeat.experimental.v2',
                          'slots': {'heading': 'name', 'text': 'price', 'image': 'image'},
                          'content': {'ar': plan, 'en': plan}}
    tree = node('n_root00', 'section', [
        node('n_head00', 'columns', [node('n_headc0', 'column', [
            node('n_title0', 'heading', content={'ar': {'text': 'تسوّق بالفئة'}, 'en': {'text': 'Shop by category'}})])]),
        node('n_list00', 'columns', [template], settings={'desktop': {'columns': 1}, 'mobile': {'stack': True}}),
    ])
    return types.SimpleNamespace(slug='category', titles={'ar': 'القسم', 'en': 'Category'}, published_tree=tree)


def consented(names):
    async def read(db, context, category_id, limit):
        assert category_id == CAT
        return [{'item_key': key, 'name': name, 'price': None, 'image': None} for key, name in names]
    return read


class VisitorCategoryPage(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.token = current_tenant_id.set(TID)

    def tearDown(self):
        current_tenant_id.reset(self.token)

    async def render(self, lang, published=True):
        from app.activities.general.modules.inventory.storefront import cards
        with patch('app.platform.site.service.check_bound_tree', AsyncMock()), \
                patch.object(pp, 'get_active_modules', AsyncMock(return_value=['inventory'])), \
                patch('app.platform.site.storefront.registry.route_availability',
                      lambda db: AsyncMock(return_value=True)), \
                patch.object(cards, 'read_category_products', consented([(P1, 'MSI Modern 15'), (P2, 'HP 15')])), \
                patch('app.platform.site.storefront.card_runtime.product_page_published',
                      AsyncMock(return_value=published)), \
                patch.object(cards, '_public_slugs', AsyncMock(return_value={P1: 'msi-modern-15', P2: 'hp-15'})):
            return await pp._render_public(AsyncMock(), category_page(), {}, TID,
                                           f'https://sites.example/site/wirya/category/c/{CAT}',
                                           link_base='/site/wirya', lang_override=lang, route_item=CAT,
                                           route_kind='c', cart_add_base='/cart/wirya/category/add',
                                           site_root='/site/wirya')

    async def test_cards_link_their_product_page_and_add_to_the_cart(self):
        for lang in ('ar', 'en'):
            with self.subTest(lang=lang):
                html = await self.render(lang)
                self.assertIn('MSI Modern 15', html)
                self.assertIn('/site/wirya/product/msi-modern-15', html)
                self.assertIn('/site/wirya/product/hp-15', html)
                self.assertEqual(html.count('class="mz-addcart" method="post"'), 2)
                self.assertIn('action="/cart/wirya/category/add?lang=%s"' % lang, html)
                self.assertIn('name="product" value="%s"' % P1, html)
        self.assertIn('أضف إلى السلة', await self.render('ar'))

    async def test_no_published_product_page_means_no_link_but_still_a_cart_button(self):
        html = await self.render('ar', published=False)
        self.assertNotIn('/product/', html)
        self.assertEqual(html.count('class="mz-addcart" method="post"'), 2)


if __name__ == '__main__':
    unittest.main()
