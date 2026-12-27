"""Clean addresses on a shop's own host (website_api/site_addresses.py, PLAN M1-09a).

Pins, on a per-workspace host: an old shape (/site/<slug>/…, ?lang=) gets a 301 to its clean
address with the rest of the query; a clean address reaches the routes in their own shape, marked
clean; a route's redirect, a form's POST included, points at the clean address; what is not a page
and every other host pass through untouched.
"""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.core.config import settings
from app.platform.site.addresses import is_clean
from website_api.site_addresses import SiteAddresses

SHOP = 'shop-c.example'


def app():
    inner = FastAPI()

    @inner.api_route('/{rest:path}', methods=['GET', 'HEAD'])
    async def echo(rest: str, request: Request):
        if request.query_params.get('go'):
            return RedirectResponse(f"/site/shop/{request.query_params['go']}?lang=en&cart_added=x", status_code=302)
        return JSONResponse({'path': request.url.path, 'query': request.url.query, 'clean': is_clean(request)})

    @inner.post('/cart/{slug}/{page}/add')
    async def add(slug: str, page: str):
        return RedirectResponse(f'/site/{slug}/{page}?lang=en&cart_added=m90', status_code=303)

    inner.add_middleware(SiteAddresses)
    return inner


def client(host):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url=f'http://{host}')


class SiteAddressesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.host = patch.object(settings, 'PUBLIC_SITE_HOST', '{slug}-c.example')
        self.host.start()

    def tearDown(self):
        self.host.stop()

    async def test_old_shapes_get_a_301_to_the_clean_address(self):
        async with client(SHOP) as c:
            for asked, moved in (('/site/shop', '/'), ('/site/shop/about', '/about'),
                                 ('/site/shop/shop?q=mouse&lang=en&p=2', '/en/shop?q=mouse&p=2'),
                                 ('/site/shop/product/m90?lang=en', '/en/product/m90'),
                                 ('/about?lang=en', '/en/about'), ('/about?lang=zz', '/about')):
                with self.subTest(asked=asked):
                    res = await c.get(asked)
                    self.assertEqual((res.status_code, res.headers['location']), (301, moved))
                    self.assertEqual(res.headers['x-robots-tag'], 'noindex, nofollow')
            head = await c.head('/site/shop/about')
            self.assertEqual((head.status_code, head.headers['location']), (301, '/about'))

    async def test_a_clean_address_reaches_the_route_in_its_own_shape(self):
        async with client(SHOP) as c:
            for asked, path, query in (('/', '/site/shop', ''), ('/about', '/site/shop/about', ''),
                                       ('/en/about?q=1', '/site/shop/about', 'q=1&lang=en'),
                                       ('/en', '/site/shop', 'lang=en'), ('/product/m90', '/site/shop/product/m90', '')):
                with self.subTest(asked=asked):
                    res = await c.get(asked)
                    self.assertEqual(res.status_code, 200)
                    self.assertEqual(res.json(), {'path': path, 'query': query, 'clean': True})

    async def test_arabic_addresses_and_hostile_ones(self):
        async with client(SHOP) as c:
            res = await c.get('/en/product/سماعة')
            self.assertEqual(res.json(), {'path': '/site/shop/product/سماعة', 'query': 'lang=en', 'clean': True})
            for asked, moved in (('/site/shop/product/سماعة', '/product/%D8%B3%D9%85%D8%A7%D8%B9%D8%A9'),
                                 ('/site/shop//evil.example/x', '/evil.example/x'),
                                 ('/site/shop/%5Cevil.example', '/%5Cevil.example'),
                                 ('/site/shop/a%0d%0aX-Header:1', '/a%0D%0AX-Header:1')):
                with self.subTest(asked=asked):
                    res = await c.get(f'http://{SHOP}{asked}')
                    self.assertEqual((res.status_code, res.headers['location']), (301, moved))

    async def test_a_routes_redirect_points_at_the_clean_address(self):
        async with client(SHOP) as c:
            res = await c.get('/about?go=cart')
            self.assertEqual((res.status_code, res.headers['location']), (302, '/en/cart?cart_added=x'))
            posted = await c.post('/cart/shop/product/add')
            self.assertEqual((posted.status_code, posted.headers['location']), (303, '/en/product?cart_added=m90'))

    async def test_what_is_not_a_page_passes_through(self):
        async with client(SHOP) as c:
            for asked in ('/robots.txt', '/sitemap.xml', '/_m/abc/core.js', '/uploads/t/x.jpg'):
                with self.subTest(asked=asked):
                    res = await c.get(asked)
                    self.assertEqual(res.json(), {'path': asked, 'query': '', 'clean': False})

    async def test_other_hosts_pass_through_untouched(self):
        for host in ('sites.example', 'shop.example', 'api.allmizan.live'):
            async with client(host) as c:
                res = await c.get('/site/shop/about?lang=en')
                self.assertEqual(res.json(), {'path': '/site/shop/about', 'query': 'lang=en', 'clean': False}, host)
                moved = await c.get('/x?go=cart')
                self.assertEqual(moved.headers['location'], '/site/shop/cart?lang=en&cart_added=x', host)
        with patch.object(settings, 'PUBLIC_SITE_HOST', 'sites.example'):  # a literal host: the routes' shape
            async with client('sites.example') as c:
                res = await c.get('/site/shop/about')
                self.assertEqual(res.json()['clean'], False)


if __name__ == '__main__':
    unittest.main()
