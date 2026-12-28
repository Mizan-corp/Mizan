"""A release must never leave the site with nothing answering (deploy/server/deploy.sh).

Production answered 502 for 40-60 s about twice a day: `docker compose up -d` stopped the old
API before the new one was listening, and the public path points straight at that port. The fix is
two slots and an edge (deploy/server/compose.yaml), and this file drives deploy.sh and the
failover guard against stub docker/curl binaries to prove the order it runs in:

    start the idle slot -> wait for it -> move the edge -> verify through the edge -> stop the old slot

and that every failure path leaves the slot that was serving in place. The stubs are the only
way to prove this without homie; the real host step is documented in docs/deploy-homie.md.
"""
import fcntl
import os
import re
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
DEPLOY = REPO / "deploy" / "server" / "deploy.sh"
GUARD = REPO / "deploy" / "failover" / "mizan-guard.sh"
COMPOSE = REPO / "deploy" / "server" / "compose.yaml"
OLD = "0" * 39 + "1"
NEW = "0" * 39 + "2"

DOCKER_STUB = """#!/usr/bin/env python3
import os, re, sys
args = sys.argv[1:]
with open(os.environ.get("STUB_LOG", "/dev/null"), "a") as fh:
    fh.write("docker " + " ".join(args) + "\\n")
if os.environ.get("STUB_FAIL") and re.search(os.environ["STUB_FAIL"], " ".join(args)):
    sys.exit(1)
missing = [x for x in os.environ.get("STUB_MISSING", "").split(",") if x]
stopped = [x for x in os.environ.get("STUB_STOPPED", "").split(",") if x]
if args[:1] == ["inspect"] and "-f" in args and "IPAddress" in " ".join(args):
    print(os.environ.get("STUB_EDGE_IP", "172.18.0.5"))
    sys.exit(0)
if args[:1] == ["inspect"]:
    name = args[-1]
    if name in missing:
        sys.exit(1)
    if "-f" in args:
        print("false" if name in stopped else "true")
    sys.exit(0)
if args[:1] == ["start"] and args[-1] in missing:
    sys.exit(1)
if args[:1] == ["stats"]:
    print("5.5MiB / 64MiB" if "preflight" in args[-1] else "190.0MiB / 512MiB")
    sys.exit(0)
if args[:1] == ["run"] and "getent" in args:
    print(os.environ.get("STUB_EDGE_IP", "172.18.0.5") + "  " + args[-1])
    sys.exit(0)
if args[:1] == ["run"]:
    print("container-id")
    sys.exit(0)
if args[:1] == ["exec"] and "psql" in " ".join(args):
    print("1")
    sys.exit(0)
sys.exit(0)
"""

CURL_STUB = """#!/usr/bin/env python3
import os, re, sys
url = sys.argv[-1]
mode = os.environ.get("STUB_CURL", "ok")
with open(os.environ.get("STUB_LOG", "/dev/null"), "a") as fh:
    fh.write("curl " + url + chr(10))
if "storage/kv" in url:
    print('{"primary":"none"}')
    print("200")
    sys.exit(0)
if "/api/version" in url:
    # STUB_VERSION_FAILS makes the first N answers fail, which is how the reload race is
    # simulated: the edge is up, the new slot is healthy, and the first request still lands on
    # the worker that holds the previous upstream.
    fails = int(os.environ.get("STUB_VERSION_FAILS") or 0)
    if fails:
        counter = os.environ.get("STUB_VERSION_COUNTER")
        seen = int(open(counter).read()) if os.path.exists(counter) else 0
        with open(counter, "w") as fh:
            fh.write(str(seen + 1))
        if seen < fails:
            sys.exit(22)
    print('{"commit": "%s"}' % (os.environ.get("STUB_VERSION") or os.environ["STUB_TAG"]))
    sys.exit(0)
_m = re.search(r":(\\d+)", url)
port = _m.group(1) if _m else "443"
if "/api/health" in url:
    if mode == "health-fail" and port != "18000":
        sys.exit(22)
    sys.exit(0)
if mode == "web-fail":
    sys.exit(22)
sys.exit(0)
"""

SLEEP_STUB = """#!/bin/sh
# The preflight samples /proc/vmstat around a sleep. A stubbed sleep that bumps pswpout is how a
# swap storm is simulated without one.
if [ -n "${STUB_SWAPOUT:-}" ] && [ -n "${STUB_VMSTAT:-}" ]; then
  awk -v add="$STUB_SWAPOUT" '{ if ($1=="pswpout") $2=$2+add; print }' "$STUB_VMSTAT" > "$STUB_VMSTAT.tmp" \
    && mv "$STUB_VMSTAT.tmp" "$STUB_VMSTAT"
fi
exit 0
"""


def write(path: Path, body: str) -> None:
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


class Release(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "edge").mkdir()
        (self.root / "edge" / "active.conf").write_text(
            "upstream mizan_api { server api-a:8000; }\n"
            "upstream mizan_web { server web-a:8080; }\n"
        )
        (self.root / "edge" / "nginx.conf").write_text("# stub\n")
        write(self.root / "backup.sh", "#!/bin/sh\necho backed up\n")
        (self.root / ".env").write_text(f"MIZAN_TAG={OLD}\n")
        (self.root / "mizan.env").write_text("POSTGRES_PASSWORD=secret\n")
        (self.root / "active-slot").write_text("a\n")
        self.log = self.root / "calls.log"
        self.log.write_text("")
        self.stubs = self.root / "bin"
        self.stubs.mkdir()
        write(self.stubs / "docker", DOCKER_STUB)
        write(self.stubs / "curl", CURL_STUB)
        write(self.stubs / "sleep", SLEEP_STUB)

    def tearDown(self):
        self.tmp.cleanup()

    def run_deploy(self, tag=NEW, **env):
        base = {
            "PATH": f"{self.stubs}:" + os.environ.get("PATH", "/usr/bin:/bin"),
            "MIZAN_HOME": str(self.root),
            "MIZAN_FENCED": str(self.root / "fenced"),
            "STUB_LOG": str(self.log),
            "STUB_TAG": tag,
        }
        base.update(env)
        return subprocess.run(
            ["sh", str(DEPLOY), tag], capture_output=True, text=True, env=base, timeout=120
        )

    def calls(self):
        return [line for line in self.log.read_text().splitlines() if line]

    def index(self, needle):
        for i, line in enumerate(self.calls()):
            if needle in line:
                return i
        self.fail(f"no call containing {needle!r} in:\n" + "\n".join(self.calls()))

    def active(self):
        return (self.root / "edge" / "active.conf").read_text()

    # ---- the release itself -------------------------------------------------------------

    def test_a_release_never_stops_the_serving_slot_before_the_new_one_answers(self):
        result = self.run_deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        started = self.index(f"up -d --no-deps api-b web-b")
        reloaded = self.index("exec -T edge nginx -s reload")
        verified = self.index("/api/version")
        stopped = self.index("stop api-a web-a")
        self.assertLess(started, reloaded)
        self.assertLess(reloaded, verified)
        self.assertLess(verified, stopped)
        self.assertEqual((self.root / "active-slot").read_text().strip(), "b")
        self.assertIn(f"MIZAN_TAG={NEW}", (self.root / ".env").read_text())
        self.assertIn("api-b:8000", self.active())
        self.assertIn("web-b:8080", self.active())
        self.assertEqual((self.root / "prev-tag").read_text().strip(), OLD)

    def test_the_slot_comes_up_on_the_new_tag_and_the_serving_one_is_left_alone(self):
        self.run_deploy()
        slot_up = [line for line in self.calls() if f"up -d --no-deps api-b web-b" in line][0]
        self.assertIn("--env-file .env.next", slot_up)
        self.assertNotIn("api-a", slot_up)
        self.assertEqual((self.root / ".env.next").read_text().strip(), f"MIZAN_TAG={NEW}")

    def test_the_other_slot_serves_the_next_release(self):
        (self.root / "active-slot").write_text("b\n")
        result = self.run_deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.index("up -d --no-deps api-a web-a")
        self.index("stop api-b web-b")
        self.assertIn("api-a:8000", self.active())
        self.assertEqual((self.root / "active-slot").read_text().strip(), "a")

    def test_an_api_that_never_gets_healthy_leaves_the_serving_slot_up(self):
        result = self.run_deploy(STUB_CURL="health-fail")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("never answered", result.stderr)
        self.assertIn("Nothing moved: a is still serving", result.stderr)
        self.assertIn("api-a:8000", self.active())
        self.assertEqual((self.root / "active-slot").read_text().strip(), "a")
        self.assertIn(f"MIZAN_TAG={OLD}", (self.root / ".env").read_text())
        calls = self.calls()
        self.assertFalse([c for c in calls if "stop api-a" in c], calls)
        self.assertTrue([c for c in calls if "stop api-b web-b" in c], calls)
        self.assertFalse([c for c in calls if "nginx -s reload" in c], calls)

    def test_the_site_documents_are_checked_before_the_slot_starts_and_upgraded_once_it_serves(self):
        result = self.run_deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        migrated = self.index("manage.py db migrate --production --yes --no-backup")
        checked = self.index("manage.py site upgrade-documents --production --dry-run")
        census = self.index("manage.py site census --production")
        started = self.index("up -d --no-deps api-b web-b")
        stopped = self.index("stop api-a web-a")
        upgraded = [i for i, c in enumerate(self.calls()) if c.endswith("site upgrade-documents --production")]
        self.assertEqual(len(upgraded), 1, self.calls())
        self.assertLess(migrated, checked)
        self.assertLess(checked, census)
        self.assertLess(census, started)
        self.assertLess(stopped, upgraded[0])
        for i in (migrated, checked, census, upgraded[0]):
            call = self.calls()[i]
            self.assertIn("--env-file .env.next run --rm --no-deps -T", call)
            self.assertIn("MIZAN_PROD_DATABASE_URL=postgresql://mizan:secret@postgres:5432/mizan api-b python manage.py", call)

    def test_a_failed_check_of_the_site_documents_stops_the_release_before_the_slot_starts(self):
        result = self.run_deploy(STUB_FAIL="--dry-run$")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse([c for c in self.calls() if "up -d --no-deps" in c or "census" in c], self.calls())
        self.assertIn("api-a:8000", self.active())
        self.assertEqual((self.root / "active-slot").read_text().strip(), "a")
        self.assertIn(f"MIZAN_TAG={OLD}", (self.root / ".env").read_text())

    def test_a_failed_upgrade_once_the_release_serves_leaves_it_serving_and_says_so(self):
        result = self.run_deploy(STUB_FAIL="upgrade-documents --production$")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("the site documents were not upgraded", result.stderr)
        self.assertIn("api-b:8000", self.active())
        self.assertEqual((self.root / "active-slot").read_text().strip(), "b")
        self.assertIn(f"MIZAN_TAG={NEW}", (self.root / ".env").read_text())
        self.assertEqual((self.root / "prev-tag").read_text().strip(), OLD)

    def test_a_version_that_does_not_match_puts_the_edge_back(self):
        result = self.run_deploy(STUB_VERSION=OLD)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("did not answer", result.stderr)
        self.assertIn("api-a:8000", self.active())
        self.assertEqual((self.root / "active-slot").read_text().strip(), "a")
        calls = self.calls()
        self.assertFalse([c for c in calls if "stop api-a" in c], calls)
        self.assertEqual(len([c for c in calls if "nginx -s reload" in c]), 2, "switched and switched back")

    def test_the_edge_check_is_retried_before_it_is_called_a_fault(self):
        # One attempt cannot tell the reload race from a routing fault. The release retries for
        # 30 s; five failures in a row then the right tag has to be a successful release, not a
        # rollback. (The sleep binary is stubbed, so the 15 attempts cost nothing here.)
        counter = self.root / "version-calls"
        result = self.run_deploy(STUB_VERSION_FAILS="5", STUB_VERSION_COUNTER=str(counter))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(counter.read_text().strip(), "6", "five failures then the answer that counts")
        self.assertEqual((self.root / "active-slot").read_text().strip(), "b")
        self.assertIn("api-b:8000", self.active())
        self.assertTrue([c for c in self.calls() if "stop api-a web-a" in c], self.calls())

    def test_a_failed_edge_check_dumps_what_the_edge_knew(self):
        # The edge is the one part whose failure is invisible from outside. When the check gives
        # up, the job log has to carry the edge's own log, its nginx error log and the config it
        # loaded, or the next failure is guesswork.
        result = self.run_deploy(STUB_VERSION=OLD)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("== edge diagnostics", result.stderr)
        self.assertIn("docker logs", result.stderr)
        self.assertIn("/var/log/nginx/edge-error.log", result.stderr)
        self.assertIn("-- edge/active.conf as the edge last loaded it", result.stderr)
        self.assertIn("api-a:8000", result.stderr)
        self.assertTrue([c for c in self.calls() if "logs --tail 120 mizan-edge-1" in c], self.calls())
        self.assertTrue([c for c in self.calls() if "tail -n 200 /var/log/nginx/edge-error.log" in c], self.calls())
        self.assertIn("api-a:8000", self.active())
        self.assertEqual((self.root / "active-slot").read_text().strip(), "a")

    def test_the_edge_writes_its_runtime_errors_where_a_dump_can_read_them(self):
        # docker logs on this host shows the entrypoint's startup lines and nothing else: nginx's
        # own notices are below warn, so a `warn` stderr log filters out even a reload. The http
        # context therefore logs to a file at notice, and that file is what the dump reads.
        conf = (REPO / "deploy" / "server" / "edge" / "nginx.conf").read_text()
        self.assertIn("error_log /var/log/nginx/edge-error.log notice;", conf)
        http = conf.split("http {", 1)[1]
        self.assertIn("edge-error.log notice;", http)
        self.assertIn("tail -n 200 /var/log/nginx/edge-error.log", DEPLOY.read_text())

    def test_a_slot_left_running_by_a_dead_run_is_stopped_before_it_is_started(self):
        # A release cut off mid-flight (the SSH session closing kills the script, so abandon never
        # runs) leaves the idle slot up and importing. The next attempt must not "start" that
        # container and move the edge onto it: it clears the slot first.
        result = self.run_deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        cleared = self.index("stop api-b web-b")
        started = self.index("up -d --no-deps api-b web-b")
        self.assertLess(cleared, started, "the idle slot is cleared before it is started")
        # and the clearing happens before the edge moves, not after
        self.assertLess(cleared, self.index("exec -T edge nginx -s reload"))

    def test_the_old_slot_is_never_removed_as_an_orphan(self):
        # --remove-orphans would delete the slot that is still serving.
        self.assertNotIn("--remove-orphans", DEPLOY.read_text())

    def test_a_second_release_is_refused_while_one_holds_the_lock(self):
        lock = open(self.root / "deploy.lock", "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.run_deploy()
        finally:
            lock.close()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("another release holds", result.stderr)
        self.assertFalse([c for c in self.calls() if "up -d" in c])

    def test_a_host_without_the_edge_is_told_to_run_the_cutover(self):
        result = self.run_deploy(STUB_MISSING="mizan-edge-1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cutover-to-slots.sh", result.stderr)
        self.assertFalse([c for c in self.calls() if "up -d" in c])

    def test_a_fenced_host_does_not_release(self):
        (self.root / "fenced").write_text("2026-12-10 latitude is the primary\n")
        result = self.run_deploy()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("fenced", result.stderr)
        self.assertFalse([c for c in self.calls() if "up -d" in c])


class SlotsAndEdge(unittest.TestCase):
    """The compose file and the script must agree about the ports, or a release waits on the
    wrong one and calls a healthy slot dead."""

    def test_the_script_waits_on_the_ports_the_compose_file_publishes(self):
        compose = COMPOSE.read_text()
        script = DEPLOY.read_text()
        for slot, api, web in (("a", "18010", "18081"), ("b", "18011", "18082")):
            self.assertIn(f'127.0.0.1:{api}:8000', compose, f"api-{slot} port")
            self.assertIn(f'127.0.0.1:{web}:8080', compose, f"web-{slot} port")
            self.assertRegex(script, rf"API_PORT_{slot.upper()}={api}")
            self.assertRegex(script, rf"WEB_PORT_{slot.upper()}={web}")

    def test_only_the_edge_answers_on_the_names_and_ports_the_public_path_uses(self):
        # Traefik's services name http://api:8000 and http://web:8080 (routes.yaml, file provider). After the
        # cutover the edge has to answer there, or the site is dark the moment the legacy
        # containers stop, with routes in a file outside this repo.
        text = COMPOSE.read_text()
        edge = re.search(r"^  edge:\n(.*?)^  tunnel:", text, re.MULTILINE | re.DOTALL).group(1)
        self.assertIn("aliases: [api, web]", edge)
        self.assertIn('127.0.0.1:18000:8000', edge)
        self.assertIn('127.0.0.1:18080:8080', edge)
        conf = (REPO / "deploy" / "server" / "edge" / "nginx.conf").read_text()
        self.assertIn("listen 8000;", conf)
        self.assertIn("listen 8080;", conf)
        for block in re.findall(r"^  (api-[ab]|web-[ab]):\n(.*?)(?=^  \w|^  #|^volumes:|^$)", text, re.MULTILINE | re.DOTALL):
            self.assertNotIn(":18000:", block[1])
            self.assertNotIn(":18080:", block[1])

    def test_the_edge_fails_fast_instead_of_hanging(self):
        conf = (REPO / "deploy" / "server" / "edge" / "nginx.conf").read_text()
        self.assertIn("proxy_connect_timeout 2s", conf)
        self.assertIn("proxy_next_upstream off", conf)

    def test_the_storefront_hosts_name_no_slot(self):
        # The web container renders storefront hosts by proxying them to `api:8000`, which the
        # edge answers to. Naming a slot there would send them to a container a release stops.
        hosts = (REPO / "deploy" / "server" / "storefront-hosts.sh").read_text()
        self.assertIn("api:8000", hosts)
        self.assertNotRegex(hosts, r"api-[ab]:8000")


class CutoverOrder(unittest.TestCase):
    """The live release script must always match the live layout.

    Copying the slots script over /srv/mizan/deploy.sh before the cutover opens a window where a
    release runs the slots script against a box that still has one api and one web container.
    So the copy lands as deploy.slots.sh, and the cutover installs it as deploy.sh only after the
    edge has served a real request.
    """

    def setUp(self):
        self.script = (REPO / "deploy" / "server" / "cutover-to-slots.sh").read_text()
        self.docs = (REPO / "docs" / "deploy-homie.md").read_text()

    def test_the_release_script_is_installed_last(self):
        installed = self.script.index("cp deploy.slots.sh deploy.sh")
        verified = self.script.index("/api/version")
        self.assertLess(verified, installed, "deploy.sh is installed before the edge is proven")
        self.assertLess(self.script.index('cp "$SLOTS" compose.yaml'), installed)

    def test_the_live_script_is_kept_before_anything_changes(self):
        kept = self.script.index("cp deploy.sh deploy.legacy.sh")
        restore = self.script.index("Putting the box back")
        legacy_compose = self.script.index("cp compose.yaml \"$LEGACY\"") if "cp compose.yaml \"$LEGACY\"" in self.script else self.script.index("cp compose.yaml")
        self.assertLess(kept, restore, "the restore command is printed before the script is kept")
        self.assertLess(legacy_compose, restore)

    def test_the_restore_command_puts_the_single_slot_script_back(self):
        self.assertIn("cp deploy.legacy.sh deploy.sh", self.script)
        self.assertIn("cp deploy.legacy.sh deploy.sh", self.docs)

    def test_the_host_steps_never_copy_the_slots_script_over_the_live_one(self):
        self.assertIn("homie:/srv/mizan/deploy.slots.sh", self.docs)
        self.assertNotIn("homie:/srv/mizan/deploy.sh\n", self.docs)

    def test_the_edge_is_on_the_network_the_public_path_uses(self):
        # The aliases only resolve if the tunnel container is on the same network as the edge.
        # compose.yaml declares no top-level networks, so every service - the tunnel included -
        # joins the project default; the edge is the only one that names a network, to alias it.
        text = COMPOSE.read_text()
        self.assertNotRegex(text, r"(?m)^networks:")
        self.assertIn("aliases: [api, web]", text)
        tunnel = re.search(r"^  tunnel:\n(.*)", text, re.MULTILINE | re.DOTALL).group(1)
        self.assertNotIn("networks:", tunnel, "the tunnel must stay on the default network")

    def test_the_cutover_proves_the_names_before_it_installs_the_script(self):
        resolved = self.script.index("getent hosts")
        installed = self.script.index("cp deploy.slots.sh deploy.sh")
        legacy_removed = self.script.index("mizan-api-1 mizan-web-1")
        self.assertLess(legacy_removed, resolved)
        self.assertLess(resolved, installed)
        self.assertIn("mizan_default", self.script)
        self.assertIn("https://api.allmizan.live/api/version", self.script)

    def test_the_cutover_holds_the_release_lock(self):
        self.assertIn('exec 8>"$ROOT/deploy.lock"', self.script)
        self.assertIn("flock -n 8", self.script)

    def test_the_guard_is_restarted_after_the_cutover(self):
        # The docs hand these steps to someone else; the guard must not read active-slot before
        # the cutover has written it.
        cutover = self.docs.index("./cutover-to-slots.sh")
        guard = self.docs.index("systemctl restart mizan-guard")
        self.assertLess(cutover, guard)


class Cutover(unittest.TestCase):
    """The cutover on a host that is short of memory must stop before it changes anything."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "edge").mkdir()
        (self.root / "edge" / "active.conf").write_text(
            "upstream mizan_api { server api-a:8000; }\n"
            "upstream mizan_web { server web-a:8080; }\n"
        )
        (self.root / "edge" / "nginx.conf").write_text("# stub\n")
        (self.root / "compose.yaml").write_text("name: mizan\nservices:\n  api:\n    image: x:1\n")
        (self.root / "compose.slots.yaml").write_text("name: mizan\nservices:\n  edge:\n    image: nginx:1.27-alpine\n")
        (self.root / "deploy.sh").write_text("#!/bin/sh\necho legacy\n")
        (self.root / "deploy.slots.sh").write_text("#!/bin/sh\necho slots\n")
        (self.root / ".env").write_text(f"MIZAN_TAG={NEW}\n")
        self.meminfo = self.root / "meminfo"
        self.vmstat = self.root / "vmstat"
        self.vmstat.write_text("pswpin 0\npswpout 0\n")
        self.log = self.root / "calls.log"
        self.log.write_text("")
        self.stubs = self.root / "bin"
        self.stubs.mkdir()
        write(self.stubs / "docker", DOCKER_STUB)
        write(self.stubs / "curl", CURL_STUB)
        write(self.stubs / "sleep", SLEEP_STUB)

    def tearDown(self):
        self.tmp.cleanup()

    def meminfo_with(self, available_mb, swap_used_mb=772, free_mb=107, swap_total_mb=6144):
        # homie as measured: 1967 MB of RAM, 107 MB free against 648 MB available, 6 GB of swap
        # with 772 MB in use. `free` is the small number; the cutover has to decide on available.
        self.meminfo.write_text(
            f"MemTotal: {1967 * 1024} kB\nMemFree: {free_mb * 1024} kB\n"
            f"MemAvailable: {available_mb * 1024} kB\n"
            f"SwapTotal: {swap_total_mb * 1024} kB\n"
            f"SwapFree: {(swap_total_mb - swap_used_mb) * 1024} kB\n"
        )

    def run_cutover(self, *args, swapout=None, foreground=True):
        env = {
            "PATH": f"{self.stubs}:" + os.environ.get("PATH", "/usr/bin:/bin"),
            "MIZAN_HOME": str(self.root),
            "MEMINFO": str(self.meminfo),
            "VMSTAT": str(self.vmstat),
            "STUB_VMSTAT": str(self.vmstat),
            "SWAP_SAMPLE_SECONDS": "10",
            **({"STUB_SWAPOUT": str(swapout)} if swapout is not None else {}),
            "STUB_LOG": str(self.log),
            "STUB_TAG": NEW,
        }
        argv = ["sh", str(REPO / "deploy" / "server" / "cutover-to-slots.sh"), *args]
        # The script detaches by default so a 30 s SSH session cannot kill it halfway. These tests
        # drive what the script does, so they ask for the run inline and read its own output.
        if foreground:
            argv.append("--foreground")
        return subprocess.run(argv, capture_output=True, text=True, env=env, timeout=120)

    def calls(self):
        return [line for line in self.log.read_text().splitlines() if line]

    def test_it_refuses_to_start_on_a_box_that_cannot_take_the_peak(self):
        self.meminfo_with(available_mb=100)
        result = self.run_cutover()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Not enough memory", result.stderr)
        self.assertIn("available 100 MB", result.stdout)
        self.assertIn("needs", result.stdout)
        self.assertFalse([c for c in self.calls() if "up -d" in c], "it started containers anyway")
        self.assertEqual((self.root / "deploy.sh").read_text(), "#!/bin/sh\necho legacy\n")

    def test_the_threshold_is_measured_not_guessed(self):
        self.meminfo_with(available_mb=2000)
        result = self.run_cutover()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        # one slot (190) + the edge (5) + 64 margin
        self.assertIn("one API slot 190 MB", result.stdout)
        self.assertIn("the edge 5 MB", result.stdout)
        self.assertIn("needs 259 MB", result.stdout)

    def test_it_decides_on_available_and_says_so(self):
        # The box as it is: 107 MB free, 648 MB available. `free` would look like a refusal.
        self.meminfo_with(available_mb=648, free_mb=107)
        result = self.run_cutover()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("free 107 MB, available 648 MB, swap in use 772 MB of 6144 MB", result.stdout)
        self.assertIn("decides on available, not on free", result.stdout)

    def test_a_swapping_box_needs_the_flag(self):
        self.meminfo_with(available_mb=648, swap_used_mb=2000)
        result = self.run_cutover()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("over the 1536 MB this script accepts", result.stderr)
        self.assertIn("--allow-swap-pressure", result.stderr)
        self.assertFalse([c for c in self.calls() if "up -d" in c], "it started containers anyway")
        self.assertEqual((self.root / "deploy.sh").read_text(), "#!/bin/sh\necho legacy\n")
        # The same box goes through once whoever is on it says so.
        again = self.run_cutover("--allow-swap-pressure")
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)
        self.assertIn("--allow-swap-pressure was given", again.stdout)

    def test_pages_going_out_are_pressure_even_when_the_level_is_fine(self):
        # 772 MB of swap is old and quiet, but 8607 pages going out during the sample is the storm.
        self.meminfo_with(available_mb=648)
        result = self.run_cutover(swapout=8607)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("The box is swapping right now: 8607 pages out", result.stderr)
        self.assertNotIn("over the 1536 MB this script accepts", result.stderr)
        self.assertFalse([c for c in self.calls() if "up -d" in c], "it started containers anyway")
        again = self.run_cutover("--allow-swap-pressure", swapout=8607)
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)

    def test_the_memory_check_runs_before_anything_is_started(self):
        self.meminfo_with(available_mb=2000)
        self.run_cutover()
        calls = self.calls()
        measured = next(i for i, c in enumerate(calls) if "mizan-edge-preflight" in c and c.startswith("docker run"))
        started = next(i for i, c in enumerate(calls) if "up -d" in c)
        self.assertLess(measured, started)

    def test_the_default_run_detaches_and_says_where_to_follow_it(self):
        # The way onto the host is an SSH command with a 30 s wall clock; the cutover has to
        # outlive the session that starts it, and the caller has to be told where the run speaks.
        self.meminfo_with(available_mb=2000)
        result = self.run_cutover(foreground=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("started the cutover in the background: pid", result.stdout)
        log = self.root / "cutover.log"
        self.assertIn(str(log), result.stdout)
        for _ in range(150):
            if log.exists() and log.read_text().strip():
                break
            time.sleep(0.1)
        self.assertTrue(log.exists() and log.read_text().strip(), "the detached run writes cutover.log")
        # It is still writing in self.tmp; tearDown can't empty the folder until it ends.
        pid = result.stdout.split("in the background: pid", 1)[1].split()[0].strip(".,;:()")
        for _ in range(300):
            state = subprocess.run(["ps", "-o", "stat=", "-p", pid], capture_output=True, text=True).stdout.strip()
            if not state or state.startswith("Z"):
                break
            time.sleep(0.1)
        self.assertTrue(not state or state.startswith("Z"), "the detached run ends")


class Guard(unittest.TestCase):
    """The guard starts the API when it is down. While a release is moving the slots that race
    is what logged "marked for removal" and tried to start a container compose was replacing."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.log = self.root / "calls.log"
        self.log.write_text("")
        self.stubs = self.root / "bin"
        self.stubs.mkdir()
        write(self.stubs / "docker", DOCKER_STUB)
        write(self.stubs / "curl", CURL_STUB)
        self.env = self.root / "guard.env"
        self.env.write_text(
            "CF_TOKEN=t\nCF_ACCOUNT=a\nCF_TUNNEL=t\nCF_KV_NAMESPACE=k\n"
            f"STATE_DIR={self.root}\nINTERVAL=1\n"
            f"ROOT={self.root}\nSLOT_FILE={self.root / 'active-slot'}\n"
            f"DEPLOY_LOCK={self.root / 'deploy.lock'}\n"
        )

    def tearDown(self):
        self.tmp.cleanup()

    def run_guard(self, stopped, missing=""):
        env = {
            "PATH": f"{self.stubs}:" + os.environ.get("PATH", "/usr/bin:/bin"),
            "ENV_FILE": str(self.env),
            "STUB_LOG": str(self.log),
            "STUB_STOPPED": stopped,
            "STUB_MISSING": missing,
        }
        self.err = ""
        try:
            done = subprocess.run(["bash", str(GUARD)], capture_output=True, text=True, env=env, timeout=4)
            self.err = done.stderr
        except subprocess.TimeoutExpired as expired:
            self.err = (expired.stderr or b"").decode() if isinstance(expired.stderr, bytes) else (expired.stderr or "")
        return [line for line in self.log.read_text().splitlines() if line]

    def test_it_starts_the_slot_that_serves(self):
        (self.root / "active-slot").write_text("b\n")
        calls = self.run_guard("mizan-api-b-1")
        self.assertIn("docker start mizan-api-b-1", calls)

    def test_it_starts_nothing_while_a_release_holds_the_lock(self):
        (self.root / "active-slot").write_text("b\n")
        lock = open(self.root / "deploy.lock", "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            calls = self.run_guard("mizan-api-b-1")
        finally:
            lock.close()
        self.assertFalse([c for c in calls if c.startswith("docker start")], calls)

    def test_it_never_starts_a_legacy_container_when_a_slot_is_named(self):
        (self.root / "active-slot").write_text("b\n")
        calls = self.run_guard("mizan-api-b-1")
        self.assertIn("docker start mizan-api-b-1", calls)
        self.assertFalse([c for c in calls if c.strip() == "docker start mizan-api-1"], calls)

    def test_a_missing_slot_container_is_reported_once_and_not_papered_over(self):
        # With slots the container named by active-slot can be gone (a release moved the slot).
        # The guard must not fall back to the legacy name: it says so and leaves it to a release.
        (self.root / "active-slot").write_text("b\n")
        calls = self.run_guard("mizan-api-b-1", missing="mizan-api-b-1")
        self.assertFalse([c for c in calls if c.strip() == "docker start mizan-api-1"], calls)
        self.assertIn("cannot start mizan-api-b-1", self.err)
        self.assertEqual(self.err.count("cannot start mizan-api-b-1"), 1, self.err)

    def test_a_host_still_on_one_slot_keeps_its_container_name(self):
        calls = self.run_guard("mizan-api-1")
        self.assertIn("docker start mizan-api-1", calls)


if __name__ == "__main__":
    unittest.main()
