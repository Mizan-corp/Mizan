"""The public site's own not-found answers (proof run on 30dfe121, 22 Dec 2026).

1. An address no published page answers on (/site/<slug>/about) returned the framework's
   {"detail":"Not found"}. A live site now answers with its own not-found page: inside the
   site's header and footer, in the visitor's language (?lang= kept on every link), 404,
   noindex, with a link to the site's home. A site that is not live here keeps the generic 404.
2. A product or category template opened at its bare address (/product) rendered an empty
   body between header and footer. It now redirects (302) to the shop page, or to the home
   page when there is none, keeping ?lang=.
3. A product address that answers nothing (the owner switched «يظهر في الموقع» off) keeps its
   404 but leads on: «المنتج ده مش متاح دلوقتي», a link to the shop and, when the product's
   category is still on the site, to that category. Nothing else about the product.

DB is faked by statement, so each test says what the site has, not the order it is read in.
"""
import os
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.core.config import settings
from app.framework.storefront_runtime import SourceUnavailable
from app.platform.tenancy.context import current_tenant_id
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
TID2 = uuid.UUID("b2b975ac-32ac-4813-9b35-e43069616c5f")
CAT = "d4e297df-65df-4b46-8867-f75291939f82"
HOST = "sites.example"

HOME_THEME = {"header": {"brand": "Wirya", "links": [
    {"label": "المتجر", "labels": {"ar": "المتجر", "en": "Shop"}, "href": "/shop"}], "actions": []},
    "footer": {"lines": ["وريا · السويس"]}}
OTHER_THEME = {"header": {"brand": "Stale snapshot", "links": [], "actions": []}}
TITLES = {"ar": "الرئيسية", "en": "Home"}

PLAIN = {"id": "n_r000", "type": "section", "settings": {}, "content": {}, "children": []}
PRODUCT_TEMPLATE = {"id": "n_r000", "type": "section", "children": [
    {"id": "n_card00", "type": "card", "card": {"content": {"ar": {
        "mode": "route", "module": "inventory", "source": "products"}}}}]}
CATEGORY_TEMPLATE = {"id": "n_r000", "type": "section", "children": [
    {"id": "n_card00", "type": "card", "card": {"content": {"ar": {
        "category": "route", "module": "inventory", "source": "category_products"}}}}]}
SHOP_CARDS = {"id": "n_r000", "type": "section", "children": [
    {"id": "n_card00", "type": "card", "card": {"content": {"ar": {
        "mode": "catalogue", "module": "inventory", "source": "products"}}}}]}


def request(query=None, host=HOST, url_query=""):
    return types.SimpleNamespace(headers={"host": host}, client=types.SimpleNamespace(host="203.0.113.7"),
                                 query_params=query or {}, cookies={}, method="GET",
                                 url=types.SimpleNamespace(query=url_query))


def activation(tid=TID, tstatus="active"):
    return MagicMock(tid=tid, tstatus=tstatus, allow_data=True, activation_theme=HOME_THEME)


def live(page_path, tid=TID, theme=None):
    return MagicMock(tid=tid, page_path=page_path, activation_theme=theme)


class FakeSite:
    """db.execute answered by what the statement reads, not by call order."""

    def __init__(self, activations=None, pages=None, live_rows=(), site_page=None, candidates=()):
        self.activations = activations or {}  # page_path -> activation row
        self.pages = pages or {}  # page_path -> page row
        self.live_rows = list(live_rows)
        self.site_page = site_page
        self.candidates = list(candidates)
        self.sql = []
        self.db = AsyncMock()
        self.db.execute.side_effect = self._exec
        self.db.connection.return_value = AsyncMock()

    async def _exec(self, stmt, params=None):
        sql = str(stmt)
        self.sql.append((sql, params))
        result = MagicMock()
        result.first.return_value = None
        result.all.return_value = []
        if "a.page_path = :p" in sql:
            result.first.return_value = self.activations.get(params["p"])
        elif "a.page_path, a.theme" in sql:
            result.all.return_value = self.live_rows
        elif "is_home FROM site_pages" in sql:
            result.first.return_value = self.site_page
        elif "WHERE tenant_id = :t AND slug = :p" in sql:
            result.first.return_value = self.pages.get(params["p"])
        elif "SELECT slug, published_tree FROM site_pages" in sql:
            result.all.return_value = self.candidates
        return result


def a_live_site(**kw):
    """A live site: home and shop and product pages public; the home page decides the chrome."""
    kw.setdefault("live_rows", [live("home", theme=HOME_THEME), live("product", theme=OTHER_THEME),
                                live("shop", theme=OTHER_THEME)])
    kw.setdefault("site_page", MagicMock(slug="home", titles=TITLES, is_home=True))
    return FakeSite(**kw)


class _Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pp._rate_hits.clear()
        self._saved_host = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        settings.PUBLIC_SITE_HOST = self._saved_host
        self.assertIsNone(current_tenant_id.get())


class AnUnknownPageOfALiveSite(_Base):
    async def test_answers_the_sites_own_not_found_page_in_arabic_by_default(self):
        site = a_live_site()
        res = await pp.public_page("site", "about", request(), site.db)
        self.assertEqual(res.status_code, 404)
        self.assertIn("text/html", res.media_type)
        body = res.body.decode()
        self.assertNotIn('"detail"', body)
        self.assertIn('lang="ar"', body)
        self.assertIn("<h1", body)
        self.assertIn("الصفحة دي مش موجودة", body)
        self.assertIn("<title>الصفحة دي مش موجودة</title>", body)
        # The home page's chrome, not another page's older snapshot.
        self.assertIn('class="mz-site-header', body)
        self.assertIn("Wirya", body)
        self.assertNotIn("Stale snapshot", body)
        self.assertIn("وريا · السويس", body)
        self.assertIn('href="/site/site/shop"', body)
        # The way home.
        self.assertIn("الرجوع للصفحة الرئيسية", body)
        self.assertIn('<a class="mz-button mz-button-primary" href="/site/site/"', body)
        self.assertIn('name="robots" content="noindex"', body)
        self.assertNotIn('rel="canonical"', body)
        self.assertEqual(res.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(res.headers.get("cache-control"), "private, no-store")
        self.assertIn("default-src 'none'", res.headers.get("content-security-policy"))

    async def test_an_english_visitor_gets_english_and_every_link_keeps_the_language(self):
        site = a_live_site()
        res = await pp.public_page("site", "about", request({"lang": "en"}), site.db)
        body = res.body.decode()
        self.assertEqual(res.status_code, 404)
        self.assertIn('lang="en"', body)
        self.assertIn("This page doesn&#x27;t exist", body)
        self.assertIn("Go to the home page", body)
        self.assertIn('href="/site/site/?lang=en"', body)
        self.assertIn('href="/site/site/shop?lang=en"', body)
        # A language the site does not offer falls back to its default, never travels.
        res = await pp.public_page("site", "about", request({"lang": "fr"}), a_live_site().db)
        body = res.body.decode()
        self.assertIn('lang="ar"', body)
        self.assertNotIn("lang=fr", body)

    async def test_a_draft_or_archived_page_answers_exactly_like_one_that_never_existed(self):
        unknown = await pp.public_page("site", "about", request(), a_live_site().db)
        pp._rate_hits.clear()
        # The page still has its activation row, but no published tree.
        draft = await pp.public_page("site", "about", request(),
                                     a_live_site(activations={"about": activation()}).db)
        self.assertEqual((draft.status_code, draft.body), (unknown.status_code, unknown.body))

    async def test_a_site_without_a_home_page_has_no_home_link(self):
        site = a_live_site(site_page=MagicMock(slug="shop", titles={"ar": "المتجر"}, is_home=False))
        res = await pp.public_page("site", "about", request(), site.db)
        body = res.body.decode().split("<body", 1)[1]
        self.assertEqual(res.status_code, 404)
        self.assertIn("الصفحة دي مش موجودة", body)
        self.assertNotIn("mz-button", body)
        self.assertNotIn("الرجوع للصفحة الرئيسية", body)

    async def test_the_lookup_only_counts_pages_this_site_serves(self):
        site = a_live_site()
        await pp.public_page("site", "about", request(), site.db)
        sql, params = next((s, p) for s, p in site.sql if "is_home FROM site_pages" in s)
        self.assertIn("status = 'published'", sql)
        self.assertIn("published_tree IS NOT NULL", sql)
        self.assertEqual(params, {"t": TID, "paths": ["home", "product", "shop"]})

    async def test_a_site_that_is_not_live_here_keeps_the_generic_404(self):
        for site in (FakeSite(),  # no enabled activation for this host and slug
                     a_live_site(live_rows=[live("home"), live("shop", tid=TID2)]),  # not one workspace
                     a_live_site(site_page=None)):  # nothing published among them
            pp._rate_hits.clear()
            with self.assertRaises(pp.HTTPException) as cm:
                await pp.public_page("site", "about", request(), site.db)
            self.assertEqual(cm.exception.status_code, 404)

    async def test_a_rate_limited_visitor_is_asked_to_slow_down_before_any_read(self):
        """The same 429 for a live page, an unknown address and the site root, so it says nothing
        about what exists; nothing is read."""
        import time

        for call in (lambda db: pp.public_page("site", "about", request(), db),
                     lambda db: pp.public_page("nothing-here", "about", request(), db),
                     lambda db: pp.public_unknown("site", "en/about", request(), db),
                     lambda db: pp.public_home("site", request(), db)):
            pp._rate_hits["203.0.113.7:" + HOST] = (int(time.time()) // pp._RATE_WINDOW_SECONDS,
                                                    pp._RATE_MAX_REQUESTS)
            site = a_live_site()
            with self.assertRaises(pp.HTTPException) as cm:
                await call(site.db)
            self.assertEqual((cm.exception.status_code, cm.exception.detail), (429, "Too many requests"))
            self.assertIn("Retry-After", cm.exception.headers)
            site.db.execute.assert_not_awaited()

    async def test_the_host_gate_still_comes_first(self):
        site = a_live_site()
        for call in (pp.public_page("site", "about", request(host="evil.example"), site.db),
                     pp.public_unknown("site", "en/about", request(host="evil.example"), site.db),
                     pp.public_unknown("site", "shop/", request(host="evil.example"), site.db)):
            with self.assertRaises(pp.HTTPException):
                await call
        site.db.execute.assert_not_awaited()

    async def test_every_other_shape_of_unknown_address_gets_the_same_page(self):
        calls = (lambda db: pp.public_unknown("site", "en/about", request(), db),
                 lambda db: pp.public_unknown("site", "a/b/c/d/e", request(), db),
                 lambda db: pp.public_page("site", "About Us", request(), db),
                 lambda db: pp.public_page_item("site", "shop", "x", "y", request(), db),
                 lambda db: pp.public_product("site", "x" * 121, request(), db))
        for call in calls:
            pp._rate_hits.clear()
            res = await call(a_live_site().db)
            self.assertEqual(res.status_code, 404)
            self.assertIn("الصفحة دي مش موجودة", res.body.decode())

    async def test_a_trailing_slash_still_reaches_the_page(self):
        res = await pp.public_unknown("site", "shop/", request(url_query="lang=en"), FakeSite().db)
        self.assertEqual(res.status_code, 307)
        self.assertEqual(res.headers["location"], "/site/site/shop?lang=en")
        res = await pp.public_unknown("site", "product/فأرة/", request(), FakeSite().db)
        self.assertEqual(res.headers["location"], "/site/site/product/%D9%81%D8%A3%D8%B1%D8%A9")

    def test_the_catch_all_is_the_last_visitor_route(self):
        paths = [route.path for route in pp.router.routes]
        self.assertEqual(paths[-1], "/site/{slug}/{rest:path}")
        self.assertLess(paths.index("/site/{slug}/product/{item_slug}"), paths.index("/site/{slug}/{rest:path}"))


class ABareTemplateAddress(_Base):
    def site(self, tree=PRODUCT_TEMPLATE, path="product"):
        page = MagicMock(slug=path, titles={"ar": "المنتج", "en": "Product"}, published_tree=tree, home_slug="home")
        return a_live_site(activations={path: activation()}, pages={path: page})

    async def visit(self, query=None, shop="/shop", tree=PRODUCT_TEMPLATE, path="product"):
        render = AsyncMock(side_effect=AssertionError("a bare template is never rendered"))
        with patch.object(pp, "_render_public", new=render), \
                patch.object(pp, "_shop_page_path", new=AsyncMock(return_value=shop)) as lookup:
            res = await pp.public_page("site", path, request(query), self.site(tree, path).db)
        return res, lookup

    async def test_the_product_page_moves_to_the_shop(self):
        res, lookup = await self.visit()
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.headers["location"], "/site/site/shop")
        self.assertEqual(lookup.await_args.args[1:], (HOST, "site", TID))

    async def test_the_language_travels_and_a_bad_one_is_dropped(self):
        res, _ = await self.visit({"lang": "en"})
        self.assertEqual(res.headers["location"], "/site/site/shop?lang=en")
        res, _ = await self.visit({"lang": "en\r\nx"})
        self.assertEqual(res.headers["location"], "/site/site/shop")

    async def test_without_a_shop_page_it_goes_home(self):
        res, _ = await self.visit({"lang": "en"}, shop=None)
        self.assertEqual((res.status_code, res.headers["location"]), (302, "/site/site?lang=en"))
        res, _ = await self.visit(shop=None)
        self.assertEqual(res.headers["location"], "/site/site")

    async def test_the_category_template_moves_too(self):
        res, _ = await self.visit(tree=CATEGORY_TEMPLATE, path="category")
        self.assertEqual((res.status_code, res.headers["location"]), (302, "/site/site/shop"))

    async def test_a_page_that_reads_no_record_renders_as_before(self):
        with patch.object(pp, "_render_public", new=AsyncMock(return_value="<html>shop</html>")), \
                patch.object(pp, "_shop_page_path", new=AsyncMock(side_effect=AssertionError)):
            res = await pp.public_page("site", "shop", request(), self.site(SHOP_CARDS, "shop").db)
        self.assertEqual(res.status_code, 200)

    async def test_a_template_with_its_record_renders_as_before(self):
        with patch.object(pp, "_render_public", new=AsyncMock(return_value="<html>p</html>")), \
                patch.object(pp, "_public_slug_for_item", new=AsyncMock(return_value=None)), \
                patch.object(pp, "_shop_page_path", new=AsyncMock(side_effect=AssertionError)):
            res = await pp.public_page_item("site", "product", "p", CAT, request(), self.site().db)
        self.assertEqual(res.status_code, 200)


class TheShopAndCategoryPages(_Base):
    async def pick(self, finder, candidates, enabled):
        site = FakeSite(candidates=[MagicMock(slug=s, published_tree=t) for s, t in candidates])

        async def activation_for(db, host, slug, path):
            return activation() if path in enabled else None

        with patch.object(pp, "_activation", new=activation_for):
            found = await finder(site.db, HOST, "site", TID)
        return found, site.sql[-1]

    async def test_the_shop_is_its_page_at_shop_first(self):
        found, (sql, params) = await self.pick(pp._shop_page_path, [("shop", SHOP_CARDS), ("deals", SHOP_CARDS)],
                                               {"shop", "deals"})
        self.assertEqual(found, "/shop")
        self.assertIn("NOT is_home", sql)
        self.assertIn("status = 'published'", sql)
        self.assertEqual(params, {"t": TID, "prefer": "shop"})

    async def test_never_a_template_and_never_a_page_visitors_cannot_open(self):
        found, _ = await self.pick(pp._shop_page_path,
                                   [("product", PRODUCT_TEMPLATE), ("shop", SHOP_CARDS), ("deals", SHOP_CARDS)],
                                   {"product", "deals"})
        self.assertEqual(found, "/deals")
        found, _ = await self.pick(pp._shop_page_path, [("product", PRODUCT_TEMPLATE)], {"product"})
        self.assertIsNone(found)

    async def test_the_category_page_is_the_category_template(self):
        found, (sql, params) = await self.pick(pp._category_page_path,
                                               [("shop", SHOP_CARDS), ("category", CATEGORY_TEMPLATE)],
                                               {"shop", "category"})
        self.assertEqual(found, "/category")
        self.assertIn('@.category == "route"', sql)
        self.assertEqual(params["prefer"], "category")
        found, _ = await self.pick(pp._category_page_path, [("category", CATEGORY_TEMPLATE)], set())
        self.assertIsNone(found)


class AProductAddressThatAnswersNothing(_Base):
    async def visit(self, query=None, shop="/shop", category=CAT, category_page="/category", home="home"):
        page = MagicMock(slug="product", titles={"ar": "صفحة المنتج", "en": "Product"},
                         published_tree=PRODUCT_TEMPLATE, home_slug=home)
        site = a_live_site(activations={"product": activation()}, pages={"product": page})
        hidden = AsyncMock(side_effect=category) if isinstance(category, Exception) else AsyncMock(return_value=category)
        with patch.object(pp, "_route_item_by_slug", new=AsyncMock(return_value=None)), \
                patch.object(pp, "_moved_product_slug", new=AsyncMock(return_value=None)), \
                patch.object(pp, "_shop_page_path", new=AsyncMock(return_value=shop)), \
                patch.object(pp, "_hidden_product_category", new=hidden), \
                patch.object(pp, "_category_page_path", new=AsyncMock(return_value=category_page)):
            res = await pp.public_product("site", "logitech-m90", request(query), site.db)
        return res, hidden

    async def test_it_says_so_and_leads_to_the_shop_and_the_category(self):
        res, hidden = await self.visit()
        self.assertEqual(res.status_code, 404)
        body = res.body.decode()
        self.assertIn("المنتج ده مش متاح دلوقتي", body)
        self.assertIn("<title>المنتج ده مش متاح دلوقتي</title>", body)
        self.assertIn('<a class="mz-button mz-button-primary" href="/site/site/shop">تصفّح المتجر</a>', body)
        self.assertIn(f'<a class="mz-button mz-button-secondary" href="/site/site/category/c/{CAT}">'
                      "منتجات من نفس الفئة</a>", body)
        self.assertIn('name="robots" content="noindex"', body)
        self.assertIn('class="mz-site-header', body)
        # The lookup is given the workspace and the typed address, nothing else.
        self.assertEqual(hidden.await_args.args[1:], (TID, "logitech-m90"))

    async def test_in_english_both_links_keep_the_language(self):
        res, _ = await self.visit({"lang": "en"})
        body = res.body.decode()
        self.assertIn("This product is not available right now", body)
        self.assertIn('href="/site/site/shop?lang=en">Browse the shop</a>', body)
        self.assertIn(f'href="/site/site/category/c/{CAT}?lang=en">More from this category</a>', body)

    async def test_no_category_link_unless_the_category_and_its_page_are_on_the_site(self):
        for kw in ({"category": None}, {"category_page": None}, {"category": SourceUnavailable("x")}):
            pp._rate_hits.clear()
            res, _ = await self.visit(**kw)
            body = res.body.decode()
            self.assertEqual(res.status_code, 404)
            self.assertIn('href="/site/site/shop"', body)
            self.assertNotIn("/c/", body)
            self.assertNotIn("منتجات من نفس الفئة", body)

    async def test_without_a_shop_page_it_leads_home_and_without_either_nowhere(self):
        res, _ = await self.visit(shop=None, category=None)
        body = res.body.decode().split("<body", 1)[1]
        self.assertIn('class="mz-button mz-button-primary" href="/site/site/">تصفّح المتجر</a>', body)
        pp._rate_hits.clear()
        res, _ = await self.visit(shop=None, category=None, home=None)
        self.assertNotIn("mz-button", res.body.decode().split("<body", 1)[1])

    async def test_nothing_about_the_product_reaches_the_page(self):
        res, _ = await self.visit()
        body = res.body.decode()
        self.assertNotIn("logitech", body.lower())
        self.assertNotIn("صفحة المنتج", body)  # not even the template page's own title


if __name__ == "__main__":
    unittest.main()
