"""Search engines on a shop site's own host: «يظهر في جوجل» (public_robots.py).

Every shop host used to answer `X-Robots-Tag: noindex, nofollow` and a robots.txt with
`Disallow: /`, because the API rule (ADR-016) ran before routing by host (deploy/server/asgi.py,
covered in deploy/server/tests/test_asgi_robots.py). Now the site answers per site, by the owner's
switch: off (every site until the owner turns it on) keeps noindex everywhere; on drops the header
on the site's pages and robots.txt, puts the index meta in the page, and robots.txt allows
crawling. A literal PUBLIC_SITE_HOST, a site that is not live, and the website API's other routes
stay noindex.
"""
import types
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.db.base import get_db
from website_api.routers import public_pages as pp
from website_api.routers import public_robots as robots

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
PATTERN = "{slug}-c.example.test"
SITE_HOST = "shop-one-c.example.test"
ON = {"header": {"brand": "Shop One"}, "seo": {"index": True}}
OFF = {"header": {"brand": "Shop One"}}


def page(titles=None, block=None):
    block = block or {"id": "n_h100", "type": "heading", "settings": {}, "content": {"ar": {"text": "أهلا"}}}
    tree = {"id": "n_r000", "type": "section", "settings": {}, "content": {}, "children": [
        {"id": "n_c000", "type": "columns", "settings": {}, "content": {}, "children": [
            {"id": "n_c100", "type": "column", "settings": {}, "content": {}, "children": [block]}]}]}
    return MagicMock(slug="home", titles=titles or {"ar": "الرئيسية"}, published_tree=tree, home_slug="home")


def db_scripted(results):
    """db.execute returns, per call in order, a result whose .first() is the next item."""
    db = AsyncMock()
    items = iter(results)

    async def _exec(stmt, params=None):
        r = MagicMock()
        r.first.return_value = next(items)
        return r

    db.execute.side_effect = _exec
    db.connection.return_value = AsyncMock()
    return db


def visit(host=SITE_HOST):
    return types.SimpleNamespace(headers={"host": host}, client=types.SimpleNamespace(host="203.0.113.7"),
                                 query_params={}, cookies={}, method="GET", state=types.SimpleNamespace())


class Configured(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pp._rate_hits.clear()
        self._saved = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = PATTERN

    def tearDown(self):
        settings.PUBLIC_SITE_HOST = self._saved


class PageTests(Configured):
    async def serve(self, theme, host=SITE_HOST, served=None):
        req = visit(host)
        row = MagicMock(tid=TID, tstatus="active", allow_data=False, activation_theme=theme)
        res = await pp.public_page("shop-one", "home", req, db_scripted([None, row, None, None, served or page()]))
        return res, req

    async def test_a_site_with_the_switch_on_says_index_in_the_page(self):
        res, req = await self.serve(ON)
        html = res.body.decode()
        self.assertEqual(res.status_code, 200)
        self.assertIn('<meta name="robots" content="index, follow, max-image-preview:large">', html)
        self.assertNotIn("noindex", html)
        self.assertTrue(getattr(req.state, robots._INDEXABLE, False))

    async def test_a_site_with_the_switch_off_says_noindex_in_the_page(self):
        for theme in (OFF, {**OFF, "seo": {}}, None):
            res, req = await self.serve(theme)
            self.assertIn('<meta name="robots" content="noindex">', res.body.decode())
            self.assertFalse(getattr(req.state, robots._INDEXABLE, False))

    async def test_a_visitors_own_page_stays_noindex_with_the_switch_on(self):
        # The cart, checkout, account and repair tracking hold nothing a search should find.
        from app.platform.site import render
        self.assertIn("checkout", render.VISITOR_ONLY_TYPES)
        res, req = await self.serve(ON, served=page(block={"id": "n_t100", "type": "maintenance_track",
                                                            "settings": {}, "content": {}}))
        self.assertEqual(res.status_code, 200)
        self.assertIn('<meta name="robots" content="noindex">', res.body.decode())
        self.assertFalse(getattr(req.state, robots._INDEXABLE, False))

    async def test_a_literal_host_is_never_indexed(self):
        settings.PUBLIC_SITE_HOST = "c.example.test"
        req = visit("c.example.test")
        row = MagicMock(tid=TID, tstatus="active", allow_data=False, activation_theme=ON)
        res = await pp.public_page("studio", "home", req, db_scripted([None, row, None, None, page()]))
        self.assertIn('<meta name="robots" content="noindex">', res.body.decode())
        self.assertFalse(getattr(req.state, robots._INDEXABLE, False))


def app_with(db):
    """The robots route and the middleware as main.py mounts them, plus two stand-ins: a site
    page that says it may be indexed, and an API route that says nothing."""
    app = FastAPI()
    app.include_router(robots.router)

    @app.get("/site/shop-one/home")
    async def site_page(request: Request):
        robots.allow_indexing(request)
        return HTMLResponse("<html>ok</html>")

    @app.get("/signup")
    async def api_route():
        return {"ok": True}

    async def scripted():
        yield db

    app.dependency_overrides[get_db] = scripted
    app.add_middleware(robots.SiteRobots)
    return app


async def get(app, path, host=SITE_HOST):
    transport = httpx.ASGITransport(app=app, client=("203.0.113.8", 1234))
    async with httpx.AsyncClient(transport=transport, base_url=f"http://{host}") as client:
        return await client.get(path, headers={"host": host})


def site_lookup(pages, indexable):
    """robots.txt's reads: bypass on, the site's public pages, bypass off."""
    return db_scripted([None, types.SimpleNamespace(pages=pages, indexable=indexable), None])


class HostTests(Configured):
    async def test_robots_txt_allows_crawling_when_the_switch_is_on(self):
        res = await get(app_with(site_lookup(3, True)), "/robots.txt")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.text, f"User-agent: *\nAllow: /\nSitemap: https://{SITE_HOST}/sitemap.xml\n")
        self.assertNotIn("x-robots-tag", res.headers)
        self.assertTrue(res.headers["content-type"].startswith("text/plain"))

    async def test_robots_txt_disallows_when_off_or_not_live(self):
        for pages, indexable in ((3, False), (3, None), (0, None)):
            pp._rate_hits.clear()
            res = await get(app_with(site_lookup(pages, indexable)), "/robots.txt")
            self.assertEqual(res.text, "User-agent: *\nDisallow: /\n", (pages, indexable))
            self.assertEqual(res.headers["x-robots-tag"], "noindex, nofollow")

    async def test_robots_txt_counts_as_a_page_view_and_a_limited_answer_never_allows(self):
        from unittest.mock import patch
        db = db_scripted([])
        with patch.object(pp, "_page_rate_ok", AsyncMock(return_value=False)) as limit:
            res = await get(app_with(db), "/robots.txt")
        self.assertEqual((res.status_code, res.text), (429, "User-agent: *\nDisallow: /\n"))
        self.assertEqual(limit.await_args.args[1], SITE_HOST)
        db.execute.assert_not_awaited()

    async def test_robots_txt_on_another_host_reads_nothing(self):
        db = db_scripted([])
        res = await get(app_with(db), "/robots.txt", host="web-api.example.test")
        self.assertEqual(res.text, "User-agent: *\nDisallow: /\n")
        db.execute.assert_not_awaited()

    async def test_the_lookup_keys_on_the_hosts_own_workspace(self):
        db = site_lookup(1, True)
        await get(app_with(db), "/robots.txt")
        sql, params = db.execute.await_args_list[1].args
        self.assertIn("t.slug = :s", str(sql))
        self.assertIn("a.enabled IS TRUE", str(sql))
        self.assertEqual(params, {"h": SITE_HOST, "s": "shop-one"})

    async def test_a_page_of_a_site_that_asks_to_be_indexed_has_no_noindex_header(self):
        res = await get(app_with(db_scripted([])), "/site/shop-one/home")
        self.assertNotIn("x-robots-tag", res.headers)

    async def test_everything_else_on_a_site_host_stays_noindex(self):
        app = app_with(db_scripted([]))
        for path in ("/signup", "/nothing-here"):
            res = await get(app, path)
            self.assertEqual(res.headers["x-robots-tag"], "noindex, nofollow", path)

    async def test_a_literal_site_host_stays_noindex(self):
        settings.PUBLIC_SITE_HOST = "c.example.test"
        res = await get(app_with(db_scripted([])), "/site/shop-one/home", host="c.example.test")
        self.assertEqual(res.headers["x-robots-tag"], "noindex, nofollow")

    async def test_other_hosts_pass_through(self):
        # The APIs get their noindex from deploy/server/asgi.py, not from here.
        res = await get(app_with(db_scripted([])), "/signup", host="web-api.example.test")
        self.assertNotIn("x-robots-tag", res.headers)


def test_the_website_api_mounts_the_route_and_the_middleware():
    import main

    assert any(m.cls is robots.SiteRobots for m in main.app.user_middleware)
    assert any(getattr(r, "path", None) == "/robots.txt" for r in main.app.routes)
