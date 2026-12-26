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
async def signed_in():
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
