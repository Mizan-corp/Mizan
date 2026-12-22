"""Per-workspace public host: PUBLIC_SITE_HOST as a pattern.

A literal PUBLIC_SITE_HOST keeps today's exact behaviour (test_public_pages.py
plus the first test here). In pattern form the workspace is the tenant whose own
slug matches the host pattern; the URL path never selects it. An unknown host or
a missing activation row is the same 404. The host shape comes from
configuration, so every separator form is covered here.
"""
import types
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock

from fastapi import HTTPException

from app.core.config import settings
from app.platform.tenancy.context import current_tenant_id
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")

# (configured PUBLIC_SITE_HOST, host for workspace "shop-one")
SHAPES = [
    ("{slug}.c.example.test", "shop-one.c.example.test"),
    (".c.example.test", "shop-one.c.example.test"),
    ("*.c.example.test", "shop-one.c.example.test"),
    ("{slug}-c.example.test", "shop-one-c.example.test"),
    ("site-{slug}.example.test", "site-shop-one.example.test"),
    ("{slug}.example.test", "shop-one.example.test"),
]


def request(host):
    return types.SimpleNamespace(headers={"host": host}, client=types.SimpleNamespace(host="203.0.113.9"),
                                 query_params={})


def db_recording(results):
    db = AsyncMock()
    items = iter(results)
    seen = []

    async def _exec(stmt, params=None):
        seen.append((str(stmt), params))
        r = MagicMock()
        r.first.return_value = next(items)
        return r

    db.execute.side_effect = _exec
    db.connection.return_value = AsyncMock()
    db.seen = seen
    return db


def row():
    return MagicMock(tid=TID, tstatus="active", allow_data=False, activation_theme=None)


class WorkspaceHostTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pp._rate_hits.clear()
        self._saved = settings.PUBLIC_SITE_HOST

    def tearDown(self):
        settings.PUBLIC_SITE_HOST = self._saved

    async def test_literal_host_lookup_is_unchanged(self):
        settings.PUBLIC_SITE_HOST = "c.example.test"
        db = db_recording([None, None, None, None, None, None])
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("studio", "home", request("c.example.test"), db)
        self.assertEqual(cm.exception.status_code, 404)
        sql, params = db.seen[1]
        self.assertEqual(params, {"h": "c.example.test", "s": "studio", "p": "home"})
        self.assertNotIn("t.slug", sql)
        self.assertIsNone(pp._host_pattern())
        self.assertEqual(pp._configured_host(), "c.example.test")

    async def test_every_configured_shape_keys_the_lookup_on_the_tenant_slug(self):
        for configured, host in SHAPES:
            settings.PUBLIC_SITE_HOST = configured
            pp._rate_hits.clear()
            # page missing: the site lookup runs next, finds no live site, and stops
            db = db_recording([None, row(), None, None, None, None, None, None])
            with self.assertRaises(HTTPException):
                await pp.public_page("shop-one", "home", request(host), db)
            sql, params = db.seen[1]
            self.assertEqual(params, {"h": host, "s": "shop-one", "p": "home"}, configured)
            self.assertIn("t.slug = :s", sql, configured)
            self.assertIsNone(pp._configured_host(), configured)

    async def test_request_path_cannot_pick_another_workspace(self):
        for configured, host in SHAPES:
            settings.PUBLIC_SITE_HOST = configured
            db = db_recording([])
            with self.assertRaises(HTTPException) as cm:
                await pp.public_page("shop-two", "home", request(host), db)
            self.assertEqual(cm.exception.status_code, 404, configured)
            db.execute.assert_not_awaited()

    async def test_unknown_host_or_missing_activation_is_404_not_500(self):
        for configured, host in SHAPES:
            settings.PUBLIC_SITE_HOST = configured
            bad = [host.replace("shop-one", "shop.one"), host.replace("shop-one", "Shop_One"),
                   "elsewhere.example.test"]
            for candidate in bad:
                pp._rate_hits.clear()
                db = db_recording([])
                with self.assertRaises(HTTPException) as cm:
                    await pp.public_page("shop-one", "home", request(candidate), db)
                self.assertEqual(cm.exception.status_code, 404, (configured, candidate))
                db.execute.assert_not_awaited()
        settings.PUBLIC_SITE_HOST = SHAPES[0][0]
        pp._rate_hits.clear()
        db = db_recording([None, None, None, None, None, None])  # no tenant, or no enabled activation row
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("shop-one", "home", request("shop-one.c.example.test"), db)
        self.assertEqual(cm.exception.status_code, 404)
        self.assertIsNone(current_tenant_id.get())

    async def test_the_site_not_found_lookup_is_keyed_like_the_activation_lookup(self):
        # The "is this site live here" read behind the site's not-found page names the
        # workspace exactly as the page lookup does: by host and slug, and on a
        # per-workspace host also by the tenant's own slug.
        for configured, host, keyed in (("{slug}.c.example.test", "shop-one.c.example.test", True),
                                        ("shop-one.c.example.test", "shop-one.c.example.test", False)):
            settings.PUBLIC_SITE_HOST = configured
            pp._rate_hits.clear()
            db = db_recording([None, None, None, None, None, None])
            with self.assertRaises(HTTPException):
                await pp.public_page("shop-one", "about", request(host), db)
            sql, params = db.seen[4]
            self.assertIn("FROM site_activation", sql)
            self.assertIn("a.enabled IS TRUE", sql)
            self.assertIn("t.status = 'active'", sql)
            self.assertEqual(params, {"h": host, "s": "shop-one"})
            self.assertEqual("t.slug = :s" in sql, keyed, configured)
            self.assertEqual(db.seen[3][0], db.seen[5][0].replace("'off'", "'on'"))
        self.assertIsNone(current_tenant_id.get())


if __name__ == "__main__":
    unittest.main()
