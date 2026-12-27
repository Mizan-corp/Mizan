"""Two-step sign-in to the admin panel (E1-12). It is off until an admin turns it on for himself, on the
panel's Account page (the owner's decision, 2026-12-27).

Off: the username and password open the session, and what a session alone must not do takes the
password again. On: the password opens nothing but a challenge; the app's code, or a recovery code,
opens the session. Whoever holds only a challenge never gets a session or an app key."""
import os
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from jose import JWTError, jwt
from sqlalchemy import text

from admin_api.routers import session as session_routes
from app.core import keys
from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.dependencies import get_current_user
from app.platform.auth import admin_session, totp
from app.platform.auth import admin_two_step as two_step
from app.platform.auth.models.user import User
from app.platform.auth.security import verify_password
from main import app
from tests.sessions import admin_session_headers, fresh_code, set_cookie, two_step_key
from tests.test_admin_session import PANEL, PASSWORD, WORKSPACE, client, person, sign_in

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
DOC = Path(__file__).resolve().parents[3] / "docs" / "SECURITY_STANDARDS.md"
NEW = "A-new-password-9"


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


async def forget_failures(*users) -> None:
    for user in users:
        await session_routes.code_failures.reset(f"admin-two-step:{user.id}")


async def login(c: AsyncClient, user: User, secret: str = PASSWORD, origin: str = PANEL):
    return await c.post("/auth/login", json={"username": user.username, "password": secret}, headers={"origin": origin})


async def password(c: AsyncClient, user: User, origin: str = PANEL):
    """The first step, with two-step on; its answer and the challenge cookie."""
    res = await login(c, user, origin=origin)
    assert res.status_code == 200, res.text
    return res, set_cookie(res, two_step.CHALLENGE_COOKIE).split(";")[0]


async def code(c: AsyncClient, step: str, value: str, origin: str = PANEL):
    return await c.post("/auth/login/code", json={"code": value}, headers={"origin": origin, "Cookie": step})


async def row_of(user) -> dict | None:
    async with AsyncSessionLocal() as db:
        r = (await db.execute(text("SELECT * FROM admin_two_step WHERE user_id = :u"), {"u": user.id})).mappings().first()
    return dict(r) if r else None


async def audit(actor: User, action: str) -> list[dict]:
    async with AsyncSessionLocal() as db:
        return list((await db.execute(text("SELECT details FROM platform_audit_logs WHERE platform_user_id = :u AND action = :a "
                                           "ORDER BY created_at"), {"u": actor.id, "a": action})).scalars())


def writes_of(res) -> dict:
    """The headers of the session an answer opened: its cookie, the panel's origin and its CSRF token."""
    return {"Cookie": set_cookie(res, admin_session.COOKIE).split(";")[0], "Origin": PANEL, "X-CSRF-Token": res.json()["csrf_token"]}


# ── Off, as everyone starts ──────────────────────────────────────────────────────────────────────

async def test_with_two_step_off_the_password_signs_in():
    user = await person(staff=True)
    async with AsyncSessionLocal() as db:  # as the release before left an admin with a staff address and no app
        await db.execute(text("INSERT INTO admin_two_step (user_id, email, email_verified_at) VALUES (:u, 'a@staff.example', now())"), {"u": user.id})
        await db.commit()
    async with client() as c:
        assert (await login(c, user, "not-it")).status_code == 401
        assert (await login(c, user, origin=WORKSPACE)).status_code == 403
        res = await login(c, user)
        assert res.status_code == 200 and res.json()["two_step"] is False and "step" not in res.json(), res.text
        line = set_cookie(res, admin_session.COOKIE).lower()
        assert "httponly" in line and "secure" in line and "samesite=strict" in line and "domain" not in line
        assert set_cookie(res, admin_session.COOKIE).split("=", 1)[1].split(";")[0] not in res.text  # never in the page
        me = (await c.get("/auth/me", headers=writes_of(res))).json()
        assert me["two_step"] is False and me["recovery_codes_left"] is None and "secret" not in me
        assert (await c.get("/admoon/overview", headers=writes_of(res))).status_code == 200
    assert await audit(user, "platform_signed_in") == [{"second_step": "off"}]


async def test_sign_in_still_takes_ten_tries_a_minute():
    user = await person(staff=True)
    app.dependency_overrides.pop(session_routes.login_limiter, None)
    where = f"203.0.113.{uuid.uuid4().int % 250 + 1}"
    async with AsyncClient(transport=ASGITransport(app=app, client=(where, 1)), base_url="https://admin-api.test") as c:
        answers = [(await login(c, user, f"guess-{n}")).status_code for n in range(11)]
    assert answers == [401] * 10 + [429]


async def test_half_a_set_up_changes_nothing():
    """A key that no code confirmed is not a second step: the password still signs in."""
    user = await person(staff=True)
    async with client() as c:
        writes = writes_of(await login(c, user))
        assert (await c.post("/auth/two-step/start", headers=writes, json={"password": PASSWORD})).status_code == 200
        assert (await login(c, user)).json()["two_step"] is False


# ── Turning it on and off ────────────────────────────────────────────────────────────────────────

async def test_turning_it_on_takes_the_password_and_the_apps_first_code():
    user = await person(staff=True)
    async with client() as c:
        writes = writes_of(await login(c, user))
        no_csrf = {k: v for k, v in writes.items() if k != "X-CSRF-Token"}
        assert (await c.post("/auth/two-step/start", headers=no_csrf, json={"password": PASSWORD})).status_code == 403
        assert (await c.post("/auth/two-step/start", headers=writes, json={})).status_code == 422
        refused = await c.post("/auth/two-step/start", headers=writes, json={"password": "not-it"})
        assert refused.status_code == 400 and "secret" not in refused.text
        assert (await row_of(user)) is None

        setup = (await c.post("/auth/two-step/start", headers=writes, json={"password": PASSWORD})).json()
        assert setup["otpauth"].startswith("otpauth://totp/") and len(set(setup["recovery_codes"])) == 10
        row = await row_of(user)
        # Stored sealed, the codes hashed, and off until the app's first code.
        assert row["enabled_at"] is None and setup["secret"] not in row["secret"] and two_step.unseal(row["secret"]) == setup["secret"]
        assert not set(setup["recovery_codes"]) & set(row["recovery_codes"])
        with pytest.raises(InvalidToken):
            Fernet(Fernet.generate_key()).decrypt(row["secret"].encode())
        assert (await c.post("/auth/two-step/enable", headers=writes, json={"code": wrong_code(setup["secret"])})).status_code == 400
        assert (await c.post("/auth/two-step/enable", headers=writes, json={"code": setup["recovery_codes"][0]})).status_code == 400
        assert (await row_of(user))["enabled_at"] is None and await audit(user, "platform_two_step_on") == []

        assert (await c.post("/auth/two-step/enable", headers=writes, json={"code": totp.code_at(setup["secret"], totp.current_step())})).status_code == 200
        assert (await c.get("/auth/me", headers=writes)).json()["two_step"] is True
        assert (await c.post("/auth/two-step/start", headers=writes, json={"password": PASSWORD})).status_code == 409  # never replaced
        res, step = await password(c, user)
        assert res.json() == {"step": "code"} and set_cookie(res, admin_session.COOKIE) is None
        used = await code(c, step, setup["recovery_codes"][0])
        assert used.status_code == 200 and used.json()["recovery_codes_left"] == 9
    assert await audit(user, "platform_two_step_on") == [{}]
    assert [d["second_step"] for d in await audit(user, "platform_signed_in")] == ["off", "recovery"]
    await forget_failures(user)


async def test_a_key_older_than_fifteen_minutes_turns_nothing_on():
    user = await person(staff=True)
    async with client() as c:
        writes = writes_of(await login(c, user))
        setup = (await c.post("/auth/two-step/start", headers=writes, json={"password": PASSWORD})).json()
        async with AsyncSessionLocal() as db:
            await db.execute(text("UPDATE admin_two_step SET secret_issued_at = now() - interval '16 minutes' WHERE user_id = :u"), {"u": user.id})
            await db.commit()
        late = await c.post("/auth/two-step/enable", headers=writes, json={"code": totp.code_at(setup["secret"], totp.current_step())})
        assert late.status_code == 400 and (await row_of(user))["enabled_at"] is None
    await forget_failures(user)


@pytest.mark.parametrize("with_recovery", [False, True])
async def test_turning_it_off_takes_the_password_and_a_code(with_recovery):
    user = await person(staff=True)
    secret = await two_step_key(user)
    async with AsyncSessionLocal() as db:
        recovery = await two_step.renew_recovery_codes(db, user.id)
        await db.commit()
    async with client() as c:
        headers, csrf = await sign_in(c, user)
        writes = {**headers, "X-CSRF-Token": csrf}

        async def off(**body):
            return (await c.post("/auth/two-step/disable", headers=writes, json=body)).status_code

        assert await off(password=PASSWORD) == 422 and await off(code=await fresh_code(user)) == 422
        assert await off(password="not-it", code=await fresh_code(user)) == 400
        assert await off(password=PASSWORD, code=wrong_code(secret)) == 400
        assert (await row_of(user))["enabled_at"] is not None
        assert await off(password=PASSWORD, code=recovery[3] if with_recovery else await fresh_code(user)) == 200
        row = await row_of(user)
        assert (row["enabled_at"], row["secret"], row["recovery_codes"]) == (None, None, [])
        assert await off(password=PASSWORD, code="123456") == 409
        assert (await login(c, user)).json()["two_step"] is False
    assert await audit(user, "platform_two_step_off") == [{"confirmed_with": "recovery" if with_recovery else "app"}]
    await forget_failures(user)


# ── On ───────────────────────────────────────────────────────────────────────────────────────────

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


async def test_a_challenge_gives_no_app_key_and_changes_nothing():
    """The password holder who lacks the phone can't set up a phone of their own, nor turn two-step off."""
    user = await person(staff=True)
    await two_step_key(user)
    async with client() as c:
        _, step = await password(c, user)
        challenged = {"Cookie": step, "Origin": PANEL}
        for path, body in (("two-step/start", {"password": PASSWORD}), ("two-step/enable", {"code": "123456"}),
                           ("two-step/disable", {"password": PASSWORD, "code": "123456"}), ("recovery-codes", {"code": "123456"}),
                           ("password", {"current": PASSWORD, "new": NEW})):
            res = await c.post(f"/auth/{path}", headers=challenged, json=body)
            assert res.status_code in (401, 403) and "secret" not in res.text, path
    assert (await row_of(user))["enabled_at"] is not None


async def test_each_code_and_each_recovery_code_works_once():
    user = await person(staff=True)
    secret = await two_step_key(user)
    async with AsyncSessionLocal() as db:
        recovery = await two_step.renew_recovery_codes(db, user.id)
        await db.commit()
    async with client() as c:
        now = totp.code_at(secret, totp.current_step())
        _, step = await password(c, user)
        assert (await code(c, step, now)).status_code == 200
        _, step = await password(c, user)
        assert (await code(c, step, now)).status_code == 400  # the same code, again
        res = await code(c, step, recovery[0].upper().replace("-", " "))  # typed loosely
        assert res.status_code == 200 and res.json()["recovery_codes_left"] == 9
        _, step = await password(c, user)
        assert (await code(c, step, recovery[0])).status_code == 400
        assert (await code(c, step, recovery[1])).status_code == 200
    await forget_failures(user)


async def test_the_challenge_works_once_within_ten_minutes_and_only_from_the_panel():
    user = await person(staff=True)
    await two_step_key(user)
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


async def test_wrong_codes_and_passwords_are_limited_per_admin():
    user = await person(staff=True)
    secret = await two_step_key(user)
    async with client() as c:
        headers, csrf = await sign_in(c, user)
        writes = {**headers, "X-CSRF-Token": csrf}
        for _ in range(3):
            _, step = await password(c, user)
            assert (await code(c, step, wrong_code(secret))).status_code == 400
        for _ in range(2):  # guessing the password from inside a session counts too
            assert (await c.post("/auth/two-step/disable", headers=writes, json={"password": "guess", "code": "123456"})).status_code == 400
        _, step = await password(c, user)
        assert (await code(c, step, await fresh_code(user))).status_code == 429
        assert (await c.post("/auth/password", headers=writes, json={"current": PASSWORD, "new": NEW})).status_code == 429
    await forget_failures(user)


async def test_new_recovery_codes_need_a_current_code_from_the_app():
    user = await person(staff=True)
    await two_step_key(user)
    async with AsyncSessionLocal() as db:
        old = await two_step.renew_recovery_codes(db, user.id)
        await db.commit()
    async with client() as c:
        headers, csrf = await sign_in(c, user)
        writes = {**headers, "X-CSRF-Token": csrf}
        assert (await c.post("/auth/recovery-codes", headers=writes, json={"code": old[0]})).status_code == 400
        res = await c.post("/auth/recovery-codes", headers=writes, json={"code": await fresh_code(user)})
        assert res.status_code == 200 and len(set(res.json()["recovery_codes"])) == 10
        _, step = await password(c, user)
        assert (await code(c, step, old[1])).status_code == 400
        assert (await code(c, step, res.json()["recovery_codes"][0])).status_code == 200
    await forget_failures(user)


# ── The password ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("on", [False, True])
async def test_changing_the_password_takes_the_current_one_and_ends_the_other_sessions(on):
    user = await person(staff=True)
    if on:
        await two_step_key(user)
    async with client() as c:
        if on:
            headers, csrf = await sign_in(c, user)
            writes = {**headers, "X-CSRF-Token": csrf}
        else:
            writes = writes_of(await login(c, user))
        elsewhere = admin_session_headers(user)

        async def change(**body):
            given = {"current": PASSWORD, "new": NEW, **({"code": await fresh_code(user)} if on else {}), **body}
            return await c.post("/auth/password", headers=writes, json=given)

        assert (await change(current="not-it")).status_code == 400
        assert (await change(new="short")).status_code == 422 and (await change(new=PASSWORD)).status_code == 422
        if on:
            assert (await change(code=None)).status_code == 428
            assert (await change(code=wrong_code(await two_step_key(user)))).status_code == 400
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            assert verify_password(PASSWORD, await db.scalar(text("SELECT password_hash FROM users WHERE id = :u"), {"u": user.id}))
        done = await change()
        assert done.status_code == 200 and NEW not in done.text and done.json()["two_step"] is on, done.text
        assert (await c.get("/auth/me", headers=writes_of(done))).status_code == 200
        for old in (writes, elsewhere):
            assert (await c.get("/auth/me", headers=old)).status_code == 401
        assert (await login(c, user)).status_code == 401 and (await login(c, user, NEW)).status_code == 200
    assert len(await audit(user, "platform_password_changed")) == 1
    await forget_failures(user)


# ── Locked out ───────────────────────────────────────────────────────────────────────────────────

def documented_sql(marker: str) -> list[str]:
    """The statements of the §1a psql block that contains `marker`."""
    blocks = re.findall(r'psql -U mizan -d mizan -v ON_ERROR_STOP=1 -c "(.*?)"', DOC.read_text(), re.S)
    sql = next(b for b in blocks if marker in b)
    return [x.strip() for x in sql.split(";") if x.strip()]


async def run_documented(marker: str, **values) -> list:
    statements = documented_sql(marker)
    assert statements[0] in ("BEGIN", "BEGIN READ ONLY") and statements[-1] in ("COMMIT", "ROLLBACK")
    out = []
    async with AsyncSessionLocal() as db:
        for statement in statements[1:-1]:
            for k, v in values.items():
                statement = statement.replace(f"<{k}>", v)
            res = await db.execute(text(statement))
            out.append(res.all() if res.returns_rows else res.rowcount)
        await (db.commit() if statements[-1] == "COMMIT" else db.rollback())
    return out


async def test_the_documented_recovery_for_a_lone_admin_works():
    """docs/SECURITY_STANDARDS.md §1a: the SQL run on the server when the only admin lost both."""
    user = await person(staff=True)
    await two_step_key(user)
    assert next(r for r in (await run_documented("BEGIN READ ONLY"))[-1] if r.username == user.username).two_step is True
    assert (await run_documented("UPDATE admin_two_step SET secret = NULL", username=user.username))[-1] == 1
    async with client() as c:
        assert (await login(c, user)).json()["two_step"] is False


def test_the_otpauth_label_names_the_account():
    uri = totp.otpauth_uri("JBSWY3DPEHPK3PXP", f"ops-{uuid.uuid4().hex[:4]}")
    assert uri.startswith("otpauth://totp/Mizan%20Admin%3Aops-") and "digits=6" in uri and "period=30" in uri
