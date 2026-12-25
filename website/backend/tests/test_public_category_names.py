"""The storefront's category links carry both names (E1-06, ERP-GAPS G5).

The public route gives the header bar and footer the shop's categories with their English names. A
header with bar links of its own still gets the list when one of its links names a category, so that
link can show the English name on English pages; a header whose own links name no category needs no
list and the route reads nothing.
"""
import unittest
import uuid
from unittest.mock import AsyncMock, patch

from website_api.routers import public_pages as pp

THEME = {"storefront": {"version": 1}}
ROWS = [{"id": "11111111-1111-4111-8111-111111111111", "name": "لابتوبات", "name_en": "Laptops"},
        {"id": "22222222-2222-4222-8222-222222222222", "name": "شاشات", "name_en": None}]


class ShopCategoriesTests(unittest.IsolatedAsyncioTestCase):
    async def call(self, theme):
        read = AsyncMock(return_value=ROWS)
        with patch.object(pp, "_activation", AsyncMock(return_value=object())), \
                patch.object(pp, "get_active_modules", AsyncMock(return_value=["inventory", "website"])), \
                patch("app.activities.general.modules.inventory.storefront.cards.site_categories", read):
            return await pp._shop_categories(AsyncMock(), "shop.test", "s", uuid.uuid4(), theme), read

    async def test_the_shops_categories_carry_both_names(self):
        links, _ = await self.call(THEME)
        self.assertEqual(links[0], {"label": "لابتوبات", "labels": {"ar": "لابتوبات", "en": "Laptops"},
                                    "href": "/category/c/" + ROWS[0]["id"]})
        self.assertEqual(links[1]["labels"], {"ar": "شاشات"})

    async def test_own_bar_links_to_a_category_still_get_the_list(self):
        theme = {**THEME, "header": {"bar_links": [{"label": "لابتوبات", "href": "/category/c/" + ROWS[0]["id"]}]}}
        links, read = await self.call(theme)
        self.assertEqual(len(links), 2)
        read.assert_awaited()

    async def test_own_bar_links_to_anything_else_read_nothing(self):
        theme = {**THEME, "header": {"bar_links": [{"label": "العروض", "href": "/offers"}]}}
        links, read = await self.call(theme)
        self.assertIsNone(links)
        read.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
