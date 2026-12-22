"""The product form carries the product's picture, stored where the website card looks for it.

A website card shows a product picture only when the product's image_url is this workspace's
product_image file for that product (inventory/storefront/cards.py) and ends in an image extension
(storefront_values.checked_media_url). The upload route records exactly that, but it was reachable
only from the third tab of the product card, so a catalogue entered through the product form had no
pictures at all. The field is declared by the inventory manifest, so every workspace's product form
shows it. The end-to-end path (upload -> public card) is in system/erp/backend/tests/
test_product_image_website_card.py; this file pins the declaration and the stored address.
"""
import os
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.activities.general.modules.inventory.services import products as service
from app.framework.layouts import forms
from app.framework.storefront_values import checked_media_url


class ProductImageFieldTests(unittest.TestCase):
    def test_the_product_form_declares_a_visible_picture_field(self):
        fields = {f["key"]: f for f in forms()["product"]["fields"]}
        self.assertIn("image", fields)
        self.assertTrue(fields["image"].get("label"))
        self.assertFalse(fields["image"].get("hidden"))
        self.assertFalse(fields["image"].get("locked"))


class StoredAddressTests(unittest.IsolatedAsyncioTestCase):
    async def _stored_name(self, filename, content_type):
        product = MagicMock(image_url=None, name="p")
        result = MagicMock()
        result.scalar_one_or_none.return_value = product
        db = AsyncMock()
        db.execute.return_value = result
        store = AsyncMock(return_value="/uploads/x.png")
        with patch("app.framework.files.store", store):
            await service.upload_product_image(db, uuid.uuid4(), b"x", filename, content_type)
        kwargs = store.call_args.kwargs
        self.assertEqual((kwargs["kind"], kwargs["content_type"]), ("product_image", content_type))
        return kwargs["filename"]

    async def test_the_extension_follows_the_files_type_not_its_name(self):
        cases = {
            ("mouse.png", "image/png"): "mouse.png",
            ("IMG_2041.JPG", "image/jpeg"): "IMG_2041.jpg",
            ("saved.jfif", "image/jpeg"): "saved.jpg",
            ("camera", "image/jpeg"): "camera.jpg",
            ("", "image/webp"): "img.webp",
            ("C:\\photos\\shot.gif", "image/gif"): "shot.gif",
            ("wrong.png", "image/webp"): "wrong.webp",
        }
        for (filename, content_type), expected in cases.items():
            with self.subTest(filename=filename):
                self.assertEqual(await self._stored_name(filename, content_type), expected)

    def test_every_accepted_type_stores_an_address_the_card_accepts(self):
        tenant = uuid.uuid4()
        for ext in service.IMAGE_EXTENSIONS.values():
            url = f"/uploads/t/{tenant}/product_image/{uuid.uuid4()}-0123456789ab{ext}"
            self.assertEqual(checked_media_url(url, tenant), url)


if __name__ == "__main__":
    unittest.main()
