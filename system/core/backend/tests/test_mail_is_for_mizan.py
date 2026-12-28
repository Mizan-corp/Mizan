"""Mizan's own mail carries only Mizan's service: owners' codes, receipts and reminders (the owner's
decision, 28 Dec 2026). A shop's traffic, to its customers or about its stock, never goes through it."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SOURCES = ("system/core/backend/app", "system/erp/backend", "website/backend/website_api", "owner/backend/owner_api", "admin/backend/admin_api")
SENDER = "system/core/backend/app/platform/notifications/service.py"
MAY_SEND = {"system/core/backend/app/platform/auth/services/owner_mail.py"}


def test_only_the_owners_mail_calls_the_mail_service():
    uses = set()
    for base in SOURCES:
        for path in (ROOT / base).rglob("*.py"):
            where = path.relative_to(ROOT).as_posix()
            if "/tests/" not in where and where != SENDER and re.search(r"\bsend_email\b|\bsmtplib\b", path.read_text(encoding="utf-8")):
                uses.add(where)
    assert uses == MAY_SEND, "a shop's traffic must not use Mizan's mail"
