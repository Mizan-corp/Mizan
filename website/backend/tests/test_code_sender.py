"""The storefront code sender (app/platform/site/code_sender.py), offline.

Pins: the configured sender stays merchant-visible unless OTP_SENDER=whatsapp and all
three OPENWA_* values are set; the gateway call carries the key in a header and never in
the URL; the chat id is the visitor's own number, never the linked one; one bounded
retry on a transient failure (timeout, 429, 5xx) and none on a refusal; every failure
returns the merchant-visible fallback so the visitor still gets a code; the OTP text
carries only the code.
"""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.platform.site import code_sender as cs

SESSION = "5ecb7824-5a2c-4e4c-ab92-44205032c6a4"
VISITOR = "+201012345678"
LINKED = "201067790350"   # the gateway's own number: never a test destination


class FakeSettings:
    def __init__(self, sender="merchant_visible", base="", session="", key=""):
        self.OTP_SENDER = sender
        self.OPENWA_BASE_URL = base
        self.OPENWA_SESSION_ID = session
        self.OPENWA_API_KEY = key


def whatsapp_sender():
    return cs.WhatsAppSender("http://openwa-otp:2785", SESSION, "k-123", timeout=1.0)


def posts(calls):
    return [c for c in calls if c[0][0] == "POST"]


class BuilderTests(unittest.TestCase):
    def test_the_default_sender_delivers_nothing(self):
        sender = cs.build_code_sender(FakeSettings())
        self.assertIsInstance(sender, cs.MerchantVisibleSender)
        self.assertEqual(sender.channel, "merchant_visible")

    def test_an_unknown_flag_value_stays_off(self):
        sender = cs.build_code_sender(FakeSettings(sender="whatsapp_typo", base="http://gw",
                                                   session=SESSION, key="k"))
        self.assertIsInstance(sender, cs.MerchantVisibleSender)

    def test_a_half_configured_gateway_stays_off(self):
        for missing in ("base", "session", "key"):
            kw = {"sender": "whatsapp", "base": "http://gw", "session": SESSION, "key": "k"}
            kw[missing] = ""
            self.assertIsInstance(cs.build_code_sender(FakeSettings(**kw)),
                                  cs.MerchantVisibleSender, missing)

    def test_a_fully_configured_gateway_is_used(self):
        sender = cs.build_code_sender(FakeSettings(sender="whatsapp", base="http://gw",
                                                   session=SESSION, key="k"))
        self.assertIsInstance(sender, cs.WhatsAppSender)
        self.assertEqual(sender.channel, "whatsapp")


class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.saved_delay = cs._RETRY_DELAY_SECONDS
        cs._RETRY_DELAY_SECONDS = 0
        self.addCleanup(setattr, cs, "_RETRY_DELAY_SECONDS", self.saved_delay)
        ready = patch.object(cs.WhatsAppSender, "session_state", AsyncMock(return_value="ready"))
        ready.start()
        self.addCleanup(ready.stop)

    async def _deliver(self, answers):
        fake = MagicMock(side_effect=answers)
        with patch.object(cs, "_request_json", fake):
            out = await whatsapp_sender().deliver(phone_e164=VISITOR, code="123456",
                                                  site_name="sites.example")
        return out, fake

    async def test_a_201_is_recorded_as_sent_by_whatsapp(self):
        out, fake = await self._deliver([(201, {"messageId": "x", "timestamp": 1})])
        self.assertEqual((out.channel, out.delivered), ("whatsapp", True))
        self.assertEqual(len(posts(fake.call_args_list)), 1)

    async def test_a_200_is_accepted_too(self):
        out, _ = await self._deliver([(200, {})])
        self.assertTrue(out.delivered)

    async def test_the_key_travels_in_a_header_and_never_in_the_url(self):
        _, fake = await self._deliver([(201, {})])
        method, url, payload, headers, timeout = posts(fake.call_args_list)[0][0]
        self.assertEqual(method, "POST")
        self.assertEqual(url, f"http://openwa-otp:2785/api/sessions/{SESSION}/messages/send-text")
        self.assertNotIn("k-123", url)
        self.assertEqual(headers["X-API-Key"], "k-123")
        self.assertEqual(payload["chatId"], "201012345678@c.us")
        self.assertNotIn(LINKED, str(payload))

    async def test_the_text_is_short_and_carries_only_the_code(self):
        _, fake = await self._deliver([(201, {})])
        text = posts(fake.call_args_list)[0][0][2]["text"]
        self.assertIn("123456", text)
        self.assertLess(len(text), 120)
        self.assertNotIn("201012345678", text)

    async def test_a_transient_failure_is_retried_once_then_falls_back(self):
        out, fake = await self._deliver([(503, None), (503, None)])
        self.assertEqual((out.channel, out.delivered), ("merchant_visible", False))
        self.assertIn("503", out.reason)
        self.assertEqual(len(posts(fake.call_args_list)), 2)

    async def test_a_throttle_is_retried_once_then_falls_back(self):
        out, fake = await self._deliver([(429, None), (429, None)])
        self.assertFalse(out.delivered)
        self.assertEqual(len(posts(fake.call_args_list)), 2)

    async def test_a_timeout_is_retried_once_then_falls_back(self):
        out, fake = await self._deliver([TimeoutError("slow"), TimeoutError("slow")])
        self.assertFalse(out.delivered)
        self.assertIn("TimeoutError", out.reason)
        self.assertEqual(len(posts(fake.call_args_list)), 2)

    async def test_a_refusal_is_not_retried(self):
        out, fake = await self._deliver([(401, None)])
        self.assertFalse(out.delivered)
        self.assertIn("401", out.reason)
        self.assertEqual(len(posts(fake.call_args_list)), 1)

    async def test_a_success_after_one_retry_is_delivered(self):
        out, fake = await self._deliver([(500, None), (201, {"messageId": "x"})])
        self.assertTrue(out.delivered)
        self.assertEqual(out.channel, "whatsapp")
        self.assertEqual(len(posts(fake.call_args_list)), 2)

    async def test_a_session_that_is_not_ready_sends_nothing(self):
        with patch.object(cs.WhatsAppSender, "session_state", AsyncMock(return_value="unreachable")):
            fake = MagicMock()
            with patch.object(cs, "_request_json", fake):
                out = await whatsapp_sender().deliver(phone_e164=VISITOR, code="123456",
                                                      site_name="sites.example")
        self.assertEqual((out.channel, out.delivered), ("merchant_visible", False))
        self.assertIn("unreachable", out.reason)
        self.assertEqual(posts(fake.call_args_list), [])


class SessionStateTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_dead_gateway_reads_as_unreachable(self):
        with patch.object(cs, "_request_json", MagicMock(side_effect=OSError("refused"))):
            self.assertEqual(await whatsapp_sender().session_state(), "unreachable")

    async def test_a_non_200_reads_as_unreachable(self):
        with patch.object(cs, "_request_json", MagicMock(return_value=(401, None))):
            self.assertEqual(await whatsapp_sender().session_state(), "unreachable")

    async def test_the_gateway_state_is_reported_as_it_is(self):
        with patch.object(cs, "_request_json", MagicMock(return_value=(200, {"status": "ready"}))):
            self.assertEqual(await whatsapp_sender().session_state(), "ready")


class MerchantVisibleTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_fallback_never_claims_delivery(self):
        out = await cs.MerchantVisibleSender().deliver(phone_e164=VISITOR, code="123456",
                                                       site_name="sites.example")
        self.assertEqual((out.channel, out.delivered), ("merchant_visible", False))
        self.assertTrue(out.reason)


if __name__ == '__main__':
    unittest.main()
