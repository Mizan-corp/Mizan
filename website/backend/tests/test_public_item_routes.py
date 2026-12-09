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

    async def test_unknown_kind_and_bad_uuid_are_generic_404_without_db(self):
        db = AsyncMock()
        for kind, item in (("x", str(PID)), ("p", "not-a-uuid"), ("c", "../../etc"), ("p", "")):
            with self.assertRaises(pp.HTTPException) as cm:
                await pp.public_page_item("site", "product", kind, item, make_request(), db)
            self.assertEqual(cm.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_activation_row_governs_item_urls(self):
        db = db_scripted([None, None, None])  # bypass on, no activation row, bypass off
        with self.assertRaises(pp.HTTPException) as cm:
            await pp.public_page_item("site", "product", "p", str(PID), make_request(), db)
        self.assertEqual(cm.exception.status_code, 404)

    async def test_route_item_and_canonical_reach_render(self):
        db = db_scripted(ok_script())
        seen = {}

        async def render(db_, page, theme, tid, canonical, link_base=None, query=None,
                         lang_override=None, route_item=None, route_kind=None,
                         form_action_base=None, form_sent=None, cart_cookie=None, cart_set_base=None,
                         cart_allow_data=False, cart_add_base=None, checkout=None, track=None, account=None, services=None, site_root=None, consent_choice=None):
            seen.update(canonical=canonical, route_item=route_item, tid=tid,
                        form_action_base=form_action_base, form_sent=form_sent)
            return "<html>ok</html>"

        with patch.object(pp, "_render_public", new=render):
            resp = await pp.public_page_item("site", "product", "p", str(PID).upper(), make_request(), db)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(seen["route_item"], str(PID))
        self.assertEqual(seen["canonical"], f"https://{HOST}/site/site/product/p/{PID}")
        self.assertEqual(seen["tid"], TID)
        self.assertEqual(seen["form_action_base"], "/forms/site/product")
        self.assertIsNone(seen["form_sent"])
        self.assertIsNone(current_tenant_id.get())

    async def test_category_kind_canonical(self):
        db = db_scripted(ok_script())
        seen = {}

        async def render(db_, page, theme, tid, canonical, link_base=None, query=None,
                         lang_override=None, route_item=None, route_kind=None,
                         form_action_base=None, form_sent=None, cart_cookie=None, cart_set_base=None,
                         cart_allow_data=False, cart_add_base=None, checkout=None, track=None, account=None, services=None, site_root=None, consent_choice=None):
            seen["canonical"] = canonical
            seen["route_kind"] = route_kind
            return "<html>ok</html>"

        with patch.object(pp, "_render_public", new=render):
            await pp.public_page_item("site", "shop", "c", str(PID), make_request(), db)
        self.assertEqual(seen["canonical"], f"https://{HOST}/site/site/shop/c/{PID}")
        self.assertEqual(seen["route_kind"], "c")

    async def test_missing_route_record_gets_generic_notice(self):
        # A route URL whose record does not resolve renders one generic
        # visitor notice with 404 - never a holed page, never which cause.
        db = db_scripted(ok_script())

        async def render(db_, page, theme, tid, canonical, link_base=None, query=None,
                         lang_override=None, route_item=None, route_kind=None,
                         form_action_base=None, form_sent=None, cart_cookie=None, cart_set_base=None,
                         cart_allow_data=False, cart_add_base=None, checkout=None, track=None, account=None, services=None, site_root=None, consent_choice=None):
            raise pp.RouteRecordUnavailable()

        with patch.object(pp, "_render_public", new=render):
            resp = await pp.public_page_item("site", "product", "p", str(PID), make_request(), db)
        self.assertEqual(resp.status_code, 404)
        body = resp.body.decode()
        self.assertIn("This item is not available", body)
        self.assertIn('lang="en"', body)
        self.assertNotIn(str(PID), body)
        self.assertIsNone(current_tenant_id.get())

    async def test_notice_language_follows_page_and_override(self):
        arabic = pp._route_notice_html({"ar": "منتج", "en": "Product"}, None)
        self.assertIn('lang="ar"', arabic)
        self.assertIn("هذا العنصر غير متاح", arabic)
        self.assertIn("<title>منتج</title>", arabic)
        english = pp._route_notice_html({"ar": "منتج", "en": "Product"}, "en")
        self.assertIn('lang="en"', english)
        # An override the page does not offer falls back to the page default.
        fallback = pp._route_notice_html({"en": "Product"}, "ar")
        self.assertIn('lang="en"', fallback)
        # The page title is escaped before it reaches the notice.
        escaped = pp._route_notice_html({"en": '<script>x</script>'}, None)
        self.assertNotIn("<script>x</script>", escaped)

    async def test_missing_route_record_notice_keeps_security_headers(self):
        db = db_scripted(ok_script())

        async def render(db_, page, theme, tid, canonical, link_base=None, query=None,
                         lang_override=None, route_item=None, route_kind=None,
                         form_action_base=None, form_sent=None, cart_cookie=None, cart_set_base=None,
                         cart_allow_data=False, cart_add_base=None, checkout=None, track=None, account=None, services=None, site_root=None, consent_choice=None):
            raise pp.RouteRecordUnavailable()

        with patch.object(pp, "_render_public", new=render):
            resp = await pp.public_page_item("site", "product", "p", str(PID), make_request(), db)
        self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")


    async def test_render_failure_is_logged_and_the_response_stays_opaque(self):
        # A 503 that discards the exception leaves an operator a status code and
        # no traceback. The reason is logged with its type; the client gets nothing.
        db = db_scripted(ok_script())

        async def render(db_, page, theme, tid, canonical, link_base=None, query=None,
                         lang_override=None, route_item=None, route_kind=None,
                         form_action_base=None, form_sent=None, cart_cookie=None, cart_set_base=None,
                         cart_allow_data=False, cart_add_base=None, checkout=None, track=None, account=None, services=None, site_root=None):
            raise pp.SourceUnavailable('Exact website card policy required.')

        with patch.object(pp, "_render_public", new=render), \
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
