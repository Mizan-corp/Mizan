"""A refused checkout's draft is short-lived (sf7 trial), against a real, migrated Postgres.

The draft (name, phone, address, notes, delivery choice) is personal data
(app/platform/site/checkout_draft.py):

- it is shown once: reading it clears it;
- one older than 30 minutes is never shown, and reading it clears it all the same;
- the nightly job `idempotency_cleanup` clears every workspace's drafts older than 30 minutes and
  leaves a fresh one and the cart itself alone.

Placing the order clears it too: pinned in website/backend/tests/test_public_checkout.py.

Skipped unless MIZAN_SIMPLE_DB names a migrated database (`python manage.py db migrate`).
"""
import json
import os
import sys
import unittest
import uuid
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_simple_product_switches_pg import DB_URL  # noqa: E402

DRAFT = {"name": "منى", "phone": "+447911123456", "address": "شارع الجيش", "delivery": "pickup", "error": "phone"}


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class CheckoutDraftTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.models.registry import load_all_models
        from app.platform.tenancy.models import Tenant

        load_all_models()
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.tids = [uuid.uuid4(), uuid.uuid4()]
        async with self.sm() as s:
            for i, t in enumerate(self.tids):
                s.add(Tenant(id=t, name=f'Draft {i}', slug=f'draft-{i}-{t.hex[:8]}', active_modules=['website']))
            await s.commit()

    async def asyncTearDown(self):
        await self.sql("DELETE FROM site_carts WHERE tenant_id = ANY(:t)", t=self.tids)
        await self.sql("DELETE FROM tenants WHERE id = ANY(:t)", t=self.tids)
        await self.engine.dispose()

    async def sql(self, statement, **params):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            res = await conn.execute(text(statement), params)
            return res.all() if res.returns_rows else res

    async def cart(self, tid, draft=None, minutes_ago=0) -> str:
        h = uuid.uuid4().hex + uuid.uuid4().hex
        await self.sql("INSERT INTO site_carts (id, tenant_id, token_hash, items, status, checkout_draft, checkout_draft_at)"
                       " VALUES (gen_random_uuid(), :t, :h, '[{\"p\": \"x\", \"q\": 1}]', 'open', CAST(:d AS jsonb),"
                       " CASE WHEN :d IS NULL THEN NULL ELSE now() - make_interval(mins => :m) END)",
                       t=tid, h=h, d=None if draft is None else json.dumps(draft), m=minutes_ago)
        return h

    async def stored(self, h):
        return (await self.sql("SELECT checkout_draft, checkout_draft_at, items FROM site_carts WHERE token_hash = :h", h=h))[0]

    async def test_the_nightly_job_clears_old_drafts_in_every_workspace(self):
        from app.platform.automation_worker.runner import run_job

        a_old = await self.cart(self.tids[0], DRAFT, minutes_ago=45)
        b_old = await self.cart(self.tids[1], DRAFT, minutes_ago=24 * 60)
        fresh = await self.cart(self.tids[1], DRAFT, minutes_ago=5)
        none = await self.cart(self.tids[0])
        async with self.sm() as s:
            out = await run_job("idempotency_cleanup", s)
        self.assertIn("بيانات طلب مرفوض", str(out))
        for h in (a_old, b_old):
            draft, at, items = await self.stored(h)
            self.assertEqual((draft, at), (None, None))
            self.assertEqual(items, [{"p": "x", "q": 1}])        # the cart itself stays
        self.assertEqual((await self.stored(fresh))[0], DRAFT)
        self.assertEqual((await self.stored(none))[:2], (None, None))


if __name__ == '__main__':
    unittest.main()
