"""/_m/<hash>/<file> on a site's host (website_api/routers/public_runtime.py, PLAN M1-13).

Pins: each page stylesheet answers under its address with a year's immutable cache; a module
answers in development from the runtime's build, never cached since the build may be older than
the sources; anything else is a 404 that reads no path it was given.
"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

import httpx
from fastapi import FastAPI

from app.platform.site import runtime_files as rf
from website_api.routers import public_runtime


def client():
    app = FastAPI()
    app.include_router(public_runtime.router)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://shop-c.example')


class RuntimeRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_every_stylesheet_answers_under_its_address_for_a_year(self):
        async with client() as c:
            for name, (digest, data) in rf.stylesheets().items():
                res = await c.get(rf.stylesheet_url(name))
                self.assertEqual(res.status_code, 200, name)
                self.assertEqual(res.content, data)
                self.assertEqual(res.headers['content-type'], 'text/css; charset=utf-8')
                self.assertEqual(res.headers['cache-control'], 'public, max-age=31536000, immutable')
                self.assertEqual(res.headers['x-content-type-options'], 'nosniff')
            head = await c.head(rf.stylesheet_url('base'))
            self.assertEqual(head.status_code, 200)

    async def test_a_module_answers_from_the_build_and_is_never_kept(self):
        root = Path(tempfile.mkdtemp())
        try:
            (root / 'src' / 'modules').mkdir(parents=True)
            (root / 'src' / 'modules' / 'core.ts').write_text('boot()')
            with patch.dict(os.environ, {'MIZAN_SITE_RUNTIME': str(root)}):
                rf.runtime.cache_clear()
                url = rf.module_url('core')
                async with client() as c:
                    self.assertEqual((await c.get(url)).status_code, 404, 'not built')
                    (root / 'dist').mkdir()
                    (root / 'dist' / 'core.js').write_text('boot();')
                    res = await c.get(url)
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.text, 'boot();')
                self.assertEqual(res.headers['content-type'], 'text/javascript; charset=utf-8')
                self.assertEqual(res.headers['cache-control'], 'no-cache')
        finally:
            rf.runtime.cache_clear()
            shutil.rmtree(root)

    async def test_anything_else_is_a_404(self):
        digest = rf.stylesheets()['base'][0]
        async with client() as c:
            for path in (f'/_m/{"0" * 16}/base.css', f'/_m/{digest}/faq.css', f'/_m/{digest}/nothing.css',
                         f'/_m/{digest}/..%2F..%2Fpackage.json', f'/_m/{digest}/base.css.map', '/_m/x/y/z.js'):
                self.assertEqual((await c.get(path)).status_code, 404, path)


if __name__ == '__main__':
    unittest.main()
