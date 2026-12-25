"""Short-lived signed links (#43, #44): an HMAC-SHA256 token over a small JSON payload with an expiry,
for URLs that can't carry the session (an <img src>, a download link).

The key is derived from SECRET_KEY and the token's purpose (app/core/keys.py, `SIGNED_LINK` +
purpose), so a token made for one purpose is refused for another, and it never passes for a session
JWT (a different format and key).
The token only proves that the server issued this link recently: the route serving it still
checks that the user it names may read the resource now.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time


class InvalidToken(ValueError):
    pass


class ExpiredToken(InvalidToken):
    pass


def _key(purpose: str) -> bytes:
    from app.core import keys

    return keys.derive(keys.SIGNED_LINK + purpose)


def _keys(purpose: str) -> list[bytes]:
    """The key, and until keys.LEGACY_UNTIL the one links were signed with before (an HMAC of
    SECRET_KEY itself), so a link handed out just before the change still opens."""
    from app.core import keys

    legacy = keys.legacy()
    return [_key(purpose)] + ([hmac.new(legacy, f"mizan-signed:{purpose}".encode(), hashlib.sha256).digest()] if legacy else [])


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(purpose: str, data: dict, ttl_seconds: int, *, now: float | None = None) -> str:
    payload = _b64(json.dumps({**data, "exp": int((now or time.time()) + ttl_seconds)}, separators=(",", ":")).encode())
    mac = _b64(hmac.new(_key(purpose), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{mac}"


def verify(purpose: str, token: str, *, now: float | None = None) -> dict:
    """The payload, or InvalidToken (tampered, other purpose) / ExpiredToken."""
    try:
        payload, mac = token.split(".")
        if not any(hmac.compare_digest(mac, _b64(hmac.new(key, payload.encode(), hashlib.sha256).digest()))
                   for key in _keys(purpose)):
            raise InvalidToken("bad signature")
        data = json.loads(_unb64(payload))
    except InvalidToken:
        raise
    except (ValueError, TypeError) as e:
        raise InvalidToken("malformed") from e
    if not isinstance(data, dict) or not isinstance(data.get("exp"), int):
        raise InvalidToken("malformed")
    if data["exp"] < (now or time.time()):
        raise ExpiredToken("expired")
    return data
