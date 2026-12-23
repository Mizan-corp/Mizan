"""Visitor dynamic template routes (Phase 3): /site/{slug}/{page}/{p|c}/{uuid}.

Pins: kind and item_id are strictly validated (404, no DB read); the same
(host, slug, page_path) activation row governs item URLs; the normalized UUID
reaches _render_public as route_item; the canonical carries the item suffix.
DB is mocked like test_public_pages.py.
"""
import types
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import os, sys
from pathlib import Path
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.platform.tenancy.context import current_tenant_id
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
PID = uuid.UUID("b2c075bd-43bd-5924-a645-d53079717d60")
HOST = "sites.example"


def make_request(host=HOST, ip="203.0.113.10"):
    return types.SimpleNamespace(headers={"host": host}, client=types.SimpleNamespace(host=ip),
                                 query_params={})


def db_scripted(results):
    db = AsyncMock()
    items = iter(results)

    async def _exec(stmt, params=None):
        r = MagicMock()
        r.first.return_value = next(items)
        return r

    db.execute.side_effect = _exec
    db.connection.return_value = AsyncMock()
    return db


def ok_script():
    # Bypass on, activation, bypass off, bind, page (same shape as
    # test_public_pages.ok_script).
    page = MagicMock(slug="product", titles={"en": "Product"}, published_tree={"id": "n_r", "type": "section"})
    return [None, pp_row(), None, None, page]


def pp_row():
    return MagicMock(tid=TID, tstatus="active", allow_data=True, activation_theme={})


async def no_public_slug(db_, tid, item_key):
    """The product page's id address keeps the id shape when no public slug applies."""
    return None


class PublicItemRouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pp._rate_hits.clear()
        # The settings singleton is built at first import, so env-before-import cannot
        # reach it once another module imported main first; set the attribute directly
        # (same pattern as test_public_pages).
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    async def test_unknown_kind_and_bad_uuid_are_the_site_not_found_without_a_record_read(self):
        # An address no route serves gets the site's own not-found page (or the generic
        # 404 for a site that is not live); the malformed segment never reaches a reader.
        db = AsyncMock()
        for kind, item in (("x", str(PID)), ("p", "not-a-uuid"), ("c", "../../etc"), ("p", "")):
            pp._rate_hits.clear()
            site_404 = AsyncMock(return_value=pp.HTMLResponse("site 404", status_code=404))
            with patch.object(pp, "_site_not_found", new=site_404), \
                    patch.object(pp, "_activation", new=AsyncMock(side_effect=AssertionError)):
                resp = await pp.public_page_item("site", "product", kind, item, make_request(), db)
            self.assertEqual(resp.status_code, 404)
            self.assertEqual(site_404.await_args.args[1:3], (HOST, "site"))
        db.execute.assert_not_called()

    async def test_activation_row_governs_item_urls(self):
        # bypass on, no activation row, bypass off; then no live site either
        db = db_scripted([None, None, None, None, None, None])
        with self.assertRaises(pp.HTTPException) as cm:
            await pp.public_page_item("site", "product", "p", str(PID), make_request(), db)
        self.assertEqual(cm.exception.status_code, 404)

    async def test_route_item_and_canonical_reach_render(self):
        db = db_scripted(ok_script())
        seen = {}

        async def render(db_, page, theme, tid, canonical, link_base=None, query=None,
                         lang_override=None, route_item=None, route_kind=None,
                         form_action_base=None, form_sent=None, cart_cookie=None, cart_set_base=None,
                         cart_allow_data=False, cart_add_base=None, checkout=None, track=None, account=None, services=None, site_root=None, **kwargs):
            seen.update(canonical=canonical, route_item=route_item, tid=tid,
                        form_action_base=form_action_base, form_sent=form_sent)
            return "<html>ok</html>"

        with patch.object(pp, "_render_public", new=render):
            resp = await pp.public_page_item("site", "shop", "p", str(PID).upper(), make_request(), db)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(seen["route_item"], str(PID))
        self.assertEqual(seen["canonical"], f"https://{HOST}/site/site/shop/p/{PID}")
        self.assertEqual(seen["tid"], TID)
        self.assertEqual(seen["form_action_base"], "/forms/site/shop")
        self.assertIsNone(seen["form_sent"])
        self.assertIsNone(current_tenant_id.get())

    async def test_a_form_sent_back_reaches_render(self):
        # public_forms.py sends a phone-or-email form left empty back with ?form_error=<node>;
        # the page route hands it to the renderer, which shows the form's error line.
        db = db_scripted(ok_script())
        seen = {}

        async def render(*args, **kwargs):
            seen.update(kwargs)
            return "<html>ok</html>"

        request = make_request()
        request.query_params = {"form_error": "n_form01", "lang": "ar"}
        with patch.object(pp, "_render_public", new=render):
            resp = await pp.public_page_item("site", "shop", "p", str(PID), request, db)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(seen["form_error"], "n_form01")

    async def test_category_kind_canonical(self):
        db = db_scripted(ok_script())
        seen = {}

        async def render(db_, page, theme, tid, canonical, link_base=None, query=None,
                         lang_override=None, route_item=None, route_kind=None,
                         form_action_base=None, form_sent=None, cart_cookie=None, cart_set_base=None,
                         cart_allow_data=False, cart_add_base=None, checkout=None, track=None, account=None, services=None, site_root=None, **kwargs):
            seen["canonical"] = canonical
            seen["route_kind"] = route_kind
            return "<html>ok</html>"

        with patch.object(pp, "_render_public", new=render):
            await pp.public_page_item("site", "shop", "c", str(PID), make_request(), db)
        self.assertEqual(seen["canonical"], f"https://{HOST}/site/site/shop/c/{PID}")
        self.assertEqual(seen["route_kind"], "c")

    async def test_product_id_address_redirects_to_the_canonical_slug(self):
        # Owner decision: the canonical product address is /product/<slug>. The
        # page-scoped id shape stays reachable for old links and for a changed slug,
        # and answers with a permanent redirect instead of serving a second address.
        db = db_scripted(ok_script())
        rendered = []

        async def render(*a, **k):
            rendered.append(a)
            return "<html>ok</html>"

        async def slug_for(db_, tid, item_key):
            self.assertEqual(item_key, str(PID))
            self.assertEqual(tid, TID)
            return "acme-widget"

        with patch.object(pp, "_render_public", new=render), \
             patch.object(pp, "_public_slug_for_item", new=slug_for):
            resp = await pp.public_page_item("site", "product", "p", str(PID), make_request(), db)
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp.headers["location"], "/site/site/product/acme-widget")
        self.assertEqual(rendered, [])
        self.assertIsNone(current_tenant_id.get())

    async def test_product_id_redirect_keeps_the_visitor_language(self):
        async def slug_for(db_, tid, item_key):
            return "acme-widget"

        for query, location in (({"lang": "en"}, "/site/site/product/acme-widget?lang=en"),
                                ({"lang": "en\"x"}, "/site/site/product/acme-widget")):
            pp._rate_hits.clear()
            request = make_request()
            request.query_params = query
            with patch.object(pp, "_render_public", new=AsyncMock()), \
                 patch.object(pp, "_public_slug_for_item", new=slug_for):
                resp = await pp.public_page_item("site", "product", "p", str(PID), request,
                                                 db_scripted(ok_script()))
            self.assertEqual(resp.status_code, 301)
            self.assertEqual(resp.headers["location"], location)

    async def test_product_id_address_without_a_public_slug_still_renders(self):
        # A record that is not exposable, or whose key would be ambiguous, keeps the
        # id address: the redirect must never point at a 404 or the wrong product.
        db = db_scripted(ok_script())
        seen = {}

        async def render(db_, page, theme, tid, canonical, **k):
            seen["canonical"] = canonical
            return "<html>ok</html>"

        async def slug_for(db_, tid, item_key):
            return None

        with patch.object(pp, "_render_public", new=render), \
             patch.object(pp, "_public_slug_for_item", new=slug_for):
            resp = await pp.public_page_item("site", "product", "p", str(PID), make_request(), db)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(seen["canonical"], f"https://{HOST}/site/site/product/p/{PID}")

    async def test_slug_route_emits_the_slug_address_as_canonical(self):
        # The canonical is the address the owner named, not the id shape the
        # page-scoped route uses internally: this is what search indexes.
        db = db_scripted(ok_script())
        seen = {}

        async def render(db_, page, theme, tid, canonical, **k):
            seen.update(canonical=canonical, route_item=k.get("route_item"))
            return "<html>ok</html>"

        async def resolve(db_, tid, item_slug):
            self.assertEqual(item_slug, "acme-widget")
            self.assertEqual(tid, TID)
            return str(PID)

        with patch.object(pp, "_render_public", new=render), \
             patch.object(pp, "_route_item_by_slug", new=resolve):
            resp = await pp.public_product("site", "acme-widget", make_request(), db)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(seen["canonical"], f"https://{HOST}/site/site/product/acme-widget")
        self.assertEqual(seen["route_item"], str(PID))

    async def test_unknown_product_address_gets_the_styled_notice_not_json(self):
        # Acceptance run, 22 Dec 2026: /product/<unknown> answered {"detail":"Not found"}.
        # It now answers with the product notice, 404, in the visitor's language, with the
        # way on to the shop page.
        async def resolve(db_, tid, item_slug):
            return None

        for lang, heading, back, href in ((None, "المنتج ده مش متاح دلوقتي", "تصفّح المتجر", "/site/site/shop"),
                                          ("en", "This product is not available right now", "Browse the shop",
                                           "/site/site/shop?lang=en")):
            page = MagicMock(slug="product", titles={"ar": "صفحة المنتج", "en": "Product"},
                             published_tree={"id": "n_r", "type": "section"}, home_slug="home")
            db = db_scripted([None, pp_row(), None, None, page])
            request = make_request()
            request.query_params = {"lang": lang} if lang else {}
            with patch.object(pp, "_route_item_by_slug", new=resolve), \
                    patch.object(pp, "_moved_product_slug", new=AsyncMock(return_value=None)), \
                    patch.object(pp, "_shop_page_path", new=AsyncMock(return_value="/shop")), \
                    patch.object(pp, "_hidden_product_category", new=AsyncMock(return_value=None)):
                resp = await pp.public_product("site", "nope-xyz", request, db)
            self.assertEqual(resp.status_code, 404)
            self.assertIn("text/html", resp.media_type)
            body = resp.body.decode()
            self.assertIn(heading, body)
            self.assertIn(f'href="{href}"', body)
            self.assertIn(back, body)
            self.assertIn('name="robots" content="noindex"', body)
            self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")
            self.assertIsNone(current_tenant_id.get())

    async def test_unknown_product_address_without_a_product_page_reads_no_product(self):
        # No published product page: the address is an unknown page of the site (here a
        # site the lookup does not find live, so the generic 404), never a product read.
        async def resolve(db_, tid, item_slug):
            raise AssertionError("no product page, nothing to resolve")

        db = db_scripted([None, pp_row(), None, None, None, None, None, None])
        with patch.object(pp, "_route_item_by_slug", new=resolve):
            with self.assertRaises(pp.HTTPException) as cm:
                await pp.public_product("site", "nope-xyz", make_request(), db)
        self.assertEqual(cm.exception.status_code, 404)

    async def test_notice_has_no_back_link_without_a_home_page(self):
        bare = pp._route_notice_document({"ar": "منتج"}, None, {}, "/site/s", back=False)
        self.assertNotIn('class="mz-button', bare)
        self.assertNotIn("<a ", bare.split("<body>", 1)[1])
        self.assertIn('href="/site/s/"', pp._route_notice_document({"ar": "منتج"}, None, {}, "/site/s", back=True))

    async def test_back_link_keeps_the_language_like_every_site_link(self):
        # Same rule as render._site_link: the default language stays at the bare address, any
        # other travels as ?lang=, and a language the page does not offer is never added.
        titles = {"ar": "منتج", "en": "Product"}
        doc = lambda lang: pp._route_notice_document(titles, lang, {}, "/site/s", back=True)  # noqa: E731
        self.assertIn('href="/site/s/?lang=en"', doc("en"))
        self.assertIn('href="/site/s/"', doc("ar"))
        self.assertIn('href="/site/s/"', doc("fr"))
        self.assertNotIn("lang=fr", doc("fr"))

    async def test_the_notice_wears_the_site_header_and_footer(self):
        # Acceptance rerun, 22 Dec: the styled 404 had no site header or footer, so a visitor on
        # an old product address lost the shop's navigation exactly when they needed it.
        theme = {"header": {"brand": "Wirya", "links": [{"label": "المتجر", "labels": {"ar": "المتجر", "en": "Shop"},
                                                         "href": "/shop"}], "actions": []},
                 "footer": {"lines": ["وريا · السويس"]}}
        titles = {"ar": "صفحة المنتج", "en": "Product"}
        arabic = pp._route_notice_document(titles, None, theme, "/site/s", back=True)
        self.assertIn('class="mz-site-header', arabic)
        self.assertIn('href="/site/s/shop"', arabic)
        self.assertIn('class="mz-site-footer', arabic)
        self.assertIn("وريا · السويس", arabic)
        self.assertIn("<h1", arabic)
        self.assertIn("هذا العنصر غير متاح", arabic)
        self.assertIn('name="robots" content="noindex"', arabic)
        self.assertNotIn('rel="canonical"', arabic)
        english = pp._route_notice_document(titles, "en", theme, "/site/s", back=True)
        # Header links keep the visitor's language, like on every other page.
        self.assertIn('href="/site/s/shop?lang=en"', english)
        self.assertIn("This item is not available", english)

    async def test_missing_route_record_gets_generic_notice(self):
        # A route URL whose record does not resolve renders one generic
        # visitor notice with 404 - never a holed page, never which cause.
        db = db_scripted(ok_script())

        async def render(db_, page, theme, tid, canonical, link_base=None, query=None,
                         lang_override=None, route_item=None, route_kind=None,
                         form_action_base=None, form_sent=None, cart_cookie=None, cart_set_base=None,
                         cart_allow_data=False, cart_add_base=None, checkout=None, track=None, account=None, services=None, site_root=None, **kwargs):
            raise pp.RouteRecordUnavailable()

        with patch.object(pp, "_public_slug_for_item", new=no_public_slug), \
             patch.object(pp, "_render_public", new=render):
            resp = await pp.public_page_item("site", "product", "p", str(PID), make_request(), db)
        self.assertEqual(resp.status_code, 404)
        body = resp.body.decode()
        self.assertIn("This item is not available", body)
        self.assertIn('lang="en"', body)
        self.assertNotIn(str(PID), body)
        self.assertIsNone(current_tenant_id.get())

    async def test_notice_language_follows_page_and_override(self):
        doc = lambda titles, lang: pp._route_notice_document(titles, lang, {}, "/site/s", back=True)  # noqa: E731
        arabic = doc({"ar": "منتج", "en": "Product"}, None)
        self.assertIn('lang="ar"', arabic)
        self.assertIn("هذا العنصر غير متاح", arabic)
        self.assertIn("<title>منتج</title>", arabic)
        english = doc({"ar": "منتج", "en": "Product"}, "en")
        self.assertIn('lang="en"', english)
        # An override the page does not offer falls back to the page default.
        fallback = doc({"en": "Product"}, "ar")
        self.assertIn('lang="en"', fallback)
        # The page title is escaped before it reaches the notice.
        escaped = doc({"en": '<script>x</script>'}, None)
        self.assertNotIn("<script>x</script>", escaped)

    async def test_missing_route_record_notice_keeps_security_headers(self):
        db = db_scripted(ok_script())

        async def render(db_, page, theme, tid, canonical, link_base=None, query=None,
                         lang_override=None, route_item=None, route_kind=None,
                         form_action_base=None, form_sent=None, cart_cookie=None, cart_set_base=None,
                         cart_allow_data=False, cart_add_base=None, checkout=None, track=None, account=None, services=None, site_root=None, **kwargs):
            raise pp.RouteRecordUnavailable()

        with patch.object(pp, "_public_slug_for_item", new=no_public_slug), \
             patch.object(pp, "_render_public", new=render):
            resp = await pp.public_page_item("site", "product", "p", str(PID), make_request(), db)
        self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")


    async def test_render_failure_is_logged_and_the_response_stays_opaque(self):
        # A 503 that discards the exception leaves an operator a status code and
        # no traceback. The reason is logged with its type; the client gets nothing.
        db = db_scripted(ok_script())

        async def render(db_, page, theme, tid, canonical, link_base=None, query=None,
                         lang_override=None, route_item=None, route_kind=None,
                         form_action_base=None, form_sent=None, cart_cookie=None, cart_set_base=None,
                         cart_allow_data=False, cart_add_base=None, checkout=None, track=None, account=None, services=None, site_root=None, **kwargs):
            raise pp.SourceUnavailable('Exact website card policy required.')

        with patch.object(pp, "_public_slug_for_item", new=no_public_slug), \
             patch.object(pp, "_render_public", new=render), \
                self.assertLogs(pp.__name__, level="WARNING") as logs:
            with self.assertRaises(pp.HTTPException) as raised:
                await pp.public_page_item("site", "product", "p", str(PID), make_request(), db)

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail, "Unavailable")
        logged = "\n".join(logs.output)
        self.assertIn("SourceUnavailable", logged)
        self.assertIn("Exact website card policy required.", logged)
        self.assertNotIn("card policy", str(raised.exception.detail))


if __name__ == '__main__':
    unittest.main()


class PagerLanguageTests(unittest.IsolatedAsyncioTestCase):
    """The pager's links follow the same rule as every other internal link: the
    language travels only when the page is served in a non-default language."""

    async def pager(self, lang_override, query=None):
        seen = {}

        def render_document(tree, meta, theme, **kwargs):
            seen.update(kwargs)
            return "<html></html>"

        page = MagicMock(titles={"ar": "المتجر", "en": "Shop"}, published_tree={"id": "n_r", "type": "section"})
        with patch("app.platform.site.service.check_bound_tree", new=AsyncMock()), \
             patch.object(pp, "get_active_modules", new=AsyncMock(return_value=set())), \
             patch("app.platform.site.storefront.card_runtime.has_card", return_value=True), \
             patch("app.platform.site.storefront.card_runtime.resolve_cards",
                   new=AsyncMock(return_value=({}, {"page": 2, "pages": 3}))), \
             patch("app.platform.site.render.render_document", new=render_document):
            await pp._render_public(AsyncMock(), page, {}, TID, "https://x/site/s/shop",
                                    lang_override=lang_override, listing_page=2, query=query,
                                    pagination_base="/site/s/shop")
        return seen["pagination"]

    async def test_english_pager_links_keep_english(self):
        pager = await self.pager("en")
        self.assertEqual((pager["prev"], pager["next"]), ("/site/s/shop?p=1&lang=en", "/site/s/shop?p=3&lang=en"))

    async def test_default_and_unknown_languages_stay_bare(self):
        for override in (None, "ar", "fr", "en<x"):
            pager = await self.pager(override)
            self.assertEqual((pager["prev"], pager["next"]), ("/site/s/shop?p=1", "/site/s/shop?p=3"))

    async def test_the_pages_of_a_search_stay_that_search(self):
        pager = await self.pager("en", query="  ماك & co ")
        self.assertEqual(pager["next"], "/site/s/shop?p=3&q=%D9%85%D8%A7%D9%83%20%26%20co&lang=en")


class StorefrontTrialFixesTests(unittest.IsolatedAsyncioTestCase):
    """Owner trial sf1: the visitor route tells the renderer it is drawing a product's own page
    (so the product's name becomes the h1) and hands it the shop's categories for the bar."""

    async def rendered(self, **kw):
        seen = {}

        def render_document(tree, meta, theme, **kwargs):
            seen.update(kwargs)
            return "<html></html>"

        page = MagicMock(titles={"ar": "المنتج"}, published_tree={"id": "n_r", "type": "section"}, slug="product")
        with patch("app.platform.site.service.check_bound_tree", new=AsyncMock()), \
             patch("app.platform.site.service.route_references", return_value={}), \
             patch.object(pp, "get_active_modules", new=AsyncMock(return_value=set())), \
             patch("app.platform.site.storefront.card_runtime.has_card", return_value=False), \
             patch("app.platform.site.storefront.repeats.has_repeat", return_value=False), \
             patch("app.platform.site.storefront.bindings.resolve_tree", new=AsyncMock(return_value={})), \
             patch("app.platform.site.render.render_document", new=render_document):
            await pp._render_public(AsyncMock(), page, {}, TID, "https://x/site/s/product/p", **kw)
        return seen

    async def test_a_product_route_says_so_and_categories_travel(self):
        cats = [{"label": "لابتوبات", "href": "/category/c/1"}]
        seen = await self.rendered(route_item=str(TID), route_kind="p", categories=cats)
        self.assertEqual((seen["route_kind"], seen["categories"]), ("p", cats))

    async def test_a_page_without_a_route_item_is_not_a_product_page(self):
        seen = await self.rendered(route_kind="p")
        self.assertIsNone(seen["route_kind"])
