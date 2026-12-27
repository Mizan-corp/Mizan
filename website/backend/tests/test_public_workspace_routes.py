"""Every anonymous visitor route on a per-workspace host.

The host boundary is shared (public_pages._workspace_gate). These tests prove
each router actually uses it: a host whose label is not the URL's workspace is
the same 404 as an unknown host, and a matching label passes the gate and asks
the activation lookup for that tenant's own row.
"""
import types
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock

from fastapi import HTTPException

from app.core.config import settings
from website_api.routers import (
    public_accounts,
    public_cart,
    public_forms,
    public_pages,
    public_requests,
    public_track,
    uploads,
)

HOST = "shop-one-c.example.test"
OTHER = "shop-two-c.example.test"
PATTERN = "{slug}-c.example.test"


def request(host=HOST, origin=None):
    headers = {"host": host}
    if origin:
        headers["origin"] = origin
    return types.SimpleNamespace(headers=headers, client=types.SimpleNamespace(host="203.0.113.9"),
                                 query_params={}, method="POST")


class RouteHostTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._saved = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = PATTERN

    def tearDown(self):
        settings.PUBLIC_SITE_HOST = self._saved

    async def _gate_rejects(self, coro_factory):
        db = AsyncMock()
        with self.assertRaises(HTTPException) as cm:
            await coro_factory(db, request(OTHER))
        self.assertEqual(cm.exception.status_code, 404)
        db.execute.assert_not_awaited()

    async def test_cart_rejects_a_host_for_another_workspace(self):
        await self._gate_rejects(lambda db, r: public_cart._mutate("shop-one", "cart", "add", r, db))

    async def test_forms_reject_a_host_for_another_workspace(self):
        await self._gate_rejects(
            lambda db, r: public_forms.submit_form("shop-one", "contact", "n_" + "a" * 8, r, db))

    async def test_accounts_reject_a_host_for_another_workspace(self):
        await self._gate_rejects(lambda db, r: public_accounts._gate("shop-one", "account", r, "code"))

    async def test_track_rejects_a_host_for_another_workspace(self):
        await self._gate_rejects(lambda db, r: public_track.track_lookup("shop-one", "track", r, db))

    async def test_requests_reject_a_host_for_another_workspace(self):
        await self._gate_rejects(
            lambda db, r: public_requests.submit_request("shop-one", "home", "n_" + "a" * 8, r, db))

    async def test_activation_keys_on_the_tenant_for_a_pattern_host(self):
        seen = []

        async def _exec(stmt, params=None):
            seen.append((str(stmt), params))
            return MagicMock(first=lambda: None)

        db = AsyncMock()
        db.execute.side_effect = _exec
        self.assertIsNone(await public_pages._activation(db, HOST, "shop-one", "home"))
        sql, params = seen[1]
        self.assertEqual(params, {"h": HOST, "s": "shop-one", "p": "home"})
        self.assertIn("t.slug = :s", sql)

    async def test_activation_is_unchanged_for_a_literal_host(self):
        seen = []

        async def _exec(stmt, params=None):
            seen.append((str(stmt), params))
            return MagicMock(first=lambda: None)

        settings.PUBLIC_SITE_HOST = "c.example.test"
        db = AsyncMock()
        db.execute.side_effect = _exec
        await public_pages._activation(db, "c.example.test", "studio", "home")
        sql, params = seen[1]
        self.assertEqual(params, {"h": "c.example.test", "s": "studio", "p": "home"})
        self.assertNotIn("t.slug", sql)

    async def test_literal_host_still_must_match_exactly(self):
        settings.PUBLIC_SITE_HOST = "c.example.test"
        with self.assertRaises(HTTPException):
            public_forms._workspace_gate("shop-one-c.example.test", "shop-one")
        self.assertIsNone(public_forms._workspace_gate("c.example.test", "studio"))

    async def test_uploads_use_the_workspace_own_public_host(self):
        db = AsyncMock()
        res = MagicMock()
        res.scalar.return_value = "shop-one"
        db.execute.return_value = res
        self.assertEqual(await uploads._public_host_for(db, str(uuid.uuid4())), HOST)
        settings.PUBLIC_SITE_HOST = "c.example.test"
        self.assertEqual(await uploads._public_host_for(db, str(uuid.uuid4())), "c.example.test")
