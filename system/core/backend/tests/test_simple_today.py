"""«النهارده في موقعك» (ADR-017 A1): the pure rules, with no database.

The WhatsApp number a tap opens, the one-tap next step of a website order, and the "last visit"
marker's reading.
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class TodayRules(unittest.TestCase):
    def test_whatsapp_number(self):
        from app.platform.site.simple.today import wa_digits
        self.assertEqual(wa_digits('01012345678'), '201012345678')
        self.assertEqual(wa_digits('+20 101 234 5678'), '201012345678')
        self.assertEqual(wa_digits('00201012345678'), '201012345678')
        # A visitor typing Arabic-Indic digits reaches the same chat.
        self.assertEqual(wa_digits('٠١٠١٢٣٤٥٦٧٨'), '201012345678')
        self.assertEqual(wa_digits('966501234567'), '966501234567')
        for bad in (None, '', '123', 'بدون رقم', '1' * 16):
            self.assertIsNone(wa_digits(bad), bad)

    def test_next_order_step(self):
        from app.platform.site.simple.today import next_order_step
        self.assertEqual(next_order_step('pending', 'delivery'), 'confirmed')
        self.assertEqual(next_order_step('confirmed', 'delivery'), 'preparing')
        self.assertEqual(next_order_step('preparing', 'delivery'), 'out_for_delivery')
        self.assertEqual(next_order_step('out_for_delivery', 'delivery'), 'completed')
        # Picked up at the shop: ready means handed over.
        self.assertEqual(next_order_step('preparing', 'pickup'), 'completed')
        self.assertIsNone(next_order_step('completed', 'delivery'))
        self.assertIsNone(next_order_step('cancelled', 'delivery'))

    def test_every_next_step_is_a_move_the_orders_endpoint_takes(self):
        from app.framework.stages import check_move, declared
        from app.platform.site.simple.today import next_order_step
        stages = [{**st, "hidden": False} for st in declared('website_order', None)]
        for st in stages:
            for delivery in ('delivery', 'pickup'):
                nxt = next_order_step(st['id'], delivery, stages)
                if nxt is not None:
                    self.assertEqual(check_move(stages, st['id'], nxt), 'forward', (st['id'], nxt))

    def test_the_next_step_skips_a_stage_the_shop_hid(self):
        from app.framework.stages import declared
        from app.platform.site.simple.today import next_order_step
        stages = [{**st, "hidden": st['id'] == 'preparing'} for st in declared('website_order', None)]
        self.assertEqual(next_order_step('confirmed', 'delivery', stages), 'out_for_delivery')
        self.assertEqual(next_order_step('confirmed', 'pickup', stages), 'completed')

    def test_the_customers_language_is_the_one_they_wrote_in(self):
        from app.platform.site.simple.today import customer_lang
        self.assertEqual(customer_lang('منى علي', 'مدينة نصر', None), 'ar')
        self.assertEqual(customer_lang('Mizan test (ignore this order)', 'Test address, Suez'), 'en')
        # More Arabic letters than Latin ones: Arabic (a Latin name, an Arabic address).
        self.assertEqual(customer_lang('Ammar', 'شارع عباس العقاد، مدينة نصر'), 'ar')
        self.assertEqual(customer_lang('Ammar Mohamed', 'Nasr City, 10 Abbas St.', 'شكرا'), 'en')
        self.assertIsNone(customer_lang('', None, '0100 123 4567'))

    def test_seen_marker_reading(self):
        from app.platform.site.simple.today import _parse_seen
        at = _parse_seen('{"at": "2026-12-23T08:00:00+00:00"}')
        self.assertEqual(at.isoformat(), '2026-12-23T08:00:00+00:00')
        self.assertEqual(_parse_seen('{"at": "2026-12-23T08:00:00"}').utcoffset().total_seconds(), 0)
        for bad in (None, '', 'x', '{}', '{"at": 5}', '{"at": "yesterday"}'):
            self.assertIsNone(_parse_seen(bad), bad)

    def test_seen_key_fits_the_settings_key(self):
        import uuid
        from types import SimpleNamespace

        from app.platform.site.simple.today import _seen_key
        key = _seen_key(SimpleNamespace(id=uuid.uuid4()))
        self.assertLessEqual(len(key), 64)
        self.assertTrue(key.startswith('site.simple_today_seen.'))


if __name__ == '__main__':
    unittest.main()
