"""The owner's session is an httpOnly `__Host-` cookie on the owner API (E1-12, SYSTEM-REVIEW R6).

It was a bearer token in localStorage, twice, on the origin the website and the admin panel share: a
script there could read it and use it anywhere for 8 hours. Now no page ever sees it. Sign-in (system
API) and signup (website API) answer with a one-time code that the page trades here for the cookie.
"""
import os
import uuid
from datetime import timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from app.core import keys
from app.core.config import settings
from app.framework import signed
from app.platform.auth import owner_session
from app.platform.auth.security import create_access_token
from main import app
from tests.sessions import COOKIE, cookie_pair, open_session
from tests.test_owner_api import client, erp_login_client, fresh_engine, make_owner  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

PANEL = "https://allmizan.live"


@pytest.fixture(autouse=True)
def production_origins(monkeypatch):
    monkeypatch.setattr(settings, "CORS_ORIGINS", [PANEL, "https://dev.allmizan.live"])


async def sign_in_code(owner, password: str = "secret123") -> str:
    async with erp_login_client() as erp:
        r = await erp.post("/account/login", json={"login": owner.login, "password": password})
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"exchange"}, "sign-in gives a one-time code, never a session token"
    return r.json()["exchange"]


async def test_the_code_opens_a_host_only_httponly_strict_cookie_and_the_page_gets_no_token():
    owner, _, _ = await make_owner()
    async with client() as c:
        r = await c.post("/account/session", json={"code": await sign_in_code(owner)}, headers={"Origin": PANEL})
        assert r.status_code == 200, r.text
        cookie = next(v for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith(f"{COOKIE}="))
        attrs = {a.split("=")[0].strip().lower(): a.strip() for a in cookie.split(";")[1:]}
        assert COOKIE.startswith("__Host-") and "domain" not in attrs
        assert {"secure", "httponly", "path", "samesite", "max-age"} <= set(attrs)
        assert attrs["samesite"].lower() == "samesite=strict" and attrs["path"] == "Path=/"
        assert set(r.json()) == {"csrf_token", "expires_in"}
        assert r.json()["expires_in"] == settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        assert cookie_pair(r).split("=", 1)[1] not in r.text, "the session itself is never in the body"

        me = await c.get("/account/me", headers={"Cookie": cookie_pair(r), "Origin": PANEL})
        assert me.status_code == 200 and me.json()["login"] == owner.login
        assert me.json()["csrf_token"] == r.json()["csrf_token"], "a reloaded page gets its CSRF token back"


async def test_a_code_works_once():
    owner, _, _ = await make_owner()
    code = await sign_in_code(owner)
    async with client() as c:
        assert (await c.post("/account/session", json={"code": code})).status_code == 200
        again = await c.post("/account/session", json={"code": code})
        assert again.status_code == 401 and "set-cookie" not in {k for k, v in again.headers.multi_items() if COOKIE in v}


async def test_an_expired_forged_or_foreign_code_opens_nothing():
    owner, _, _ = await make_owner()
    code = await sign_in_code(owner)
    data = signed.verify(owner_session.EXCHANGE, code)
    async with client() as c:
        for bad in (
            signed.sign(owner_session.EXCHANGE, {k: v for k, v in data.items() if k != "exp"}, -1),  # a minute passed
            signed.sign("owner-email-undo", {k: v for k, v in data.items() if k != "exp"}, 60),  # another purpose
            code[:-2] + ("AA" if code[-2:] != "AA" else "BB"),
            owner_session.issue(owner),  # a session is not a code
            "x" * 40,
        ):
            r = await c.post("/account/session", json={"code": bad})
            assert r.status_code == 401, bad[:20]
        assert owner_session.EXCHANGE_SECONDS == 60
        assert (await c.post("/account/session", json={"code": code})).status_code == 200  # the real one still works


async def test_a_code_from_before_the_sessions_were_ended_opens_nothing():
    from app.db.base import AsyncSessionLocal
    from app.platform.auth.models.owner import OwnerAccount
    from app.platform.auth.sessions import sessions_end_now

    owner, _, _ = await make_owner()
    code = await sign_in_code(owner)
    async with AsyncSessionLocal() as db:
        (await db.get(OwnerAccount, owner.id)).tokens_valid_after = sessions_end_now()
        await db.commit()
    async with client() as c:
        assert (await c.post("/account/session", json={"code": code})).status_code == 401


async def test_only_the_cookie_is_a_session_a_bearer_token_is_refused():
    owner, _, _ = await make_owner()
    session = owner_session.issue(owner)
    async with client() as c:
        assert (await c.get("/account/me", headers={"Cookie": f"{COOKIE}={session}"})).status_code == 200
        assert (await c.get("/account/me", headers={"Authorization": f"Bearer {session}"})).status_code == 401
        # A token copied out of localStorage before the deploy can't be replayed as the cookie.
        old = create_access_token({"sub": str(owner.id), "scope": "owner"}, key="mizan/jwt/owner/v1")
        for h in ({"Cookie": f"{COOKIE}={old}"}, {"Authorization": f"Bearer {old}"}):
            assert (await c.get("/account/me", headers=h)).status_code == 401
        expired = create_access_token({"sub": str(owner.id), "scope": "owner"}, timedelta(seconds=-1), key=keys.OWNER_SESSION)
        assert (await c.get("/account/me", headers={"Cookie": f"{COOKIE}={expired}"})).status_code == 401


async def test_writes_need_the_sessions_own_csrf_token():
    owner, _, _ = await make_owner()
    other, _, _ = await make_owner()
    async with client() as c:
        h = await open_session(c, await sign_in_code(owner))
        theirs = await open_session(c, await sign_in_code(other))
        only_cookie = {"Cookie": h["Cookie"]}
        body = {"full_name": "اسم جديد"}
        other_first = "y" if h["X-CSRF-Token"][0] == "x" else "x"  # one real token in 64 starts with "x"
        for bad in (
            only_cookie,
            {**only_cookie, "X-CSRF-Token": other_first + h["X-CSRF-Token"][1:]},
            {**only_cookie, "X-CSRF-Token": theirs["X-CSRF-Token"]},
            {"Cookie": h["Cookie"] + "; csrf_token=planted", "X-CSRF-Token": "planted"},  # a planted double-submit pair
            {**only_cookie, "Authorization": "Bearer x"},  # a header next to the cookie doesn't skip the check
        ):
            assert (await c.patch("/account/me", headers=bad, json=body)).status_code == 403, bad
        assert (await c.patch("/account/me", headers=h, json=body)).status_code == 200


async def test_the_session_works_only_from_the_panels_own_origins_reads_included():
    """Workspace and shop hosts are same-site with the owner API, so the browser sends the cookie
    from them too, and CORS answers workspace hosts."""
    owner, _, _ = await make_owner()
    async with client() as c:
        h = await open_session(c, await sign_in_code(owner))
        for origin in ("https://shop.allmizan.live", "https://shop-c.allmizan.live", "https://evil.example"):
            assert (await c.get("/account/workspaces", headers={**h, "Origin": origin})).status_code == 403, origin
            r = await c.post("/account/session", json={"code": await sign_in_code(owner)}, headers={"Origin": origin})
            assert r.status_code == 403, "nor can another origin sign its visitor in to an account it chose"
        assert (await c.get("/account/workspaces", headers={**h, "Origin": PANEL})).status_code == 200


async def test_signing_out_ends_the_session_on_the_server():
    owner, _, _ = await make_owner()
    async with client() as c:
        h = await open_session(c, await sign_in_code(owner))
        assert (await c.post("/account/logout", headers={"Cookie": h["Cookie"]})).status_code == 403  # no CSRF token
        r = await c.post("/account/logout", headers=h)
        assert r.status_code == 204
        cleared = next(v for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith(f"{COOKIE}="))
        assert "max-age=0" in cleared.lower()
        assert (await c.get("/account/me", headers=h)).status_code == 401


async def test_a_password_change_ends_other_sessions_and_renews_this_one():
    owner, _, _ = await make_owner()
    async with client() as c:
        here = await open_session(c, await sign_in_code(owner))
        elsewhere = await open_session(c, await sign_in_code(owner))
        r = await c.post("/account/password", headers=here, json={"current_password": "secret123", "new_password": "another-pass-1"})
        assert r.status_code == 200, r.text
        assert "access_token" not in r.json()
        fresh = {"Cookie": cookie_pair(r), "X-CSRF-Token": r.json()["csrf_token"]}
        assert (await c.get("/account/me", headers=elsewhere)).status_code == 401
        assert (await c.get("/account/me", headers=here)).status_code == 401
        assert (await c.patch("/account/me", headers=fresh, json={"full_name": "بعد التغيير"})).status_code == 200


async def test_every_owner_route_takes_the_cookie_session_or_is_listed_here():
    """A new route can't fall back to a bearer token, or forget the session, unnoticed."""
    from fastapi.routing import APIRoute

    from app.platform.auth.services.owners import get_current_owner
    from owner_api.routers.billing import optional_owner

    signed_out = {
        ("POST", "/account/session"): "opens the session; the one-time code is the authority",
        ("POST", "/account/logout"): "ends whatever session the cookie holds",
        ("POST", "/account/email/undo"): "the signed link in the notice is the authority (#518)",
        ("POST", "/account/paymob/callback"): "Paymob's server, by HMAC",
        ("POST", "/account/cron/paymob-reconcile"): "the scheduler, by CRON_SECRET",
        ("POST", "/installations/check-in"): "an on-site install, by its signed licence",
    }

    def calls(dependant) -> set:
        return {dependant.call} | {c for d in dependant.dependencies for c in calls(d)}

    bare = set()
    for route in app.routes:
        if isinstance(route, APIRoute) and not {get_current_owner, optional_owner} & calls(route.dependant):
            bare |= {(m, route.path) for m in route.methods}
    platform = {(m, p) for m, p in bare if p in ("/", "/health", "/api/health", "/version", "/robots.txt")}
    assert bare - platform - set(signed_out) == set(), "an owner route without the owner's session"
    assert set(signed_out) <= bare, "an entry that no longer needs to be listed"


async def test_a_code_names_its_owner_only():
    """Nothing else travels in it: no session, no email, no login."""
    owner, _, _ = await make_owner()
    data = signed.verify(owner_session.EXCHANGE, await sign_in_code(owner))
    assert set(data) == {"o", "n", "ms", "exp"} and uuid.UUID(data["o"]) == owner.id


async def test_the_erp_does_not_take_the_owners_cookie():
    from app.dependencies import get_current_user
    from fastapi import Depends, FastAPI

    erp = FastAPI()

    @erp.get("/me")
    async def erp_me(user=Depends(get_current_user)):
        return {"id": str(user.id)}

    owner, _, _ = await make_owner()
    async with AsyncClient(transport=ASGITransport(app=erp), base_url="http://test") as c:
        for h in ({"Cookie": f"{COOKIE}={owner_session.issue(owner)}"}, {"Cookie": f"access_token={owner_session.issue(owner)}"}):
            assert (await c.get("/me", headers=h)).status_code == 401
