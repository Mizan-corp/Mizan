"""Offline tests for storefront code delivery (app/platform/site/code_sender.py):
the default is the merchant-visible fallback, a half-configured gateway stays on
the fallback, and the WhatsApp sender never claims delivery it cannot prove -
a down session, a dead gateway or an error answer all fall back."""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import code_sender

PHONE = "+201012345678"
CODE = "123456"
SITE = "sites.example"


def conf(**over):
    base = dict(
        OTP_SENDER="merchant_visible",
        OPENWA_BASE_URL="http://127.0.0.1:2785",
        OPENWA_SESSION_ID="otp",
        OPENWA_API_KEY="k",
    )
    base.update(over)
    return SimpleNamespace(**base)


class FactoryTests(unittest.TestCase):
    def test_default_is_the_merchant_visible_fallback(self):
        sender = code_sender.build_code_sender(conf())
        self.assertIsInstance(sender, code_sender.MerchantVisibleSender)
        self.assertEqual(sender.channel, "merchant_visible")

    def test_a_half_configured_gateway_stays_on_the_fallback(self):
        for missing in ("OPENWA_BASE_URL", "OPENWA_SESSION_ID", "OPENWA_API_KEY"):
            sender = code_sender.build_code_sender(conf(OTP_SENDER="whatsapp", **{missing: ""}))
            self.assertIsInstance(sender, code_sender.MerchantVisibleSender, missing)

    def test_a_configured_whatsapp_channel_builds_the_gateway_client(self):
        sender = code_sender.build_code_sender(conf(OTP_SENDER="whatsapp"))
        self.assertIsInstance(sender, code_sender.WhatsAppSender)
        self.assertEqual(sender.channel, "whatsapp")


class MerchantVisibleTests(unittest.IsolatedAsyncioTestCase):
    async def test_it_delivers_nothing_and_says_so(self):
        out = await code_sender.MerchantVisibleSender().deliver(
            phone_e164=PHONE, code=CODE, site_name=SITE)
        self.assertFalse(out.delivered)
        self.assertEqual(out.channel, "merchant_visible")
        self.assertTrue(out.reason)


class WhatsAppSenderTests(unittest.IsolatedAsyncioTestCase):
    def sender(self):
        return code_sender.WhatsAppSender("http://127.0.0.1:2785/", "otp", "secret-key")

    async def test_a_session_that_is_not_ready_falls_back_without_sending(self):
        calls = []

        def fake(method, url, payload=None, headers=None, timeout=None):
            calls.append((method, url, payload, headers))
            return 200, {"status": "qr_ready"}

        with patch.object(code_sender, "_request_json", fake):
            out = await self.sender().deliver(phone_e164=PHONE, code=CODE, site_name=SITE)
        self.assertFalse(out.delivered)
        self.assertEqual(out.channel, "merchant_visible")
        self.assertIn("qr_ready", out.reason)
        self.assertEqual(len(calls), 1)  # the health read only
        self.assertEqual(calls[0][1], "http://127.0.0.1:2785/api/sessions/otp")
        self.assertEqual(calls[0][3]["X-API-Key"], "secret-key")

    async def test_a_ready_session_sends_the_code_in_a_header_authenticated_call(self):
        calls = []

        def fake(method, url, payload=None, headers=None, timeout=None):
            calls.append((method, url, payload, headers))
            if method == "GET":
                return 200, {"status": "ready"}
            return 201, {"ok": True}

        with patch.object(code_sender, "_request_json", fake):
            out = await self.sender().deliver(phone_e164=PHONE, code=CODE, site_name=SITE)
        self.assertTrue(out.delivered)
        self.assertEqual(out.channel, "whatsapp")
        send = calls[-1]
        self.assertEqual(send[1], "http://127.0.0.1:2785/api/sessions/otp/messages/send-text")
        self.assertEqual(send[2]["chatId"], "201012345678@c.us")
        self.assertIn(CODE, send[2]["text"])
        self.assertIn(SITE, send[2]["text"])
        self.assertNotIn("secret-key", send[1])  # the key never rides in a URL
        self.assertEqual(send[3]["X-API-Key"], "secret-key")

    async def test_an_error_answer_falls_back(self):
        def fake(method, url, payload=None, headers=None, timeout=None):
            return (200, {"status": "ready"}) if method == "GET" else (500, None)

        with patch.object(code_sender, "_request_json", fake):
            out = await self.sender().deliver(phone_e164=PHONE, code=CODE, site_name=SITE)
        self.assertFalse(out.delivered)
        self.assertIn("500", out.reason)

    async def test_a_dead_gateway_falls_back_instead_of_raising(self):
        def boom(*a, **k):
            raise OSError("connection refused")

        with patch.object(code_sender, "_request_json", boom):
            state = await self.sender().session_state()
            out = await self.sender().deliver(phone_e164=PHONE, code=CODE, site_name=SITE)
        self.assertEqual(state, "unreachable")
        self.assertFalse(out.delivered)
        self.assertIn("unreachable", out.reason)

    async def test_a_non_json_or_unexpected_status_is_unreachable(self):
        with patch.object(code_sender, "_request_json", lambda *a, **k: (401, None)):
            self.assertEqual(await self.sender().session_state(), "unreachable")


if __name__ == "__main__":
    unittest.main()
