"""The API trusts X-Forwarded-For only from its own proxies.

uvicorn ran with --forwarded-allow-ips "*", which trusts every peer and takes the left-most
X-Forwarded-For entry as the client. That entry is whatever the client sent, so every rate limit
keyed on the client's address could be reset with one header. The image now lists the private
networks the proxies (the edge, Traefik, the web slots, the tunnel connector) run on, and uvicorn
reads the header from the right, stopping at the first address outside them.

The behaviour through that list is tested in system/core/backend/tests/test_rate_limit_client_address.py;
these checks pin the image itself.
"""

from __future__ import annotations

import ipaddress
import re
from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[1] / "Dockerfile.api"


def _cmd_args(text: str) -> list[str]:
    return re.findall(r'"([^"]*)"', text[text.index("CMD ["):].split("]")[0])


def test_the_api_does_not_trust_every_peer():
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert "--forwarded-allow-ips" not in _cmd_args(text), "the trusted proxies are FORWARDED_ALLOW_IPS"
    assert "--proxy-headers" in _cmd_args(text), "X-Forwarded-Proto still has to reach the apps"


def test_the_trusted_proxies_are_private_networks_only():
    text = DOCKERFILE.read_text(encoding="utf-8")
    match = re.search(r"^ENV FORWARDED_ALLOW_IPS=(\S+)$", text, re.M)
    assert match, "Dockerfile.api sets no FORWARDED_ALLOW_IPS"
    entries = match.group(1).split(",")
    assert "*" not in entries
    for entry in entries:
        net = ipaddress.ip_network(entry)
        assert net.is_private, entry
    for public in ("162.158.90.12", "203.0.113.50", "8.8.8.8", "2606:4700::1"):
        address = ipaddress.ip_address(public)
        assert not any(address in ipaddress.ip_network(entry) for entry in entries
                       if ipaddress.ip_network(entry).version == address.version), public
