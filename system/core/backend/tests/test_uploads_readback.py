"""ERP-origin uploads readback (app.framework.uploads_readback).

The blanket StaticFiles /uploads mount is gone: current sign-in branding stays
anonymous (the public tenant-resolution bootstrap already exposes it),
everything else needs an ERP session for the same workspace plus a recorded
workspace_files row, and po_invoice needs the purchases permission. DB is
mocked; UPLOAD_DIR points at a temp tree with one real file.
"""
import contextlib
import os
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import unquote

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException

from app.core.config import settings
from app.framework import uploads_readback as ur

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
OTHER = uuid.UUID("b2b975ac-32ac-4813-9b35-e43069616c5f")
LOGO_PATH = f"t/{TID}/logo/file-abc123.png"
COVER_PATH = f"t/{TID}/cover/file-def456.png"
PO_PATH = f"t/{TID}/po_invoice/{uuid.uuid4()}-deadbeef.pdf"
IMG_PATH = f"t/{TID}/product_image/{uuid.uuid4()}-deadbeef.png"
# An extra photo: stored under its product (owner "<product>/<photo>"), one folder deeper.
EXTRA_PATH = f"t/{TID}/product_image/{uuid.uuid4()}/2d4adc1412a8-96d765e7296b.webp"


class FakeDB:
    def __init__(self, file_row=None, branding_hit=False):
        self._file = file_row
        self._branding = branding_hit
        self.tenant_scoped_reads = 0

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        result = MagicMock()
        if "set_config" in sql:
            return result
        if "store_settings" in sql:
            result.first.return_value = (1,) if self._branding else None
            return result
        raise AssertionError("unexpected execute: " + sql[:120])

    async def scalar(self, stmt):
        self.tenant_scoped_reads += 1
        return self._file


def file_row(url):
    return MagicMock(url=url, content_type="image/png", tenant_id=TID)


def request_anon():
    req = MagicMock()
    req.cookies = {}
    req.headers = {}
    req.method = "GET"
    return req


def user_with(perms=(), tenant=TID):
    return MagicMock(tenant_id=tenant, effective_permissions=frozenset(perms))


class Stored:
    """A folder with one file of each kind."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self._saved = settings.UPLOAD_DIR
        settings.UPLOAD_DIR = self._dir.name
        for rel in (LOGO_PATH, COVER_PATH, PO_PATH, IMG_PATH, EXTRA_PATH):
            full = os.path.join(self._dir.name, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as fh:
                fh.write(b"png-bytes")

    def tearDown(self):
        settings.UPLOAD_DIR = self._saved
        self._dir.cleanup()


class Tests(Stored, unittest.IsolatedAsyncioTestCase):
    async def test_malformed_path_404(self):
        with self.assertRaises(HTTPException) as ctx:
            await ur.serve_workspace_upload("..%2f..%2fetc/passwd", request_anon(), FakeDB())
        self.assertEqual(ctx.exception.status_code, 404)

    async def test_current_branding_logo_serves_anonymously(self):
        db = FakeDB(file_row(LOGO_PATH), branding_hit=True)
        resp = await ur.serve_workspace_upload(LOGO_PATH, request_anon(), db)
        self.assertEqual(resp.status_code, 200)

    async def test_recorded_but_not_current_branding_needs_session(self):
        db = FakeDB(file_row(LOGO_PATH), branding_hit=False)
        with self.assertRaises(HTTPException) as ctx:
            await ur.serve_workspace_upload(LOGO_PATH, request_anon(), db)
        self.assertEqual(ctx.exception.status_code, 401)

    async def test_po_invoice_needs_session(self):
        db = FakeDB(file_row(PO_PATH))
        with self.assertRaises(HTTPException) as ctx:
            await ur.serve_workspace_upload(PO_PATH, request_anon(), db)
        self.assertEqual(ctx.exception.status_code, 401)

    async def test_po_invoice_needs_purchases_permission(self):
        db = FakeDB(file_row(PO_PATH))
        with patch("app.dependencies.get_current_user",
                   new=AsyncMock(return_value=user_with(()))):
            with self.assertRaises(HTTPException) as ctx:
                await ur.serve_workspace_upload(PO_PATH, request_anon(), db)
        self.assertEqual(ctx.exception.status_code, 404)

    async def test_po_invoice_serves_with_purchases_permission(self):
        db = FakeDB(file_row(PO_PATH))
        with patch("app.dependencies.get_current_user",
                   new=AsyncMock(return_value=user_with(("purchases",)))):
            resp = await ur.serve_workspace_upload(PO_PATH, request_anon(), db)
        self.assertEqual(resp.status_code, 200)

    async def test_product_image_serves_to_workspace_member(self):
        db = FakeDB(file_row(IMG_PATH))
        with patch("app.dependencies.get_current_user",
                   new=AsyncMock(return_value=user_with(()))):
            resp = await ur.serve_workspace_upload(IMG_PATH, request_anon(), db)
        self.assertEqual(resp.status_code, 200)

    async def test_extra_product_photo_serves_to_workspace_member(self):
        # sf2 trial: the product form's extra-photo thumbnails were 404 because the path pattern
        # allowed one level only; the public site served the same files.
        db = FakeDB(file_row(EXTRA_PATH))
        with patch("app.dependencies.get_current_user",
                   new=AsyncMock(return_value=user_with(()))):
            resp = await ur.serve_workspace_upload(EXTRA_PATH, request_anon(), db)
        self.assertEqual(resp.status_code, 200)
        with self.assertRaises(HTTPException) as ctx:
            await ur.serve_workspace_upload(EXTRA_PATH, request_anon(), FakeDB(file_row(EXTRA_PATH)))
        self.assertEqual(ctx.exception.status_code, 401)

    async def test_deeper_paths_still_404(self):
        for rel in (f"t/{TID}/product_image/a/b/c.png", f"t/{TID}/product_image/a//c.png",
                    f"t/{TID}/product_image/../x.png"):
            with self.subTest(rel=rel), self.assertRaises(HTTPException) as ctx:
                await ur.serve_workspace_upload(rel, request_anon(), FakeDB(file_row(rel)))
            self.assertEqual(ctx.exception.status_code, 404)

    async def test_other_workspace_file_never_served(self):
        db = FakeDB(file_row(IMG_PATH))
        with patch("app.dependencies.get_current_user",
                   new=AsyncMock(return_value=user_with((), tenant=OTHER))):
            with self.assertRaises(HTTPException) as ctx:
                await ur.serve_workspace_upload(IMG_PATH, request_anon(), db)
        self.assertEqual(ctx.exception.status_code, 404)

    async def test_unrecorded_path_never_served(self):
        db = FakeDB(file_row=None)
        with patch("app.dependencies.get_current_user",
                   new=AsyncMock(return_value=user_with(("purchases",)))):
            with self.assertRaises(HTTPException) as ctx:
                await ur.serve_workspace_upload(IMG_PATH, request_anon(), db)
        self.assertEqual(ctx.exception.status_code, 404)

    async def test_factory_mounts_readback_not_staticfiles(self):
        src = (Path(__file__).resolve().parents[1] / "app" / "factory.py").read_text()
        self.assertNotIn('app.mount("/uploads"', src)
        self.assertIn("uploads_readback", src)


class InstalledServer(Stored):
    """The same files at their own address, /uploads/…, on a shop's own server: there every other address is the app's page,
    and no nginx stands before it as on the cloud."""

    async def _get(self, path, db, *, user=None):
        """The server's answer to `path`, sent as it is: a client would tidy the dots away."""
        from app.db.base import get_db
        from app.factory import create_app
        from app.onprem.server import build_server_app

        web = Path(self._dir.name).parent / f"web-{Path(self._dir.name).name}"
        web.mkdir(exist_ok=True)
        self.addCleanup(shutil.rmtree, web, True)
        (web / "index.html").write_text("<html>the app</html>", encoding="utf-8")
        api = create_app(title="Test", routers=[], serve_files=True)
        api.dependency_overrides[get_db] = lambda: db
        with patch.object(settings, "MIZAN_WEB_DIR", str(web)):
            root = build_server_app(api)
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http", "path": unquote(path),
                 "raw_path": path.encode(), "root_path": "", "query_string": b"", "headers": [(b"host", b"shop")],
                 "client": ("127.0.0.1", 1), "server": ("shop", 80)}
        signed_in = patch("app.dependencies.get_current_user", new=AsyncMock(return_value=user)) if user else contextlib.nullcontext()
        with signed_in:
            await root(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in sent[0]["headers"]}
        return sent[0]["status"], headers, b"".join(m.get("body", b"") for m in sent[1:])


class OnInstalledServer(InstalledServer, unittest.IsolatedAsyncioTestCase):
    async def test_the_logo_and_the_sign_in_cover_are_drawn_before_sign_in(self):
        """With the app's page for an answer, the menu showed a letter where the logo should be."""
        for rel in (LOGO_PATH, COVER_PATH):
            for at in ("/uploads/", "/api/uploads/"):
                status, headers, body = await self._get(at + rel, FakeDB(file_row(rel), branding_hit=True))
                self.assertEqual((status, body), (200, b"png-bytes"), at + rel)
                self.assertEqual((headers["content-type"], headers["x-content-type-options"]), ("image/png", "nosniff"), at + rel)

    async def test_the_app_keeps_its_own_addresses(self):
        for path in ("/", "/products", "/uploadsx"):
            status, _, body = await self._get(path, FakeDB())
            self.assertEqual((status, body), (200, b"<html>the app</html>"), path)

    async def test_everything_else_needs_a_sign_in(self):
        for rel in (PO_PATH, IMG_PATH, EXTRA_PATH, LOGO_PATH):  # that logo is an old one
            status, _, body = await self._get("/uploads/" + rel, FakeDB(file_row(rel)))
            self.assertEqual(status, 401, rel)
            self.assertNotIn(b"png-bytes", body)

    async def test_a_document_needs_its_permission_and_its_own_shop(self):
        for user, wanted in ((user_with(), 404), (user_with(("purchases",), OTHER), 404), (user_with(("purchases",)), 200)):
            status, _, body = await self._get("/uploads/" + PO_PATH, FakeDB(file_row(PO_PATH)), user=user)
            self.assertEqual((status, body == b"png-bytes"), (wanted, wanted == 200))

    async def test_a_missing_picture_is_a_404_and_not_the_apps_page(self):
        gone = f"t/{TID}/product_image/{uuid.uuid4()}-gone.png"
        for row in (None, file_row(gone)):  # never stored; stored once, and its file is gone
            status, _, body = await self._get("/uploads/" + gone, FakeDB(row), user=user_with())
            self.assertEqual((status, b"the app" in body), (404, False))
        old_logo = f"t/{TID}/logo/file-gone.png"
        self.assertEqual((await self._get("/uploads/" + old_logo, FakeDB(file_row(old_logo), branding_hit=True)))[0], 404)

    async def test_nothing_outside_the_folder(self):
        outside = Path(self._dir.name).parent / f"secret-{Path(self._dir.name).name}.png"
        outside.write_bytes(b"secret")
        self.addCleanup(outside.unlink, True)
        link = f"t/{TID}/logo/link.png"
        try:
            os.symlink(outside, os.path.join(self._dir.name, link))
        except OSError:  # Windows, without the right to make links
            link = LOGO_PATH + "/../../../../" + outside.name
        up = f"t/{TID}/logo/"
        for rel in (link, f"../{outside.name}", f"{up}../../../../{outside.name}", f"{up}%2e%2e/%2e%2e/%2e%2e/%2e%2e/{outside.name}",
                    f"{up}..%2f..%2f..%2f..%2f{outside.name}", f"{up}..\\..\\..\\..\\{outside.name}", f"/{outside}", f"%2f{outside}", str(outside)):
            status, _, body = await self._get("/uploads/" + rel, FakeDB(file_row(rel), branding_hit=True), user=user_with(("purchases",)))
            self.assertEqual((status, b"secret" in body), (404, False), rel)

    async def test_no_folder_is_listed(self):
        for rel in ("", "t", "t/", f"t/{TID}", f"t/{TID}/logo", f"t/{TID}/logo/", f"t/{TID}/logo/."):
            status, _, body = await self._get("/uploads/" + rel, FakeDB(file_row(rel), branding_hit=True), user=user_with(("purchases",)))
            self.assertEqual((status, b"file-abc123" in body), (404, False), rel)


if __name__ == "__main__":
    unittest.main()
