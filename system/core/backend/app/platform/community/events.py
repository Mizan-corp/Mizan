"""Webhooks for community modules (ADR-007 D4).

`publish(db, event, data)` is called inside the transaction that made the change: it records a
delivery for every installed module subscribed to the event (and allowed it), so a change and its
event commit together and nothing is lost. `deliver_soon()` then tries them right away in a task
of its own; anything that fails is retried with backoff for about a day by the hourly scheduler
(`deliver_due`, .github/workflows/jobs.yml) and, on site, by the server.

A delivery is a POST of
  {"id", "event", "created_at", "workspace": {"id"}, "module", "data": {...}}
with headers Mizan-Event, Mizan-Delivery, Mizan-Timestamp and
  Mizan-Signature: sha256=<hex HMAC-SHA256 of "<timestamp>.<body>" with the webhook secret>.
Receivers should reject timestamps older than five minutes.

The address is the module's, so it is treated as hostile (SSRF). Its name is resolved once; every
address must be public (`public_ip`: no loopback, private, link-local, shared, metadata or
multicast address, also not hidden in an IPv4-mapped, NAT64, 6to4 or Teredo IPv6 address), and the
POST goes to one of exactly those addresses, with TLS and the Host header still for the name.
Redirects are not followed: a 3xx is a failed attempt. There is no egress proxy yet; the checks
above are the boundary.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import http.client
import ipaddress
import json
import logging
import socket
import ssl
import time
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.community.models import WebhookDelivery

logger = logging.getLogger("mizan.community.webhooks")
BACKOFF = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2),
           timedelta(hours=6), timedelta(hours=12)]  # then it's given up (about a day in all)
TIMEOUT = 5


def _subscribed(module, event: str) -> bool:
    hooks = module.manifest.get("webhooks") or {}
    if event not in (hooks.get("events") or []) or not hooks.get("url"):
        return False
    return event.startswith("record.") or f"events:{event}" in (module.scopes or [])


async def publish(db: AsyncSession, event: str, data: dict, only_module: str | None = None) -> list[uuid.UUID]:
    """Record the event for subscribed modules (in the caller's transaction)."""
    from app.platform.community.service import installed
    from app.platform.tenancy.context import current_tenant_id

    try:
        modules = await installed(db)
    except Exception:  # never let a webhook problem break the change itself
        logger.exception("Couldn't look up community modules for %s", event)
        return []
    ids = []
    for m in modules:
        if (only_module and m.module_id != only_module) or not _subscribed(m, event):
            continue
        delivery_id = uuid.uuid4()
        payload = {"id": str(delivery_id), "event": event, "created_at": datetime.now(UTC).isoformat(),
                   "workspace": {"id": str(current_tenant_id.get())}, "module": m.module_id, "data": data}
        db.add(WebhookDelivery(id=delivery_id, module_id=m.module_id, event=event,
                               payload=json.loads(json.dumps(payload, default=str))))
        ids.append(delivery_id)
    return ids


def deliver_soon(ids: list[uuid.UUID]) -> None:
    """Try these deliveries now, after the caller's commit, without holding up its response."""
    if not ids:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return

    async def later():
        await asyncio.sleep(0.2)
        try:
            await deliver_due(ids=ids)
        except Exception:
            logger.exception("Webhook delivery failed")

    loop.create_task(later())


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


UNSAFE = "Webhook address must be HTTPS on a public host"
# Addresses inside these IPv6 prefixes carry an IPv4 address in their last 32 bits (NAT64, and the
# old IPv4-compatible form, which also holds :: and ::1); they are judged by that IPv4 address.
_EMBEDS_IPV4 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("::/96"))
# Cloud metadata endpoints that are not in a private range (Azure's wire server). The others
# (169.254.169.254, fd00:ec2::254, 100.100.100.200) are link-local, private or shared space.
_METADATA = frozenset({ipaddress.ip_address("168.63.129.16")})


class UnsafeAddress(Exception):
    """The webhook address is not HTTPS, does not resolve, or resolves to a non-public address."""


def public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Globally routable unicast, and nothing private hidden inside an IPv6 address."""
    if ip.version == 6:
        if ip.ipv4_mapped is not None:
            return public_ip(ip.ipv4_mapped)
        if ip.sixtofour is not None or ip.teredo is not None:
            return False
        for net in _EMBEDS_IPV4:
            if ip in net:
                return public_ip(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    return ip.is_global and not ip.is_multicast and ip not in _METADATA


def resolve_public(url: str) -> tuple[str, int, str, list[str]]:
    """(host, port, path, addresses) for an HTTPS URL, resolved once.

    Every address the name resolves to must be public, and these are the only addresses the
    delivery may connect to: resolving again when connecting would let the name point somewhere
    else in between (DNS rebinding)."""
    try:
        parts = urlsplit(url)
        port = parts.port or 443
    except ValueError:
        raise UnsafeAddress(UNSAFE) from None
    if parts.scheme != "https" or not parts.hostname:
        raise UnsafeAddress(UNSAFE)
    try:
        infos = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError):
        raise UnsafeAddress(UNSAFE) from None
    addresses = list(dict.fromkeys(info[4][0] for info in infos))
    if not addresses or not all(public_ip(ipaddress.ip_address(a.split("%")[0])) for a in addresses):
        raise UnsafeAddress(UNSAFE)
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return parts.hostname, port, path, addresses


def safe_url(url: str) -> bool:
    """HTTPS to a public address only (no localhost, private, link-local or metadata addresses)."""
    try:
        resolve_public(url)
    except UnsafeAddress:
        return False
    return True


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS to one already-validated address. The certificate is still checked against the URL's
    host name (SNI and hostname check), and the Host header carries that name."""

    def __init__(self, host: str, address: str, port: int):
        super().__init__(host, port, timeout=TIMEOUT, context=ssl.create_default_context())
        self._address = address

    def connect(self):
        sock = socket.create_connection((self._address, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def _post(url: str, body: bytes, headers: dict) -> int:
    """POST to the webhook and return the status. Redirects are not followed: a 3xx is the answer."""
    host, port, path, addresses = resolve_public(url)
    failure: Exception = UnsafeAddress(UNSAFE)
    for address in addresses:  # the next validated address only if this one cannot be reached
        conn = _PinnedHTTPSConnection(host, address, port)
        try:
            conn.connect()
        except OSError as e:
            conn.close()
            failure = e
            continue
        try:
            conn.request("POST", path, body=body, headers=headers)
            return conn.getresponse().status
        finally:
            conn.close()
    raise failure


async def deliver_due(ids: list[uuid.UUID] | None = None, limit: int = 100) -> dict:
    """Send pending deliveries that are due (or the given ones), across workspaces."""
    from app.db.base import AsyncSessionLocal
    from app.platform.community.models import CommunityModule

    sent = failed = 0
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        stmt = select(WebhookDelivery).where(WebhookDelivery.status == "pending")
        stmt = stmt.where(WebhookDelivery.id.in_(ids)) if ids else stmt.where(WebhookDelivery.next_attempt_at <= func.now())
        rows = list((await db.execute(stmt.order_by(WebhookDelivery.created_at).limit(limit))).scalars())
        for d in rows:
            m = await db.scalar(select(CommunityModule).where(CommunityModule.tenant_id == d.tenant_id,
                                                              CommunityModule.module_id == d.module_id))
            url = ((m.manifest.get("webhooks") or {}).get("url") if m else None) or ""
            d.attempts += 1
            if m is None or m.status != "active" or not m.webhook_secret:
                d.status, d.last_error = "failed", "The module was removed or has no webhook secret"
                failed += 1
                continue
            body = json.dumps(d.payload, ensure_ascii=False).encode()
            ts = str(int(time.time()))
            headers = {"Content-Type": "application/json", "User-Agent": "Mizan-Webhooks/1",
                       "Mizan-Event": d.event, "Mizan-Delivery": str(d.id), "Mizan-Timestamp": ts,
                       "Mizan-Signature": sign(m.webhook_secret, ts, body)}
            code, error = None, None
            try:
                code = await asyncio.to_thread(_post, url, body, headers)
            except UnsafeAddress as e:
                error = str(e)
            except (OSError, http.client.HTTPException) as e:
                error = str(e)[:300] or type(e).__name__
            if code is not None and 300 <= code < 400:
                error = "Redirects are not followed: the webhook address must answer itself"
            d.last_status_code, d.last_error = code, error
            if code is not None and 200 <= code < 300:
                d.status, d.delivered_at = "delivered", datetime.now(UTC)
                sent += 1
            elif d.attempts > len(BACKOFF):
                d.status = "failed"
                failed += 1
            else:
                d.next_attempt_at = datetime.now(UTC) + BACKOFF[d.attempts - 1]
        await db.commit()
    return {"message": f"Webhooks: {sent} delivered, {failed} given up, {len(rows) - sent - failed} to retry",
            "items_processed": len(rows)}
