"""Over a limit, a visitor gets a page of the site (limits.py): sf12 trial, the whole app over a real,
migrated Postgres, posting as a browser does.

The tester asked for codes, verified and signed out until the sixth action, a sign-out, answered raw
JSON, "Not found", and left them signed in. Here: signing out always works; every public form over
its limit answers 429 with Retry-After in the site's design and language; a number with an account
and one without get the same bytes; two people on one address don't block each other's numbers.

Runs on DATABASE_URL or MIZAN_SIMPLE_DB, and is skipped without a database.
"""
import hashlib
import json
import os
import re
import secrets
import sys
import time
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

DB_URL = os.environ.get('MIZAN_SIMPLE_DB') or os.environ.get('DATABASE_URL', '')
if '/unused' in DB_URL:
    DB_URL = ''
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

HOST = 'limits-pg.example'
THEME = {"header": {"brand": "Wirya Limits", "links": [], "actions": []}, "footer": {"lines": ["footer limits"]}}
BLANK = {"id": "n_r000", "type": "section", "settings": {}, "content": {}, "children": []}
KNOWN, UNKNOWN = "+201012345601", "+201012345602"
HTML = {"accept": "text/html,application/xhtml+xml,*/*;q=0.8", "origin": f"https://{HOST}"}


@unittest.skipUnless(DB_URL, 'needs a migrated Postgres (DATABASE_URL or MIZAN_SIMPLE_DB)')
class OverTheLimitTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from httpx import ASGITransport, AsyncClient
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
        from sqlalchemy.pool import NullPool

        import main
        from app.core.config import settings
        from app.db import base
        from app.platform.tenancy.models import Tenant
        from website_api import limits, ratelimit

        self.engine = create_async_engine(DB_URL, poolclass=NullPool)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.tid, self.slug = uuid.uuid4(), 'lim-' + uuid.uuid4().hex[:8]
        clock = types.SimpleNamespace(time=lambda at=time.time(): at, monotonic=time.monotonic)

        async def get_db():
            async with self.sm() as s:
                yield s
        main.app.dependency_overrides[base.get_db] = get_db
        self.addCleanup(main.app.dependency_overrides.clear)
        for p in (patch.object(base, "AsyncSessionLocal", self.sm), patch.object(settings, "PUBLIC_SITE_HOST", HOST),
                  patch.object(ratelimit, "_open_session", self.sm),  # the shared counter, which conftest cuts off
                  # One moment for the whole test, for the counter and for the wait a page tells: no
                  # minute or hour turns between two requests, or between the two pages compared.
                  patch.object(ratelimit, "time", clock), patch.object(limits, "time", clock),
                  patch.object(ratelimit, "_degraded", False)):
            p.start()
            self.addCleanup(p.stop)
        async with self.sm() as s:
            s.add(Tenant(id=self.tid, name='Limits', slug=self.slug, status='active', active_modules=['website']))
            await s.commit()
        for page, home in (("home", True), ("account", False), ("cart", False)):
            await self.sql("INSERT INTO site_pages (id, tenant_id, slug, titles, status, published_tree, is_home)"
                           " VALUES (gen_random_uuid(), :t, :p, CAST(:ti AS jsonb), 'published', CAST(:tr AS jsonb), :h)",
                           t=self.tid, p=page, ti=json.dumps({"ar": page, "en": page}), tr=json.dumps(BLANK), h=home)
            await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                           " VALUES (:t, :h, :s, :p, true, true, CAST(:th AS jsonb))",
                           t=self.tid, h=HOST, s=self.slug, p=page, th=json.dumps(THEME))
        self.customer = uuid.uuid4()
        await self.sql("INSERT INTO site_customers (id, tenant_id, phone_e164) VALUES (:c, :t, :p)",
                       c=self.customer, t=self.tid, p=KNOWN)
        self.client = AsyncClient(transport=ASGITransport(app=main.app, client=("198.51.100.20", 1)),
                                  base_url=f"https://{HOST}", headers=HTML)

    async def asyncTearDown(self):
        await self.client.aclose()
        for table in ('site_customer_sessions', 'site_customer_codes', 'site_customers', 'site_carts', 'site_activation',
                      'site_pages'):
            await self.sql(f'DELETE FROM {table} WHERE tenant_id = :t', t=self.tid)
        await self.sql('DELETE FROM tenants WHERE id = :t', t=self.tid)
        await self.sql('DELETE FROM site_rate_hits')
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            res = await conn.execute(text(statement), params)
            return res.all() if res.returns_rows else None

    async def post(self, path, lang="ar", **form):
        return await self.client.post(f"{path}?lang={lang}", data={"website": "", **form})

    def assert_page(self, res, lang="ar", page="account"):
        """The refusal as a visitor sees it."""
        self.assertEqual(res.status_code, 429, res.text[:200])
        wait = int(res.headers["retry-after"])
        self.assertGreater(wait, 0)
        self.assertTrue(res.headers["content-type"].startswith("text/html"))
        self.assertIn("no-store", res.headers["cache-control"])
        for text in ("Wirya Limits", "footer limits", 'name="robots" content="noindex"', f'<html lang="{lang}"'):
            self.assertIn(text, res.text)
        self.assertIn({"ar": "جرّب تاني بعد", "en": "Try again in"}[lang], res.text)
        self.assertNotIn("Not found", res.text)
        suffix = "?lang=en" if lang == "en" else ""
        self.assertIn(f'href="/site/{self.slug}/{page}{suffix}"', res.text)
        return wait

    async def test_the_testers_walk_ends_signed_out(self):
        account = f"/account/{self.slug}/account"
        for _ in range(20):
            await self.post(f"{account}/code", phone="not a number")
        self.assert_page(await self.post(f"{account}/code", phone="01012345601"))
        self.assert_page(await self.post(f"{account}/code", lang="en", phone="01012345601"), "en")
        # Asking for codes is over; signing in, and out, is not.
        self.assertEqual((await self.post(f"{account}/verify", phone="01012345601", code="1")).status_code, 303)
        for _ in range(8):  # signing out is never counted (pinned in test_public_accounts.py)
            token = secrets.token_urlsafe(32)
            await self.sql("INSERT INTO site_customer_sessions (id, tenant_id, customer_id, token_hash, expires_at)"
                           " VALUES (gen_random_uuid(), :t, :c, :h, now() + interval '1 day')", t=self.tid, c=self.customer,
                           h=hashlib.sha256(token.encode()).hexdigest())
            self.client.cookies.set(f"mizan_acct_{self.slug}", token)
            res = await self.post(f"{account}/signout")
            self.assertEqual(res.status_code, 303)
            self.assertIn("account=out", res.headers["location"])
        self.assertEqual(await self.sql("SELECT 1 FROM site_customer_sessions WHERE tenant_id = :t", t=self.tid), [])

    async def test_every_public_form_answers_with_a_page(self):
        from website_api.routers import public_accounts, public_cart, public_forms, public_requests, public_track

        # Two of each, then refused: the real numbers are pinned in test_public_client_address.py.
        for p in (patch.object(public_cart, "_CART_RATE_MAX_REQUESTS", 2), patch.object(public_cart, "_CHECKOUT_RATE_MAX_REQUESTS", 2),
                  patch.object(public_forms, "_FORM_RATE_MAX_REQUESTS", 2), patch.object(public_requests, "_RATE_MAX_REQUESTS", 2),
                  patch.object(public_track, "_TRACK_RATE_MAX_REQUESTS", 2),
                  patch.dict(public_accounts._ACTION_LIMITS, {k: 2 for k in public_accounts._ACTION_LIMITS})):
            p.start()
            self.addCleanup(p.stop)
        s, product = self.slug, str(uuid.uuid4())
        forms = {f"/cart/{s}/cart/add": ("cart", {"product": product}),
                 f"/cart/{s}/cart/checkout": ("cart", {"name": "x"}),
                 f"/forms/{s}/account/n_form001": ("account", {"name": "x"}),
                 f"/requests/{s}/account/n_form001": ("account", {"name": "x"}),
                 f"/track/{s}/account": ("account", {"code": "x"}),
                 **{f"/account/{s}/account/{action}": ("account", form) for action, form in (
                     ("code", {"phone": "x"}), ("verify", {"phone": "x", "code": "1"}), ("delete", {"confirm": "no"}),
                     ("address/save", {"label": "x"}), ("address/delete", {"id": "x"}), ("address/default", {"id": "x"}),
                     ("wishlist/add", {"product": product}), ("wishlist/remove", {"product": product}))}}
        for path, (page, form) in forms.items():
            await self.sql("DELETE FROM site_rate_hits")
            seen = [(await self.post(path, **form)).status_code for _ in range(2)]
            self.assertNotIn(429, seen, path)
            for lang in ("ar", "en"):
                self.assert_page(await self.post(path, lang=lang, **form), lang, page)
            # A script that asks for JSON gets JSON, with the same status and wait.
            res = await self.client.post(path, data=form, headers={"accept": "application/json"})
            self.assertEqual((res.status_code, "retry-after" in res.headers), (429, True))
            self.assertEqual(res.json(), {"detail": "Too many requests"})

    async def test_a_refusal_says_nothing_about_the_number(self):
        account = f"/account/{self.slug}/account"
        bodies = {}
        for phone in (KNOWN, UNKNOWN):
            await self.sql("DELETE FROM site_rate_hits")
            sent = await self.post(f"{account}/code", phone=phone)
            self.assertIn("account=sent", sent.headers["location"])
            again = await self.post(f"{account}/code", phone=phone)  # the button pressed twice
            self.assertEqual((again.status_code, "account=wait" in again.headers["location"]), (303, True))
            for _ in range(30):
                self.assertIn("account=bad", (await self.post(f"{account}/verify", phone=phone, code="000000")).headers["location"])
            verify = await self.post(f"{account}/verify", phone=phone, code="000000")
            self.assert_page(verify)
            await self.sql("INSERT INTO site_customer_codes (id, tenant_id, phone_e164, code_hash, code_salt, expires_at, created_at)"
                           " SELECT gen_random_uuid(), :t, :p, 'h', 's', now(), now() - interval '2 hours'"
                           " FROM generate_series(1, 9)", t=self.tid, p=phone)
            daily = await self.post(f"{account}/code", phone=phone)
            self.assertAlmostEqual(self.assert_page(daily), 22 * 3600, delta=30)
            self.assertIn("22 ساعة", daily.text)
            token = re.compile(r'(nonce|csrf)[^"]*"[^"]*"')
            bodies[phone] = [token.sub("", r.text) for r in (again, verify, daily)] + [again.headers["location"]]
        self.assertEqual(bodies[KNOWN], bodies[UNKNOWN])

    async def test_one_persons_number_does_not_block_anothers_on_the_same_address(self):
        account = f"/account/{self.slug}/account"
        for _ in range(31):
            res = await self.post(f"{account}/verify", phone=KNOWN, code="000000")
        self.assertEqual(res.status_code, 429)
        self.assertEqual((await self.post(f"{account}/verify", phone=UNKNOWN, code="000000")).status_code, 303)
        self.assertIn("account=sent", (await self.post(f"{account}/code", phone=UNKNOWN)).headers["location"])

    async def test_on_the_shops_own_host_the_links_are_its_clean_addresses(self):
        from app.core.config import settings

        host = f"{self.slug}.shops-limits.example"
        await self.sql("UPDATE site_activation SET host = :h WHERE tenant_id = :t", h=host, t=self.tid)
        await self.sql("UPDATE tenants SET slug = :s WHERE id = :t", s=self.slug, t=self.tid)
        with patch.object(settings, "PUBLIC_SITE_HOST", "{slug}.shops-limits.example"):
            for lang, back in (("ar", "/account"), ("en", "/en/account")):
                await self.sql("DELETE FROM site_rate_hits")
                for _ in range(6):
                    res = await self.client.post(f"https://{host}/track/{self.slug}/account?lang={lang}", data={"code": "x"},
                                                 headers={"origin": f"https://{host}"})
                self.assertEqual(res.status_code, 429, res.text[:200])
                self.assertIn(f'href="{back}"', res.text)
                self.assertNotIn(f"/site/{self.slug}", res.text)
                opened = await self.client.get(f"https://{host}{back}")
                self.assertEqual(opened.status_code, 200)

    async def test_a_site_that_is_not_here_stays_the_generic_answer(self):
        for _ in range(6):
            res = await self.post("/track/no-such-site/home", code="x")
        self.assertEqual((res.status_code, res.json()), (404, {"detail": "Not found"}))

    async def test_a_page_view_over_its_limit_is_a_fixed_page_that_reads_nothing(self):
        from website_api.routers import public_pages as pp

        home = f"/site/{self.slug}/home"
        self.assertNotEqual((await self.client.get(home)).status_code, 429)
        with patch.object(pp, "_RATE_MAX_REQUESTS", 0):  # over it, whichever minute this runs in
            for path, headers, lang in ((home, {}, "ar"), (home, {"accept-language": "en-GB,ar;q=0.5"}, "en"),
                                        (home + "?lang=ar", {"accept-language": "en"}, "ar"),
                                        (f"/site/{self.slug}/no-such-page?lang=en", {}, "en"),
                                        ("/site/no-such-site/home", {}, "ar")):
                with patch.object(pp, "_site_not_found", side_effect=AssertionError("read the site")), \
                        patch.object(pp, "_activation", side_effect=AssertionError("read the site")):
                    res = await self.client.get(path, headers=headers)
                self.assertEqual(res.status_code, 429, path)
                self.assertTrue(0 < int(res.headers["retry-after"]) <= 60)
                self.assertTrue(res.headers["content-type"].startswith("text/html"))
                self.assertIn(f'<html lang="{lang}"', res.text)
                self.assertIn({"ar": "جرّب تاني بعد دقيقة.", "en": "Try again in 1 minute."}[lang], res.text)
                self.assertNotIn("Wirya Limits", res.text)

    async def test_the_words_stand_alone_when_the_site_cannot_be_drawn(self):
        from website_api.routers import public_pages as pp

        for _ in range(5):
            await self.post(f"/track/{self.slug}/account", code="x")
        with patch.object(pp, "_site_not_found", side_effect=OSError("down")):
            res = await self.post(f"/track/{self.slug}/account", lang="en", code="x")
        self.assertEqual((res.status_code, "retry-after" in res.headers), (429, True))
        self.assertIn("Try again in 1 minute.", res.text)
        self.assertTrue(res.text.startswith("<!doctype html>"))


class WordsTests(unittest.TestCase):
    def test_the_wait_in_both_languages(self):
        from website_api.limits import wording

        for wait, ar, en in ((1, "دقيقة", "1 minute"), (61, "دقيقتين", "2 minutes"), (299, "5 دقايق", "5 minutes"),
                             (660, "11 دقيقة", "11 minutes"), (3600, "ساعة", "1 hour"), (3601, "ساعتين", "2 hours"),
                             (9000, "3 ساعات", "3 hours"), (86400, "24 ساعة", "24 hours")):
            words = wording(wait)
            self.assertTrue(words["ar"][1].endswith(f"بعد {ar}."), words)
            self.assertTrue(words["en"][1].endswith(f"in {en}."), words)


if __name__ == '__main__':
    unittest.main()
