"""Code delivery for storefront sign-in: one interface, three senders.

docs/storefront-accounts-design.md D5. Nothing outside this module knows how a
one-time code travels, so switching the channel is a small change here and one
setting, never a change to the visitor endpoints.

- *whatsapp* - the v1 sender, posting to the self-hosted OpenWA gateway
  (github.com/rmyndharis/OpenWA, MIT) on homie. It is disabled until
  OTP_SENDER=whatsapp and all three OPENWA_* values are set: nothing that needs a
  real number is enabled before the owner supplies a dedicated one.
- *merchant_visible* - the development and degradation fallback, and the
  default: nothing is delivered, the code stays in site_customer_codes.code_plain
  and the Website tab's panel shows it for the merchant to read out.
- *provider SMS* - a documented escape hatch only. It is not implemented: it
  needs a provider account, credentials, a per-message cost the owner accepts and
  his approval for that spend.

The gateway is an unofficial WhatsApp client. Its own project says the risk of a
restriction is never zero and that a first message to a stranger is the risky
class, so a send never claims delivery: 201 means the gateway accepted the
message, not that the visitor received it, and the fallback stays available.
A sender that is down never fails a visitor's request and never retries in a
loop - it reports the fallback and the code request still answers the same
uniform redirect.

The gateway does record delivered and read acks on its own message rows, so
anything that wants proof should poll the message status by id, never treat 201
as an arrival.

A transient failure - a timeout, a 429 or a 5xx - gets exactly one retry, then
the merchant-visible fallback. A refusal (any other 4xx, or a session that is not
ready) is not retried: repeating it cannot help and would only add load. A sender
that is down never fails a visitor's request and never retries in a loop, and the
code request still answers the same uniform redirect.

Sending to the linked number itself is not a case this code guards against: a
self-addressed message got no ack in testing, and a real visitor is always a
different number. That is a rule for tests and for anyone poking at the gateway,
not a runtime check.

Deferred on purpose: an email fallback. A storefront visitor has no address on
file (site_customers is keyed by phone, see D1/D2), so the only fallback that
exists today is the merchant-visible panel. Adding email means collecting an
address on the sign-in form and changing the uniform-answer rule, which is the
owner's call. See docs/storefront-otp-delivery.md.
"""
from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol

from app.core.config import settings as _settings

_TIMEOUT_SECONDS = 5.0

# One bounded retry on a transient failure, then the fallback. Nothing here
# loops: a gateway that is down must not become load.
_RETRY_DELAY_SECONDS = 0.5


def _is_transient(status: int | None) -> bool:
    """True when repeating the call could plausibly work: a transport failure
    (status None), a throttle, or a server error. A 4xx refusal is final."""
    if status is None:
        return True
    return status == 429 or 500 <= status <= 599

# The session states the gateway reports (POST /api/sessions, GET /api/sessions/:id).
# Anything other than "ready" is down for our purposes, including "unreachable",
# which is what a dead gateway or a wrong key looks like from here.
_READY = "ready"


@dataclass(frozen=True)
class Delivery:
    """What happened to one code. `delivered` is true only when a sender carried
    it; `reason` is for the merchant's log line and never for the visitor."""

    channel: str
    delivered: bool
    reason: str = ""


class CodeSender(Protocol):
    channel: str

    async def deliver(self, *, phone_e164: str, code: str, site_name: str) -> Delivery: ...


class MerchantVisibleSender:
    """The fallback: deliver nothing, leave the plaintext for the panel."""

    channel = "merchant_visible"

    async def deliver(self, *, phone_e164: str, code: str, site_name: str) -> Delivery:
        return Delivery(self.channel, False, "merchant-visible sender: the code stays in the panel")


def _request_json(
    method: str,
    url: str,
    payload: dict | None = None,
    headers: dict | None = None,
    timeout: float = _TIMEOUT_SECONDS,
) -> tuple[int, object]:
    """One small JSON request. urllib, not httpx: httpx is a dev dependency here
    and a sender must not add a runtime one for two calls."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            return response.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as exc:
        # An error answer is still an answer: the caller reads the status.
        return exc.code, None


class WhatsAppSender:
    """The OpenWA gateway client: health, then one send-text call."""

    channel = "whatsapp"

    def __init__(
        self,
        base_url: str,
        session_id: str,
        api_key: str,
        timeout: float = _TIMEOUT_SECONDS,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._session = session_id
        self._key = api_key
        self._timeout = timeout

    @property
    def cache_key(self) -> str:
        """Identifies this gateway + session, so a cached health answer never
        outlives a configuration change."""
        return f"{self._base}|{self._session}"

    @property
    def _headers(self) -> dict[str, str]:
        # The key travels in a header, never in a URL.
        return {"X-API-Key": self._key}

    async def session_state(self) -> str:
        """The gateway's own session status, or "unreachable"."""
        try:
            status, body = await asyncio.to_thread(
                _request_json,
                "GET",
                f"{self._base}/api/sessions/{self._session}",
                None,
                self._headers,
                self._timeout,
            )
        except Exception:  # noqa: BLE001 - a dead gateway must never reach the visitor
            return "unreachable"
        if status != 200 or not isinstance(body, dict):
            return "unreachable"
        state = body.get("status")
        return state if isinstance(state, str) and state else "unreachable"

    async def _send_once(self, chat_id: str, text: str) -> tuple[int | None, str]:
        """One send-text call. Returns (status, error name); status is None when
        the call never got an answer."""
        try:
            status, _ = await asyncio.to_thread(
                _request_json,
                "POST",
                f"{self._base}/api/sessions/{self._session}/messages/send-text",
                {"chatId": chat_id, "text": text},
                self._headers,
                self._timeout,
            )
            return status, ""
        except Exception as exc:  # noqa: BLE001 - a dead gateway must never reach the visitor
            return None, type(exc).__name__

    async def deliver(self, *, phone_e164: str, code: str, site_name: str) -> Delivery:
        state = await self.session_state()
        if state != _READY:
            return Delivery("merchant_visible", False, f"whatsapp session {state}")
        chat_id = phone_e164.lstrip("+") + "@c.us"
        text = f"كود الدخول على {site_name}: {code}\nصالح لمدة 5 دقايق."
        status, error = await self._send_once(chat_id, text)
        retried = False
        if _is_transient(status):
            retried = True
            await asyncio.sleep(_RETRY_DELAY_SECONDS)
            status, error = await self._send_once(chat_id, text)
        suffix = " after one retry" if retried else ""
        if status is None:
            return Delivery("merchant_visible", False,
                            f"whatsapp gateway unreachable ({error}){suffix}")
        if status not in (200, 201):
            return Delivery("merchant_visible", False, f"whatsapp gateway answered {status}{suffix}")
        # Accepted by the gateway, not confirmed delivered: see the module docstring.
        return Delivery("whatsapp", True, f"accepted by the gateway{suffix}")


def build_code_sender(settings=None) -> CodeSender:
    """The configured sender. Defaults to the merchant-visible fallback, and
    stays there unless the whatsapp channel is asked for *and* fully configured:
    a half-configured gateway is a misconfiguration, not a reason to fail a
    visitor's sign-in."""
    conf = settings if settings is not None else _settings
    if (conf.OTP_SENDER or "").strip().lower() != "whatsapp":
        return MerchantVisibleSender()
    if not (conf.OPENWA_BASE_URL and conf.OPENWA_SESSION_ID and conf.OPENWA_API_KEY):
        return MerchantVisibleSender()
    return WhatsAppSender(conf.OPENWA_BASE_URL, conf.OPENWA_SESSION_ID, conf.OPENWA_API_KEY)
