"""An email address never reaches the server's log in full.

The mail sender logged the recipient on every send and every failure. Failures are errors, so
production prints them, and an SMTP refusal repeats the address in its own text. The staff address an
admin's sign-in codes go to (E1-12) is meant to be known to that admin only, and an owner's address
resets their password.
"""
import smtplib
import unittest
from unittest.mock import patch

from app.core.config import settings
from app.platform.notifications import service

ADDRESS = "Someone.Private@example.com"
MASKED = "S**************@example.com"


class MailLogTest(unittest.IsolatedAsyncioTestCase):
    async def _send(self, outcome, **providers) -> tuple[dict, str]:
        """send_email with the transport replaced; its answer and everything it logged."""
        def transport(*_args, **_kw):
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        with patch.object(settings, "EMAIL_SMTP_HOST", providers.get("smtp", "")), \
             patch.object(service, "RESEND_API_KEY", providers.get("resend", "")), \
             patch.object(service, "SENDGRID_API_KEY", providers.get("sendgrid", "")), \
             patch.object(service, "_smtp_send", transport), \
             patch("urllib.request.urlopen", transport), \
             self.assertLogs("mizan.email", level="DEBUG") as logs:
            answer = await service.send_email(ADDRESS, "Your code", "<p>123456</p>", text="123456")
        return answer, "\n".join(logs.output)

    def _hidden(self, text: str) -> None:
        self.assertNotIn(ADDRESS.lower(), text.lower())
        self.assertNotIn("someone.private", text.lower())

    async def test_a_refused_smtp_send(self):
        refused = smtplib.SMTPRecipientsRefused({ADDRESS: (550, f"5.1.1 <{ADDRESS.lower()}> unknown".encode())})
        answer, log = await self._send(refused, smtp="smtp.example")
        self.assertFalse(answer["ok"])
        self._hidden(log)
        self._hidden(answer["error"])  # callers log it too (owner_mail.send_once)
        self.assertIn(MASKED, log)
        self.assertIn("550", log)  # the reason stays readable

    async def test_a_failure_of_the_other_providers(self):
        for provider in ("resend", "sendgrid"):
            answer, log = await self._send(ValueError(f"cannot mail {ADDRESS}"), **{provider: "key"})
            self.assertFalse(answer["ok"])
            self._hidden(log)
            self._hidden(answer["error"])

    async def test_a_sent_email_and_a_simulated_one(self):
        for providers in ({"smtp": "smtp.example"}, {}):
            answer, log = await self._send("<id@example>", **providers)
            self.assertTrue(answer["ok"])
            self._hidden(log)
            self.assertIn(MASKED, log)


class SourceTest(unittest.TestCase):
    def test_no_log_line_takes_a_whole_address(self):
        """`logger.x(..., owner.email, ...)` and `to_email` go through mask()."""
        import ast
        from pathlib import Path

        repo = Path(__file__).resolve().parents[4]
        found = []
        for root in ("system/core/backend/app", "system/erp/backend", "website/backend", "owner/backend", "admin/backend"):
            for path in (repo / root).rglob("*.py"):
                if "tests" in path.parts:
                    continue
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                            and isinstance(node.func.value, ast.Name) and node.func.value.id in ("logger", "log"):
                        for arg in node.args:
                            name = arg.attr if isinstance(arg, ast.Attribute) else getattr(arg, "id", "")
                            if name in ("email", "to_email", "address", "new_email", "old_email"):
                                found.append(f"{path.relative_to(repo)}:{node.lineno} {name}")
        self.assertEqual(found, [], "log mask(address) (app/platform/auth/services/owner_mail.py)")
