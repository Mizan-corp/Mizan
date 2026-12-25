"""Browser end-to-end tests across the four apps (#80): website, owner panel, ERP, admin panel.

Run with the stack and the four dev servers up:
    E2E_BROWSER=1 python -m pytest -q browser      (from e2e/)
App URLs default to the local dev servers (E2E_WEBSITE_URL, E2E_OWNER_URL, E2E_APP_URL,
E2E_ADMIN_URL; API: E2E_API_BASE, E2E_ADMIN_API). Each test gets a fresh browser context.

Owners and workspaces are made through the admin API by a temporary platform admin (signup is
rate-limited to 5 an hour, so only the signup test signs up); everything the run creates is
removed at the end.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx
import pytest

if not os.environ.get("E2E_BROWSER"):
    pytest.skip("browser tests: set E2E_BROWSER=1 (needs the dev servers)", allow_module_level=True)

from playwright.sync_api import Browser, Page, sync_playwright  # noqa: E402

from helpers import DB  # noqa: E402

WEBSITE = os.environ.get("E2E_WEBSITE_URL", "http://localhost:5174").rstrip("/")
OWNER = os.environ.get("E2E_OWNER_URL", "http://localhost:5176").rstrip("/")
APP = os.environ.get("E2E_APP_URL", "http://localhost:5173").rstrip("/")
ADMIN = os.environ.get("E2E_ADMIN_URL", "http://localhost:5175").rstrip("/")
API = os.environ.get("E2E_API_BASE", "http://localhost:8000").rstrip("/")
ADMIN_API = os.environ.get("E2E_ADMIN_API", "http://localhost:8002").rstrip("/")
MAILPIT = os.environ.get("E2E_MAILPIT_URL", "http://localhost:8025").rstrip("/")  # docker-compose.yml's mail catcher
PASSWORD = "Browser-e2e-9!"
ROOT = Path(__file__).resolve().parents[2]


def workspace_url(slug: str, path: str = "/") -> str:
    """The dev servers serve workspaces by path (/c/<slug>); production by subdomain."""
    return f"{APP}/c/{slug}{path if path != '/' else ''}"


@pytest.fixture(scope="session")
def created(db: DB):
    """Remove the workspaces, owners and platform users this run creates."""
    tenants = {r[0] for r in db.q("SELECT id FROM tenants")}
    owners = {r[0] for r in db.q("SELECT id FROM owner_accounts")}
    yield
    new_tenants = [str(r[0]) for r in db.q("SELECT id FROM tenants") if r[0] not in tenants]
    new_owners = [str(r[0]) for r in db.q("SELECT id FROM owner_accounts") if r[0] not in owners]
    if new_tenants:
        db.q("DELETE FROM tenants WHERE id = ANY(%s::uuid[])", (new_tenants,))
    if new_owners:
        db.q("DELETE FROM owner_accounts WHERE id = ANY(%s::uuid[])", (new_owners,))


def operator_sql(db: DB, marker: str, **values: str) -> str:
    """Run the operator's SQL from docs/SECURITY_STANDARDS.md §1a (the psql block containing `marker`),
    as an operator would: psql in the compose stack's database container, or, with no compose stack
    here, the same statements over the test's database connection. Returns psql's last line."""
    doc = (ROOT / "docs" / "SECURITY_STANDARDS.md").read_text()
    sql = next(b for b in re.findall(r'psql -U mizan -d mizan -v ON_ERROR_STOP=1 -c "(.*?)"', doc, re.S) if marker in b)
    for k, v in values.items():
        assert re.fullmatch(r"[A-Za-z0-9@._-]+", v), v
        sql = sql.replace(f"<{k}>", v)
    psql = os.environ.get("E2E_OPERATOR_PSQL", "docker compose exec -T db psql -U postgres -d inventory_db").split()
    in_compose = shutil.which("docker") and subprocess.run(
        ["docker", "compose", "ps", "-q", "db"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if in_compose:
        out = subprocess.run([*psql, "-v", "ON_ERROR_STOP=1", "-c", sql], cwd=ROOT, capture_output=True, text=True, check=True)
        return next(line for line in reversed(out.stdout.splitlines()) if re.match(r"(INSERT|UPDATE) ", line))
    statements = [x.strip() for x in sql.split(";") if x.strip()]
    with db.conn.cursor() as cur:
        for statement in statements[1:-1]:
            cur.execute(statement)
        tag = f"INSERT 0 {cur.rowcount}" if statements[-2].startswith("INSERT") else f"UPDATE {cur.rowcount}"
    db.conn.commit()
    return tag


def mailpit_code(address: str, after: float) -> str:
    """The 6-digit code in the newest message to `address` that Mailpit caught after `after` (epoch s)."""
    deadline = time.time() + 30
    while time.time() < deadline:
        found = httpx.get(f"{MAILPIT}/api/v1/search", params={"query": f'to:"{address}"'}, timeout=10).json()
        for m in found.get("messages", []):
            if datetime.fromisoformat(m["Created"].replace("Z", "+00:00")).timestamp() >= after - 2:  # newest first
                text = httpx.get(f"{MAILPIT}/api/v1/message/{m['ID']}", timeout=10).json()["Text"]
                return re.search(r"\b(\d{6})\b", text).group(1)
        time.sleep(1)
    raise AssertionError(f"no code reached {address} in Mailpit ({MAILPIT})")


def new_platform_user(db: DB) -> dict:
    """A platform admin in a throwaway workspace of its own, with a staff address set by the operator's
    SQL (E1-12). No authenticator app yet."""
    import bcrypt

    tag = uuid.uuid4().hex[:8]
    home = uuid.uuid4()
    login = f"e2e-plat-{tag}"
    db.q("INSERT INTO tenants (id, name, slug, status) VALUES (%s, %s, %s, 'active')", (str(home), f"E2E platform {tag}", f"e2e-plat-{tag}"))
    db.q(
        "INSERT INTO users (id, tenant_id, username, full_name, role, is_superadmin, is_active, password_hash) "
        "VALUES (%s, %s, %s, 'E2E Platform', 'superadmin', true, true, %s)",
        (str(uuid.uuid4()), str(home), login, bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt()).decode()),
    )
    address = f"{login}@e2e.mizan.test"
    assert operator_sql(db, "INSERT INTO admin_two_step", username=login, address=address) == "INSERT 0 1"
    return {"login": login, "password": PASSWORD, "address": address}


@pytest.fixture(scope="session")
def platform_admin(db: DB, created) -> dict:
    """A platform admin with an authenticator app: login, password, the app's key and the headers of an
    admin session. Signed in as a new admin does (E1-12): the password, the code emailed to the staff
    address (read from Mailpit), then the app's set-up."""
    admin = new_platform_user(db)

    # The session is a Secure, httpOnly cookie and writes carry its CSRF token; httpx keeps Secure
    # cookies off plain http, so the cookies go in by hand.
    def cookie(r: httpx.Response, name: str) -> str:
        return next(v.split(";")[0] for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith(f"{name}="))

    asked = time.time()
    r = httpx.post(f"{ADMIN_API}/auth/login", json={"username": admin["login"], "password": PASSWORD}, timeout=30)
    r.raise_for_status()
    assert r.json()["step"] == "email" and "secret" not in r.json()
    r = httpx.post(f"{ADMIN_API}/auth/login/email-code", json={"code": mailpit_code(admin["address"], asked)}, timeout=30,
                   headers={"Cookie": cookie(r, "__Host-mizan_admin_step")})
    r.raise_for_status()
    headers = {"Cookie": cookie(r, "__Host-mizan_admin"), "X-CSRF-Token": r.json()["csrf_token"]}
    secret = r.json()["setup"]["secret"]
    r = httpx.post(f"{ADMIN_API}/auth/two-step/enable", json={"code": totp_code(secret)}, headers=headers, timeout=30)
    r.raise_for_status()
    assert len(r.json()["recovery_codes"]) == 10
    return {**admin, "secret": secret, "headers": headers}


@pytest.fixture()
def new_platform_admin(db: DB, created) -> dict:
    """A platform admin with a staff address and no authenticator app: their first sign-in."""
    return new_platform_user(db)


def totp_code(secret: str, ahead: int = 0) -> str:
    """An authenticator app's code (RFC 6238) for the admin panel's second step; `ahead` steps of
    30 s later, because no code works twice."""
    import base64
    import hashlib
    import hmac
    import struct

    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", int(time.time() // 30) + ahead), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    return str((struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF) % 10**6).zfill(6)


@pytest.fixture()
def workspace(platform_admin) -> dict:
    """A fresh trial workspace and its owner (owner login = the workspace admin's username)."""
    tag = uuid.uuid4().hex[:8]
    login = f"e2e-own-{tag}"
    r = httpx.post(f"{ADMIN_API}/admoon/tenants", timeout=60,
                   headers=platform_admin["headers"],
                   json={"company_name": f"متجر المتصفح {tag}", "sector": "retail", "owner_full_name": "مالك اختبار",
                         "owner_username": login, "owner_password": PASSWORD})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"id": body["id"], "slug": body["slug"], "name": f"متجر المتصفح {tag}", "login": login, "password": PASSWORD}


@pytest.fixture(scope="session")
def browser() -> Browser:
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture()
def page(browser: Browser) -> Page:
    context = browser.new_context(viewport={"width": 1366, "height": 900}, locale="ar-EG")
    context.set_default_timeout(30_000)
    pg = context.new_page()
    yield pg
    context.close()


def retry_after(r) -> float:
    """Seconds to wait after a 429 (headers of an httpx or Playwright response)."""
    value = r.headers.get("Retry-After") or r.headers.get("retry-after") or "60"
    return max(int(value), 1) + 1


def erp_login(slug: str, login: str, password: str, attempts: int = 3) -> httpx.Response:
    """POST /auth/login for a workspace user, waiting out the sign-in rate limit.

    The limit is 10 sign-ins a minute per client address, and here every client (this process,
    the browser through the dev servers, the API suite before it) is the same address, the
    Docker gateway. The API suite's last sign-ins can still be in the window when these tests
    run, so a 429 says nothing about the flow under test: wait as helpers.Api.login does."""
    for _ in range(attempts):
        r = httpx.post(f"{API}/auth/login", headers={"X-Tenant-Slug": slug}, timeout=30,
                       json={"username": login, "password": password})
        if r.status_code != 429:
            return r
        time.sleep(retry_after(r))
    raise AssertionError(f"sign-in still rate-limited after {attempts} attempts: {r.text[:200]}")


def owner_sign_in(page: Page, login: str, password: str) -> None:
    page.get_by_label("اسم المستخدم").fill(login)
    page.get_by_label("كلمة المرور", exact=True).fill(password)
    page.get_by_role("button", name="دخول", exact=True).click()


def skip_tour(page: Page) -> None:
    """New owners get a welcome tour over the panel; skip it if it's showing."""
    button = page.get_by_role("button", name="تخطَّ الجولة")
    try:
        button.wait_for(state="visible", timeout=5000)
    except Exception:
        return
    button.click()
    button.wait_for(state="hidden")
