"""Signed passes: an address or a cookie that opens one thing of one shop, for a while, to whoever holds it.

`<shop>.<until>[.<about>].<signature>`: `about` is a word of the purpose's own (the editor's origin for a preview). A pass is
good for one purpose only, so a link can't stand in for the cookie it leaves."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import time
import uuid
from dataclasses import dataclass

_PASS = re.compile(r"([0-9a-f]{32})\.(\d{10})(?:\.([A-Za-z0-9_-]{1,340}))?\.([0-9a-f]{64})")


@dataclass(frozen=True)
class Pass:
    tenant_id: uuid.UUID
    about: str


def _signature(purpose: str, who: str, until: str, about: str) -> str:
    from app.core.config import settings

    said = f"site-pass|{purpose}|{who}|{until}|{about}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), said, hashlib.sha256).hexdigest()


def issue(purpose: str, tenant_id: uuid.UUID, seconds: int, about: str = "") -> str:
    who, until = uuid.UUID(str(tenant_id)).hex, str(int(time.time()) + seconds)
    word = base64.urlsafe_b64encode(about.encode()).decode().rstrip("=")
    return ".".join(p for p in (who, until, word, _signature(purpose, who, until, word)) if p)


def read(value: str | None, purpose: str) -> Pass | None:
    """What a pass opens, or None: made up, for something else, or run out."""
    match = _PASS.fullmatch(value or "")
    if match is None:
        return None
    who, until, word, signature = match.groups(default="")
    if not hmac.compare_digest(signature, _signature(purpose, who, until, word)) or int(until) <= time.time():
        return None
    return Pass(uuid.UUID(who), base64.urlsafe_b64decode(word + "=" * (-len(word) % 4)).decode())
