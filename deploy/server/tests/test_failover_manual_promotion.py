"""latitude's watchdog no longer promotes by itself (ADR-011, "Automatic promotion turned off").

The watchdog promoted latitude's standby when homie looked gone for three minutes. The cluster it
promoted into served nothing (its api and tunnel at 0 replicas, images a hand-applied tag) and the
public DNS points at homie, so a promotion could not keep the site up; it only wrote the
primary=latitude flag, which fences homie when it comes back and turns a short outage into a manual
recovery. Owner decision (2026-12-25): production stays on homie, automatic promotion is off, and
promotion is a manual command.

These run mizan-db-watchdog.sh against stub docker, curl, kubectl and sleep binaries: "homie gone"
is a standby in recovery with no WAL receiver, homie's database bridge refusing connections, and
Cloudflare seeing no tunnel connector but latitude's own. The manifest check is file-only.
"""
from __future__ import annotations

import os
import re
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[2]
WATCHDOG = DEPLOY / "failover" / "mizan-db-watchdog.sh"
MANIFEST = DEPLOY / "k3s" / "mizan.yaml"
LATITUDE_IP = "198.51.100.7"
HOMIE_IP = "203.0.113.9"

DOCKER = """#!/usr/bin/env python3
import os, sys
sql = sys.argv[-1]
with open(os.environ["STUB_LOG"], "a") as fh:
    fh.write("docker " + sql + "\\n")
if "pg_is_in_recovery" in sql:
    print(os.environ.get("STUB_RECOVERY", "t"))
elif "pg_promote" in sql:
    print("t")
"""

CURL = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
url = next(a for a in reversed(args) if a.startswith("http"))
log = open(os.environ["STUB_LOG"], "a")
if "cdn-cgi/trace" in url:
    print("ip=%s" % os.environ["LATITUDE_IP"])
elif url.endswith("/connections"):
    ips = [os.environ["LATITUDE_IP"]] + ([os.environ["HOMIE_IP"]] if os.environ.get("STUB_HOMIE_CF") == "online" else [])
    print(json.dumps({"success": True, "result": [{"conns": [{"origin_ip": ip} for ip in ips]}]}))
elif "storage/kv" in url:
    log.write("curl kv " + " ".join(a for a in args if a in ("-X", "PUT")) + "\\n")
elif "api.brevo.com" in url:
    log.write("email " + json.loads(sys.stdin.read())["subject"] + "\\n")
"""

KUBECTL = """#!/bin/sh
echo "kubectl $*" >> "$STUB_LOG"
"""

# homie's database bridge: "down" until STUB_BACK_AFTER sleeps have passed, if that is set.
TIMEOUT = """#!/bin/sh
n=$(cat "$STUB_SLEEPS" 2>/dev/null || echo 0)
[ -n "${STUB_BACK_AFTER:-}" ] && [ "$n" -ge "$STUB_BACK_AFTER" ] && exit 0
exit 1
"""

# The watchdog loops forever: the stub sleep ends it after STUB_ROUNDS rounds.
SLEEP = """#!/bin/sh
n=$(( $(cat "$STUB_SLEEPS" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$STUB_SLEEPS"
[ "$n" -ge "$STUB_ROUNDS" ] && kill -TERM "$PPID"
exit 0
"""


def _write(path: Path, body: str) -> None:
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


class Watchdog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.bin, self.state, self.log = root / "bin", root / "state", root / "calls.log"
        self.bin.mkdir()
        self.log.write_text("")
        for name, body in (("docker", DOCKER), ("curl", CURL), ("kubectl", KUBECTL), ("timeout", TIMEOUT), ("sleep", SLEEP)):
            _write(self.bin / name, body)
        self.sleeps = root / "sleeps"

    def tearDown(self):
        self.tmp.cleanup()

    def run_watchdog(self, *args: str, rounds: int = 3, **env: str) -> subprocess.CompletedProcess:
        base = {
            "PATH": f"{self.bin}:{os.environ['PATH']}", "STUB_LOG": str(self.log), "STUB_SLEEPS": str(self.sleeps),
            "STUB_ROUNDS": str(rounds), "LATITUDE_IP": LATITUDE_IP, "HOMIE_IP": HOMIE_IP,
            "ENV_FILE": "/nonexistent", "CF_TOKEN": "t", "CF_ACCOUNT": "a", "CF_TUNNEL": "u", "CF_KV_NAMESPACE": "k",
            "BREVO_API_KEY": "b", "STATE_DIR": str(self.state), "FAIL_AFTER": "0", "MIN_UPTIME": "0", "INTERVAL": "0",
        }
        return subprocess.run(["bash", str(WATCHDOG), *args], env={**base, **env}, capture_output=True, text=True, timeout=60)

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines()

    def promoted(self) -> bool:
        calls = self.calls()
        return any("pg_promote" in c for c in calls) or any(c.startswith(("curl kv", "kubectl")) for c in calls)

    def test_homie_gone_only_emails_once_and_promotes_nothing(self):
        result = self.run_watchdog(rounds=4)
        self.assertFalse(self.promoted(), self.calls())
        self.assertFalse((self.state / "promoted").exists())
        self.assertEqual([c for c in self.calls() if c.startswith("email")],
                         ["email Mizan: homie looks down (no automatic failover)"], result.stderr)
        self.assertIn("automatic promotion is off", result.stderr)

    def test_homie_coming_back_says_so_once(self):
        result = self.run_watchdog(rounds=5, STUB_BACK_AFTER="2")
        self.assertFalse(self.promoted(), self.calls())
        self.assertEqual([c for c in self.calls() if c.startswith("email")],
                         ["email Mizan: homie looks down (no automatic failover)", "email Mizan: homie is back"], result.stderr)

    def test_homie_seen_on_cloudflare_is_not_counted(self):
        self.run_watchdog(rounds=3, STUB_HOMIE_CF="online")
        self.assertFalse(self.promoted(), self.calls())
        self.assertFalse([c for c in self.calls() if c.startswith("email")])

    def test_the_switch_turns_the_automatic_promotion_back_on(self):
        self.run_watchdog(rounds=2, AUTO_PROMOTE="1")
        calls = self.calls()
        self.assertIn("curl kv -X PUT", calls)
        self.assertTrue([c for c in calls if "pg_promote" in c])
        self.assertIn("kubectl -n mizan scale deploy/pg-bridge-latitude --replicas=1", calls)
        self.assertTrue((self.state / "promoted").exists())

    def test_the_status_line_says_whether_promotion_is_on(self):
        self.assertIn("automatic promotion: off", self.run_watchdog("--once").stderr)
        self.assertIn("automatic promotion: on", self.run_watchdog("--once", AUTO_PROMOTE="1").stderr)
        self.assertFalse(self.promoted(), self.calls())

    def test_the_manual_command_without_yes_changes_nothing(self):
        result = self.run_watchdog("--promote")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.promoted(), self.calls())
        self.assertIn("DRY RUN: SELECT pg_promote", result.stderr)
        self.assertFalse((self.state / "promoted").exists())

    def test_the_manual_command_promotes(self):
        result = self.run_watchdog("--promote", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls()
        self.assertIn("curl kv -X PUT", calls)
        self.assertTrue([c for c in calls if "pg_promote" in c])
        self.assertIn("kubectl -n mizan patch svc postgres -p {\"spec\":{\"selector\":{\"app\":\"pg-bridge-latitude\"}}}", calls)
        self.assertTrue((self.state / "promoted").exists())

    def test_the_manual_command_refuses_a_standby_that_is_not_in_recovery(self):
        result = self.run_watchdog("--promote", "--yes", STUB_RECOVERY="f")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.promoted(), self.calls())


def _deployments() -> dict[str, int]:
    found = {}
    for doc in MANIFEST.read_text().split("\n---\n"):
        kind = re.search(r"^kind: (\w+)", doc, re.M)
        if kind and kind.group(1) == "Deployment":
            name = re.search(r"metadata: \{name: ([\w-]+)", doc).group(1)
            found[name] = int(re.search(r"^  replicas: (\d+)", doc, re.M).group(1))
    return found


class ClusterManifest(unittest.TestCase):
    """Applying the manifest must not put a stale copy of the apps into the tunnel: the cluster is
    not in the release path (deploy/k3s/README.md). The database bridge stays: latitude's standby
    streams from homie through it."""

    def test_nothing_that_serves_starts_from_the_file(self):
        replicas = _deployments()
        self.assertEqual({name: replicas[name] for name in ("api", "web", "tunnel")}, {"api": 0, "web": 0, "tunnel": 0})

    def test_the_replication_bridge_stays(self):
        self.assertEqual(_deployments()["pg-bridge"], 1)


if __name__ == "__main__":
    unittest.main()
