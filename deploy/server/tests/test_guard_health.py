"""mizan-guard.sh watches the API's health, not only its container (deploy/failover/mizan-guard.sh).

Docker's healthcheck is /healthz (liveness), so a container whose connection pool is exhausted by
queries the disk is holding up stays "running" and answers 503 from the edge until a person
notices: that is what happened on 2026-12-30. The guard now polls readiness (/api/health), leaves a
container alone while it is still booting (the API needs about 2.5 minutes to bind its port on this
box), restarts it once, and alarms instead of restarting again.

These run the script against stub docker, curl, python3 and sleep binaries: the KV flag answers 404
(homie is the primary), latitude's standby streams, and the API answers /api/health with whatever the
test says.
"""
from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

GUARD = Path(__file__).resolve().parents[2] / "failover" / "mizan-guard.sh"

# python3 is stubbed in this test's PATH, so the stubs name their interpreter absolutely.

DOCKER = """#!/usr/bin/python3
import os, sys, time
args = sys.argv[1:]
log = open(os.environ["STUB_LOG"], "a")
restarts = os.environ["STUB_RESTARTS"]
def restarted():
    try:
        return set(open(restarts).read().split())
    except FileNotFoundError:
        return set()
if args[:1] == ["inspect"]:
    name = args[-1]
    running = set(filter(None, os.environ.get("STUB_RUNNING", "mizan-api-a-1,mizan-postgres-1").split(",")))
    if args[args.index("-f") + 1] == "{{.State.Running}}":
        print("true" if name in running else "false")
    else:
        age = 0 if name in restarted() else int(os.environ.get("STUB_AGE", "6000"))
        print(time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - age)) + ".000000000Z")
elif args[:1] == ["restart"]:
    log.write("docker restart " + args[1] + "\\n"); log.flush()
    open(restarts, "a").write(args[1] + "\\n")
    if os.environ.get("STUB_HEALTHY_AFTER_RESTART") == "1":
        open(os.environ["STUB_HEALTHY"], "w").close()
elif args[:1] == ["exec"]:
    log.write("docker exec " + " ".join(args[1:4] if args[2] != "nginx" else args[1:]) + "\\n"); log.flush()
    if args[2] == "nginx":
        if args[3:] == ["-s", "reload"] and os.environ.get("STUB_RELOAD_HELPS", "1") == "1" and os.path.exists(os.environ["STUB_STALE"]):
            os.remove(os.environ["STUB_STALE"])
        sys.exit(0)
    if any("pg_stat_replication" in a for a in args):
        print("1")
    else:
        sys.exit(0 if os.path.exists(os.environ["STUB_HEALTHY"]) else 1)
elif args[:1] in (["start"], ["stop"]):
    log.write("docker " + args[0] + " " + args[1] + "\\n"); log.flush()
"""

CURL = """#!/usr/bin/python3
import os, sys
args = sys.argv[1:]
url = next((a for a in reversed(args) if a.startswith("http")), "")
log = open(os.environ["STUB_LOG"], "a")
if "storage/kv" in url:
    print('{"success":false,"errors":[]}')
    print("404")
elif "/api/health" in url:
    healthy = os.path.exists(os.environ["STUB_HEALTHY"])
    print('{"status":"ok","database":"connected","migrations":"current","app_role":"usable"}'
          if healthy else '{"status":"not_ready","not_ready":["database"],"database":"timeout"}')
    sys.exit(0 if healthy else 22)
elif url.endswith(":18000/api/version"):
    print("502" if os.path.exists(os.environ["STUB_STALE"]) else "200", end="")
else:
    print("200")
"""

# The alarm email goes through python3 (smtplib); the stub records it and sends nothing.
PYTHON3 = """#!/usr/bin/python3
import os, sys
compile(sys.stdin.read(), "email", "exec")
with open(os.environ["STUB_LOG"], "a") as fh:
    fh.write("email " + os.environ["SUBJECT"] + " | " + os.environ["TEXT"].splitlines()[0] + "\\n")
"""

# The guard loops forever: the stub sleep ends it after STUB_ROUNDS rounds.
SLEEP = """#!/bin/sh
n=$(( $(cat "$STUB_SLEEPS" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$STUB_SLEEPS"
[ "$n" -ge "$STUB_ROUNDS" ] && kill -TERM "$PPID"
exit 0
"""


def _write(path: Path, body: str) -> None:
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.bin, self.state, self.log = root / "bin", root / "state", root / "calls.log"
        self.bin.mkdir()
        self.log.write_text("")
        self.healthy = root / "healthy"
        self.stale = root / "stale"   # the edge still sends to the API's old address
        for name, body in (("docker", DOCKER), ("curl", CURL), ("python3", PYTHON3), ("sleep", SLEEP)):
            _write(self.bin / name, body)
        self.sleeps = root / "sleeps"
        self.machine()
        self.restarts = root / "restarts"
        # The host is cut over to slots, as homie is: the serving slot is api-a.
        self.slot = root / "active-slot"
        self.slot.write_text("a\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_guard(self, *args: str, rounds: int = 4, **env: str) -> subprocess.CompletedProcess:
        base = {
            "PATH": f"{self.bin}:{os.environ['PATH']}", "STUB_LOG": str(self.log), "STUB_SLEEPS": str(self.sleeps),
            "STUB_ROUNDS": str(rounds), "STUB_RESTARTS": str(self.restarts), "STUB_HEALTHY": str(self.healthy), "STUB_STALE": str(self.stale),
            "ENV_FILE": "/nonexistent", "CF_TOKEN": "t", "CF_ACCOUNT": "a", "CF_TUNNEL": "u", "CF_KV_NAMESPACE": "k",
            "STATE_DIR": str(self.state), "PRESSURE_DIR": str(self.state.parent), "INTERVAL": "0", "HEALTH_FAILS": "2", "BOOT_GRACE": "0",
            "MAIL_ENV": "/nonexistent", "ALERT_TO": "owner@example.com", "SLOT_FILE": str(self.slot),
        }
        return subprocess.run(["bash", str(GUARD), *args], env={**base, **env}, capture_output=True, text=True, timeout=60)

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines()

    def restarted(self) -> list[str]:
        return [c for c in self.calls() if c.startswith("docker restart")]

    def emails(self) -> list[str]:
        return [c for c in self.calls() if c.startswith("email")]

    def test_a_ready_api_is_left_alone(self):
        self.healthy.touch()
        result = self.run_guard(rounds=4)
        self.assertEqual(self.restarted(), [], result.stderr)
        self.assertEqual(self.emails(), [], result.stderr)

    def test_a_wedged_api_is_restarted_once_and_then_alarmed(self):
        result = self.run_guard(rounds=8)   # never answers: no STUB_HEALTHY file
        self.assertEqual(self.restarted(), ["docker restart mizan-api-a-1"], result.stderr)
        self.assertEqual([e.split(" | ")[0] for e in self.emails()], ["email Mizan: the API is running but not ready"], result.stderr)
        self.assertIn("ALARM", result.stderr)
        self.assertTrue((self.state / "health-alerted").exists())

    def test_an_api_that_comes_back_after_the_restart_is_not_alarmed(self):
        result = self.run_guard(rounds=8, STUB_HEALTHY_AFTER_RESTART="1")
        self.assertEqual(self.restarted(), ["docker restart mizan-api-a-1"], result.stderr)
        self.assertEqual(self.emails(), [], result.stderr)
        self.assertIn("ready again after the guard restarted it", result.stderr)
        self.assertFalse((self.state / "health-restarted").exists())

    def test_a_container_that_is_still_booting_is_not_restarted(self):
        result = self.run_guard(rounds=4, BOOT_GRACE="600", STUB_AGE="30")
        self.assertEqual(self.restarted(), [], result.stderr)
        self.assertEqual(self.emails(), [], result.stderr)
        self.assertIn("health is not judged for 600s", result.stderr)

    def machine(self, io="5.00", memory="0.10"):
        """A machine's /proc/pressure, by default a calm one: the tests don't read the one they run on."""
        for what, full in (("memory", memory), ("io", io)):
            (self.state.parent / what).write_text(f"some avg10=90.00 avg60=20.00 avg300=5.00 total=9\nfull avg10={full} avg60=8.00 avg300=1.00 total=9\n")
        return self.state.parent

    def starved(self, **how):
        return {"PRESSURE_DIR": str(self.machine(**how)), "HEALTH_FAILS": "3", "STARVED_FAILS": "6"}

    def test_a_missed_check_says_how_short_of_memory_and_disk_the_machine_was(self):
        (self.state.parent / "meminfo").write_text("MemTotal: 2000000 kB\nMemAvailable: 87040 kB\nSwapFree: 1048576 kB\n")
        said = "waiting in 10 s/60 s: memory 12.50%/8.00%, io 24.90%/8.00%, 85 MB free, 1024 MB of swap left"
        result = self.run_guard(rounds=1, MEMINFO=str(self.state.parent / "meminfo"), **self.starved(memory="12.50", io="24.90"))
        self.assertIn(f"is not ready (1 of 3); {said}", result.stderr)

    def test_an_api_that_only_waits_for_the_disk_is_not_restarted(self):
        # 2027-01-01: three missed checks in a storm of 12 minutes, and the restart read the API again from that disk.
        for short in ({"io": "39.02"}, {"memory": "25.00"}):
            result = self.run_guard(rounds=5, **self.starved(**short))
            self.assertEqual((self.restarted(), self.emails()), ([], []), result.stderr)
            self.assertIn("left alone (5 of 6); waiting in 10 s/60 s", result.stderr)
            self.sleeps.unlink()

    def test_an_api_stuck_through_a_very_long_wait_is_restarted_once_all_the_same(self):
        result = self.run_guard(rounds=11, **self.starved(io="58.00"))
        self.assertEqual(self.restarted(), ["docker restart mizan-api-a-1"], result.stderr)
        self.assertIn("not ready for 6 checks", result.stderr)

    def test_an_api_still_stuck_when_the_disk_is_calm_again_is_restarted(self):
        # 2026-12-30: the slow disk left the pool exhausted, and only a restart gave it back.
        here = self.starved(io="58.00")
        _write(self.bin / "sleep", SLEEP.replace("exit 0", '[ "$n" -lt 4 ] || sed -i "s/^full avg10=58.00/full avg10=3.00/" "$PRESSURE_DIR/io"\nexit 0'))
        result = self.run_guard(rounds=6, **here)
        self.assertEqual(self.restarted(), [], result.stderr)
        self.assertIn("left alone (4 of 6)", result.stderr); self.assertIn("is not ready (2 of 3)", result.stderr)
        self.sleeps.unlink(); self.starved(io="58.00")
        self.assertEqual(self.run_guard(rounds=7, **here).returncode and self.restarted(), ["docker restart mizan-api-a-1"])

    def test_a_day_with_missed_checks_is_told_once_in_one_line_the_morning_after(self):
        self.run_guard(rounds=3, DAY_LINE_HOUR="0", **self.starved(io="58.00"))
        self.assertEqual(self.emails(), [])   # the day isn't over
        today = next(self.state.glob("missed-*")); lines = today.read_text().split("\n"); at = lines[0].split()[0]
        today.rename(self.state / "missed-2026-12-30"); (self.state / "missed-2026-12-30").write_text("\n".join(lines) + f"{at} restart 51\n")
        self.healthy.touch(); self.sleeps.unlink()
        result = self.run_guard(rounds=3, DAY_LINE_HOUR="24")
        self.assertEqual(self.emails(), [], result.stderr)   # not before the morning
        self.sleeps.unlink()
        result = self.run_guard(rounds=3, DAY_LINE_HOUR="0")
        self.assertEqual(self.emails(), [f"email Mizan: homie on 2026-12-30 | 2026-12-30: the site missed 3 checks of its health, {at} to {lines[2].split()[0]}, 3 of them while the machine waited "
                                         f"for its disk (at worst 58% of the time). The guard restarted the API at {at}."], result.stderr)
        self.assertEqual(list(self.state.glob("missed-*")), [])

    def test_a_quiet_day_says_nothing(self):
        self.healthy.touch()
        self.run_guard(rounds=3, DAY_LINE_HOUR="0")
        self.assertEqual((self.emails(), list(self.state.glob("missed-*"))), ([], []))

    def test_a_kernel_without_pressure_files_is_no_reason_to_stop_watching(self):
        result = self.run_guard(rounds=8, PRESSURE_DIR="/nonexistent", MEMINFO="/nonexistent")
        self.assertEqual(self.restarted(), ["docker restart mizan-api-a-1"], result.stderr)
        self.assertIn("not known", result.stderr)

    def test_the_log_says_how_long_a_start_took(self):
        self.healthy.touch()
        result = self.run_guard(rounds=4, BOOT_GRACE="600", STUB_AGE="30")
        self.assertEqual(result.stderr.count("answers, 3"), 1, result.stderr)

    def test_bringing_the_tunnel_up_touches_nothing_it_depends_on(self):
        # Without --no-deps, compose recreates postgres when its lines in compose.yaml have changed.
        lines = [line for line in GUARD.read_text().splitlines() if "docker compose" in line and " up " in line]
        self.assertEqual(len(lines), 1)
        self.assertIn("up -d --no-deps tunnel", lines[0])

    def test_one_slow_check_is_not_an_incident(self):
        result = self.run_guard(rounds=2, HEALTH_FAILS="3")
        self.assertEqual(self.restarted(), [], result.stderr)

    def test_a_release_holds_the_guard_off_the_api(self):
        lock = Path(self.tmp.name) / "deploy.lock"
        lock.write_text("")
        holder = subprocess.Popen(["flock", str(lock), "sleep", "30"])
        try:
            result = self.run_guard(rounds=3, DEPLOY_LOCK=str(lock))
        finally:
            holder.kill()
            holder.wait()
        self.assertEqual(self.restarted(), [], result.stderr)
        self.assertIn("a release is moving the slots", result.stderr)

    def test_a_host_not_cut_over_to_slots_is_asked_from_inside_its_container(self):
        self.slot.unlink()
        result = self.run_guard(rounds=4, STUB_RUNNING="mizan-api-1,mizan-postgres-1")
        self.assertEqual(self.restarted(), ["docker restart mizan-api-1"], result.stderr)
        self.assertIn("docker exec mizan-api-1 python", "\n".join(self.calls()), result.stderr)

    def reloads(self):
        return [c for c in self.calls() if c == "docker exec mizan-edge-1 nginx -s reload"]

    def test_the_edge_is_reloaded_when_a_ready_api_is_at_a_new_address(self):
        self.healthy.touch(); self.stale.touch()
        result = self.run_guard(rounds=4)
        self.assertEqual(len(self.reloads()), 1, result.stderr)
        self.assertEqual((self.restarted(), self.emails()), ([], []), result.stderr)

    def test_the_edge_does_not_wait_for_the_boot_window(self):
        self.healthy.touch(); self.stale.touch()
        result = self.run_guard(rounds=2, BOOT_GRACE="600", STUB_AGE="60")
        self.assertEqual(len(self.reloads()), 1, result.stderr)

    def test_the_edge_is_left_alone_while_the_api_itself_is_not_ready(self):
        self.stale.touch()
        result = self.run_guard(rounds=2)
        self.assertEqual(self.reloads(), [], result.stderr)

    def test_an_edge_a_reload_does_not_help_is_told_to_a_person(self):
        self.healthy.touch(); self.stale.touch()
        result = self.run_guard(rounds=6, STUB_RELOAD_HELPS="0")
        self.assertEqual(len(self.emails()), 1, result.stderr)
        self.assertEqual(self.restarted(), [], result.stderr)

    def test_the_status_line_says_whether_the_api_is_ready(self):
        self.assertIn("api health: not ready", self.run_guard("--status").stdout)
        self.healthy.touch()
        self.assertIn("api health: ready", self.run_guard("--status").stdout)
        self.assertEqual(self.restarted(), [])


if __name__ == "__main__":
    unittest.main()
