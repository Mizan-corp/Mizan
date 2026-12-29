"""An uploaded photo is judged by its bytes, not by its name or the type a browser gives it: a text file renamed .jpg was
stored as a category's photo and showed broken. Every photo a screen of the ERP sends: a product's and its extra ones,
a category's, a supplier's invoice."""
import os
import sys
import unittest
import uuid
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi import HTTPException, UploadFile
from starlette.datastructures import Headers

from app.models.registry import load_all_models

load_all_models()
from app.activities.general.modules.inventory.routes import catalog, products
from app.activities.general.modules.purchases.routes import purchases
from app.framework import pictures

TEXT = b'this is a note, not a picture\n' * 20


def drawn(kind, **options):
    from PIL import Image

    out = BytesIO()
    Image.new('RGB', (40, 30), 'red').save(out, kind, **options)
    return out.getvalue()


def sent(data, name='photo.jpg', declared='image/jpeg'):
    return UploadFile(BytesIO(data), filename=name, headers=Headers({'content-type': declared}))


class PictureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        for allowed in (patch('app.framework.storage.ensure_room', AsyncMock()),
                        patch.object(purchases.purchase_service, 'order_in_reach', AsyncMock())):  # the branch rule has its own tests
            allowed.start()
            self.addCleanup(allowed.stop)

    def test_the_type_is_read_from_the_bytes(self):
        from PIL import Image

        phone = BytesIO()  # a phone's JPEG with a second picture in it
        Image.new('RGB', (40, 30), 'red').save(phone, 'MPO', save_all=True, append_images=[Image.new('RGB', (20, 15), 'blue')])
        for data, kind in ((drawn('JPEG'), 'image/jpeg'), (drawn('PNG'), 'image/png'), (drawn('GIF'), 'image/gif'),
                           (drawn('WEBP'), 'image/webp'), (phone.getvalue(), 'image/jpeg'), (drawn('BMP'), None), (TEXT, None),
                           (b'', None), (b'\xff\xd8\xff' + TEXT, None), (b'<svg xmlns="http://www.w3.org/2000/svg"/>', None)):
            self.assertEqual(pictures.picture_type(data), kind)

    async def test_a_text_file_named_jpg_is_refused_with_the_reason(self):
        db, some = AsyncMock(), uuid.uuid4()
        for upload in (lambda f: products.upload_category_image(some, f, db, None), lambda f: products.upload_product_image(some, f, db, None),
                       lambda f: catalog.add_image(some, f, db, None)):
            with self.assertRaises(HTTPException) as refused:
                await upload(sent(TEXT))
            self.assertEqual((refused.exception.status_code, refused.exception.detail), (400, pictures.NOT_A_PICTURE))
        with self.assertRaises(HTTPException) as refused:
            await purchases.upload_invoice_image(some, sent(TEXT, 'invoice.pdf', 'application/pdf'), db, None)
        self.assertEqual((refused.exception.status_code, refused.exception.detail), (400, purchases.NOT_AN_INVOICE))
        db.commit.assert_not_awaited()

    async def test_a_picture_under_another_types_name_is_kept_as_what_it_is(self):
        with patch.object(products.product_service, 'upload_category_image', AsyncMock()) as store:
            await products.upload_category_image(uuid.uuid4(), sent(drawn('PNG')), AsyncMock(), None)
        self.assertEqual(store.await_args.args[-1], 'image/png')
        for data, kind in ((drawn('WEBP'), 'image/webp'), (b'%PDF-1.7\n...', 'application/pdf')):
            with patch.object(purchases.purchase_service, 'upload_invoice_image', AsyncMock()) as store:
                await purchases.upload_invoice_image(uuid.uuid4(), sent(data), AsyncMock(), None)
            self.assertEqual(store.await_args.args[-1], kind)


if __name__ == '__main__':
    unittest.main()
