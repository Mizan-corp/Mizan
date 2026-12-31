"""Signup collects the owner's email and phone and sends the code to verify the email (#72)."""
import json
import os
import re
import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from main import app

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()


@pytest.fixture
def inbox(monkeypatch):
    from app.platform.notifications import service as mail
    from website_api.routers import signup

    sent = []

    async def fake_send(to_email, subject, html_content, attachments=None, text=None, reply_to=None):
        sent.append({"to": to_email, "subject": subject, "text": text})
        return {"ok": True}

    monkeypatch.setattr(mail, "send_email", fake_send)
    monkeypatch.setattr(mail, "email_enabled", lambda: True)
    app.dependency_overrides[signup.signup_limiter] = lambda: None
    yield sent
    app.dependency_overrides.clear()


async def test_signup_takes_email_and_phone_and_sends_a_code(inbox):
    from app.db.base import AsyncSessionLocal

    tag = uuid.uuid4().hex[:8]
    mail_addr = f"Signup-{tag}@Example.com"
    base = {"company_name": f"متجر {tag}", "sector": "retail", "scale": "small", "owner_username": f"su_{tag}",
            "owner_password": "longpass1", "owner_full_name": "مالك الاختبار"}
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            assert (await c.post("/platform/signup", json=base)).status_code == 422  # email and phone are required
            assert (await c.post("/platform/signup", json={**base, "owner_email": "not-an-email", "owner_phone": "01001234567"})).status_code == 422
            r = await c.post("/platform/signup", json={**base, "owner_email": mail_addr, "owner_phone": "+20 100 123 4567"})
            assert r.status_code == 200, r.text
            # A one-time code for the owner API, which sets the session's cookie (E1-12): no owner token.
            assert "owner_token" not in r.json()
            async with AsyncSessionLocal() as db:
                from app.platform.auth import owner_session

                assert (await owner_session.redeem(db, r.json()["owner_exchange"])).login == f"su_{tag}"
        assert len(inbox) == 1 and inbox[0]["to"] == mail_addr.lower() and re.search(r"\b\d{6}\b", inbox[0]["text"])
        async with AsyncSessionLocal() as db:
            row = (await db.execute(text("SELECT email, phone, email_verified_at FROM owner_accounts WHERE login = :l"),
                                    {"l": f"su_{tag}"})).one()
            # Nobody asked for sample data, so the shop is empty, with its one branch.
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            count = lambda table: db.scalar(text(  # noqa: E731
                f"SELECT count(*) FROM {table} WHERE tenant_id = (SELECT t.id FROM tenants t JOIN owner_accounts o"
                " ON o.id = t.owner_account_id WHERE o.login = :l)"), {"l": f"su_{tag}"})
            assert [await count(t) for t in ("products", "sales", "customers", "warehouses")] == [0, 0, 0, 1]
            assert row.email == mail_addr.lower() and row.phone == "+20 100 123 4567" and row.email_verified_at is None

            # Once verified, the address can't open a second account.
            await db.execute(text("UPDATE owner_accounts SET email_verified_at = now() WHERE login = :l"), {"l": f"su_{tag}"})
            await db.commit()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post("/platform/signup", json={**base, "owner_username": f"su2_{tag}", "owner_email": mail_addr,
                                                       "owner_phone": "01001234567"})
            assert r.status_code == 409
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM tenants WHERE owner_account_id IN (SELECT id FROM owner_accounts WHERE login LIKE :l)"),
                             {"l": f"su%_{tag}"})
            await db.execute(text("DELETE FROM owner_accounts WHERE login LIKE :l"), {"l": f"su%_{tag}"})
            await db.commit()


async def test_signup_offers_only_finished_activities(inbox):
    """PLAN E1-08: the wizard lists what /platform/branding offers, and sign-up refuses an activity
    marked "offered": false before any account or mail."""
    import app.catalog as app_catalog
    from app.catalog import activities
    from app.catalog.sectors import NOT_OFFERED, OFFERED, SECTORS
    from app.db.base import AsyncSessionLocal
    from app.framework import sizes

    assert activities()["fashion"]["offered"] is False and "fashion" in SECTORS
    tag = uuid.uuid4().hex[:8]
    body = {"company_name": f"محل {tag}", "sector": "fashion", "scale": "small", "owner_username": f"su_{tag}",
            "owner_password": "longpass1", "owner_full_name": "مالك الاختبار", "owner_email": f"r-{tag}@example.com",
            "owner_phone": "01001234567"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        page = (await c.get("/platform/branding")).json()
        offered = page["offered"]
        assert page["sizes"] == sizes.asked(OFFERED)
        assert offered == OFFERED and {"retail", "restaurant"} <= set(offered) and "fashion" not in offered
        r = await c.post("/platform/signup", json=body)
        assert r.status_code == 422 and r.json()["detail"] == NOT_OFFERED
        # Every other one too, by its own id or an old name of it, whatever the page let through.
        old = json.loads((Path(app_catalog.__file__).parent / "legacy_ids.json").read_text(encoding="utf-8"))["legacy_activities"]
        closed = {a for a in SECTORS if a not in OFFERED}
        assert {"fashion", "healthcare", "dental"} <= closed
        for sector in sorted(closed | {name for name, now in old.items() if now in closed}):
            r = await c.post("/platform/signup", json={**body, "sector": sector})
            assert r.status_code == 422 and r.json()["detail"] == NOT_OFFERED, sector
    assert inbox == []
    async with AsyncSessionLocal() as db:
        assert await db.scalar(text("SELECT count(*) FROM owner_accounts WHERE login = :l"), {"l": f"su_{tag}"}) == 0


async def test_signup_never_gives_a_workspace_a_shop_sites_host(inbox, monkeypatch):
    """With shop sites at {slug}-c.allmizan.live, a business called "Shop C" must not get the URL
    name `shop-c`: shop-c.allmizan.live is the shop site of the workspace `shop`."""
    from app.core.config import settings
    from app.db.base import AsyncSessionLocal

    monkeypatch.setattr(settings, "PUBLIC_SITE_HOST", "{slug}-c.allmizan.live")
    tag = uuid.uuid4().hex[:8]
    body = {"company_name": f"Shop{tag} C", "sector": "retail", "scale": "small", "owner_username": f"suc_{tag}",
            "owner_password": "longpass1", "owner_full_name": "مالك الاختبار", "owner_email": f"suc-{tag}@example.com",
            "owner_phone": "01001234567"}
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post("/platform/signup", json=body)
        assert r.status_code == 200, r.text
        assert r.json()["tenant"]["slug"] == f"shop{tag}-c-2"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM tenants WHERE owner_account_id IN (SELECT id FROM owner_accounts WHERE login = :l)"),
                             {"l": f"suc_{tag}"})
            await db.execute(text("DELETE FROM owner_accounts WHERE login = :l"), {"l": f"suc_{tag}"})
            await db.commit()


async def test_signup_skips_a_name_whose_shop_site_is_another_workspaces_address(inbox, monkeypatch):
    """The reverse case: "Shop" while a workspace `shop-c` exists (made before the rule) gets
    `shop-2`: the shop site of `shop` would be shop-c's address."""
    from app.core.config import settings
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.models import Tenant

    monkeypatch.setattr(settings, "PUBLIC_SITE_HOST", "{slug}-c.allmizan.live")
    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        db.add(Tenant(id=uuid.uuid4(), name=f"Before the rule {tag}", slug=f"shop{tag}-c"))
        await db.commit()
    body = {"company_name": f"Shop{tag}", "sector": "retail", "scale": "small", "owner_username": f"sur_{tag}",
            "owner_password": "longpass1", "owner_full_name": "مالك الاختبار", "owner_email": f"sur-{tag}@example.com",
            "owner_phone": "01001234567"}
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post("/platform/signup", json=body)
        assert r.status_code == 200, r.text
        assert r.json()["tenant"]["slug"] == f"shop{tag}-2"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM tenants WHERE owner_account_id IN (SELECT id FROM owner_accounts WHERE login = :l)"
                                  " OR slug = :s"), {"l": f"sur_{tag}", "s": f"shop{tag}-c"})
            await db.execute(text("DELETE FROM owner_accounts WHERE login = :l"), {"l": f"sur_{tag}"})
            await db.commit()


async def test_a_username_is_checked_where_it_is_typed(inbox):
    from app.db.base import AsyncSessionLocal

    tag = uuid.uuid4().hex[:8]
    body = {"company_name": f"متجر {tag}", "sector": "retail", "owner_username": f"un_{tag}", "owner_password": "longpass1",
            "owner_full_name": "مالك الاختبار", "owner_email": f"un-{tag}@example.com", "owner_phone": "01001234567"}
    ask = "/platform/signup/username"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            assert (await c.get(ask, params={"username": f"un_{tag}"})).json() == {"free": True}
            assert (await c.post("/platform/signup", json=body)).status_code == 200
            assert (await c.get(ask, params={"username": f"un_{tag}"})).json() == {"free": False}
            assert (await c.get(ask, params={"username": "a b"})).status_code == 422
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM tenants WHERE owner_account_id IN (SELECT id FROM owner_accounts WHERE login = :l)"),
                             {"l": f"un_{tag}"})
            await db.execute(text("DELETE FROM owner_accounts WHERE login = :l"), {"l": f"un_{tag}"})
            await db.commit()


async def test_asking_about_usernames_never_uses_up_the_sign_ups(monkeypatch):
    from website_api.routers import signup

    counted = []

    async def hit(key):
        counted.append(key)

    monkeypatch.setattr(signup.username_limiter, "hit", hit)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        await c.get("/platform/signup/username", params={"username": "someone"})
    assert len(counted) == 1 and counted[0].startswith("signup-username:")
