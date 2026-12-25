"""A client cannot choose the address its rate limits count under (SYSTEM-REVIEW R12).

The public path is Cloudflare -> Traefik -> the edge nginx -> uvicorn (deploy/server/README.md);
a shop host adds the web slot's nginx, which proxies back through the edge. Each proxy appends its
peer to X-Forwarded-For, so the right-hand entries are written by our own proxies and the left-hand
ones by whoever sent the request. uvicorn ran with --forwarded-allow-ips "*", which makes the
left-most entry the client: one forged header per request was a fresh allowance on every limiter.

These tests build uvicorn exactly as deploy/server/Dockerfile.api starts it and send it what each
hop really delivers, then check the address the app sees and the key the limiters use.
"""
import asyncio
import os
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import uvicorn
from starlette.requests import Request

from app.core.ratelimit import RateLimiter

REPO = Path(__file__).resolve().parents[4]
DOCKERFILE = REPO / "deploy" / "server" / "Dockerfile.api"

EDGE = "172.18.0.5"               # the edge nginx: uvicorn's TCP peer on mizan_default
TRAEFIK = "172.18.0.3"            # stack-traefik-1, attached to mizan_default
WEB = "172.18.0.9"                # a web slot (shop hosts proxy back to api:8000, the edge)
TUNNEL = "172.18.0.7"             # the cloudflared connector (the unused fallback path)
CLOUDFLARE_EDGE = "162.158.90.12"
VISITOR = "203.0.113.50"
FORGED = "6.6.6.6"
BEHIND = {"MIZAN_BEHIND_CLOUDFLARE": "1"}


def image_uvicorn_options() -> tuple[bool, str]:
    """(proxy_headers, forwarded_allow_ips) as the image's CMD and ENV give them to uvicorn."""
    text = DOCKERFILE.read_text(encoding="utf-8")
    args = re.findall(r'"([^"]*)"', text[text.index("CMD ["):].split("]")[0])
    proxy_headers = "--proxy-headers" in args and "--no-proxy-headers" not in args
    if "--forwarded-allow-ips" in args:
        return proxy_headers, args[args.index("--forwarded-allow-ips") + 1]
    env = re.search(r"^ENV FORWARDED_ALLOW_IPS=(\S+)", text, re.M)
    return proxy_headers, env.group(1) if env else "127.0.0.1"


def through_image(headers: dict[str, str], peer: str = EDGE) -> Request:
    """The request the app sees when the image's uvicorn receives `headers` from `peer`."""
    proxy_headers, allowed = image_uvicorn_options()
    seen = {}

    async def app(scope, receive, send):
        seen["request"] = Request(scope)

    config = uvicorn.Config(app, proxy_headers=proxy_headers, forwarded_allow_ips=allowed, log_config=None,
                            ws="none", lifespan="off")
    config.load()
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
        "scheme": "http", "path": "/", "raw_path": b"/", "query_string": b"", "root_path": "",
        "headers": [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()],
        "client": (peer, 40000), "server": ("127.0.0.1", 8000),
    }
    asyncio.run(config.loaded_app(scope, None, None))
    return seen["request"]


def plain_request(peer: str, **headers) -> Request:
    return Request({"type": "http", "method": "POST", "path": "/auth/login", "query_string": b"",
                    "headers": [(k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()],
                    "client": (peer, 0)})


class ProxyChainTests(unittest.TestCase):
    def test_forged_forwarded_for_never_becomes_the_client(self):
        # Traefik trusting Cloudflare keeps the client's own entries: "<forged>, <visitor>, <cf>".
        request = through_image({"x-forwarded-for": f"{FORGED}, {VISITOR}, {CLOUDFLARE_EDGE}, {TRAEFIK}",
                                 "x-forwarded-proto": "https", "cf-connecting-ip": VISITOR})
        self.assertEqual(request.client.host, CLOUDFLARE_EDGE)
        self.assertEqual(request.url.scheme, "https")

    def test_cloudflare_traffic_counts_under_the_visitor(self):
        from app.core.client_ip import client_ip

        chains = (
            f"{CLOUDFLARE_EDGE}, {TRAEFIK}",                               # Traefik replaced the header
            f"{FORGED}, {VISITOR}, {CLOUDFLARE_EDGE}, {TRAEFIK}",          # Traefik kept it
            f"{CLOUDFLARE_EDGE}, {TRAEFIK}, {WEB}",                        # a shop host, via the web slot
        )
        with patch.dict(os.environ, BEHIND):
            for chain in chains:
                request = through_image({"x-forwarded-for": chain, "cf-connecting-ip": VISITOR})
                self.assertEqual(client_ip(request), VISITOR, chain)

    def test_the_origin_reached_directly_counts_under_the_sender(self):
        from app.core.client_ip import client_ip

        attacker = "198.51.100.9"
        with patch.dict(os.environ, BEHIND):
            for chain in (f"{attacker}, {TRAEFIK}", f"{FORGED}, {CLOUDFLARE_EDGE}, {attacker}, {TRAEFIK}"):
                request = through_image({"x-forwarded-for": chain, "cf-connecting-ip": FORGED})
                self.assertEqual(client_ip(request), attacker, chain)

    def test_the_tunnel_path_counts_under_the_visitor(self):
        # cloudflared forwards Cloudflare's header ("<client's own>, <visitor>") and the edge adds itself.
        from app.core.client_ip import client_ip

        with patch.dict(os.environ, BEHIND):
            request = through_image({"x-forwarded-for": f"{FORGED}, {VISITOR}, {TUNNEL}", "cf-connecting-ip": VISITOR})
            self.assertEqual(client_ip(request), VISITOR)

    def test_the_image_trusts_only_private_proxies(self):
        proxy_headers, allowed = image_uvicorn_options()
        self.assertTrue(proxy_headers)
        self.assertNotIn("*", allowed)
        request = through_image({"x-forwarded-for": FORGED}, peer=CLOUDFLARE_EDGE)
        self.assertEqual(request.client.host, CLOUDFLARE_EDGE)


class CoreLimiterKeyTests(unittest.TestCase):
    """app/core/ratelimit.py: sign-in, password, signup, beacon and check-in limits."""

    def test_forged_forwarded_for_does_not_change_the_key(self):
        limiter = RateLimiter()
        key = limiter._get_client_key(plain_request("203.0.113.10", x_forwarded_for=FORGED))
        self.assertEqual(key, "rl:203.0.113.10")

    def test_forged_cf_connecting_ip_from_a_non_cloudflare_peer_does_not_change_the_key(self):
        limiter = RateLimiter()
        with patch.dict(os.environ, BEHIND):
            self.assertEqual(limiter._get_client_key(plain_request("203.0.113.10", cf_connecting_ip=FORGED)),
                             "rl:203.0.113.10")
            self.assertEqual(limiter._get_client_key(plain_request(CLOUDFLARE_EDGE, cf_connecting_ip=VISITOR)),
                             f"rl:{VISITOR}")

    def test_a_flood_of_forged_addresses_is_one_key(self):
        limiter = RateLimiter(max_requests=10_000, window_seconds=60)

        async def flood():
            for i in range(2000):
                await limiter(plain_request("203.0.113.10", x_forwarded_for=f"10.{i // 256}.{i % 256}.1"))

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("REDIS_URL", None)
            asyncio.run(flood())
        self.assertEqual(len(limiter._attempts), 1)

    def test_distinct_real_addresses_do_not_grow_memory_without_bound(self):
        from app.core.ratelimit import MEMORY_KEYS

        limiter = RateLimiter(max_requests=5, window_seconds=60)

        async def flood():
            for i in range(MEMORY_KEYS + 500):
                await limiter(SimpleNamespace(client=SimpleNamespace(host=f"198.18.{i // 256}.{i % 256}"),
                                              headers={}))
                await limiter.add(f"user:{i}")

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("REDIS_URL", None)
            asyncio.run(flood())
        self.assertLessEqual(len(limiter._attempts), MEMORY_KEYS)


if __name__ == "__main__":
    unittest.main()
