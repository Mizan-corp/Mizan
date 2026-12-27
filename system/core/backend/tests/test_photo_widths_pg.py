"""Product photos and the logo get their widths at upload, and older ones from the backfill, on a
real, migrated Postgres with files on a temporary disk (platform/site/photos.py, photo_backfill.py).

Two workspaces throughout: what one uploads, deletes or backfills never touches the other. Uses the
workspaces and helpers of test_site_media_pipeline_pg.py. Skipped without a migrated database.
"""
import hashlib
import io
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from tests import test_site_media_pipeline_pg as pipeline
from tests.test_site_media_pipeline_pg import DB_URL, jpeg


def noisy(w, h):
    """A photo with detail, so its narrower copies are smaller than it is."""
    from PIL import Image

    img = Image.effect_noise((w // 8, h // 8), 60).resize((w, h)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


@unittest.skipUnless(DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class PhotoWidthsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await pipeline.PipelineTests.asyncSetUp(self)
        self.products = {}
        for t in (self.a, self.b):
            self.products[t] = await self.product(t)

    async def asyncTearDown(self):
        for t in (self.a, self.b):
            await self.exec("DELETE FROM product_images WHERE tenant_id = :t", t=t)
            await self.exec("DELETE FROM products WHERE tenant_id = :t", t=t)
            await self.exec("DELETE FROM audit_log WHERE tenant_id = :t", t=t)
            await self.exec("DELETE FROM store_settings WHERE tenant_id = :t", t=t)
        await pipeline.PipelineTests.asyncTearDown(self)

    async def exec(self, sql, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            res = await conn.execute(text(sql), params)
            return res.all() if res.returns_rows else None

    async def product(self, t):
        from app.activities.general.modules.inventory.models.product import Product

        pid = uuid.uuid4()
        async with self.bound(t) as db:
            db.add(Product(id=pid, tenant_id=t, name="ماوس", code=f"M-{pid.hex[:6]}", retail_price=1, cost_price=1,
                           is_active=True))
            await db.commit()
        return pid

    def bound(self, t):
        """A session bound to workspace `t`, as a request of its user has."""
        from contextlib import asynccontextmanager

        from app.platform.tenancy.context import bind_tenant, current_tenant_id

        @asynccontextmanager
        async def session():
            async with self.sm() as db:
                await bind_tenant(db, t)
                try:
                    yield db
                finally:
                    current_tenant_id.set(None)
        return session()

    async def files(self, t):
        rows = await self.exec("SELECT id, kind, owner_id, url, size FROM workspace_files WHERE tenant_id = :t ORDER BY url", t=t)
        return {k: [r for r in rows if r.kind == k] for k in {r.kind for r in rows}}

    async def photo(self, t, data, name="photo.jpg"):
        from app.activities.general.modules.inventory.services.products import upload_product_image

        async with self.bound(t) as db:
            return await upload_product_image(db, self.products[t], data, name, "image/jpeg")

    def disk(self):
        return {str(p.relative_to(self.tmp.name)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in Path(self.tmp.name).rglob("*") if p.is_file()}

    async def test_the_product_forms_photos_get_widths_that_go_with_them(self):
        from app.activities.general.modules.inventory.services import catalog, products

        data = noisy(1000, 800)
        url = await self.photo(self.a, data)
        await self.photo(self.b, data)
        files = await self.files(self.a)
        (original,) = files["product_image"]
        self.assertEqual((original.url, original.size), (url, len(data)))
        widths = files["product_image_width"]
        self.assertTrue(widths)
        self.assertEqual({w.owner_id for w in widths}, {str(original.id)})
        self.assertTrue(all(w.size < len(data) for w in widths), "no copy as big as the original is stored")
        ((w, h, listed),) = await self.exec("SELECT width, height, widths FROM site_media WHERE tenant_id = :t", t=self.a)
        self.assertEqual((w, h, {x["url"] for x in listed}), (1000, 800, {x.url for x in widths}))

        # An extra photo of the same product, then a new main photo: each keeps or loses only its own.
        user = SimpleNamespace(id=None, full_name="t")
        async with self.bound(self.a) as db:
            extra = await catalog.add_product_image(db, self.products[self.a], noisy(900, 900), "b.jpg", "image/jpeg", user)
            extra_id = extra.id
            await db.commit()
        self.assertEqual(len(await self.exec("SELECT 1 FROM site_media WHERE tenant_id = :t", t=self.a)), 2)
        await self.photo(self.a, noisy(700, 700))
        now = await self.files(self.a)
        self.assertNotIn(url, {r.url for r in now["product_image"]})
        self.assertFalse({x.url for x in widths} & {x.url for x in now["product_image_width"]}, "the old photo's widths stayed")
        self.assertFalse(any(self.on_disk(x.url) for x in widths))

        async with self.bound(self.a) as db:
            await catalog.remove_product_image(db, self.products[self.a], extra_id, user)
            await db.commit()
        async with self.bound(self.a) as db:
            await products.remove_product_image(db, self.products[self.a], user)
        self.assertEqual(await self.files(self.a), {})
        self.assertEqual(await self.exec("SELECT 1 FROM site_media WHERE tenant_id = :t", t=self.a), [])
        self.assertTrue((await self.files(self.b))["product_image_width"], "the other shop's widths are its own")

    async def test_the_workspace_logo(self):
        from app.platform.settings import branding

        async with self.bound(self.a) as db:
            await branding.store_workspace_logo(db, pipeline.upload(noisy(1200, 400), "logo.jpg"))
        files = await self.files(self.a)
        self.assertEqual({w.owner_id for w in files["logo_width"]}, {str(files["logo"][0].id)})

    async def test_an_upload_stands_without_its_widths(self):
        # Not a photo the pipeline can read; the storage failing half-way.
        url = await self.photo(self.a, b"\xff\xd8\xff not really a photo")
        self.assertTrue(self.on_disk(url))
        self.assertEqual(set(await self.files(self.a)), {"product_image"})

        from app.framework import files as store
        real, calls = store.store, []

        async def failing(db, data, **kw):
            if kw["kind"].endswith("_width"):
                calls.append(kw["filename"])
                if len(calls) == 3:
                    raise OSError("disk")
            return await real(db, data, **kw)
        with patch.object(store, "store", failing):
            url = await self.photo(self.a, noisy(1000, 800))
        self.assertEqual(len(calls), 3)
        files = await self.files(self.a)
        self.assertEqual([r.url for r in files["product_image"]], [url], "the photo is recorded as uploaded")
        self.assertNotIn("product_image_width", files)
        self.assertEqual(list(self.disk()), [url.removeprefix("/uploads/")], "no stray copy is left on the disk")

    async def old_photo(self, t, kind, data, owner=None):
        """A file as it was stored before its screen made widths."""
        from app.framework import files

        async with self.bound(t) as db:
            url = await files.store(db, data, kind=kind, filename="old.jpg", content_type="image/jpeg", owner_id=owner,
                                    replace=False)
            await db.commit()
        return url

    async def test_the_backfill(self):
        from app.platform.site.photo_backfill import backfill

        for t in (self.a, self.b):
            await self.old_photo(t, "product_image", noisy(1000, 800), str(self.products[t]))
            await self.old_photo(t, "site_image", noisy(1434, 442))
        await self.old_photo(self.a, "po_invoice", noisy(800, 800))  # a business document, not a site photo
        gone = await self.old_photo(self.a, "product_image", jpeg(500, 500), "x")
        Path(self.tmp.name, gone.removeprefix("/uploads/")).unlink()
        before, other = self.disk(), await self.files(self.b)
        quiet = {"say": lambda *_: None}

        dry = await backfill(self.sm, str(self.a), dry_run=True, **quiet)
        self.assertEqual(self.disk(), before, "a dry run writes no file")
        self.assertEqual(await self.exec("SELECT 1 FROM site_media WHERE tenant_id = :t", t=self.a), [])
        self.assertEqual((dry["photos"], dry["made"], [u for u, _ in dry["skipped"]]), (3, 2, [gone]))

        real = await backfill(self.sm, str(self.a), **quiet)
        self.assertEqual((real["made"], real["files"], real["bytes"]), (dry["made"], dry["files"], dry["bytes"]))
        after = self.disk()
        self.assertEqual({k: v for k, v in after.items() if k in before}, before, "the originals are untouched")
        self.assertEqual(len(after) - len(before), real["files"])
        added = await self.exec("SELECT COALESCE(sum(size), 0) FROM workspace_files WHERE tenant_id = :t"
                                " AND kind LIKE '%\\_width'", t=self.a)
        self.assertEqual(int(added[0][0]), real["bytes"], "the dry run's bytes are the disk it takes")
        self.assertNotIn("po_invoice_width", await self.files(self.a))

        again = await backfill(self.sm, str(self.a), **quiet)
        self.assertEqual((again["already"], again["made"], again["files"]), (2, 0, 0))
        self.assertEqual(self.disk(), after)
        self.assertEqual(await self.files(self.b), other, "the other workspace was not touched")
        self.assertEqual(await self.exec("SELECT 1 FROM site_media WHERE tenant_id = :t", t=self.b), [])

        with self.assertRaises(LookupError):
            await backfill(self.sm, "no-such-workspace", **quiet)

    async def quota(self, t):
        """What the storage quota charges workspace `t`: its files' bytes, and the rows of each module
        (their bytes are the tables' average row size, which every workspace's writes move)."""
        from app.framework.storage import measure

        async with self.bound(t) as db:
            out = await measure(db, t)
            await db.commit()
        rows = {m: e["rows"] for m, e in out["by_module"].items() if e["rows"]}
        return out["by_module"].get("files", {"bytes": 0})["bytes"], rows, out["generated_bytes"]

    async def test_an_upload_is_charged_its_original_alone(self):
        from app.platform.site import media

        await self.quota(self.a)  # the first measure writes its own record, which the next one counts
        start, rows, made = await self.quota(self.a)
        self.assertEqual((start, made), (0, 0))
        data = noisy(1000, 800)
        await self.photo(self.a, data)
        files, after, made = await self.quota(self.a)
        self.assertEqual(files, len(data))
        self.assertEqual(sum(after.values()) - sum(rows.values()), 1, "one record: the photo's")
        self.assertEqual(made, sum(w.size for w in (await self.files(self.a))["product_image_width"]))
        self.assertGreater(made, 0)
        # The Studio's library the same (#540), and its own total.
        studio = noisy(1600, 900)
        await self.call(self.a, media.upload_media, pipeline.upload(studio))
        files, after, _ = await self.quota(self.a)
        self.assertEqual(files, len(data) + len(studio))
        self.assertEqual(sum(after.values()) - sum(rows.values()), 2)
        self.assertEqual((await self.call(self.a, media.list_media))["total_bytes"], len(data) + len(studio))
        # The upload's own check asks for the photo's size, whatever its widths weigh.
        with patch("app.framework.storage.ensure_room", AsyncMock()) as room:
            await self.call(self.a, media.upload_media, pipeline.upload(studio))
        self.assertEqual([c.args[1] for c in room.await_args_list], [len(studio)])

    async def test_the_backfill_changes_no_quota(self):
        from app.framework import files as store
        from app.framework.storage import generated_everywhere, usage
        from app.platform.site.photo_backfill import backfill

        await self.quota(self.a)  # the first measure writes its own record, which the next one counts
        # Files on the disk, then files in the database (their bytes are rows of a table too).
        for backend in (store.backend(), store._DB()):
            with patch.object(store, "backend", return_value=backend):
                await self.old_photo(self.a, "product_image", noisy(1000, 800), "x")
                await self.old_photo(self.a, "site_image", noisy(1434, 442))
                files, rows, made = await self.quota(self.a)
                async with self.bound(self.a) as db:
                    shown = {m["module"]: m["rows"] for m in (await usage(db, self.a))["by_module"]}
                async with self.sm() as db:
                    everywhere = await generated_everywhere(db)
                done = await backfill(self.sm, str(self.a), say=lambda *_: None)
                self.assertEqual(done["made"], 2)
                self.assertEqual(await self.quota(self.a), (files, rows, made + done["bytes"]))
                async with self.bound(self.a) as db:
                    self.assertEqual({m["module"]: m["rows"] for m in (await usage(db, self.a))["by_module"]}, shown)
                async with self.sm() as db:
                    self.assertGreaterEqual(await generated_everywhere(db), everywhere + done["bytes"])
        await self.exec("DELETE FROM workspace_file_blobs WHERE tenant_id = :t", t=self.a)

    async def test_a_page_reads_only_its_workspaces_photos(self):
        from app.platform.site.assemble import media_facts

        a, b = await self.photo(self.a, noisy(1000, 800)), await self.photo(self.b, noisy(1000, 800))
        async with self.bound(self.a) as db:
            facts = await media_facts(db, self.a, {a, b})
        self.assertEqual(set(facts), {a})
        ((size,),) = await self.exec("SELECT size FROM workspace_files WHERE url = :u", u=a)
        self.assertEqual(facts[a]["size"], size)

    on_disk = pipeline.PipelineTests.on_disk
    call = pipeline.PipelineTests.call


if __name__ == "__main__":
    unittest.main()
