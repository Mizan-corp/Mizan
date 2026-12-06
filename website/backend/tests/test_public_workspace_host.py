"""Per-workspace public host: PUBLIC_SITE_HOST in suffix form (".c.example").

A literal PUBLIC_SITE_HOST keeps today's exact behaviour (covered by
test_public_pages.py plus the first test here). In suffix form the workspace is
the tenant whose own slug equals the single host label; the URL path never
selects it. An unknown host or a missing activation row is the same 404.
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
SUFFIX = ".c.example.test"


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
        db = db_recording([None, None, None])
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("studio", "home", request("c.example.test"), db)
        self.assertEqual(cm.exception.status_code, 404)
        sql, params = db.seen[1]
        self.assertEqual(params, {"h": "c.example.test", "s": "studio", "p": "home"})
        self.assertNotIn("t.slug", sql)
        self.assertIsNone(pp._configured_suffix())
        self.assertEqual(pp._configured_host(), "c.example.test")

    async def test_suffix_host_keys_the_lookup_on_the_tenant_slug(self):
        for configured in (SUFFIX, "*" + SUFFIX):
            settings.PUBLIC_SITE_HOST = configured
            pp._rate_hits.clear()
            db = db_recording([None, row(), None, None, None])  # page missing: stops after the lookup
            with self.assertRaises(HTTPException):
                await pp.public_page("shop-one", "home", request("shop-one" + SUFFIX), db)
            sql, params = db.seen[1]
            self.assertEqual(params, {"h": "shop-one" + SUFFIX, "s": "shop-one", "p": "home"})
            self.assertIn("t.slug = :s", sql)

    async def test_request_path_cannot_pick_another_workspace(self):
        settings.PUBLIC_SITE_HOST = SUFFIX
        db = db_recording([])
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("shop-two", "home", request("shop-one" + SUFFIX), db)
        self.assertEqual(cm.exception.status_code, 404)
        db.execute.assert_not_awaited()

    async def test_unknown_host_or_missing_activation_is_404_not_500(self):
        settings.PUBLIC_SITE_HOST = SUFFIX
        for host in ("c.example.test", "a.b" + SUFFIX, "x.other.test", "bad_label" + SUFFIX):
            pp._rate_hits.clear()
            db = db_recording([])
            with self.assertRaises(HTTPException) as cm:
                await pp.public_page("shop-one", "home", request(host), db)
            self.assertEqual(cm.exception.status_code, 404, host)
            db.execute.assert_not_awaited()
        pp._rate_hits.clear()
        db = db_recording([None, None, None])  # no tenant, or no enabled activation row
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("shop-one", "home", request("shop-one" + SUFFIX), db)
        self.assertEqual(cm.exception.status_code, 404)
        self.assertIsNone(current_tenant_id.get())


if __name__ == "__main__":
    unittest.main()
