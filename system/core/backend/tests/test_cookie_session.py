"""An API's cookie session (app/platform/auth/cookie_session.py): the admin panel's and the owner
panel's. Each API checks the CSRF token of its own session only.

The four APIs share the CSRF middleware, and on localhost they share cookies too (a cookie ignores
the port). The admin session's check ran on whichever API received its cookie, so signing in to the
admin panel in local development made every ERP write answer 403, bearer token or not.
"""
import types
import unittest
import uuid

from httpx import ASGITransport, AsyncClient
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from app.middleware import CSRFMiddleware
from app.platform.auth import admin_session

STAFF = types.SimpleNamespace(id=uuid.uuid4(), username="staff", role="superadmin", tenant_id=None)
OWNER = types.SimpleNamespace(id=uuid.uuid4())


def _sessions():
    from app.platform.auth import owner_session

    return {"admin": (admin_session.SESSION, admin_session.issue(STAFF)),
            "owner": (owner_session.SESSION, owner_session.issue(OWNER))}


async def _write(own, headers: dict) -> int:
    """POST to an API whose cookie session is `own` (None: the ERP and the website API have none)."""
    async def endpoint(request: Request):
        return PlainTextResponse("written")

    app = Starlette(routes=[Route("/things", endpoint, methods=["POST"])])
    app.add_middleware(CSRFMiddleware)
    if own is not None:
        app.state.cookie_session = own
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as c:
        return (await c.post("/things", headers=headers)).status_code


class PerApiTest(unittest.IsolatedAsyncioTestCase):
    async def test_another_apis_session_cookie_does_not_block_a_bearer_write(self):
        cookie = f"{admin_session.COOKIE}={admin_session.issue(STAFF)}"
        self.assertEqual(await _write(None, {"Cookie": cookie, "Authorization": "Bearer erp-token"}), 200)

    async def test_nor_does_it_stand_in_for_the_double_submit_token(self):
        for session, token in _sessions().values():
            csrf = session.csrf_token(session.payload_of(token))
            headers = {"Cookie": f"{session.cookie}={token}", "X-CSRF-Token": csrf}
            self.assertEqual(await _write(None, headers), 403, "this API has no such session")

    async def test_an_api_checks_its_own_sessions_token_whatever_comes_with_it(self):
        sessions = _sessions()
        for name, (session, token) in sessions.items():
            cookie, csrf = f"{session.cookie}={token}", session.csrf_token(session.payload_of(token))
            other, other_token = sessions["owner" if name == "admin" else "admin"]
            both = f"{cookie}; {other.cookie}={other_token}"
            self.assertEqual(await _write(session, {"Cookie": cookie, "X-CSRF-Token": csrf}), 200, name)
            self.assertEqual(await _write(session, {"Cookie": both, "X-CSRF-Token": csrf}), 200, name)
            for headers in ({"Cookie": cookie}, {"Cookie": cookie, "Authorization": "Bearer x"},
                            {"Cookie": f"{cookie}; csrf_token=p", "X-CSRF-Token": "p"},
                            {"Cookie": both, "X-CSRF-Token": other.csrf_token(other.payload_of(other_token))}):
                self.assertEqual(await _write(session, headers), 403, f"{name}: {sorted(headers)}")


class ShapeTest(unittest.TestCase):
    def test_a_session_cookie_must_be_host_prefixed(self):
        from app.platform.auth.cookie_session import CookieSession

        with self.assertRaises(ValueError):
            CookieSession(cookie="mizan_owner", scope="owner", session_key="k", csrf_key="c")

    def test_a_session_opens_only_its_own_panel(self):
        sessions = _sessions()
        for name, (session, token) in sessions.items():
            other, _ = sessions["owner" if name == "admin" else "admin"]
            self.assertIsNotNone(session.payload_of(token))
            self.assertIsNone(other.payload_of(token), "different keys and scopes")
        self.assertNotEqual(*(s.cookie for s, _ in sessions.values()))

    def test_the_apis_declare_their_sessions(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[4]
        for main, module in (("admin/backend/main.py", "admin_session"), ("owner/backend/main.py", "owner_session"),
                             ("deploy/studio-test/control-plane/admin.py", "admin_session"),
                             ("deploy/studio-test/control-plane/owner.py", "owner_session")):
            self.assertIn(f"state.cookie_session = {module}.SESSION", (root / main).read_text(encoding="utf-8"), main)
