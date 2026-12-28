"""Signed in to the ERP, a shop site's origin gets nothing from the API (ADR-021 D10 "Origins").

A shop site ({slug}-c.allmizan.live) is same-site with api.allmizan.live, so the browser sends the
API's session cookie with a shop page's credentialed fetch. These sign in for real and then ask as
the ERP and as a shop page: the ERP's origin gets the answer, the shop's gets no CORS answer to read,
and no cookie the sign-in sets names a parent domain.
"""
import uuid
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.auth.routes import auth as auth_routes
from app.platform.auth.security import hash_password
from app.platform.tenancy.models import Tenant
from main import app
from tests.conftest import give_roles

PASSWORD = "Isolation1Secret!"
ERP = "https://acme.allmizan.live"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    yield
    await engine.dispose()


@pytest.fixture
async def signed_in(monkeypatch):
    # Every test here signs in, and the limiter counts the whole run's sign-ins as one address.
    monkeypatch.setitem(app.dependency_overrides, auth_routes.login_limiter, lambda: None)
    tid = uuid.uuid4()
    slug = f"iso-{tid.hex[:8]}"
    async with AsyncSessionLocal() as session:
        session.add(Tenant(id=tid, name=f"Isolation {tid.hex[:4]}", slug=slug, status="active"))
        await session.flush()
        username = f"owner_{tid.hex[:6]}"
        session.add(User(id=uuid.uuid4(), tenant_id=tid, username=username, full_name="Isolation Owner",
                         role="admin", password_hash=hash_password(PASSWORD), is_active=True))
        await give_roles(session)
        await session.commit()
    with patch.object(settings, "PUBLIC_SITE_HOST", "{slug}-c.allmizan.live"):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="https://api.allmizan.live") as c:
            login = await c.post("/auth/login", json={"username": username, "password": PASSWORD, "tenant_slug": slug},
                                 headers={"Origin": ERP})
            assert login.status_code == 200, login.text
            yield c, login, f"https://{slug}-c.allmizan.live"


def _no_cors(response):
    return {k: v for k, v in response.headers.items() if k.startswith("access-control-")}


async def test_the_sign_in_sets_only_host_only_cookies(signed_in):
    _, login, _ = signed_in
    cookies = login.headers.get_list("set-cookie")
    assert any(c.startswith("access_token=") for c in cookies), cookies
    for cookie in cookies:
        assert "domain=" not in cookie.lower(), cookie


async def test_the_erp_reads_its_session_with_the_cookie(signed_in):
    c, _, _ = signed_in
    me = await c.get("/auth/me", headers={"Origin": ERP})  # the cookie alone, no bearer token
    assert me.status_code == 200, me.text
    assert me.headers["access-control-allow-origin"] == ERP
    assert me.headers["access-control-allow-credentials"] == "true"


async def test_a_shop_page_gets_no_credentialed_cors_answer(signed_in):
    c, _, shop = signed_in
    me = await c.get("/auth/me", headers={"Origin": shop})
    assert "access-control-allow-origin" not in me.headers, _no_cors(me)
    assert "access-control-allow-credentials" not in me.headers, _no_cors(me)


async def test_a_shop_page_cannot_preflight_a_write(signed_in):
    c, _, shop = signed_in
    pre = await c.options("/auth/me/password", headers={
        "Origin": shop, "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "content-type, x-csrf-token"})
    assert pre.status_code == 400
    assert "access-control-allow-origin" not in pre.headers, _no_cors(pre)
    assert "access-control-allow-credentials" not in pre.headers, _no_cors(pre)


async def test_a_session_handed_over_leaves_the_cookie_a_password_sign_in_does(signed_in):
    """«افتح النظام»: the panel hands the app a token. Pictures and links carry no header, so without the cookie
    every product photo failed (28 Dec 2026)."""
    c, login, _ = signed_in
    bearer = {"Authorization": f"Bearer {login.json()['access_token']}"}
    signed = next(k for k in login.headers.get_list("set-cookie") if k.startswith("access_token="))
    c.cookies.clear()
    assert (await c.get("/auth/me")).status_code == 401

    kept = await c.post("/auth/session", headers=bearer)
    assert kept.status_code == 204, kept.text
    cookie = next(k for k in kept.headers.get_list("set-cookie") if k.startswith("access_token="))

    def limits(header):
        parts = [p.strip().lower() for p in header.split(";")]
        return parts[0], {p for p in parts[1:] if not p.startswith(("max-age", "expires"))}

    def seconds(header):
        return int(next(p.split("=")[1] for p in header.split(";") if p.strip().lower().startswith("max-age")))

    assert limits(cookie) == limits(signed)
    assert 0 <= seconds(signed) - seconds(cookie) <= 60  # as long as the token lasts, never longer
    assert (await c.get("/auth/me")).status_code == 200  # the cookie alone

    out = await c.post("/auth/logout", headers=bearer)
    assert out.status_code == 204
    assert "access_token" not in c.cookies
    c.cookies.clear()
    assert (await c.post("/auth/session", headers=bearer)).status_code == 401  # signed out: no cookie again


async def test_only_the_token_in_the_header_becomes_a_cookie(signed_in):
    c, _, _ = signed_in  # holds the cookie of its own sign-in
    csrf = {"X-CSRF-Token": c.cookies.get("csrf_token") or ""}
    assert (await c.post("/auth/session", headers=csrf)).status_code in (401, 403)
    assert (await c.post("/auth/session", headers={"Authorization": "Bearer nonsense"})).status_code == 401
    token = (await c.post("/auth/print-token", headers=csrf)).json()["token"]
    c.cookies.clear()
    assert (await c.post("/auth/session", headers={"Authorization": f"Bearer {token}"})).status_code == 401
