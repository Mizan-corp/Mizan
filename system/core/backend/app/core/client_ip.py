"""The client's address, for rate limits and audit records: one answer for every API.

Production is Cloudflare -> Traefik -> the edge nginx -> uvicorn (deploy/server/README.md). uvicorn
reads X-Forwarded-For from the right and skips only the proxies it trusts (FORWARDED_ALLOW_IPS in
deploy/server/Dockerfile.api: the private networks the proxies run on), so `request.client.host` is
the first address outside them: the Cloudflare edge that connected, or whoever reached the origin
without Cloudflare. The left-most X-Forwarded-For entries are whatever the client wrote, so this
module never reads that header.

CF-Connecting-IP is the visitor only when the deployment says it is behind Cloudflare
(MIZAN_BEHIND_CLOUDFLARE) and that address is in Cloudflare's published ranges: Cloudflare sets the
header on every request it forwards, while anyone else can send any value. Otherwise the address is
the peer itself, which is also what local development and on-site installs get.
"""
import ipaddress
import os

from app.core.cloudflare_ranges import IPV4, IPV6

_CLOUDFLARE = tuple(ipaddress.ip_network(net) for net in (*IPV4, *IPV6))


def _address(value: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    if not value:
        return None
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError:
        return None
    if address.version == 6 and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def from_cloudflare(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return any(address in net for net in _CLOUDFLARE if net.version == address.version)


def client_ip(request) -> str:
    """The address a rate limit counts this request under (and an audit record stores)."""
    client = getattr(request, "client", None)
    peer = getattr(client, "host", None) if client else None
    address = _address(peer)
    if address is None:
        return peer or "unknown"
    if os.environ.get("MIZAN_BEHIND_CLOUDFLARE") and from_cloudflare(address):
        headers = getattr(request, "headers", None) or {}
        visitor = _address(headers.get("cf-connecting-ip"))
        if visitor is not None:
            return str(visitor)
    return str(address)
