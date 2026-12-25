"""The client's address for rate limits (app/core/client_ip.py) and the vendored Cloudflare ranges.

CF-Connecting-IP is believed only when the address uvicorn resolved is one of Cloudflare's and the
deployment says it is behind Cloudflare; X-Forwarded-For is never read. The proxy chain in front of
it is pinned in test_rate_limit_client_address.py.
"""
import ipaddress
import os
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from app.core import cloudflare_ranges
from app.core.client_ip import client_ip, from_cloudflare
from app.core.ratelimit import BoundedHits

CLOUDFLARE_EDGE = "162.158.90.12"
CLOUDFLARE_EDGE_V6 = "2a06:98c1:3120::3"
VISITOR = "203.0.113.50"
BEHIND = {"MIZAN_BEHIND_CLOUDFLARE": "1"}


def request(peer, **headers):
    return SimpleNamespace(client=SimpleNamespace(host=peer) if peer is not None else None,
                           headers={k.lower().replace("_", "-"): v for k, v in headers.items()})


class CloudflareRangesTests(unittest.TestCase):
    def test_the_vendored_lists_parse_and_are_dated(self):
        v4 = [ipaddress.ip_network(net) for net in cloudflare_ranges.IPV4]
        v6 = [ipaddress.ip_network(net) for net in cloudflare_ranges.IPV6]
        self.assertGreaterEqual(len(v4), 10)
        self.assertGreaterEqual(len(v6), 5)
        self.assertTrue(all(net.version == 4 for net in v4))
        self.assertTrue(all(net.version == 6 for net in v6))
        for net in (*v4, *v6):
            self.assertTrue(net.is_global, net)
        fetched = date.fromisoformat(cloudflare_ranges.FETCHED)
        self.assertLessEqual(fetched, date.today())

    def test_no_private_network_overlaps_cloudflare(self):
        # 172.64.0.0/13 is Cloudflare's; Docker's 172.16.0.0/12 is not, and must never match.
        for host in ("172.18.0.5", "10.42.0.7", "192.168.1.20", "127.0.0.1", "fd00::5"):
            self.assertFalse(from_cloudflare(ipaddress.ip_address(host)), host)
        for host in (CLOUDFLARE_EDGE, "172.64.1.1", CLOUDFLARE_EDGE_V6):
            self.assertTrue(from_cloudflare(ipaddress.ip_address(host)), host)


class ClientIpTests(unittest.TestCase):
    def test_a_cloudflare_peer_gives_the_visitor(self):
        with patch.dict(os.environ, BEHIND):
            self.assertEqual(client_ip(request(CLOUDFLARE_EDGE, cf_connecting_ip=VISITOR)), VISITOR)
            self.assertEqual(client_ip(request(CLOUDFLARE_EDGE_V6, cf_connecting_ip="2001:db8::7")), "2001:db8::7")

    def test_a_forged_cf_connecting_ip_from_anyone_else_is_ignored(self):
        with patch.dict(os.environ, BEHIND):
            for peer in ("198.51.100.9", "172.18.0.5", "192.168.1.20", "127.0.0.1"):
                self.assertEqual(client_ip(request(peer, cf_connecting_ip="1.1.1.1")), peer)

    def test_forwarded_for_is_never_read(self):
        with patch.dict(os.environ, BEHIND):
            self.assertEqual(client_ip(request("198.51.100.9", x_forwarded_for="6.6.6.6, 7.7.7.7")), "198.51.100.9")
            self.assertEqual(client_ip(request(CLOUDFLARE_EDGE, x_forwarded_for="6.6.6.6", cf_connecting_ip=VISITOR)),
                             VISITOR)

    def test_without_the_deployment_flag_the_header_is_not_read(self):
        # Local development and on-site installs: the peer, even if it were Cloudflare's.
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MIZAN_BEHIND_CLOUDFLARE", None)
            self.assertEqual(client_ip(request(CLOUDFLARE_EDGE, cf_connecting_ip=VISITOR)), CLOUDFLARE_EDGE)
            self.assertEqual(client_ip(request("192.168.1.20", cf_connecting_ip=VISITOR)), "192.168.1.20")

    def test_a_cloudflare_peer_without_a_usable_header_stays_the_peer(self):
        with patch.dict(os.environ, BEHIND):
            self.assertEqual(client_ip(request(CLOUDFLARE_EDGE)), CLOUDFLARE_EDGE)
            self.assertEqual(client_ip(request(CLOUDFLARE_EDGE, cf_connecting_ip="not-an-ip")), CLOUDFLARE_EDGE)
            self.assertEqual(client_ip(request(CLOUDFLARE_EDGE, cf_connecting_ip=f"{VISITOR}, 6.6.6.6")),
                             CLOUDFLARE_EDGE)

    def test_addresses_are_normalised_and_odd_peers_pass_through(self):
        with patch.dict(os.environ, BEHIND):
            self.assertEqual(client_ip(request("::ffff:198.51.100.9")), "198.51.100.9")
            self.assertEqual(client_ip(request(CLOUDFLARE_EDGE, cf_connecting_ip=" 2001:DB8::7 ")), "2001:db8::7")
            self.assertEqual(client_ip(request("testclient")), "testclient")
            self.assertEqual(client_ip(request(None)), "unknown")


class BoundedHitsTests(unittest.TestCase):
    def test_it_keeps_at_most_its_limit_dropping_the_least_recently_written(self):
        hits = BoundedHits(limit=3)
        for key in ("a", "b", "c"):
            hits[key] = [1.0]
        hits["a"] = [1.0, 2.0]  # written again: now the newest
        hits["d"] = [3.0]
        self.assertEqual(list(hits), ["c", "a", "d"])
        self.assertEqual(hits.get("b", []), [])
        hits.clear()
        self.assertEqual(len(hits), 0)


if __name__ == "__main__":
    unittest.main()
