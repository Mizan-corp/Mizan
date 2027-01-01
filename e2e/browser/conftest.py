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
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from urllib.parse import urlsplit

import httpx
import pytest

if not os.environ.get("E2E_BROWSER"):
    pytest.skip("browser tests: set E2E_BROWSER=1 (needs the dev servers)", allow_module_level=True)

from playwright.sync_api import Browser, Page, Response, sync_playwright  # noqa: E402

from helpers import DB  # noqa: E402

WEBSITE = os.environ.get("E2E_WEBSITE_URL", "http://localhost:5174").rstrip("/")
OWNER = os.environ.get("E2E_OWNER_URL", "http://localhost:5176").rstrip("/")
APP = os.environ.get("E2E_APP_URL", "http://localhost:5173").rstrip("/")
ADMIN = os.environ.get("E2E_ADMIN_URL", "http://localhost:5175").rstrip("/")
API = os.environ.get("E2E_API_BASE", "http://localhost:8000").rstrip("/")
ADMIN_API = os.environ.get("E2E_ADMIN_API", "http://localhost:8002").rstrip("/")
PASSWORD = "Browser-e2e-9!"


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
    db.q("DELETE FROM platform_staff WHERE username LIKE %s", ("e2e-plat-%",))


def new_platform_user(db: DB) -> dict:
    """A platform staff account (ADR-022), with two-step sign-in off, as everyone starts."""
    import bcrypt

    login = f"e2e-plat-{uuid.uuid4().hex[:8]}"
    db.q("INSERT INTO platform_staff (id, username, full_name, password_hash) VALUES (%s, %s, 'E2E Platform', %s)",
         (str(uuid.uuid4()), login, bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt()).decode()))
    return {"login": login, "password": PASSWORD}


@pytest.fixture(scope="session")
def platform_admin(db: DB, created) -> dict:
    """A platform admin: login, password, and the headers of an admin session, signed in with the password."""
    admin = new_platform_user(db)
    r = httpx.post(f"{ADMIN_API}/auth/login", json={"username": admin["login"], "password": PASSWORD}, timeout=30)
    r.raise_for_status()
    # The session is a Secure, httpOnly cookie and writes carry its CSRF token; httpx keeps Secure
    # cookies off plain http, so the cookie goes in by hand.
    session = next(v.split(";")[0] for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith("__Host-mizan_admin="))
    return {**admin, "headers": {"Cookie": session, "X-CSRF-Token": r.json()["csrf_token"]}}


@pytest.fixture()
def new_platform_admin(db: DB, created) -> dict:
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


@contextmanager
def answered(page: Page, path: str, timeout: float = 30_000) -> Iterator[None]:
    """Until what is done inside has brought the page the whole of an accepted answer from `path`, or `timeout` has passed.
    Not `Response.finished()`: it has no limit, and never returns when the page moved on while the answer was arriving."""
    accepted = []

    def heard(r: Response) -> None:
        if path in r.url and r.ok:
            accepted.append(r.request)

    page.on("response", heard)
    try:
        with page.expect_request_finished(lambda r: r in accepted, timeout=timeout):
            yield
    finally:
        page.remove_listener("response", heard)


def submit_sign_in(page: Page, submit: Callable[[], None], attempts: int = 3) -> Response:
    """Sign in through a page's form, waiting out the shared sign-in limit (see erp_login), and return the
    answer: accepted or refused, never a 429. `submit` fills the form and sends it, again after a wait.
    Every browser test that signs in through a form does it here or through the helpers below."""
    def is_sign_in(r: Response) -> bool:
        return r.request.method == "POST" and urlsplit(r.url).path.endswith(("/login", "/login/code"))

    for _ in range(attempts):
        with page.expect_response(is_sign_in) as answer:
            submit()
        if answer.value.status != 429:
            return answer.value
        page.wait_for_timeout(retry_after(answer.value) * 1000)
    raise AssertionError(f"sign-in still rate-limited after {attempts} attempts: {page.url}")


def by_username(page: Page) -> None:
    """On a workspace's sign-in page: past the names of who signed in on this device, if it shows them."""
    page.locator("input[type=password], [data-signin-other]").first.wait_for()
    if page.locator("[data-signin-other]").count():
        page.locator("[data-signin-other]").click()


def erp_sign_in(page: Page, workspace: dict) -> Response:
    """Sign in on the workspace's own sign-in page, in either language. Once accepted, the page has moved on."""
    def submit() -> None:
        by_username(page)
        page.locator("input[autocomplete=username]").fill(workspace["login"])
        page.locator("input[type=password]").fill(workspace["password"])
        page.locator("button[type=submit]").last.click()

    page.goto(workspace_url(workspace["slug"], "/login"))
    answer = submit_sign_in(page, submit)
    if answer.ok:
        page.wait_for_url(lambda url: "/login" not in url)
    return answer


def owner_sign_in(page: Page, login: str, password: str) -> None:
    """Sign in on the owner panel's sign-in page, already open."""
    def submit() -> None:
        page.get_by_label("اسم المستخدم").fill(login)
        page.get_by_label("كلمة السر", exact=True).fill(password)
        page.get_by_role("button", name="دخول", exact=True).click()

    submit_sign_in(page, submit)


def admin_sign_in(page: Page, admin: dict) -> None:
    """The admin panel's password step."""
    def submit() -> None:
        page.get_by_label("Username").fill(admin["login"])
        page.get_by_label("Password").fill(admin["password"])
        page.get_by_role("button", name="Sign in", exact=True).click()

    page.goto(f"{ADMIN}/")
    submit_sign_in(page, submit)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """What the page showed when its test failed: a picture, its text, and what the till keeps on the device, in $E2E_SHOWN."""
    out = yield
    page, where = item.funcargs.get("page"), os.environ.get("E2E_SHOWN")
    if call.when != "call" or not out.get_result().failed or not page or not where:
        return
    import json
    from pathlib import Path
    at = Path(where) / f"{item.name}-{int(time.time())}"
    at.parent.mkdir(parents=True, exist_ok=True)
    told = {"url": page.url, "spy": getattr(page, "spy", None)}
    for what, how in {"text": "() => document.body.innerText", "dialogs": "() => [...document.querySelectorAll('[role=dialog]')].map((d) => d.innerText)",
                      "focus": "() => [document.activeElement?.tagName, document.activeElement?.getAttribute('aria-label'), document.activeElement?.value, navigator.onLine, document.readyState]",
                      "seen by the page": "() => JSON.parse(sessionStorage.getItem('spy') ?? '[]')",
                      "on the device": """() => Promise.race([new Promise((r) => setTimeout(() => r('no answer in 5 s'), 5000)), new Promise((done) => { const o = indexedDB.open('mizan'); o.onerror = () => done('no database'); o.onsuccess = () => {
                        const q = o.result.transaction('sale_queue').objectStore('sale_queue').getAll(); q.onsuccess = () => done(q.result.map((x) => [x.status, x.unfinished, x.savedAt])); q.onerror = () => done('no answer'); }; })])"""}.items():
        try:
            told[what] = page.evaluate(how)
        except Exception as e:  # noqa: BLE001
            told[what] = f"{type(e).__name__}: {e}"[:300]
    at.with_suffix(".json").write_text(json.dumps(told, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        page.screenshot(path=at.with_suffix(".png"), timeout=10_000)
    except Exception:  # noqa: BLE001
        pass
