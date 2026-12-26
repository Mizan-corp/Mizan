"""The media pipeline on a real, migrated Postgres (PLAN M1-08a; site/media.py, site/images.py, v172).

Runs against MIZAN_SIMPLE_DB, or DATABASE_URL when it names a database (CI's migrated one), with
files on a temporary disk. It creates its own workspaces with random slugs and deletes them.

Pins: an upload stores the original as sent plus each width in AVIF and WebP, owned by it and
counted by the storage quota, and its size and focal point in site_media; the media list shows
them. Whichever code saves a page's draft or published tree or the site settings, ORM or raw SQL,
the database lists the files it names in site_media_refs, and only for its workspace; the delete
route reads that list, so a file in use anywhere stays, and once the last use is gone the file and
all of its widths go. A visitor's page asks site_media for the files it draws, in its workspace.
"""
import io
import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_DEFAULT = os.environ.get('DATABASE_URL', '')
DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '') or ('' if 'unused' in _DEFAULT else _DEFAULT)


def jpeg(w, h):
    from PIL import Image

    buf = io.BytesIO()
    Image.new('RGB', (w, h), (120, 160, 200)).save(buf, 'JPEG', quality=85)
    return buf.getvalue()


def upload(data, name='shop.jpg'):
    from fastapi import UploadFile
    from starlette.datastructures import Headers

    return UploadFile(file=io.BytesIO(data), filename=name, headers=Headers({'content-type': 'image/jpeg'}))


@unittest.skipUnless(DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.core.config import settings
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant

        install_tenancy_events()
        self.tmp = tempfile.TemporaryDirectory()
        self.upload_dir = patch.object(settings, 'UPLOAD_DIR', self.tmp.name)
        self.upload_dir.start()
        self.env = patch.dict(os.environ, {'BLOB_READ_WRITE_TOKEN': '', 'VERCEL': ''})
        self.env.start()
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        tag = uuid.uuid4().hex[:8]
        self.a, self.b = uuid.uuid4(), uuid.uuid4()
        async with self.sm() as s:
            s.add_all([Tenant(id=self.a, name='Media A', slug=f'media-a-{tag}', active_modules=['website']),
                       Tenant(id=self.b, name='Media B', slug=f'media-b-{tag}', active_modules=['website'])])
            await s.commit()

    async def asyncTearDown(self):
        from sqlalchemy import text

        from app.platform.tenancy.context import current_tenant_id

        current_tenant_id.set(None)
        async with self.engine.begin() as conn:
            for table in ('site_media_refs', 'site_media', 'site_pages', 'site_settings', 'workspace_files'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id IN (:a, :b)'), {'a': self.a, 'b': self.b})
            await conn.execute(text('DELETE FROM tenants WHERE id IN (:a, :b)'), {'a': self.a, 'b': self.b})
        await self.engine.dispose()
        self.env.stop()
        self.upload_dir.stop()
        self.tmp.cleanup()

    async def call(self, tenant, fn, *args):
        from app.platform.tenancy.context import bind_tenant

        async with self.sm() as db:
            await bind_tenant(db, tenant)
            return await fn(*args, db, SimpleNamespace(tenant_id=tenant))

    async def rows(self, sql, **params):
        from sqlalchemy import text

        async with self.engine.connect() as conn:
            return (await conn.execute(text(sql), params)).all()

    def on_disk(self, url):
        return (Path(self.tmp.name) / url.removeprefix('/uploads/')).is_file()

    async def test_an_upload_stores_the_original_its_widths_and_its_size(self):
        from app.platform.site import media

        data = jpeg(4000, 3000)
        out = await self.call(self.a, media.upload_media, upload(data))
        self.assertEqual((out['width'], out['height'], out['focal']), (4000, 3000, [0.5, 0.5]))
        self.assertEqual(out['widths'], [320, 640, 960, 1280, 1920, 2560])
        self.assertTrue(self.on_disk(out['url']))
        self.assertEqual(Path(self.tmp.name, out['url'].removeprefix('/uploads/')).read_bytes(), data, 'kept as sent')
        files = await self.rows("SELECT kind, owner_id, url, size, content_type, name FROM workspace_files "
                                "WHERE tenant_id = :t ORDER BY kind, content_type, size", t=self.a)
        original = [f for f in files if f.kind == 'site_image']
        widths = [f for f in files if f.kind == 'site_image_width']
        self.assertEqual(len(original), 1)
        self.assertEqual(len(widths), 12)
        self.assertEqual({f.owner_id for f in widths}, {out['id']})
        self.assertEqual({f.content_type for f in widths}, {'image/avif', 'image/webp'})
        self.assertTrue(all(self.on_disk(f.url) for f in widths))
        self.assertIn('shop-320w.avif', {f.name for f in widths})
        (row,) = await self.rows("SELECT file_id, url, width, height, focal_x, focal_y, widths FROM site_media "
                                 "WHERE tenant_id = :t", t=self.a)
        self.assertEqual((str(row.file_id), row.url, row.width, row.height), (out['id'], out['url'], 4000, 3000))
        stored = row.widths if isinstance(row.widths, list) else json.loads(row.widths)
        self.assertEqual({w['url'] for w in stored}, {f.url for f in widths})
        self.assertEqual(sum(w['size'] for w in stored), sum(f.size for f in widths))
        listed = await self.call(self.a, media.list_media)
        self.assertEqual([(i['id'], i['width'], i['widths']) for i in listed['items']],
                         [(out['id'], 4000, [320, 640, 960, 1280, 1920, 2560])])
        self.assertEqual(listed['total_bytes'], sum(f.size for f in files), 'the quota counts the widths')
        self.assertEqual((await self.call(self.b, media.list_media))['items'], [])

        focal = await self.call(self.a, lambda db, user: media.set_focal(uuid.UUID(out['id']), media.FocalIn(focal=[0.3, 0.6]), db, user))
        self.assertEqual(focal['focal'], [0.3, 0.6])

    async def test_refs_follow_every_save_and_guard_the_delete(self):
        from fastapi import HTTPException
        from sqlalchemy import text

        from app.platform.site import media
        from app.platform.site.models import SitePage, SiteSettings
        from app.platform.tenancy.context import bind_tenant

        out = await self.call(self.a, media.upload_media, upload(jpeg(1000, 800)))
        url, file_id = out['url'], uuid.UUID(out['id'])
        widths = [r.url for r in await self.rows("SELECT url FROM workspace_files WHERE owner_id = :o", o=out['id'])]
        self.assertEqual(len(widths), 6)
        photo = {'file': url, 'kind': 'image'}
        page_id = uuid.uuid4()

        async def refs(tenant=self.a):
            return sorted((r.place, r.url) for r in await self.rows(
                "SELECT place, url FROM site_media_refs WHERE tenant_id = :t", t=tenant))

        async def delete():
            try:
                await self.call(self.a, lambda db, user: media.delete_media(file_id, db, user))
            except HTTPException as err:
                return err.status_code
            return 204

        # The ORM saves a draft that names the photo in a media field and in a schema-1 <img>.
        async with self.sm() as db:
            await bind_tenant(db, self.a)
            db.add(SitePage(id=page_id, slug='about', titles={'en': 'About'}, kind='page', status='draft',
                            draft_tree={'schema': 2, 'kind': 'page', 'template': None, 'sections': [
                                {'content': {'photo': photo, 'body': {'en': f'<p><img src="{url}">.</p>'}}}]}))
            await db.commit()
        self.assertEqual(await refs(), [('draft', url)])
        self.assertEqual(await delete(), 409)

        # Published by raw SQL, then the draft drops it: the published tree still names it.
        async with self.sm() as db:
            await bind_tenant(db, self.a)
            await db.execute(text("UPDATE site_pages SET published_tree = draft_tree, status = 'published' "
                                  "WHERE tenant_id = :t AND id = :p"), {'t': self.a, 'p': page_id})
            await db.execute(text("UPDATE site_pages SET draft_tree = CAST(:d AS jsonb) WHERE tenant_id = :t AND id = :p"),
                             {'t': self.a, 'p': page_id, 'd': json.dumps({'schema': 2, 'sections': []})})
            await db.commit()
        self.assertEqual(await refs(), [('published', url)])
        self.assertEqual(await delete(), 409)
        # A title change alone leaves the refs as they are.
        async with self.sm() as db:
            await bind_tenant(db, self.a)
            await db.execute(text("UPDATE site_pages SET titles = CAST(:x AS jsonb) WHERE tenant_id = :t AND id = :p"),
                             {'t': self.a, 'p': page_id, 'x': json.dumps({'en': 'About us'})})
            await db.commit()
        self.assertEqual(await refs(), [('published', url)])

        # The site settings (a logo) name it while the page no longer does.
        async with self.sm() as db:
            await bind_tenant(db, self.a)
            db.add(SiteSettings(value={'header': {'logo': url}}))
            await db.execute(text("UPDATE site_pages SET published_tree = NULL WHERE tenant_id = :t AND id = :p"),
                             {'t': self.a, 'p': page_id})
            await db.commit()
        self.assertEqual(await refs(), [('settings', url)])
        self.assertEqual(await delete(), 409)
        self.assertEqual(await refs(self.b), [], 'refs stay in their workspace')

        async with self.sm() as db:
            await bind_tenant(db, self.a)
            await db.execute(text("UPDATE site_settings SET value = '{}'::jsonb WHERE tenant_id = :t"), {'t': self.a})
            await db.commit()
        self.assertEqual(await refs(), [])
        self.assertEqual(await delete(), 204)
        self.assertFalse(self.on_disk(url))
        self.assertFalse([w for w in widths if self.on_disk(w)])
        self.assertEqual(await self.rows("SELECT id FROM workspace_files WHERE tenant_id = :t", t=self.a), [])
        self.assertEqual(await self.rows("SELECT id FROM site_media WHERE tenant_id = :t", t=self.a), [])

    async def test_deleting_a_page_drops_its_refs(self):
        from sqlalchemy import text

        page_id = uuid.uuid4()
        async with self.engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO site_pages (id, tenant_id, kind, slug, titles, status, draft_tree, is_home)"
                " VALUES (:p, :t, 'page', 'x', '{}'::jsonb, 'draft', CAST(:d AS jsonb), false)"),
                {'p': page_id, 't': self.b, 'd': json.dumps({'a': '/uploads/t/b/site_image/x-1.jpg'})})
        self.assertEqual(len(await self.rows("SELECT id FROM site_media_refs WHERE page_id = :p", p=page_id)), 1)
        async with self.engine.begin() as conn:
            await conn.execute(text("DELETE FROM site_pages WHERE tenant_id = :t AND id = :p"), {'t': self.b, 'p': page_id})
        self.assertEqual(await self.rows("SELECT id FROM site_media_refs WHERE page_id = :p", p=page_id), [])

    async def test_a_visitors_page_reads_the_facts_of_its_own_workspace(self):
        from app.platform.site import media
        from app.platform.site.assemble import media_facts

        out = await self.call(self.a, media.upload_media, upload(jpeg(700, 350)))
        async with self.sm() as db:
            facts = await media_facts(db, self.a, {out['url'], '/uploads/never-seen.jpg'})
            other = await media_facts(db, self.b, {out['url']})
        self.assertEqual(list(facts), [out['url']])
        self.assertEqual((facts[out['url']]['width'], facts[out['url']]['height']), (700, 350))
        self.assertEqual(sorted((w['type'], w['w']) for w in facts[out['url']]['widths']),
                         [('image/avif', 320), ('image/avif', 700), ('image/webp', 320), ('image/webp', 700)])
        self.assertEqual(other, {})


if __name__ == '__main__':
    unittest.main()
