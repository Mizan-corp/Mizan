"""The admin panel's second step (E1-12, SYSTEM-REVIEW R6): after the password, a code from an
authenticator app or a one-time recovery code; the session cookie only after it."""
import base64
import hashlib
import hmac
import os
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import Depends, FastAPI
from cryptography.fernet import Fernet, InvalidToken
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from jose import JWTError, jwt

from admin_api.routers import session as session_routes
from app.core import keys
from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.dependencies import get_current_user
from app.platform.auth import admin_session, totp
from app.platform.auth import admin_two_step as two_step
from app.platform.auth.models.user import User
from main import app
from tests.sessions import fresh_code, set_cookie, two_step_key
from tests.test_admin_session import PANEL, PASSWORD, WORKSPACE, client, person, sign_in

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    app.dependency_overrides[session_routes.login_limiter] = lambda: None
    yield
    app.dependency_overrides.pop(session_routes.login_limiter, None)
    await engine.dispose()


def wrong_code(secret: str) -> str:
    return next(f"{n:06d}" for n in range(10**6) if totp.matching_step(secret, f"{n:06d}") is None)


async def password(c: AsyncClient, user: User, origin: str = PANEL):
    """The first step; its answer and the challenge cookie."""
    res = await c.post("/auth/login", json={"username": user.username, "password": PASSWORD}, headers={"origin": origin})
    assert res.status_code == 200, res.text
    line = set_cookie(res, two_step.CHALLENGE_COOKIE)
    return res, line.split(";")[0]


async def code(c: AsyncClient, step: str, value: str, origin: str = PANEL):
    return await c.post("/auth/login/code", json={"code": value}, headers={"origin": origin, "Cookie": step})


async def test_the_password_alone_opens_nothing():
    user = await person(staff=True)
    await two_step_key(user)
    async with client() as c:
        res, step = await password(c, user)
        assert res.json() == {"step": "code"}
        assert set_cookie(res, admin_session.COOKIE) is None
        line = set_cookie(res, two_step.CHALLENGE_COOKIE)
        attrs = {a.strip().split("=")[0].lower(): a.strip() for a in line.split(";")[1:]}
        assert {"secure", "httponly"} <= set(attrs) and attrs["samesite"].lower() == "samesite=strict"
        assert "domain" not in attrs and attrs["max-age"] == "Max-Age=600"
        assert (await c.get("/auth/me", headers={"Cookie": step, "Origin": PANEL})).status_code == 401
        assert (await c.get("/admoon/overview", headers={"Cookie": step, "Origin": PANEL})).status_code == 401
        challenge = step.split("=", 1)[1]
        assert (await c.get("/admoon/overview", headers={"Cookie": f"{admin_session.COOKIE}={challenge}"})).status_code == 401
        # Its own key (R17): neither SECRET_KEY nor the admin session's key verifies it.
        for key in (settings.SECRET_KEY.encode(), keys.derive(keys.ADMIN_SESSION)):
            with pytest.raises(JWTError):
                jwt.decode(challenge, key, algorithms=[settings.ALGORITHM])
    erp = FastAPI()

    @erp.get("/auth/me")
    async def me(current: User = Depends(get_current_user)):
        return {"id": str(current.id)}

    async with AsyncClient(transport=ASGITransport(app=erp), base_url="https://api.test") as c:
        assert (await c.get("/auth/me", headers={"Authorization": f"Bearer {challenge}"})).status_code == 401


async def test_an_admin_without_a_second_step_sets_it_up_and_gets_recovery_codes_once():
    user = await person(staff=True)
    async with client() as c:
        res, step = await password(c, user)
        body = res.json()
        assert body["step"] == "setup" and re.fullmatch(r"[A-Z2-7]{32}", body["secret"])
        uri = urlparse(body["otpauth"])
        assert uri.scheme == "otpauth" and uri.netloc == "totp"
        assert parse_qs(uri.query)["secret"] == [body["secret"]] and parse_qs(uri.query)["issuer"] == ["Mizan Admin"]
        assert (await code(c, step, wrong_code(body["secret"]))).status_code == 400
        res = await code(c, step, totp.code_at(body["secret"], totp.current_step()))
        assert res.status_code == 200, res.text
        assert set_cookie(res, admin_session.COOKIE)
        codes = res.json()["recovery_codes"]
        assert len(codes) == 10 == len(set(codes)) and all(re.fullmatch(r"[a-z2-9]{5}-[a-z2-9]{5}", x) for x in codes)
        # The key is stored sealed, the recovery codes only as HMACs, neither under SECRET_KEY itself.
        async with AsyncSessionLocal() as db:
            row = await two_step.state(db, user.id)
        assert body["secret"] not in row.secret and not set(codes) & set(row.recovery_codes)
        with pytest.raises(InvalidToken):
            Fernet(base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest())).decrypt(row.secret.encode())
        plain = codes[0].replace("-", "")
        assert hmac.new(settings.SECRET_KEY.encode(), plain.encode(), hashlib.sha256).hexdigest() not in row.recovery_codes
        assert hmac.new(keys.derive(keys.ADMIN_RECOVERY), plain.encode(), hashlib.sha256).hexdigest() in row.recovery_codes
        # From now on: a code, and the key is never shown again.
        res, step = await password(c, user)
        assert res.json() == {"step": "code"}
        res = await code(c, step, totp.code_at(body["secret"], totp.current_step() + 1))
        assert res.status_code == 200 and "recovery_codes" not in res.json()


async def test_each_code_and_each_recovery_code_works_once():
    user = await person(staff=True)
    async with client() as c:
        res, step = await password(c, user)
        secret = res.json()["secret"]
        now = totp.code_at(secret, totp.current_step())
        recovery = (await code(c, step, now)).json()["recovery_codes"]
        _, step = await password(c, user)
        assert (await code(c, step, now)).status_code == 400  # the setup's code, again
        res = await code(c, step, recovery[0].upper().replace("-", " "))  # typed loosely
        assert res.status_code == 200 and res.json()["recovery_codes_left"] == 9
        _, step = await password(c, user)
        assert (await code(c, step, recovery[0])).status_code == 400
        assert (await code(c, step, recovery[1])).status_code == 200


async def test_the_challenge_works_once_within_ten_minutes_and_only_from_the_panel():
    user = await person(staff=True)
    async with client() as c:
        _, step = await password(c, user)
        assert (await code(c, step, await fresh_code(user), origin=WORKSPACE)).status_code == 403
        async with client() as fresh:  # no challenge cookie
            assert (await fresh.post("/auth/login/code", json={"code": await fresh_code(user)}, headers={"origin": PANEL})).status_code == 401
        assert (await code(c, step, await fresh_code(user))).status_code == 200
        assert (await code(c, step, await fresh_code(user))).status_code == 401  # used
        # A password change or reset ends a waiting challenge like any session (#77).
        _, step = await password(c, user)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("UPDATE users SET tokens_valid_after = :t WHERE id = :u"), {"t": datetime.now(UTC), "u": user.id})
            await db.commit()
        assert (await code(c, step, await fresh_code(user))).status_code == 401


async def test_wrong_codes_are_limited_per_admin():
    user = await person(staff=True)
    secret = await two_step_key(user)
    wrong = wrong_code(secret)
    async with client() as c:
        for _ in range(5):
            _, step = await password(c, user)
            assert (await code(c, step, wrong)).status_code == 400
        _, step = await password(c, user)
        assert (await code(c, step, await fresh_code(user))).status_code == 429
    await session_routes.code_failures.reset(f"admin-two-step:{user.id}")


async def test_new_recovery_codes_need_a_current_code_from_the_app():
    user = await person(staff=True)
    async with client() as c:
        res, step = await password(c, user)
        old = (await code(c, step, totp.code_at(res.json()["secret"], totp.current_step()))).json()["recovery_codes"]
        headers, csrf = await sign_in(c, user)
        writes = {**headers, "X-CSRF-Token": csrf}
        assert (await c.post("/auth/recovery-codes", headers=writes, json={"code": old[0]})).status_code == 400
        res = await c.post("/auth/recovery-codes", headers=writes, json={"code": await fresh_code(user)})
        assert res.status_code == 200 and len(set(res.json()["recovery_codes"])) == 10
        _, step = await password(c, user)
        assert (await code(c, step, old[1])).status_code == 400
        assert (await code(c, step, res.json()["recovery_codes"][0])).status_code == 200


async def test_a_teammate_resets_a_lost_second_step_with_their_own_code():
    me, them = await person(staff=True), await person(staff=True)
    await two_step_key(them)
    async with client() as c:
        headers, csrf = await sign_in(c, me)
        writes = {**headers, "X-CSRF-Token": csrf}
        team = (await c.get("/admoon/team", headers=headers)).json()["items"]
        assert {p["id"]: p["two_step"] for p in team}[str(them.id)] is True
        assert (await c.post(f"/admoon/team/{me.id}/two-step/reset", headers=writes, json={"code": await fresh_code(me)})).status_code == 409
        assert (await c.post(f"/admoon/team/{them.id}/two-step/reset", headers=writes, json={"code": wrong_code(await two_step_key(me))})).status_code == 400
        res = await c.post(f"/admoon/team/{them.id}/two-step/reset", headers=writes, json={"code": await fresh_code(me)})
        assert res.status_code == 200, res.text
        res, _ = await password(c, them)
        assert res.json()["step"] == "setup"
    async with AsyncSessionLocal() as db:
        logged = await db.scalar(text("SELECT count(*) FROM platform_audit_logs WHERE platform_user_id = :u "
                                      "AND action = 'platform_two_step_reset'"), {"u": me.id})
    assert logged == 1


async def test_the_documented_recovery_for_a_lone_admin_works():
    """docs/SECURITY_STANDARDS.md §1a: the SQL run on the server when the only admin lost both."""
    user = await person(staff=True)
    await two_step_key(user)
    doc = (Path(__file__).resolve().parents[3] / "docs" / "SECURITY_STANDARDS.md").read_text()
    sql = re.search(r'psql -U mizan -d mizan -v ON_ERROR_STOP=1 -c "(.*?)"', doc, re.S).group(1)
    statements = [x.strip() for x in sql.replace("<username>", user.username).split(";") if x.strip()]
    assert statements[0] == "BEGIN" and statements[-1] == "COMMIT"
    async with AsyncSessionLocal() as db:
        for statement in statements[1:-1]:
            await db.execute(text(statement))
        await db.commit()
    async with client() as c:
        res, _ = await password(c, user)
    assert res.json()["step"] == "setup"


def test_the_otpauth_label_names_the_account():
    uri = totp.otpauth_uri("JBSWY3DPEHPK3PXP", f"ops-{uuid.uuid4().hex[:4]}")
    assert uri.startswith("otpauth://totp/Mizan%20Admin%3Aops-") and "digits=6" in uri and "period=30" in uri
