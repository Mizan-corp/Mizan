"""/_dev/sections, the variant gallery (website_api/routers/dev_sections.py, PLAN M1-06).

Pins: the gallery page carries no script and frames only its own frame; the frame is served under
the public section pages' CSP, except that the gallery may frame it; every stylesheet it links
answers; unknown switches are refused; and in production every address is a 404.
"""
import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

import httpx
from fastapi import FastAPI

from website_api.routers import dev_sections, public_runtime
from website_api.routers.public_pages import _SECTION_HEADERS


def client():
    app = FastAPI()
    app.include_router(dev_sections.router)
    app.include_router(public_runtime.router)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://localhost:8002')


class GalleryRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_page_has_no_script_and_frames_only_its_own_frame(self):
        async with client() as c:
            res = await c.get('/_dev/sections', params={'theme': 'tech', 'lang': 'en', 'width': '1440'})
        self.assertEqual(res.status_code, 200)
        policy = res.headers['content-security-policy']
        self.assertIn("default-src 'none'", policy)
        self.assertIn("frame-src 'self'", policy)
        self.assertNotIn('script-src', policy)
        self.assertEqual((res.headers['x-robots-tag'], res.headers['cache-control']), ('noindex', 'no-store'))
        self.assertNotIn('<script', res.text)
        self.assertIn('src="/_dev/sections/frame?theme=tech&amp;lang=en" style="inline-size:1440px"', res.text)

    async def test_the_frame_is_a_section_page_under_the_public_policy(self):
        async with client() as c:
            res = await c.get('/_dev/sections/frame', params={'theme': 'sign', 'lang': 'ar'})
            self.assertEqual(res.status_code, 200)
            public = _SECTION_HEADERS['Content-Security-Policy']
            self.assertEqual(res.headers['content-security-policy'],
                             public.replace("frame-ancestors 'none'", "frame-ancestors 'self'"))
            self.assertEqual(res.headers['x-content-type-options'], 'nosniff')
            self.assertIn('class="mz-site mz-theme-sign"', res.text)
            sheets = re.findall(r'<link rel="stylesheet" href="([^"]+)"', res.text)
            self.assertGreaterEqual(len(sheets), 3)
            for href in sheets:
                self.assertEqual((await c.get(href)).status_code, 200, href)
            one = await c.get('/_dev/sections/frame', params={'lang': 'en', 'only': 'rich-text--prose--ready'})
            self.assertEqual((one.status_code, one.text.count('<section ')), (200, 1))

    async def test_unknown_switches_and_entries_are_refused(self):
        async with client() as c:
            for path, params in (('/_dev/sections', {'theme': 'neon'}), ('/_dev/sections', {'lang': 'fr'}),
                                 ('/_dev/sections', {'width': '500'}), ('/_dev/sections/frame', {'theme': 'x'})):
                self.assertEqual((await c.get(path, params=params)).status_code, 400, params)
            self.assertEqual((await c.get('/_dev/sections/frame', params={'only': 'faq--nope--ready'})).status_code, 404)

    async def test_production_answers_404(self):
        with patch('app.core.config.settings.APP_ENV', 'production'):
            async with client() as c:
                for path in ('/_dev/sections', '/_dev/sections/frame'):
                    self.assertEqual((await c.get(path)).status_code, 404, path)


if __name__ == '__main__':
    unittest.main()
