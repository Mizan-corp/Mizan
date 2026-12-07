"""The public page route is the seam where the consent cookie has to become rendered copy.

The block itself and the POST route are covered in test_site_consent_block.py. This drives the
real public page route with a request that carries `mizan_consent`, so a cookie that is never
read (or read from a request the helper does not have) fails here instead of on a live page.
"""

import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from starlette.requests import Request

from website_api.routers import public_pages as pp

HOST = "shop.c.example.test"
TENANT = uuid.UUID("11111111-1111-4111-8111-111111111111")


def _consent_tree():
    node = {"id": "n_consent01", "type": "consent", "settings": {"desktop": {}},
            "content": {
                "ar": {"title": "ملفات تعريف الارتباط", "body": "نستخدم تحليلات لقياس الزيارات.",
                       "allow_label": "موافق", "deny_label": "رفض", "change_label": "تقدر تغيّر اختيارك.",
                       "allowed_text": "تم تسجيل موافقتك.", "denied_text": "تم تسجيل رفضك.",
                       "unset_text": "لم تحدد اختيارك بعد."},
                "en": {"title": "Cookies", "body": "We use analytics to measure visits.",
                       "allow_label": "Allow", "deny_label": "Deny", "change_label": "Change any time.",
                       "allowed_text": "Your consent is recorded.", "denied_text": "Your refusal is recorded.",
                       "unset_text": "You have not chosen yet."},
            }}
    return {"id": "n_root0001", "type": "section", "settings": {"desktop": {}}, "content": {},
            "children": [{"id": "n_col00001", "type": "columns", "settings": {"desktop": {"columns": 1}},
                          "content": {},
                          "children": [{"id": "n_column01", "type": "column",
                                        "settings": {"desktop": {}}, "content": {},
                                        "children": [node]}]}]}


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
                               published_tree=_consent_tree())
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
        with patch.object(pp, "_public_host", lambda _request: HOST), \
             patch.object(pp, "_workspace_gate", lambda *_a: None), \
             patch.object(pp, "_rate_ok", lambda *_a: True), \
             patch.object(pp, "_activation", AsyncMock(return_value=row)), \
             patch.object(pp, "bind_tenant", _noop), \
             patch("app.platform.site.service.check_bound_tree", _noop):
            response = await pp._serve_public("studio", "about", None, None, _request(cookie), _db())
        return response.body.decode("utf-8")

    async def test_an_allowed_cookie_renders_the_allowed_state(self):
        html = await self._serve("allow")
        assert "تم تسجيل موافقتك." in html
        assert "تم تسجيل رفضك." not in html
        assert "لم تحدد اختيارك بعد." not in html
        assert "mz-consent-allowed" in html

    async def test_a_denied_cookie_renders_the_denied_state(self):
        html = await self._serve("deny")
        assert "تم تسجيل رفضك." in html
        assert "تم تسجيل موافقتك." not in html
        assert "mz-consent-denied" in html

    async def test_no_cookie_renders_the_not_yet_chosen_state_with_the_form(self):
        html = await self._serve(None)
        assert "لم تحدد اختيارك بعد." in html
        assert "تم تسجيل موافقتك." not in html
        assert 'action="/site/consent"' in html
