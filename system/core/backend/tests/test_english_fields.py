"""English fields on the shop's chrome and the Help Desk's edit guard (E1-06, ERP-GAPS G5).

- The storefront header bar and footer list the shop's categories with both names: an English page
  shows the English one, and a category with none keeps its Arabic.
- A header's own bar link to a category, saved with its name alone (the Simple Studio's build), takes
  the category's English name on English pages; the label the owner saved stays on Arabic pages, and
  a link the owner already translated, or one to anything else, is left alone.
- A service saved before its English description existed is edited without a false 409.
"""
import types
import unittest
import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

from app.models.registry import load_all_models

load_all_models()

from app.activities.general.modules.inventory.storefront import cards  # noqa: E402
from app.platform.site import render  # noqa: E402

LAPTOPS = {"id": "11111111-1111-4111-8111-111111111111", "name": "لابتوبات", "name_en": "Laptops"}
SCREENS = {"id": "22222222-2222-4222-8222-222222222222", "name": "شاشات", "name_en": None}


class CategoryLinksTests(unittest.TestCase):
    def test_both_names_per_language_with_the_arabic_as_the_plain_label(self):
        links = cards.category_links([LAPTOPS, SCREENS])
        self.assertEqual(links[0], {"label": "لابتوبات", "labels": {"ar": "لابتوبات", "en": "Laptops"},
                                    "href": "/category/c/" + LAPTOPS["id"]})
        self.assertEqual(links[1]["labels"], {"ar": "شاشات"})

    def test_the_bar_shows_the_page_languages_name(self):
        links = cards.category_links([LAPTOPS, SCREENS])
        self.assertEqual([label for _, label in render._theme_links(render._shop_categories({}, links), lang="en")],
                         ["Laptops", "شاشات"])
        self.assertEqual([label for _, label in render._theme_links(render._shop_categories({}, links), lang="ar")],
                         ["لابتوبات", "شاشات"])


class SavedBarLinksTests(unittest.TestCase):
    def setUp(self):
        self.live = cards.category_links([LAPTOPS, SCREENS])

    def labels(self, header, lang):
        return [label for _, label in render._theme_links(render._shop_categories(header, self.live), lang=lang)]

    def test_a_saved_category_link_takes_the_english_name(self):
        header = {"bar_links": [{"label": "اللابتوبات", "href": "/category/c/" + LAPTOPS["id"]},
                                {"label": "شاشات", "href": "/category/c/" + SCREENS["id"]}]}
        self.assertEqual(self.labels(header, "en"), ["Laptops", "شاشات"])
        # The Arabic page keeps the owner's own words.
        self.assertEqual(self.labels(header, "ar"), ["اللابتوبات", "شاشات"])

    def test_translated_links_and_other_links_are_left_alone(self):
        header = {"bar_links": [
            {"label": "لابتوبات", "labels": {"ar": "لابتوبات", "en": "Notebooks"}, "href": "/category/c/" + LAPTOPS["id"]},
            {"label": "العروض", "href": "/offers"}]}
        self.assertEqual(self.labels(header, "en"), ["Notebooks", "العروض"])

    def test_no_shop_list_keeps_the_saved_links_as_they_were(self):
        header = {"bar_links": [{"label": "لابتوبات", "href": "/category/c/" + LAPTOPS["id"]}]}
        self.assertEqual(render._shop_categories(header, None), header["bar_links"])


class OfferingEditTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_service_saved_before_the_english_description_edits_without_a_409(self):
        from app.activities.general.modules.helpdesk import router
        from app.activities.general.modules.helpdesk.schemas import OfferingUpdate

        row = types.SimpleNamespace(id=uuid.uuid4(), name="صيانة", name_en=None, description="كشف",
                                    description_en=None, starting_amount=Decimal("150.00"), currency="EGP",
                                    price_kind="starting_at", icon="", is_active=True)
        result = MagicMock()
        result.scalar_one_or_none.return_value = row
        db = AsyncMock()
        db.execute.return_value = result
        db.add = MagicMock()
        user = types.SimpleNamespace(tenant_id=uuid.uuid4(), id=uuid.uuid4(), full_name="owner")
        old = {"name": "صيانة", "name_en": "", "description": "كشف", "starting_amount": "150.00", "currency": "EGP"}
        payload = OfferingUpdate(expected=old, values={**old, "description_en": "Check-up"})
        out = await router.update_offering(row.id, payload, db, user)
        self.assertEqual((out["description"], out["description_en"]), ("كشف", "Check-up"))
        db.commit.assert_awaited()


if __name__ == "__main__":
    unittest.main()
