"""The ceiling on sign-in codes sent for one shop in an hour, over a real, migrated Postgres, two
shops (platform/site/send_ceiling.py, public_accounts.account_code).

Runs on DATABASE_URL or MIZAN_SIMPLE_DB, and is skipped without a database.
"""
import asyncio
import os
import sys
import time
import types
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

DB_URL = os.environ.get('MIZAN_SIMPLE_DB') or os.environ.get('DATABASE_URL', '')
if '/unused' in DB_URL:
    DB_URL = ''
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from tests import test_public_accounts as accounts  # noqa: E402  (the module: its tests stay its own)


class Gateway:
    """A WhatsApp gateway that carries every code, and remembers whose."""
    channel = "whatsapp"

    def __init__(self, delivered=True):
        self.sent, self.delivered = [], delivered

    async def deliver(self, *, phone_e164, code, site_name):
        self.sent.append(phone_e164)
        return types.SimpleNamespace(channel=self.channel, delivered=self.delivered, reason="")


@unittest.skipUnless(DB_URL, 'needs a migrated Postgres (DATABASE_URL or MIZAN_SIMPLE_DB)')
class SendCeilingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # The ceiling counts clock hours: a test never starts in the last seconds of one.
        left = 3600 - time.time() % 3600
        if left < 20:
            await asyncio.sleep(left + 1)
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
        from sqlalchemy.pool import NullPool

        from app.core.config import settings
        from app.models.registry import load_all_models
        from app.platform.tenancy.models import Tenant
        from website_api import ratelimit

        load_all_models()
        self.engine = create_async_engine(DB_URL, poolclass=NullPool)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        for p in (patch.object(ratelimit, "_open_session", self.sm), patch.object(ratelimit, "_degraded", False),
                  patch.object(settings, "PUBLIC_SITE_HOST", accounts.HOST),
                  patch.object(settings, "OTP_SENDS_PER_SHOP_HOUR", 2)):
            p.start()
            self.addCleanup(p.stop)
        self.a, self.b = uuid.uuid4(), uuid.uuid4()
        async with self.sm() as s:
            for t in (self.a, self.b):
                s.add(Tenant(id=t, name='Ceiling', slug='ceil-' + t.hex[:8], active_modules=['website']))
            await s.commit()

    async def asyncTearDown(self):
        for t in (self.a, self.b):
            await self.sql('DELETE FROM site_customer_codes WHERE tenant_id = :t', t=t)
            await self.sql('DELETE FROM tenants WHERE id = :t', t=t)
        await self.sql('DELETE FROM site_rate_hits')
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            res = await conn.execute(text(statement), params)
            return res.all() if res.returns_rows else None

    async def ask(self, shop, n, gateway, ip="203.0.113.10"):
        """One visitor asks for the code of phone number `n`."""
        from website_api.routers import public_accounts as pa

        req = accounts.make_request(form=accounts.make_form([("phone", f"010123456{n:02d}")]), ip=ip)
        row = types.SimpleNamespace(tid=shop, tstatus="active")
        async with self.sm() as db:
            with patch(accounts._ACTIVATION, AsyncMock(return_value=row)), \
                    patch.object(pa, "build_code_sender", return_value=gateway):
                return await pa.account_code("site", "account", req, db)

    async def codes(self, shop):
        return [tuple(r) for r in await self.sql(
            "SELECT right(phone_e164, 2), sent_via, code_plain IS NOT NULL FROM site_customer_codes"
            " WHERE tenant_id = :t ORDER BY created_at", t=shop)]

    async def reached(self, shop):
        from app.platform.site.send_ceiling import last_reached
        from app.platform.tenancy.context import bind_tenant, current_tenant_id

        async with self.sm() as db:
            await bind_tenant(db, shop)
            try:
                return await last_reached(db, shop)
            finally:
                current_tenant_id.set(None)

    async def test_over_the_ceiling_codes_wait_in_the_shops_list(self):
        gateway = Gateway()
        for n, ip in ((1, "203.0.113.1"), (2, "203.0.113.2"), (3, "203.0.113.3"), (4, "203.0.113.4")):  # any addresses
            res = await self.ask(self.a, n, gateway, ip)
            self.assertIn("account=sent", res.headers["location"], "the visitor's step is the same")
        self.assertEqual(gateway.sent, ["+201012345601", "+201012345602"])
        # Sent ones leave no copy; the kept ones can be read out by the shop.
        self.assertEqual(await self.codes(self.a), [("01", "whatsapp", False), ("02", "whatsapp", False),
                                                    ("03", "over_ceiling", True), ("04", "over_ceiling", True)])
        # The other shop has its own count.
        self.assertIsNone(await self.reached(self.b))
        await self.ask(self.b, 5, gateway)
        self.assertEqual(gateway.sent[-1], "+201012345605")
        self.assertIsNone(await self.reached(self.b))

        told = await self.reached(self.a)
        self.assertEqual((told["limit"], told["kept"], told["active"]), (2, 2, True))
        now, resumes = datetime.now(timezone.utc), datetime.fromisoformat(told["resumes_at"])
        self.assertEqual((resumes.minute, resumes.second), (0, 0))
        self.assertTrue(now < resumes <= now + timedelta(hours=1))

    async def test_the_visitors_page_says_the_shop_will_pass_it_on(self):
        from website_api.routers import public_pages as pp

        gateway = Gateway()
        for n in (1, 2, 3):
            res = await self.ask(self.a, n, gateway)
        cookie = res.headers["set-cookie"].split("mizan_acode_site=", 1)[1].split(";", 1)[0]
        request = types.SimpleNamespace(cookies={"mizan_acode_site": cookie})
        async with self.sm() as db:
            from app.platform.tenancy.context import bind_tenant, current_tenant_id

            await bind_tenant(db, self.a)
            sent = await pp._code_sent(db, request, "site", types.SimpleNamespace(tid=self.a, country="EG"))
            current_tenant_id.set(None)
        self.assertEqual(sent["via"], "shop")

    async def test_an_hour_ago_and_a_day_ago(self):
        for hours, n in ((30, 1), (2, 2), (2, 3)):
            await self.sql("INSERT INTO site_customer_codes (id, tenant_id, phone_e164, code_hash, code_salt, sent_via, expires_at,"
                           " created_at) VALUES (gen_random_uuid(), :t, :p, 'h', 's', 'over_ceiling', now(),"
                           " date_trunc('hour', now()) - make_interval(hours => :h) + make_interval(mins => :n))",
                           t=self.a, p=f"+2010123456{n:02d}", h=hours, n=n)
        told = await self.reached(self.a)
        self.assertEqual((told["kept"], told["active"]), (2, False))
        self.assertEqual(datetime.fromisoformat(told["reached_at"]).minute, 2, "the first of that hour")
        await self.sql("DELETE FROM site_customer_codes WHERE tenant_id = :t AND phone_e164 <> '+201012345601'", t=self.a)
        self.assertIsNone(await self.reached(self.a), "yesterday's is no longer news")

    async def test_without_a_sender_nothing_is_counted(self):
        gateway = Gateway(delivered=False)
        gateway.channel = "merchant_visible"
        for n in (1, 2, 3):
            await self.ask(self.a, n, gateway)
        self.assertEqual({via for _, via, _ in await self.codes(self.a)}, {"merchant_visible"})
        self.assertIsNone(await self.reached(self.a))

    async def test_a_send_that_fails_counts_and_stays_readable(self):
        gateway = Gateway(delivered=False)
        for n in (1, 2, 3):
            await self.ask(self.a, n, gateway)
        self.assertEqual(len(gateway.sent), 2)
        self.assertEqual(await self.codes(self.a), [("01", "merchant_visible", True), ("02", "merchant_visible", True),
                                                    ("03", "over_ceiling", True)])


if __name__ == '__main__':
    unittest.main()
