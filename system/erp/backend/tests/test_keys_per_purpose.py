"""One key per purpose (SYSTEM-REVIEW R17): SECRET_KEY itself signs nothing.

Sessions of each API, print tokens, owners' email codes, signed links and the development licence
key each use a key derived from SECRET_KEY for that purpose (app/core/keys.py). What SECRET_KEY
itself signed before still verifies until keys.LEGACY_UNTIL, so the deploy signs nobody out.
"""
import base64
import hashlib
import hmac
import importlib.util
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from jose import JWTError, jwt

from main import app
from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.staff import PlatformStaff
from app.platform.auth.models.user import User
from app.platform.auth.security import create_access_token, hash_password
from app.platform.permissions.roles import standard_permissions
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant
from tests.conftest import give_roles

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
PASSWORD = "Pass12345!"


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _admin_app():
    """The admin API (admin/backend/main.py), as production serves it beside the system API."""
    if "mizan_admin_main" in sys.modules:
        return sys.modules["mizan_admin_main"].app
    folder = Path(__file__).resolve().parents[4] / "admin" / "backend"
    sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location("mizan_admin_main", folder / "main.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["mizan_admin_main"] = module
    spec.loader.exec_module(module)
    return module.app


def _client(target) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=target), base_url="http://test")


async def _people() -> dict:
    """A workspace admin, and someone on the platform team who also has a login in the workspace."""
    from sqlalchemy import text

    tid = uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        s.add(Tenant(id=tid, name=f"Keys {tid.hex[:6]}", slug=f"keys-{tid.hex[:10]}", status="active"))
        await s.flush()
        admin = User(id=uuid.uuid4(), tenant_id=tid, username=f"admin_{tid.hex[:8]}", full_name="admin", role="admin",
                     password_hash=hash_password(PASSWORD), permissions=standard_permissions("admin"), is_active=True)
        # The same person on the platform team and in the workspace: two accounts, one name and password here.
        login = User(id=uuid.uuid4(), tenant_id=tid, username=f"staff_{tid.hex[:8]}", full_name="staff", role="admin",
                     password_hash=hash_password(PASSWORD), is_active=True)
        staff = PlatformStaff(id=login.id, username=login.username, full_name="staff", password_hash=login.password_hash)
        s.add_all([admin, login, staff])
        await give_roles(s)
        await s.commit()
    return {"tenant": tid, "admin": admin, "staff": staff}


def _claims(user: User) -> dict:
    return {"sub": str(user.id), "role": user.role, "username": user.username,
            "tid": str(user.tenant_id) if user.tenant_id else None}


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# --- SECRET_KEY signs nothing -------------------------------------------------------------------

def test_sessions_and_print_tokens_are_not_signed_with_secret_key():
    from app.platform.auth import owner_session

    owner = type("Owner", (), {"id": uuid.uuid4()})()
    user = type("U", (), {"id": uuid.uuid4(), "role": "admin", "username": "u", "tenant_id": uuid.uuid4(),
                          "full_name": "u"})()
    from app.platform.auth.services import auth as auth_service

    for kind, token in {
        "ERP session": auth_service.issue_token(user)["access_token"],
        "owner session": owner_session.issue(owner),
        "developer session": create_access_token({"sub": str(uuid.uuid4()), "scope": "developer"}),
        "print token": create_access_token({"sub": str(user.id), "scope": "print"}),
    }.items():
        with pytest.raises(JWTError):
            jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
            pytest.fail(f"a new {kind} verifies with SECRET_KEY itself")


def test_owner_codes_signed_links_and_the_dev_licence_key_are_not_keyed_with_secret_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    from app.framework import signed
    from app.platform.auth.services import owner_mail
    from app.platform.licensing import keys as licence_keys

    owner_id = uuid.uuid4()
    before = hmac.new(settings.SECRET_KEY.encode(), f"{owner_id}:verify_email:123456".encode(), hashlib.sha256).hexdigest()
    assert owner_mail._hash(owner_id, "verify_email", "123456") != before, "owner codes are keyed with SECRET_KEY"

    link_before = hmac.new(settings.SECRET_KEY.encode(), b"mizan-signed:clinic-media", hashlib.sha256).digest()
    assert signed._key("clinic-media") != link_before, "signed links are keyed with an HMAC of SECRET_KEY"

    raw = lambda k: k.public_bytes(Encoding.Raw, PublicFormat.Raw)  # noqa: E731
    dev_before = Ed25519PrivateKey.from_private_bytes(
        hashlib.sha256(f"mizan-dev-licence:{settings.SECRET_KEY}".encode()).digest()).public_key()
    assert raw(licence_keys._dev_private_key().public_key()) != raw(dev_before), "the dev licence key is SECRET_KEY's"


def test_each_purpose_has_its_own_hkdf_key():
    from app.core import keys

    labels = [keys.ERP_SESSION, keys.ADMIN_SESSION, keys.OWNER_SESSION, keys.DEVELOPER_SESSION, keys.PRINT_TOKEN,
              keys.OWNER_CODE, keys.SIGNED_LINK + "clinic-media", keys.DEV_LICENCE, keys.ADMIN_CSRF, keys.OWNER_CSRF]
    derived = [keys.derive(label) for label in labels]
    assert len(set(labels)) == len(labels) and len(set(derived)) == len(derived)
    assert all(len(k) == 32 and k != settings.SECRET_KEY.encode() for k in derived)
    # RFC 5869 with no salt: PRK = HMAC(zeros, SECRET_KEY), OKM = HMAC(PRK, info || 0x01) for 32 bytes.
    prk = hmac.new(b"\0" * 32, settings.SECRET_KEY.encode(), hashlib.sha256).digest()
    assert keys.derive(keys.ERP_SESSION) == hmac.new(prk, keys.ERP_SESSION.encode() + b"\x01", hashlib.sha256).digest()


# --- each API opens with its own sessions only --------------------------------------------------

@needs_db
async def test_an_admin_api_session_opens_only_the_admin_api():
    people = await _people()
    admin_app = _admin_app()
    async with _client(admin_app) as admin_api, _client(app) as erp:
        # The admin API's session is an httpOnly cookie, never a token in the answer, and comes after
        # the password and a code from the admin's authenticator app (E1-12).
        from sqlalchemy import text

        from app.core import keys
        from app.platform.auth import admin_session, admin_two_step, totp

        secret = totp.new_secret()
        async with AsyncSessionLocal() as s:
            await s.execute(text("INSERT INTO admin_two_step (user_id, secret, enabled_at) VALUES (:u, :s, now())"),
                            {"u": people["staff"].id, "s": admin_two_step.seal(secret)})
            await s.commit()
        challenge = await admin_api.post("/auth/login", json={"username": people["staff"].username, "password": PASSWORD})
        assert challenge.status_code == 200 and challenge.json() == {"step": "code"}
        signed_in = await admin_api.post(
            "/auth/login/code", json={"code": totp.code_at(secret, totp.current_step())},
            headers={"Cookie": f"{admin_two_step.CHALLENGE_COOKIE}={challenge.cookies[admin_two_step.CHALLENGE_COOKIE]}"})
        assert signed_in.status_code == 200

        token = signed_in.cookies[admin_session.COOKIE]
        cookie = {"Cookie": f"{admin_session.COOKIE}={token}"}
        assert (await admin_api.get("/admoon/overview", headers=cookie)).status_code == 200
        for where in (_bearer(token), {"Cookie": f"access_token={token}"}):
            r = await erp.get("/auth/me", headers=where)
            assert r.status_code == 401, "a session signed in to the admin API opened the ERP"
        with pytest.raises(JWTError):
            jwt.decode(token, keys.derive(keys.ERP_SESSION), algorithms=[settings.ALGORITHM])


@needs_db
async def test_an_erp_session_does_not_open_the_admin_api_even_for_platform_staff():
    people = await _people()
    admin_app = _admin_app()
    async with _client(admin_app) as admin_api, _client(app) as erp:
        signed_in = await erp.post("/auth/login", json={"username": people["staff"].username, "password": PASSWORD})
        assert signed_in.status_code == 200
        token = signed_in.json()["access_token"]
        assert (await erp.get("/auth/me", headers=_bearer(token))).status_code == 200
        r = await admin_api.get("/admoon/overview", headers=_bearer(token))
        assert r.status_code == 401, "an ERP session opened the admin API"


@needs_db
async def test_a_print_token_is_not_a_session_and_a_session_is_not_a_print_token():
    people = await _people()
    async with _client(app) as erp:
        session = create_access_token(_claims(people["admin"]))
        printing = (await erp.post("/auth/print-token", headers=_bearer(session))).json()["token"]
        assert (await erp.get("/auth/me", headers=_bearer(printing))).status_code == 401
        from app.core import keys

        with pytest.raises(JWTError):
            jwt.decode(session, keys.derive(keys.PRINT_TOKEN), algorithms=[settings.ALGORITHM])


# --- the transition: what SECRET_KEY signed before keeps working until LEGACY_UNTIL -------------

@needs_db
async def test_sessions_signed_before_keep_working_until_the_cutoff(monkeypatch):
    from app.core import keys

    people = await _people()
    now = datetime.now(UTC)
    before = jwt.encode({**_claims(people["admin"]), "exp": int(now.timestamp()) + 3600, "iat": int(now.timestamp()),
                         "iat_ms": int(now.timestamp() * 1000), "jti": str(uuid.uuid4())},
                        settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    async with _client(app) as erp:
        assert (await erp.get("/auth/me", headers=_bearer(before))).status_code == 200
        monkeypatch.setattr(keys, "LEGACY_UNTIL", datetime(2000, 1, 1, tzinfo=UTC))
        assert (await erp.get("/auth/me", headers=_bearer(before))).status_code == 401
        # New sessions never depended on it.
        assert (await erp.get("/auth/me", headers=_bearer(create_access_token(_claims(people["admin"]))))).status_code == 200


def test_owner_codes_and_links_sent_before_keep_working_until_the_cutoff(monkeypatch):
    from app.core import keys
    from app.framework import signed
    from app.platform.auth.services import owner_mail

    owner_id = uuid.uuid4()
    sent_before = owner_mail.OwnerCode(code_hash=hmac.new(
        settings.SECRET_KEY.encode(), f"{owner_id}:reset_password:654321".encode(), hashlib.sha256).hexdigest())
    sent_now = owner_mail.OwnerCode(code_hash=owner_mail._hash(owner_id, "reset_password", "654321"))

    payload = base64.urlsafe_b64encode(b'{"id":"x","exp":4102444800}').rstrip(b"=").decode()
    old_key = hmac.new(settings.SECRET_KEY.encode(), b"mizan-signed:clinic-media", hashlib.sha256).digest()
    link_before = f"{payload}.{base64.urlsafe_b64encode(hmac.new(old_key, payload.encode(), hashlib.sha256).digest()).rstrip(b'=').decode()}"

    assert owner_mail._matches(sent_before, owner_id, "reset_password", "654321")
    assert owner_mail._matches(sent_now, owner_id, "reset_password", "654321")
    assert not owner_mail._matches(sent_now, owner_id, "reset_password", "000000")
    assert signed.verify("clinic-media", link_before)["id"] == "x"
    with pytest.raises(signed.InvalidToken):
        signed.verify("other-purpose", link_before)

    monkeypatch.setattr(keys, "LEGACY_UNTIL", datetime(2000, 1, 1, tzinfo=UTC))
    assert not owner_mail._matches(sent_before, owner_id, "reset_password", "654321")
    assert owner_mail._matches(sent_now, owner_id, "reset_password", "654321")
    with pytest.raises(signed.InvalidToken):
        signed.verify("clinic-media", link_before)
    assert signed.verify("clinic-media", signed.sign("clinic-media", {"id": "y"}, 60))["id"] == "y"
