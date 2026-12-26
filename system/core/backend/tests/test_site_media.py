"""Offline tests for the site media library (app/platform/site/media.py):
upload validation matches the established image rules (types, 5MB cap, empty),
storage goes through the shared files service as multi-file site_image records
(replace=False, no owner) with their widths owned by the original (PLAN M1-08a), the
focal point is set per photo, an in-use file is found in site_media_refs, and
list/delete stay inside the bound workspace. The database side is in
test_site_media_pipeline_pg.py."""

import io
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

from fastapi import HTTPException, UploadFile
from starlette.datastructures import Headers

from app.models.registry import load_all_models

load_all_models()  # mapper configuration cascades across the full registry

from app.platform.site import media

TID = uuid.uuid4()


def make_upload(data: bytes, content_type: str, filename: str = "shot.png") -> UploadFile:
    return UploadFile(file=io.BytesIO(data), filename=filename,
                      headers=Headers({"content-type": content_type}))


def make_png(w: int = 8, h: int = 8) -> bytes:
    import struct
    import zlib

    def chunk(typ, payload):
        return (struct.pack(">I", len(payload)) + typ + payload
                + struct.pack(">I", zlib.crc32(typ + payload) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xbe\x1e\x1e" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


VALID_PNG = make_png()


class UploadValidationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = AsyncMock()
        self.user = SimpleNamespace(tenant_id=TID)

    async def test_rejects_unsupported_type(self):
        with self.assertRaises(HTTPException) as ctx:
            await media.upload_media(make_upload(b"x", "image/svg+xml"), self.db, self.user)
        self.assertEqual(ctx.exception.status_code, 400)

    async def test_rejects_declared_type_without_matching_signature(self):
        # HTML polyglot claiming to be a PNG: declared type alone must not pass
        with self.assertRaises(HTTPException) as ctx:
            await media.upload_media(make_upload(b"<html><script>alert(1)</script>", "image/png"),
                                     self.db, self.user)
        self.assertEqual(ctx.exception.status_code, 400)
        # wrong signature for the declared type
        with self.assertRaises(HTTPException) as ctx:
            await media.upload_media(make_upload(b"\x89PNG\r\n\x1a\nrest", "image/jpeg"),
                                     self.db, self.user)
        self.assertEqual(ctx.exception.status_code, 400)

    async def test_rejects_truncated_file_with_valid_signature(self):
        # signature passes but the payload does not structurally decode as a PNG
        with self.assertRaises(HTTPException) as ctx:
            await media.upload_media(make_upload(b"\x89PNG\r\n\x1a\n" + b"junk" * 10, "image/png"),
                                     self.db, self.user)
        self.assertEqual(ctx.exception.status_code, 400)

    async def test_signature_checks_per_type(self):
        ok = media._signature_matches
        self.assertTrue(ok(b"\x89PNG\r\n\x1a\n...", "image/png"))
        self.assertTrue(ok(b"\xff\xd8\xff\xe0....", "image/jpeg"))
        self.assertTrue(ok(b"GIF89a....", "image/gif"))
        self.assertTrue(ok(b"RIFF\x00\x00\x00\x00WEBPvp8", "image/webp"))
        self.assertFalse(ok(b"RIFF\x00\x00\x00\x00WAVE", "image/webp"))  # RIFF but not WebP
        self.assertFalse(ok(b"", "image/png"))

    async def test_rejects_oversize(self):
        with self.assertRaises(HTTPException) as ctx:
            await media.upload_media(make_upload(b"x" * (media.MAX_UPLOAD_SIZE + 1), "image/png"),
                                     self.db, self.user)
        self.assertEqual(ctx.exception.status_code, 400)

    async def test_rejects_empty(self):
        with self.assertRaises(HTTPException) as ctx:
            await media.upload_media(make_upload(b"", "image/png"), self.db, self.user)
        self.assertEqual(ctx.exception.status_code, 400)

    async def test_stores_as_multi_file_site_image_with_its_widths(self):
        stored = media.WorkspaceFile(id=uuid.uuid4(), kind=media.KIND, owner_id=None,
                               url=f"/uploads/t/{TID}/site_image/file-abc.png",
                               size=3, content_type="image/png")
        result = MagicMock()
        result.scalar_one.return_value = stored
        self.db.execute.return_value = result
        self.db.add = MagicMock()
        urls = iter([stored.url, "/uploads/w-8.avif", "/uploads/w-8.webp"])
        with patch.object(media.files, "store", new=AsyncMock(side_effect=lambda *a, **k: next(urls))) as store:
            out = await media.upload_media(make_upload(VALID_PNG, "image/png"), self.db, self.user)
        original, *widths = [c.kwargs for c in store.await_args_list]
        self.assertEqual(original["kind"], "site_image")
        self.assertIsNone(original["owner_id"])
        self.assertIs(original["replace"], False)  # a library: new uploads never replace others
        self.assertEqual(original["content_type"], "image/png")
        # An 8 px photo gets one width, its own, in AVIF and WebP, owned by the original.
        self.assertEqual([(w["kind"], w["owner_id"], w["content_type"], w["filename"], w["replace"]) for w in widths],
                         [("site_image_width", str(stored.id), "image/avif", "shot-8w.avif", False),
                          ("site_image_width", str(stored.id), "image/webp", "shot-8w.webp", False)])
        row = self.db.add.call_args.args[0]
        self.assertIsInstance(row, media.SiteMedia)
        self.assertEqual((row.file_id, row.url, row.width, row.height), (stored.id, stored.url, 8, 8))
        self.assertEqual([(w["w"], w["h"], w["type"], w["url"]) for w in row.widths],
                         [(8, 8, "image/avif", "/uploads/w-8.avif"), (8, 8, "image/webp", "/uploads/w-8.webp")])
        self.assertEqual((out["url"], out["width"], out["height"], out["widths"]), (stored.url, 8, 8, [8]))
        self.db.commit.assert_awaited()

    async def test_a_photo_too_large_to_decode_is_refused_before_anything_is_stored(self):
        with patch.object(media.images, "MAX_PIXELS", 63), \
                patch.object(media.files, "store", new=AsyncMock()) as store:
            with self.assertRaises(HTTPException) as ctx:
                await media.upload_media(make_upload(VALID_PNG, "image/png"), self.db, self.user)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("8 × 8 px", ctx.exception.detail)
        store.assert_not_awaited()


def found(file=None, facts=None):
    result = MagicMock()
    result.first.return_value = (file, facts) if file is not None else None
    return result


def refs(hit):
    result = MagicMock()
    result.first.return_value = (uuid.uuid4(),) if hit else None
    return result


class DeleteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = AsyncMock()
        self.user = SimpleNamespace(tenant_id=TID)
        self.stored = media.WorkspaceFile(id=uuid.uuid4(), kind=media.KIND, owner_id=None,
                                          url=f"/uploads/t/{TID}/site_image/file-abc.png",
                                          size=3, content_type="image/png")

    async def test_missing_or_other_workspace_file_is_404(self):
        self.db.execute.return_value = found()
        with self.assertRaises(HTTPException) as ctx:
            await media.delete_media(uuid.uuid4(), self.db, self.user)
        self.assertEqual(ctx.exception.status_code, 404)

    async def test_in_use_file_is_refused_with_409(self):
        self.db.execute.side_effect = [found(self.stored), refs(True)]  # a page or the site settings name it
        with patch.object(media.files, "remove", new=AsyncMock()) as remove:
            with self.assertRaises(HTTPException) as ctx:
                await media.delete_media(self.stored.id, self.db, self.user)
        self.assertEqual(ctx.exception.status_code, 409)
        remove.assert_not_awaited()  # an in-use image is never deleted

    async def test_in_use_reads_the_refs_of_this_workspace_by_url(self):
        self.db.execute.side_effect = [refs(False)]
        await media._in_use(self.db, TID, self.stored.url)
        sql = str(self.db.execute.await_args.args[0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn("FROM site_media_refs", sql)
        self.assertIn(f"site_media_refs.tenant_id = '{TID.hex}'", sql.replace("-", ""))
        self.assertIn(f"site_media_refs.url = '{self.stored.url}'", sql)
        self.assertNotIn("LIKE", sql)

    async def test_delete_removes_the_widths_then_the_file(self):
        self.db.execute.side_effect = [found(self.stored), refs(False)]
        with patch.object(media.files, "remove", new=AsyncMock()) as remove:
            await media.delete_media(self.stored.id, self.db, self.user)
        self.assertEqual([c.kwargs for c in remove.await_args_list],
                         [{"kind": "site_image_width", "owner_id": str(self.stored.id)}, {"url": self.stored.url}])
        self.db.commit.assert_awaited()


class FocalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = AsyncMock()
        self.user = SimpleNamespace(tenant_id=TID)
        self.stored = media.WorkspaceFile(id=uuid.uuid4(), kind=media.KIND, owner_id=None,
                                          url=f"/uploads/t/{TID}/site_image/file-abc.png",
                                          size=3, content_type="image/png")

    async def test_sets_the_photos_focal_point(self):
        facts = media.SiteMedia(file_id=self.stored.id, url=self.stored.url, width=40, height=30,
                                focal_x=0.5, focal_y=0.5, widths=[])
        self.db.execute.return_value = found(self.stored, facts)
        out = await media.set_focal(self.stored.id, media.FocalIn(focal=[0.25, 0.8]), self.db, self.user)
        self.assertEqual((facts.focal_x, facts.focal_y, out["focal"]), (0.25, 0.8, [0.25, 0.8]))
        self.db.commit.assert_awaited()

    async def test_refuses_a_point_off_the_photo_and_an_upload_from_before_the_pipeline(self):
        with self.assertRaises(HTTPException) as ctx:
            await media.set_focal(self.stored.id, media.FocalIn(focal=[1.2, 0.5]), self.db, self.user)
        self.assertEqual(ctx.exception.status_code, 422)
        self.db.execute.return_value = found(self.stored, None)
        with self.assertRaises(HTTPException) as ctx:
            await media.set_focal(self.stored.id, media.FocalIn(focal=[0.2, 0.5]), self.db, self.user)
        self.assertEqual(ctx.exception.status_code, 409)
        self.db.commit.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
