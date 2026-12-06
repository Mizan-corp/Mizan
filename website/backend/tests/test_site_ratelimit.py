"""Shared anonymous rate limiting (website_api/ratelimit.py), offline.

Pins: one atomic upsert per call that returns the count; the bucket is a hash with its
window length in front, never a raw address; the limit is hits <= limit; each caller
prunes only its own window class and at most every 30 seconds; a database failure
falls back to the in-memory counter and is logged once, then once on recovery.
"""
import logging
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from website_api import ratelimit as rl


class FakeSession:
    def __init__(self, counts):
        self.counts = counts
        self.calls = []
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        self.calls.append((sql, params))
        result = MagicMock()
        if sql.startswith('INSERT'):
            result.scalar_one.return_value = self.counts.pop(0)
        return result

    async def commit(self):
        self.committed = True


def opener(session):
    return lambda: session


class RateLimitTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        rl._last_prune.clear()
        rl._degraded = False

    async def test_allows_up_to_the_limit_and_refuses_after(self):
        for count, expected in ((1, True), (5, True), (6, False)):
            s = FakeSession([count])
            with patch.object(rl, '_open_session', opener(s)):
                self.assertIs(await rl.allow('k', 60, 5, lambda: self.fail('no fallback')), expected)
            self.assertTrue(s.committed)

    async def test_one_atomic_upsert_returns_the_count(self):
        s = FakeSession([1])
        with patch.object(rl, '_open_session', opener(s)):
            await rl.allow('1.2.3.4:host:site:home:n_req001', 60, 5, lambda: True)
        sql, params = s.calls[0]
        self.assertIn('ON CONFLICT (bucket, window_start) DO UPDATE SET hits = site_rate_hits.hits + 1', sql)
        self.assertIn('RETURNING hits', sql)
        self.assertEqual(params['w'] % 60, 0)

    async def test_the_bucket_is_a_hash_with_its_window_and_never_the_raw_key(self):
        s = FakeSession([1])
        with patch.object(rl, '_open_session', opener(s)):
            await rl.allow('203.0.113.10:host', 60, 5, lambda: True)
        bucket = s.calls[0][1]['b']
        self.assertTrue(bucket.startswith('60:'))
        self.assertNotIn('203.0.113.10', bucket)
        self.assertEqual(len(bucket), 3 + 64)
        self.assertLessEqual(len(bucket), 80)
        self.assertEqual(bucket, rl.bucket_for('203.0.113.10:host', 60))
        self.assertNotEqual(bucket, rl.bucket_for('203.0.113.10:host', 3600))

    async def test_prune_covers_only_its_own_window_class_and_is_throttled(self):
        s1, s2 = FakeSession([1]), FakeSession([1])
        with patch.object(rl, '_open_session', opener(s1)):
            await rl.allow('a', 60, 5, lambda: True)
        with patch.object(rl, '_open_session', opener(s2)):
            await rl.allow('b', 60, 5, lambda: True)
        deletes = [c for c in s1.calls if c[0].startswith('DELETE')]
        self.assertEqual(len(deletes), 1)
        self.assertIn('bucket LIKE :prefix', deletes[0][0])
        self.assertEqual(deletes[0][1]['prefix'], '60:%')
        window_start = s1.calls[0][1]['w']
        self.assertEqual(deletes[0][1]['cutoff'], window_start - 120)
        self.assertEqual([c for c in s2.calls if c[0].startswith('DELETE')], [])

    async def test_the_hour_class_prunes_with_its_own_prefix(self):
        s = FakeSession([1])
        with patch.object(rl, '_open_session', opener(s)):
            await rl.allow('tenant:x', 3600, 60, lambda: True)
        delete = next(c for c in s.calls if c[0].startswith('DELETE'))
        self.assertEqual(delete[1]['prefix'], '3600:%')

    async def test_the_day_class_is_allowed_and_keeps_two_days(self):
        s = FakeSession([1])
        with patch.object(rl, '_open_session', opener(s)):
            self.assertIs(await rl.allow('verify:host:site:+201000000000', 86400, 30,
                                         lambda: self.fail('no fallback')), True)
        delete = next(c for c in s.calls if c[0].startswith('DELETE'))
        self.assertEqual(delete[1]['prefix'], '86400:%')
        window_start = s.calls[0][1]['w']
        self.assertEqual(delete[1]['cutoff'], window_start - 2 * 86400)
        bucket = s.calls[0][1]['b']
        self.assertTrue(bucket.startswith('86400:'))
        self.assertNotIn('201000000000', bucket)

    async def test_windows_outside_one_second_to_one_day_are_refused(self):
        for bad in (0, -1, 86401):
            with self.assertRaises(ValueError):
                await rl.allow('k', bad, 5, lambda: True)

    async def test_a_database_failure_falls_back_and_logs_once_then_on_recovery(self):
        def boom():
            raise ConnectionRefusedError('db down')
        answers = iter([True, False, True])
        with self.assertLogs(rl.logger, level=logging.INFO) as logs:
            with patch.object(rl, '_open_session', boom):
                self.assertIs(await rl.allow('k', 60, 5, lambda: next(answers)), True)
                self.assertIs(await rl.allow('k', 60, 5, lambda: next(answers)), False)
                self.assertIs(await rl.allow('k', 60, 5, lambda: next(answers)), True)
            self.assertEqual(len(logs.records), 1)
            self.assertEqual(logs.records[0].levelno, logging.WARNING)
            s = FakeSession([1])
            with patch.object(rl, '_open_session', opener(s)):
                self.assertIs(await rl.allow('k', 60, 5, lambda: self.fail('db is back')), True)
            self.assertEqual([r.levelno for r in logs.records], [logging.WARNING, logging.INFO])

    async def test_the_log_line_carries_no_key_or_address(self):
        def boom():
            raise ConnectionRefusedError('db down 203.0.113.10')
        with self.assertLogs(rl.logger, level=logging.WARNING) as logs:
            with patch.object(rl, '_open_session', boom):
                await rl.allow('203.0.113.10:host', 60, 5, lambda: True)
        text = logs.records[0].getMessage()
        self.assertNotIn('203.0.113.10', text)


class MigrationTests(unittest.TestCase):
    def test_table_is_platform_level_with_the_composite_key_and_no_tenant(self):
        from app.db.migrations import MIGRATIONS
        sql = next(s for n, s in MIGRATIONS if n == 'v138_site_rate_hits').lower()
        self.assertIn('create table if not exists site_rate_hits', sql)
        self.assertIn('primary key (bucket, window_start)', sql)
        self.assertNotIn('tenant_id', sql.replace('no tenant column', ''))
        self.assertIn('create index if not exists ix_site_rate_hits_window', sql)
        self.assertIn('grant select, insert, update, delete on site_rate_hits to mizan_app', sql)


if __name__ == '__main__':
    unittest.main()
