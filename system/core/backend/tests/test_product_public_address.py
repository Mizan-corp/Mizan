"""The product form's «عنوان الصفحة» (public address) field.

Acceptance run, 22 Dec 2026: the products API stored a slug and the website resolved
/product/<slug>, but the inventory manifest's product form never declared the field, so
no owner could set one, and every product was addressed by its Arabic name
(/product/ماوس-لوجيتك-b100-سلك). These tests pin the field on the form, the save's
normalization and refusals (the same ones the form shows inline through
GET /products/public-address), and that a rename never moves a product that has an
address of its own.
"""
import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException

from app.models.registry import load_all_models

load_all_models()

from app.activities.general.modules.inventory.schemas.product import ProductUpdate
from app.activities.general.modules.inventory.services import products as svc
from app.core.exceptions import ConflictError
from app.framework.layouts import forms

PID = uuid.UUID("b2c075bd-43bd-5924-a645-d53079717d60")


def scalars(values):
    r = MagicMock()
    r.scalars.return_value.all.return_value = list(values)
    return r


class FormFieldTests(unittest.TestCase):
    def test_the_product_form_declares_the_address_field(self):
        fields = {f["key"]: f for f in forms()["product"]["fields"]}
        self.assertIn("slug", fields)
        self.assertEqual(fields["slug"]["label"], "عنوان الصفحة")
        self.assertFalse(fields["slug"].get("hidden"))
        self.assertFalse(fields["slug"].get("locked"))

    def test_the_field_sits_right_after_the_names(self):
        keys = [f["key"] for f in forms()["product"]["fields"]]
        self.assertEqual(keys.index("slug"), keys.index("name_en") + 1)


class NormalizationTests(unittest.TestCase):
    def test_typed_addresses_are_normalized_like_the_resolver(self):
        self.assertEqual(svc.typed_slug("  Dell Latitude 5490 "), "dell-latitude-5490")
        self.assertEqual(svc.typed_slug("ماوس لوجيتك B100 (سلك)"), "ماوس-لوجيتك-b100-سلك")
        from app.activities.general.modules.inventory.storefront.cards import _public_slug_key
        for raw in ("Dell  Latitude__5490", "ماوس لوجيتك B100", "كابل اتعدّش", "a" * 130):
            self.assertEqual(svc.typed_slug(raw), _public_slug_key(raw))

    def test_a_mark_on_a_letter_never_splits_the_word(self):
        for raw, key in (("كابل اتعدّش", "كابل-اتعدش"), ("سَمّاعة", "سماعة"), ("مؤقّت أصلي", "مؤقت-أصلي"),
                         ("نيم\u200cفاصلة", "نيمفاصلة")):
            self.assertEqual(svc.typed_slug(raw), key)
        # What an address already stored holds is left as it is.
        self.assertEqual(svc.typed_slug("كابل-اتعد-ش"), "كابل-اتعد-ش")

    def test_a_rename_remembers_the_address_the_marks_had_split(self):
        self.assertEqual(svc.previous_addresses(None, "اتعدّش", None, None, "كابل"), ["اتعدش", "اتعد-ش"])
        self.assertIsNone(svc.previous_addresses(None, "اتعدّش", None, None, "اتعدش"))

    def test_nothing_typed_means_no_address(self):
        for raw in (None, "", "   "):
            self.assertIsNone(svc.typed_slug(raw))

    def test_an_address_with_no_letter_or_digit_is_refused_not_dropped(self):
        for raw in ("---", "!!", "٫٫"):
            with self.assertRaises(HTTPException) as cm:
                svc.typed_slug(raw)
            self.assertEqual(cm.exception.status_code, 422)
            self.assertEqual(cm.exception.detail, svc.SLUG_NEEDS_TEXT)


class UniquenessTests(unittest.IsolatedAsyncioTestCase):
    async def test_another_products_address_is_refused_by_name(self):
        db = AsyncMock()
        db.scalar.return_value = "ماوس لوجيتك"
        with self.assertRaises(ConflictError) as cm:
            await svc.ensure_slug_free(db, "mouse", PID)
        self.assertEqual(cm.exception.detail, "عنوان الصفحة «mouse» مستخدم للصنف «ماوس لوجيتك»")
        db.execute.assert_not_called()

    async def test_another_products_name_address_is_refused_too(self):
        # A stored address wins over a name, so taking it would move that product's page.
        db = AsyncMock()
        db.scalar.return_value = None
        db.execute.return_value = scalars(["Logitech B100 Mouse", "Logitech B100"])
        with self.assertRaises(ConflictError) as cm:
            await svc.ensure_slug_free(db, "logitech-b100", PID)
        self.assertIn("«Logitech B100»", cm.exception.detail)
        sql = str(db.execute.call_args.args[0])
        self.assertIn("products.slug IS NULL", sql)
        self.assertIn("products.is_active", sql)

    async def test_a_free_address_passes(self):
        db = AsyncMock()
        db.scalar.return_value = None
        db.execute.return_value = scalars(["Logitech B100 Mouse"])
        await svc.ensure_slug_free(db, "logitech-b100", PID)


class PublicAddressHintTests(unittest.IsolatedAsyncioTestCase):
    BASE = "https://shop.example/site/shop/product/"

    async def hint(self, slug, name="ماوس لوجيتك B100", free=True):
        db = AsyncMock()
        base = AsyncMock(return_value=self.BASE)
        guard = AsyncMock(side_effect=None if free else ConflictError("عنوان الصفحة «x» مستخدم للصنف «y»"))
        with patch("app.platform.site.service.public_product_base", new=base), \
             patch.object(svc, "ensure_slug_free", new=guard):
            return await svc.public_address(db, slug, name, PID), guard

    async def test_typed_address_shows_as_saved_with_the_full_base(self):
        out, guard = await self.hint("Logitech B100")
        self.assertEqual(out, {"base": self.BASE, "slug": "logitech-b100", "from_name": False, "error": None})
        guard.assert_awaited_once()
        self.assertEqual(guard.call_args.args[1:], ("logitech-b100", PID))

    async def test_without_an_address_the_name_address_shows(self):
        out, guard = await self.hint("")
        self.assertEqual(out, {"base": self.BASE, "slug": "ماوس-لوجيتك-b100", "from_name": True, "error": None})
        guard.assert_not_awaited()

    async def test_refusals_come_back_as_the_saves_own_messages(self):
        out, _ = await self.hint("---")
        self.assertEqual(out["error"], svc.SLUG_NEEDS_TEXT)
        out, _ = await self.hint("x", free=False)
        self.assertEqual(out["error"], "عنوان الصفحة «x» مستخدم للصنف «y»")


class PublicProductBaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_base_names_the_workspace_site_and_none_without_a_host(self):
        from app.platform.site import service
        with patch.object(service, "_site_slug", new=AsyncMock(return_value="wirya")), \
             patch.object(service, "_public_host_for", return_value="wirya.example"):
            self.assertEqual(await service.public_product_base(AsyncMock()), "https://wirya.example/site/wirya/product/")
        # On the shop's own host the address is the clean one (PLAN M1-09a).
        with patch.object(service, "_site_slug", new=AsyncMock(return_value="wirya")), \
             patch("app.core.config.settings.PUBLIC_SITE_HOST", "{slug}-c.example"):
            self.assertEqual(await service.public_product_base(AsyncMock()), "https://wirya-c.example/product/")
            self.assertEqual(service.public_address("wirya-c.example", "wirya"), "https://wirya-c.example/")
            self.assertEqual(service.public_address("wirya-c.example", "wirya", "about"), "https://wirya-c.example/about")
        with patch.object(service, "_site_slug", new=AsyncMock(return_value="wirya")), \
             patch.object(service, "_public_host_for", return_value=""):
            self.assertIsNone(await service.public_product_base(AsyncMock()))
        with patch.object(service, "_site_slug", new=AsyncMock(side_effect=HTTPException(409, "no slug"))):
            self.assertIsNone(await service.public_product_base(AsyncMock()))


class RenameKeepsTheAddressTests(unittest.IsolatedAsyncioTestCase):
    """Once a product has an address of its own, renaming it never moves its page."""

    async def update(self, product, data):
        db = AsyncMock()
        found = MagicMock()
        found.scalar_one_or_none.return_value = product
        db.execute.return_value = found
        user = SimpleNamespace(id=uuid.uuid4(), full_name="Owner")
        guard = AsyncMock()
        with patch.object(svc, "audit_log", new=AsyncMock()), \
             patch.object(svc, "_commit_or_conflict", new=AsyncMock()), \
             patch.object(svc, "ensure_slug_free", new=guard), \
             patch.object(svc, "ensure_barcode_free", new=AsyncMock()), \
             patch("app.platform.community.events.publish", new=AsyncMock(return_value=[])), \
             patch("app.platform.community.events.deliver_soon"):
            await svc.update_product(db, PID, data, user)
        return guard

    def product(self, slug):
        return SimpleNamespace(id=PID, name="ماوس", slug=slug, code=None, barcode=None, is_active=True,
                               subcategory_id=None, category_id=None, extra={}, retail_price=10, cost_price=4, avg_cost=4, kind="stocked", never_count=False, offering_id=None)

    async def test_a_rename_alone_keeps_the_stored_address(self):
        p = self.product("logitech-b100")
        await self.update(p, ProductUpdate(name="ماوس لاسلكي"))
        self.assertEqual(p.name, "ماوس لاسلكي")
        self.assertEqual(p.slug, "logitech-b100")

    async def test_resending_the_same_address_with_a_rename_keeps_it(self):
        p = self.product("logitech-b100")
        guard = await self.update(p, ProductUpdate(name="ماوس لاسلكي", slug="logitech-b100"))
        self.assertEqual(p.slug, "logitech-b100")
        guard.assert_not_awaited()

    async def test_a_new_address_is_normalized_and_checked(self):
        p = self.product(None)
        guard = await self.update(p, ProductUpdate(slug="Logitech B100"))
        self.assertEqual(p.slug, "logitech-b100")
        guard.assert_awaited_once()

    async def test_an_empty_address_clears_it_back_to_the_name(self):
        p = self.product("logitech-b100")
        await self.update(p, ProductUpdate(slug=""))
        self.assertIsNone(p.slug)


if __name__ == "__main__":
    unittest.main()
