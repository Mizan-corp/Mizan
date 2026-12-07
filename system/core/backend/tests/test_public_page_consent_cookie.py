"""The public page route is where the consent cookie becomes rendered copy.

`test_site_consent_block.py` proves the renderer shows the allowed, denied and not-yet-chosen
state from a `consent_choice` argument. This drives the real public page route with a request
that carries `mizan_consent` and asserts the value the route hands the renderer, because that
seam is where a cookie read from a request the helper did not have once lived.
"""

import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from starlette.requests import Request

from website_api.routers import public_pages as pp

HOST = "shop.c.example.test"
TENANT = uuid.UUID("11111111-1111-4111-8111-111111111111")

TREE = {"id": "n_root0001", "type": "section", "settings": {"desktop": {}}, "content": {},
        "children": [{"id": "n_col00001", "type": "columns", "settings": {"desktop": {"columns": 1}},
                      "content": {},
                      "children": [{"id": "n_column01", "type": "column",
                                    "settings": {"desktop": {}}, "content": {},
                                    "children": [{"id": "n_consent01", "type": "consent",
                                                  "settings": {"desktop": {}},
                                                  "content": {"en": {"title": "Cookies"}}}]}]}]}


def _request(cookie: str | None):
    headers = [(b"host", HOST.encode())]
    if cookie is not None:
        headers.append((b"cookie", f"mizan_consent={cookie}".encode()))
    return Request({"type": "http", "method": "GET", "http_version": "1.1", "scheme": "https",
                    "path": "/site/studio/about", "raw_path": b"/site/studio/about",
                    "query_string": b"", "headers": headers, "client": ("203.0.113.9", 4444),
                    "server": (HOST, 443), "root_path": ""})


def _db():
    page_row = SimpleNamespace(slug="about", titles={"ar": "من نحن", "en": "About"},
                               published_tree=TREE)
    result = MagicMock()
    result.first.return_value = page_row
    db = AsyncMock()
    db.execute.return_value = result
    return db


async def _noop(*_args, **_kwargs):
    return None


class PublicPageConsentCookieTests(unittest.IsolatedAsyncioTestCase):
    async def _serve(self, cookie: str | None):
        row = SimpleNamespace(tid=TENANT, tstatus="active", allow_data=False, activation_theme={})
        renderer = AsyncMock(return_value="<html>page</html>")
        with patch.object(pp, "_public_host", lambda _request: HOST), \
             patch.object(pp, "_workspace_gate", lambda *_a: None), \
             patch.object(pp, "_rate_ok", lambda *_a: True), \
             patch.object(pp, "_activation", AsyncMock(return_value=row)), \
             patch.object(pp, "bind_tenant", _noop), \
             patch.object(pp, "_render_public", renderer), \
             patch("app.platform.site.service.check_bound_tree", _noop):
            await pp._serve_public("studio", "about", None, None, _request(cookie), _db())
        return renderer.call_args.kwargs.get("consent_choice")

    async def test_an_allowed_cookie_reaches_the_renderer_as_allow(self):
        self.assertEqual(await self._serve("allow"), "allow")

    async def test_a_denied_cookie_reaches_the_renderer_as_deny(self):
        self.assertEqual(await self._serve("deny"), "deny")

    async def test_no_cookie_reaches_the_renderer_empty(self):
        self.assertEqual(await self._serve(None), "")

    async def test_an_unexpected_cookie_value_is_passed_through_and_renders_as_not_chosen(self):
        # The block only treats the two known values as a choice; anything else is the
        # not-yet-chosen state, so a junk cookie can never look like consent.
        self.assertEqual(await self._serve("yes-please"), "yes-please")
