"""The admin panel's second step (E1-12, SYSTEM-REVIEW R6). The password alone opens nothing and gives no
authenticator key. An admin with an app gives its code or a recovery code; an admin with none, a code
emailed to their staff address, and only after one is an app key issued."""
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
from app.platform.auth import admin_email, admin_session, totp
from app.platform.auth import admin_two_step as two_step
from app.platform.auth.models.user import User
from main import app
from tests.sessions import (admin_session_headers, code_in, forget_sent_codes, fresh_code, mail_sink, set_cookie,
                            staff_address, two_step_key)
from tests.test_admin_session import PANEL, PASSWORD, WORKSPACE, client, person, sign_in

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
DOC = Path(__file__).resolve().parents[3] / "docs" / "SECURITY_STANDARDS.md"


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    app.dependency_overrides[session_routes.login_limiter] = lambda: None
    yield
    app.dependency_overrides.pop(session_routes.login_limiter, None)
    await engine.dispose()


@pytest.fixture
def inbox(monkeypatch) -> list[dict]:
    return mail_sink(monkeypatch)


def wrong_code(secret: str) -> str:
    return next(f"{n:06d}" for n in range(10**6) if totp.matching_step(secret, f"{n:06d}") is None)


def other_than(code: str) -> str:
    return f"{(int(code) + 1) % 10**6:06d}"


async def forget_failures(user) -> None:
    await session_routes.code_failures.reset(f"admin-two-step:{user.id}")


async def password(c: AsyncClient, user: User, origin: str = PANEL, **extra):
    """The first step; its answer and the challenge cookie."""
    res = await c.post("/auth/login", json={"username": user.username, "password": PASSWORD, **extra}, headers={"origin": origin})
    assert res.status_code == 200, res.text
    line = set_cookie(res, two_step.CHALLENGE_COOKIE)
    return res, line.split(";")[0]


async def code(c: AsyncClient, step: str, value: str, origin: str = PANEL):
    return await c.post("/auth/login/code", json={"code": value}, headers={"origin": origin, "Cookie": step})


async def emailed(c: AsyncClient, step: str, value: str, origin: str = PANEL):
    return await c.post("/auth/login/email-code", json={"code": value}, headers={"origin": origin, "Cookie": step})


async def row_of(user) -> dict | None:
    async with AsyncSessionLocal() as db:
        r = (await db.execute(text("SELECT * FROM admin_two_step WHERE user_id = :u"), {"u": user.id})).mappings().first()
    return dict(r) if r else None


async def new_admin(addressed: bool = True) -> User:
    user = await person(staff=True)
    if addressed:
        await staff_address(user)
    return user


async def by_email(c: AsyncClient, user: User, inbox: list[dict]) -> dict:
    """Password and emailed code; the session's headers (cookie, origin, CSRF) and the answer."""
    _, step = await password(c, user)
    res = await emailed(c, step, code_in(inbox[-1]))
    assert res.status_code == 200, res.text
    cookie = set_cookie(res, admin_session.COOKIE).split(";")[0]
    return {"headers": {"Cookie": cookie, "Origin": PANEL, "X-CSRF-Token": res.json()["csrf_token"]}, "body": res.json()}


def no_session(res) -> bool:
    return set_cookie(res, admin_session.COOKIE) is None


# ── The password alone ───────────────────────────────────────────────────────────────────────────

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


async def test_the_password_alone_gives_an_admin_without_an_app_no_key_and_no_session(inbox):
    user = await new_admin()
    async with client() as c:
        res, step = await password(c, user)
        body = res.json()
        assert body == {"step": "email", "to": admin_email.mask(f"{user.username}@staff.example"), "sent": True}
        assert no_session(res) and "secret" not in res.text and "otpauth" not in res.text
        assert [m["to"] for m in inbox] == [f"{user.username}@staff.example"]
        # The challenge opens the emailed-code step only: not the app's, and no session anywhere.
        assert (await code(c, step, "123456")).status_code == 401
        assert (await c.get("/auth/me", headers={"Cookie": step, "Origin": PANEL})).status_code == 401
    assert (await row_of(user))["secret"] is None


# ── Signing in with an emailed code ───────────────────────────────────────────────────────────────

async def test_the_emailed_code_signs_in_proves_the_address_and_offers_the_app(inbox):
    user = await new_admin()
    assert (await row_of(user))["email_verified_at"] is None
    async with client() as c:
        signed = await by_email(c, user, inbox)
        body = signed["body"]
        assert body["two_step"] is False and re.fullmatch(r"[A-Z2-7]{32}", body["setup"]["secret"])
        uri = urlparse(body["setup"]["otpauth"])
        assert uri.scheme == "otpauth" and parse_qs(uri.query)["secret"] == [body["setup"]["secret"]]
        assert parse_qs(uri.query)["issuer"] == ["Mizan Admin"]
        assert (await row_of(user))["email_verified_at"] is not None
        assert (await c.get("/auth/me", headers=signed["headers"])).json()["two_step"] is False
        # The app's first code turns it on: the ten recovery codes, once.
        secret = body["setup"]["secret"]
        assert (await c.post("/auth/two-step/enable", headers=signed["headers"], json={"code": wrong_code(secret)})).status_code == 400
        res = await c.post("/auth/two-step/enable", headers=signed["headers"], json={"code": totp.code_at(secret, totp.current_step())})
        assert res.status_code == 200, res.text
        codes = res.json()["recovery_codes"]
        assert len(codes) == 10 == len(set(codes)) and all(re.fullmatch(r"[a-z2-9]{5}-[a-z2-9]{5}", x) for x in codes)
        # Stored sealed and hashed, neither under SECRET_KEY itself.
        row = await row_of(user)
        assert secret not in row["secret"] and not set(codes) & set(row["recovery_codes"])
        with pytest.raises(InvalidToken):
            Fernet(base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest())).decrypt(row["secret"].encode())
        plain = codes[0].replace("-", "")
        assert hmac.new(keys.derive(keys.ADMIN_RECOVERY), plain.encode(), hashlib.sha256).hexdigest() in row["recovery_codes"]
        # From now on: the app's code; no email, and the key is never shown again.
        sent = len(inbox)
        res, step = await password(c, user)
        assert res.json() == {"step": "code"} and len(inbox) == sent
        res = await code(c, step, totp.code_at(secret, totp.current_step() + 1))
        assert res.status_code == 200 and "setup" not in res.json() and res.json()["two_step"] is True
    # The emailed code is stored only as a keyed hash under its own key.
    async with AsyncSessionLocal() as db:
        hashes = (await db.execute(text("SELECT code_hash FROM admin_email_codes WHERE user_id = :u"), {"u": user.id})).scalars().all()
    sent_code = code_in(inbox[0])
    assert sent_code not in "".join(hashes)
    assert hmac.new(keys.derive(keys.ADMIN_EMAIL_CODE), f"{user.id}:sign_in:{sent_code}".encode(), hashlib.sha256).hexdigest() in hashes


async def test_an_emailed_code_is_refused_wrong_expired_reused_or_after_five_tries(inbox):
    user = await new_admin()
    async with client() as c:
        _, step = await password(c, user)
        right = code_in(inbox[-1])
        res = await emailed(c, step, other_than(right))
        assert res.status_code == 400 and no_session(res)
        # Expired: more than 15 minutes old.
        async with AsyncSessionLocal() as db:
            await db.execute(text("UPDATE admin_email_codes SET expires_at = now() - interval '1 second', "
                                  "created_at = now() - interval '16 minutes' WHERE user_id = :u"), {"u": user.id})
            await db.commit()
        res = await emailed(c, step, right)
        assert res.status_code == 400 and no_session(res)
        # Five wrong tries spend the code: the right one fails after them.
        await forget_failures(user)
        await forget_sent_codes(user)
        _, step = await password(c, user)
        right = code_in(inbox[-1])
        for _ in range(5):
            assert (await emailed(c, step, other_than(right))).status_code == 400
        await forget_failures(user)
        res = await emailed(c, step, right)
        assert res.status_code == 400 and no_session(res)
        # A new code replaces the previous one; a used one never works again. (Three codes went out
        # this hour so far: move them out of it.)
        await forget_sent_codes(user, minutes=61)
        _, step = await password(c, user)
        older = code_in(inbox[-1])
        await forget_sent_codes(user)
        resent = await c.post("/auth/login/email-code/send", headers={"origin": PANEL, "Cookie": step})
        assert resent.status_code == 200
        newer = code_in(inbox[-1])
        if older != newer:
            assert (await emailed(c, step, older)).status_code == 400
        assert (await emailed(c, step, newer)).status_code == 200
    async with AsyncSessionLocal() as db:
        assert await admin_email.check_code(db, user, "sign_in", newer, f"{user.username}@staff.example") is False
    await forget_failures(user)


async def test_codes_are_asked_for_at_most_once_a_minute_and_three_times_an_hour(inbox):
    user = await new_admin()
    async with client() as c:
        res, step = await password(c, user)  # the first
        assert res.json()["sent"] is True and len(inbox) == 1

        def resend():
            return c.post("/auth/login/email-code/send", headers={"origin": PANEL, "Cookie": step})

        res = await resend()  # a second within the minute
        assert res.status_code == 429 and len(inbox) == 1
        res, _ = await password(c, user)  # signing in again meanwhile: told so, nothing sent
        assert res.json()["sent"] is False and len(inbox) == 1
        await forget_sent_codes(user)
        assert (await resend()).status_code == 200  # the second
        await forget_sent_codes(user)
        assert (await resend()).status_code == 200  # the third
        await forget_sent_codes(user)
        res = await resend()  # a fourth within the hour
        assert res.status_code == 429 and "3 codes" in res.json()["detail"] and len(inbox) == 3


async def test_an_emailed_code_never_opens_an_admin_who_has_an_app(inbox):
    user = await new_admin()
    async with client() as c:
        _, step = await password(c, user)
        sent = code_in(inbox[-1])
        await two_step_key(user)  # meanwhile their app was turned on
        res = await emailed(c, step, sent)
        assert res.status_code == 409 and no_session(res)
        res, step = await password(c, user)
        assert res.json() == {"step": "code"} and len(inbox) == 1
        res = await emailed(c, step, sent)  # the app's challenge doesn't take an emailed code either
        assert res.status_code == 401 and no_session(res)


async def test_no_app_key_before_a_verified_emailed_code(inbox):
    user = await new_admin()
    async with client() as c:
        res, step = await password(c, user)
        assert "secret" not in res.json()
        res = await emailed(c, step, other_than(code_in(inbox[-1])))
        assert res.status_code == 400 and "secret" not in res.text
        assert (await code(c, step, "123456")).status_code == 401
    assert (await row_of(user))["secret"] is None
    await forget_failures(user)


async def test_a_session_alone_cannot_set_up_an_app(inbox):
    user = await new_admin()
    headers = {**admin_session_headers(user), "Origin": PANEL}
    async with client() as c:
        mine = totp.new_secret()
        res = await c.post("/auth/two-step/enable", headers=headers, json={"code": totp.code_at(mine, totp.current_step())})
        assert res.status_code == 400
        res = await c.post("/auth/two-step/start", headers=headers, json={"code": "123456"})
        assert res.status_code == 400 and "secret" not in res.text
        assert (await row_of(user))["secret"] is None
        # With a fresh emailed code ("enrol"), the session gets a key; the app's code turns it on.
        assert (await c.post("/auth/email-code", headers=headers, json={"purpose": "enrol"})).status_code == 200
        res = await c.post("/auth/two-step/start", headers=headers, json={"code": code_in(inbox[-1])})
        assert res.status_code == 200, res.text
        secret = res.json()["secret"]
        # A key not turned on within 15 minutes needs a new emailed code.
        async with AsyncSessionLocal() as db:
            await db.execute(text("UPDATE admin_two_step SET secret_issued_at = now() - interval '16 minutes' WHERE user_id = :u"),
                             {"u": user.id})
            await db.commit()
        res = await c.post("/auth/two-step/enable", headers=headers, json={"code": totp.code_at(secret, totp.current_step())})
        assert res.status_code == 400
        await forget_sent_codes(user)
        await c.post("/auth/email-code", headers=headers, json={"purpose": "enrol"})
        secret = (await c.post("/auth/two-step/start", headers=headers, json={"code": code_in(inbox[-1])})).json()["secret"]
        res = await c.post("/auth/two-step/enable", headers=headers, json={"code": totp.code_at(secret, totp.current_step())})
        assert res.status_code == 200 and len(res.json()["recovery_codes"]) == 10
        # On now: never replaced from a session.
        assert (await c.post("/auth/email-code", headers=headers, json={"purpose": "enrol"})).status_code == 409
    await forget_failures(user)


async def test_with_no_mail_service_an_admin_without_an_app_is_refused_and_one_with_an_app_is_not(monkeypatch):
    from app.platform.notifications import service as mail

    monkeypatch.setattr(mail, "email_enabled", lambda: False)
    user = await new_admin()
    async with client() as c:
        res = await c.post("/auth/login", json={"username": user.username, "password": PASSWORD}, headers={"origin": PANEL})
        assert res.status_code == 503 and res.json()["detail"] == admin_email.NO_MAIL
        assert set_cookie(res, two_step.CHALLENGE_COOKIE) is None and no_session(res)
        headers = {**admin_session_headers(user), "Origin": PANEL}
        res = await c.post("/auth/email-code", headers=headers, json={"purpose": "enrol"})
        assert res.status_code == 503 and res.json()["detail"] == admin_email.NO_MAIL
        await two_step_key(user)
        res, step = await password(c, user)
        assert res.json() == {"step": "code"}
        assert (await code(c, step, await fresh_code(user))).status_code == 200


async def test_with_no_address_on_file_there_is_no_sign_in(inbox):
    user = await new_admin(addressed=False)
    async with client() as c:
        res = await c.post("/auth/login", json={"username": user.username, "password": PASSWORD}, headers={"origin": PANEL})
    assert res.status_code == 409 and res.json()["detail"] == admin_email.NO_ADDRESS
    assert "Team page" in admin_email.NO_ADDRESS and "operator" in admin_email.NO_ADDRESS
    assert set_cookie(res, two_step.CHALLENGE_COOKIE) is None and no_session(res) and inbox == []


async def test_the_code_goes_only_to_the_address_on_file(inbox):
    user = await new_admin()
    async with client() as c:
        _, step = await password(c, user, email="thief@evil.example", to="thief@evil.example")
        await forget_sent_codes(user)
        await c.post("/auth/login/email-code/send", json={"email": "thief@evil.example"}, headers={"origin": PANEL, "Cookie": step})
    assert len(inbox) == 2 and {m["to"] for m in inbox} == {f"{user.username}@staff.example"}


# ── The app ──────────────────────────────────────────────────────────────────────────────────────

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


async def test_wrong_codes_are_limited_per_admin_app_and_emailed_together(inbox):
    user = await new_admin()
    async with client() as c:
        _, step = await password(c, user)
        right = code_in(inbox[-1])
        for _ in range(3):
            assert (await emailed(c, step, other_than(right))).status_code == 400
        secret = await two_step_key(user)
        for _ in range(2):
            _, step = await password(c, user)
            assert (await code(c, step, wrong_code(secret))).status_code == 400
        _, step = await password(c, user)
        assert (await code(c, step, await fresh_code(user))).status_code == 429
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


async def test_a_teammate_resets_a_lost_app_with_their_own_code_and_the_address_stays(inbox):
    me, them = await person(staff=True), await new_admin()
    await two_step_key(them)
    async with client() as c:
        headers, csrf = await sign_in(c, me)
        writes = {**headers, "X-CSRF-Token": csrf}
        team = {p["id"]: p for p in (await c.get("/admoon/team", headers=headers)).json()["items"]}
        assert team[str(them.id)]["two_step"] is True and team[str(them.id)]["email"] == f"{them.username}@staff.example"
        assert (await c.post(f"/admoon/team/{me.id}/two-step/reset", headers=writes, json={"code": await fresh_code(me)})).status_code == 409
        assert (await c.post(f"/admoon/team/{them.id}/two-step/reset", headers=writes, json={"code": wrong_code(await two_step_key(me))})).status_code == 400
        res = await c.post(f"/admoon/team/{them.id}/two-step/reset", headers=writes, json={"code": await fresh_code(me)})
        assert res.status_code == 200, res.text
        res, _ = await password(c, them)
        assert res.json()["step"] == "email" and inbox[-1]["to"] == f"{them.username}@staff.example"
    async with AsyncSessionLocal() as db:
        logged = await db.scalar(text("SELECT count(*) FROM platform_audit_logs WHERE platform_user_id = :u "
                                      "AND action = 'platform_two_step_reset'"), {"u": me.id})
    assert logged == 1
    await forget_failures(me)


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


async def test_the_documented_recovery_for_a_lone_admin_works(inbox):
    """docs/SECURITY_STANDARDS.md §1a: the SQL run on the server when the only admin lost both."""
    user = await new_admin()
    await two_step_key(user)
    assert (await run_documented("UPDATE admin_two_step SET secret = NULL", username=user.username))[-1] == 1
    row = await row_of(user)
    assert row["secret"] is None and row["enabled_at"] is None and row["email"] == f"{user.username}@staff.example"
    async with client() as c:
        res, _ = await password(c, user)
    assert res.json()["step"] == "email"


def test_the_otpauth_label_names_the_account():
    uri = totp.otpauth_uri("JBSWY3DPEHPK3PXP", f"ops-{uuid.uuid4().hex[:4]}")
    assert uri.startswith("otpauth://totp/Mizan%20Admin%3Aops-") and "digits=6" in uri and "period=30" in uri
