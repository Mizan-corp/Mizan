"""Signed passes (app/platform/site/passes.py): one shop, one purpose, until they run out."""
import os
import sys
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import passes  # noqa: E402

SHOP, OTHER = uuid.uuid4(), uuid.uuid4()


class PassTests(unittest.TestCase):
    def test_it_says_whose_it_is_and_what_it_is_about(self):
        for about in ('', 'https://allmizan.live', 'http://127.0.0.1:5411'):
            self.assertEqual(passes.Pass(SHOP, about), passes.read(passes.issue('preview', SHOP, 600, about), 'preview'))

    def test_nothing_else_opens(self):
        value = passes.issue('preview', SHOP, 600, 'https://allmizan.live')
        who, until, about, signature = value.split('.')
        other_about = passes.issue('preview', SHOP, 600, 'https://evil.example').split('.')[2]
        self.assertIsNone(passes.read(value, 'link'))
        for made_up in (value.replace(SHOP.hex, OTHER.hex), f'{who}.{int(until) + 9}.{about}.{signature}', f'{who}.{until}.{signature}',
                        f'{who}.{until}.{other_about}.{signature}', value + 'x', '', None):
            self.assertIsNone(passes.read(made_up, 'preview'), made_up)

    def test_it_runs_out(self):
        value = passes.issue('preview', SHOP, 600)
        with patch('app.platform.site.passes.time.time', return_value=time.time() + 601):
            self.assertIsNone(passes.read(value, 'preview'))


if __name__ == '__main__':
    unittest.main()
