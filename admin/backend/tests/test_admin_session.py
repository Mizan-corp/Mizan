"""The admin panel's session (E1-12, SYSTEM-REVIEW R6): an httpOnly `__Host-` cookie on the admin
API's host, never a token the page can read; writes carry a CSRF token bound to the session; ERP
sessions do not open the admin API and the admin session does not open the ERP."""
import os
import uuid

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from admin_api.routers import session as session_routes
from app.db.base import AsyncSessionLocal
from app.dependencies import get_current_user
from app.platform.auth import admin_session
from app.platform.auth import admin_two_step as two_step
from app.platform.auth.models.staff import PlatformStaff
from app.platform.auth.models.user import User
from app.platform.auth.security import create_access_token, hash_password
from app.platform.tenancy.models import Tenant
from main import app
from tests.sessions import fresh_code, set_cookie, staff_member, two_step_key

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

PASSWORD = "Admin-Panel-9"
PANEL = "http://localhost:5175"  # the admin panel's dev origin, in the default CORS_ORIGINS
WORKSPACE = "https://acme.allmizan.live"  # a workspace's host: CORS_ORIGIN_REGEX admits it, the panel's list does not


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    app.dependency_overrides[session_routes.login_limiter] = lambda: None
    yield
    app.dependency_overrides.pop(session_routes.login_limiter, None)
    await engine.dispose()


async def person(staff: bool) -> PlatformStaff | User:
    """Someone on the platform team, or a workspace's admin."""
    if staff:
        return await staff_member(PASSWORD)
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        tag = uuid.uuid4().hex[:8]
        home = Tenant(id=uuid.uuid4(), name=f"Admin session {tag}", slug=f"adm-{tag}")
        db.add(home)
        await db.flush()
        user = User(id=uuid.uuid4(), tenant_id=home.id, username=f"adm-{tag}", full_name="Admin session", role="admin",
                    password_hash=hash_password(PASSWORD))
        db.add(user)
        await db.commit()
        return user


def client() -> AsyncClient:
    # The tests send the cookie by hand: an explicit Cookie header wins over the client's jar.
    return AsyncClient(transport=ASGITransport(app=app), base_url="https://admin-api.test")


def session_cookie(res) -> str:
    """The admin cookie's Set-Cookie line (one, exactly)."""
    line = set_cookie(res, admin_session.COOKIE)
    assert line, res.headers
    return line


async def signed_in(c: AsyncClient, user: User, origin: str = PANEL):
    """Both steps (the password, then the app's code); the answer that sets the session."""
    await two_step_key(user)
    res = await c.post("/auth/login", json={"username": user.username, "password": PASSWORD}, headers={"origin": origin})
    assert res.status_code == 200, res.text
    step = set_cookie(res, two_step.CHALLENGE_COOKIE).split(";")[0]
    res = await c.post("/auth/login/code", json={"code": await fresh_code(user)}, headers={"origin": origin, "Cookie": step})
    assert res.status_code == 200, res.text
    return res


async def sign_in(c: AsyncClient, user: User, origin: str = PANEL) -> tuple[dict, str]:
    res = await signed_in(c, user, origin)
    return {"Cookie": session_cookie(res).split(";")[0], "Origin": origin}, res.json()["csrf_token"]


async def test_sign_in_sets_a_host_only_httponly_strict_cookie_and_gives_the_page_no_token():
    user = await person(staff=True)
    async with client() as c:
        res = await signed_in(c, user)
    line = session_cookie(res)
    token = line.split(";")[0].split("=", 1)[1]
    attrs = {a.strip().split("=")[0].lower(): a.strip() for a in line.split(";")[1:]}
    assert {"secure", "httponly", "path", "samesite", "max-age"} <= set(attrs)
    assert attrs["samesite"].lower() == "samesite=strict" and attrs["path"] == "Path=/"
    assert "domain" not in attrs
    # Nothing the page can keep: no token in the answer, no ERP session cookie.
    assert token not in res.text and "access_token" not in res.json()
    assert not any(v.startswith("access_token=") for k, v in res.headers.multi_items() if k == "set-cookie")
    body = res.json()
    assert body["username"] == user.username and body["csrf_token"]


async def test_the_session_is_the_cookie_and_me_gives_the_same_csrf_token():
    user = await person(staff=True)
    async with client() as c:
        headers, csrf = await sign_in(c, user)
        me = await c.get("/auth/me", headers=headers)
        assert me.status_code == 200, me.text
        assert me.json()["csrf_token"] == csrf and me.json()["id"] == str(user.id)
        assert (await c.get("/admoon/overview", headers=headers)).status_code == 200
    async with client() as fresh:  # no cookie, no session
        assert (await fresh.get("/auth/me")).status_code == 401
        assert (await fresh.get("/admoon/overview")).status_code == 401


async def test_someone_who_is_not_platform_staff_gets_no_session():
    user = await person(staff=False)
    async with client() as c:
        res = await c.post("/auth/login", json={"username": user.username, "password": PASSWORD}, headers={"origin": PANEL})
    assert res.status_code == 401
    assert not any(k == "set-cookie" and v.startswith(admin_session.COOKIE) for k, v in res.headers.multi_items())


async def test_erp_sessions_do_not_open_the_admin_api():
    user = await person(staff=True)
    erp_token = create_access_token({"sub": str(user.id), "tid": str(uuid.uuid4())})
    async with client() as c:
        assert (await c.get("/admoon/overview", headers={"Authorization": f"Bearer {erp_token}"})).status_code == 401
        assert (await c.get("/admoon/overview", headers={"Cookie": f"access_token={erp_token}"})).status_code == 401
        # The admin token under the ERP's cookie name, or as a bearer token, is no session either.
        admin_token = admin_session.issue(user)
        assert (await c.get("/admoon/overview", headers={"Authorization": f"Bearer {admin_token}"})).status_code == 401
        assert (await c.get("/admoon/overview", headers={"Cookie": f"access_token={admin_token}"})).status_code == 401


async def test_the_admin_session_does_not_open_the_erp():
    user = await person(staff=True)
    erp = FastAPI()

    @erp.get("/auth/me")
    async def me(current: User = Depends(get_current_user)):
        return {"id": str(current.id)}

    token = admin_session.issue(user)
    async with AsyncClient(transport=ASGITransport(app=erp), base_url="https://api.test") as c:
        assert (await c.get("/auth/me", headers={"Authorization": f"Bearer {token}"})).status_code == 401
        assert (await c.get("/auth/me", headers={"Cookie": f"access_token={token}"})).status_code == 401


async def test_writes_need_the_sessions_own_csrf_token():
    user = await person(staff=True)
    async with client() as c:
        headers, csrf = await sign_in(c, user)
        write = "/admoon/tenants"  # creates a workspace; an empty body is refused once past CSRF (422)
        assert (await c.post(write, headers=headers, json={})).status_code == 403
        altered = ("y" if csrf[0] == "x" else "x") + csrf[1:]  # one token in 64 starts with x already
        assert (await c.post(write, headers={**headers, "X-CSRF-Token": altered}, json={})).status_code == 403
        # A double-submit pair a sibling host could plant is not the session's token.
        planted = {**headers, "Cookie": headers["Cookie"] + "; csrf_token=planted", "X-CSRF-Token": "planted"}
        assert (await c.post(write, headers=planted, json={})).status_code == 403
        # Another header does not excuse the session from its token.
        assert (await c.post(write, headers={**headers, "Authorization": "Bearer x"}, json={})).status_code == 403
        # Another session's token is not this one's.
        _, other = await sign_in(c, user)
        assert (await c.post(write, headers={**headers, "X-CSRF-Token": other}, json={})).status_code == 403
        assert (await c.post(write, headers={**headers, "X-CSRF-Token": csrf}, json={})).status_code == 422


async def test_the_session_works_only_from_the_panels_own_origins():
    user = await person(staff=True)
    async with client() as c:
        res = await c.post("/auth/login", json={"username": user.username, "password": PASSWORD}, headers={"origin": WORKSPACE})
        assert res.status_code == 403
        headers, _ = await sign_in(c, user)
        assert (await c.get("/auth/me", headers={**headers, "Origin": WORKSPACE})).status_code == 403
        assert (await c.get("/auth/me", headers={**headers, "Origin": "null"})).status_code == 403
        assert (await c.get("/auth/me", headers=headers)).status_code == 200


async def test_signing_out_ends_the_session_on_the_server():
    user = await person(staff=True)
    async with client() as c:
        headers, csrf = await sign_in(c, user)
        assert (await c.post("/auth/logout", headers=headers)).status_code == 403  # no CSRF token
        res = await c.post("/auth/logout", headers={**headers, "X-CSRF-Token": csrf})
        assert res.status_code == 204
        cleared = session_cookie(res)
        assert "Max-Age=0" in cleared or "expires=Thu, 01 Jan 1970" in cleared
        assert (await c.get("/auth/me", headers=headers)).status_code == 401
