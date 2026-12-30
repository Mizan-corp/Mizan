#!/usr/bin/env python3
"""Smoke-test built installers on this machine (CI: Linux and Windows).

    python installer/ci_smoke.py

Uses installer/build/ output. Mints a throwaway licence signed with a key made
for this run, then:
0. the built server has everything the checkout has: module routes, event listeners,
   hooks, site sections, print templates, jobs (`mizan-server contents`);
1. single device, with sample data: `payload/server/mizan-server install`, run, health, sign-in, products and
   sales, then the shop's own work (walk.py);
2. LAN: the one-file `dist/MizanSetup-*` headless install (unpacks its embedded
   payload), run, HTTPS health, sign-in, products and sales, the tills' certificate download;
3. on that server: a restore over a database a newer version changed, the scheduled jobs it missed
   while it was off (each once), then an update;
4. the version shops download today, installed, worked with, updated to this build and walked again.
No background service is registered; everything lives in a temporary folder.

    python installer/ci_smoke.py --service

Only on a CI machine, as root or administrator, in the real folders with the real background service:
1. the published version, as a shop has it, updated to this build while its till sells: by the update it is
   offered, and by a new Mizan Setup run over it; then by one that can't start. No sale may be lost;
2. an update that can't start. The old version must be running again, on the data it had.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import zipfile
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from walk import Shop, before, close_shift, sells, walk

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"
WINDOWS = os.name == "nt"
EXE = ".exe" if WINDOWS else ""
RELEASES = "https://github.com/mizan-corp/mizan-releases/releases"
MODULES = ["inventory", "sales", "pos", "finance", "contacts", "purchases", "operations", "hr", "repairs"]
PASSWORD = "-Smoke1234!"  # starts with "-": it must never be taken for an option
UNVERIFIED = ssl._create_unverified_context()


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


PUBLIC = ""
while not PUBLIC.startswith("-"):  # one key in 64 does, and was once taken for an option: test with one every time
    KEY = Ed25519PrivateKey.generate()
    PUBLIC = b64(KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))
TEST_ARGS = ["--app-env", "development", "--cloud-url", "http://127.0.0.1:9", f"--licence-public-key={PUBLIC}"]


def licence(mode: str) -> str:
    now = datetime.now(UTC)
    payload = {
        "v": 1,
        "lid": str(uuid.uuid4()),
        "workspace": {"id": str(uuid.uuid4()), "name": f"Smoke {mode}", "slug": f"smoke-{mode}", "sector": "retail",
                      "scale": "small", "modules": MODULES, "palette": {"hue": 350, "name": "mizan"}},
        "owner": {"login": "owner", "full_name": "Smoke Test"},
        "mode": mode,
        "plan": "trial",
        "limits": {"max_users": 3, "max_branches": 1, "max_storage_mb": 1024, "max_monthly_sales": 100},
        "valid_until": (now + timedelta(days=30)).isoformat(),
        "issued_at": now.isoformat(),
    }
    body = f"MZN1.{b64(json.dumps(payload, separators=(',', ':')).encode())}"
    return f"{body}.{b64(KEY.sign(body.encode()))}"


def request(url: str, data: dict | None = None, token: str | None = None) -> tuple[int, bytes]:
    headers = {"Content-Type": "application/json"} if data else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data else None, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10, context=UNVERIFIED) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def wait_healthy(base: str, proc: subprocess.Popen, log: Path, timeout: float = 120) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"mizan-server run exited ({proc.returncode}):\n{log.read_text(encoding="utf-8", errors='replace')[-3000:]}")
        try:
            status, body = request(f"{base}/api/health")
            if status == 200 and json.loads(body).get("status") == "ok":
                return
        except OSError:
            pass
        time.sleep(1.5)
    raise SystemExit(f"{base} didn't become healthy:\n{log.read_text(encoding="utf-8", errors='replace')[-3000:]}")


def check_contents(server: Path) -> list[str]:
    """The built server against the checkout it was built from. 1.0.2 had every module's manifest and none
    of their routes, and passed everything else here. Returns the build's scheduled jobs."""
    def ask(cmd: list[str]) -> dict:
        r = subprocess.run([*cmd, "contents"], cwd=HERE / "server", text=True, encoding="utf-8", errors="replace", capture_output=True)
        lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
        if r.returncode != 0 or not lines:
            raise SystemExit(f"contents of {cmd[0]} failed ({r.returncode}):\n{r.stderr[-3000:]}")
        return json.loads(lines[-1])

    print("\n▸ contents: the build against the checkout", flush=True)
    built, checkout = ask([str(server)]), ask([sys.executable, "-m", "mizan_server"])
    for what, expected in checkout.items():
        lost, extra = sorted(set(expected) - set(built[what])), sorted(set(built[what]) - set(expected))
        if lost or extra:
            raise SystemExit(f"contents: {what}: {len(built[what])} in the build, {len(expected)} in the checkout; "
                             f"missing {lost[:5]}, unexpected {extra[:5]}")
        if not expected and what != "errors":
            raise SystemExit(f"contents: the checkout has no {what}: this check is looking in the wrong place")
    print("✔ contents: " + ", ".join(f"{len(v)} {k}" for k, v in built.items()), flush=True)
    return built["jobs"]


def check_modules(name: str, base: str, token: str) -> None:
    """Signed in, the shop's own pages answer."""
    for path in ("/api/products", "/api/sales"):
        status, body = request(f"{base}{path}", token=token)
        if status != 200:
            raise SystemExit(f"{name}: {path} answered {status}: {body[:300]!r}")


def check(name: str, cmd: list[str], env: dict, base: str, home: Path, server: Path, lan: bool,
          then: Callable[[], None] | None = None) -> None:
    print(f"\n▸ {name}: install", flush=True)
    r = subprocess.run(cmd, env=env, text=True, encoding="utf-8", errors="replace", capture_output=True)
    print(r.stdout[-2500:], r.stderr[-2500:], sep="\n")
    if r.returncode != 0:
        for f in home.parent.glob("progress.jsonl"):
            print(f.read_text(encoding="utf-8", errors="replace")[-3000:])
        pgbin = server.parent.parent / "pgsql" / "bin"
        v = subprocess.run([str(pgbin / f"initdb{EXE}"), "--version"], capture_output=True, text=True)
        print(f"diagnostics: initdb --version → {v.returncode:#x} {v.stdout.strip()} {v.stderr.strip()}")
        print(f"diagnostics: {len(list(pgbin.glob('*')))} files in {pgbin}: {sorted(f.name for f in pgbin.glob('*.dll'))[:40]}")
        raise SystemExit(f"{name}: install failed ({r.returncode})")

    print(f"▸ {name}: run", flush=True)
    log = home / "run.log"
    with open(log, "w") as out:
        proc = subprocess.Popen([str(server), "run"], env=env, stdout=out, stderr=subprocess.STDOUT)
    try:
        wait_healthy(base, proc, log)
        status, body = request(f"{base}/api/auth/login", {"username": "owner", "password": PASSWORD})
        if status != 200 or "access_token" not in json.loads(body):
            raise SystemExit(f"{name}: sign-in failed ({status}): {body[:300]!r}")
        check_modules(name, base, json.loads(body)["access_token"])
        status, _ = request(f"{base}/")
        if status != 200:
            raise SystemExit(f"{name}: the app page returned {status}")
        if lan:
            status, _ = request(f"{base}/api/onprem/ca.crt")
            if status != 200:
                raise SystemExit(f"{name}: certificate download returned {status}")
            if "zeroconf isn't installed" in log.read_text(encoding="utf-8", errors="replace"):
                raise SystemExit(f"{name}: the build is missing zeroconf (mizan.local)")
        st = subprocess.run([str(server), "status", "--json"], env=env, text=True, encoding="utf-8", errors="replace", capture_output=True)
        info = json.loads(st.stdout)
        if info.get("licence", {}).get("status") != "active":
            raise SystemExit(f"{name}: licence isn't active: {st.stdout}")
        bk = subprocess.run([str(server), "backup"], env=env, text=True, encoding="utf-8", errors="replace", capture_output=True)
        if bk.returncode != 0:
            raise SystemExit(f"{name}: backup failed: {bk.stdout}{bk.stderr}")
        print(f"✔ {name}: healthy, sign-in, products and sales, licence active, backup", flush=True)
        if then:
            then()
    finally:
        proc.terminate()
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            proc.kill()
        pg_ctl = server.parent.parent / "pgsql" / "bin" / f"pg_ctl{EXE}"
        subprocess.run([str(pg_ctl), "stop", "-D", str(home / "pg"), "-m", "fast"], capture_output=True)


def signed_release(release: dict) -> str:
    """A release offer as Mizan Cloud signs it (licence key, release prefix MZR1)."""
    body = f"MZR1.{b64(json.dumps(release, separators=(',', ':')).encode())}"
    return f"{body}.{b64(KEY.sign(body.encode()))}"


BROKEN_MIGRATION = "29991231_01_changes_the_data.sql"


def newer_payload(install_dir: Path, tmp: Path, broken: bool) -> tuple[str, Path]:
    """This build with a bumped VERSION. broken: see update_to_newer."""
    current = (install_dir / "VERSION").read_text(encoding="utf-8").strip()
    parts = current.split("-")[0].split(".")
    newer = ".".join([*parts[:-1], str(int(parts[-1]) + 1)])
    archive = tmp / f"payload-{newer}{'-broken' if broken else ''}.zip"
    payload = BUILD / "payload"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(payload.rglob("*")):
            if f.is_file() and f.name != "VERSION":
                info = zipfile.ZipInfo.from_file(f, f.relative_to(payload).as_posix())
                info.compress_type = zipfile.ZIP_DEFLATED
                data = f.read_bytes()
                if broken and f.name == "manifest.json" and "app" in f.parts:
                    data = json.dumps({**json.loads(data), "category": "none"}).encode()
                z.writestr(info, data)
        if broken:
            core = next(payload.rglob("app/platform/core/manifest.json"))
            z.writestr(zipfile.ZipInfo.from_file(core, core.relative_to(payload).with_name("migrations").as_posix() + "/" + BROKEN_MIGRATION),
                       "UPDATE products SET name = name || ' ?'; CREATE TABLE left_by_a_broken_version (id integer);")
        info = zipfile.ZipInfo.from_file(payload / "VERSION", "VERSION")  # by name alone it's its owner's to read, not the service's
        z.writestr(info, newer)
    return newer, archive


def update_to_newer(env: dict, home: Path, install_dir: Path, tmp: Path, *, broken: bool = False, force: bool = False) -> tuple[str, dict, str]:
    """Offer this build with a bumped VERSION, as Mizan Cloud does, and take it with `mizan-server update --yes`.
    Returns the version offered, the recorded outcome and the log. broken: it changes the shop's data and tables, and then
    refuses to start, since a manifest with `category` isn't mounted (system_api/router.py)."""
    newer, archive = newer_payload(install_dir, tmp, broken)
    release = {"version": newer, "platform": "windows" if WINDOWS else "linux", "url": archive.as_uri(),
               "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(), "notes": "smoke test"}
    state_file = home / "mizan" / "state.json"
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    state["update_available"] = {"version": newer, "release": signed_release(release)}
    state_file.write_text(json.dumps(state), encoding="utf-8")

    r = subprocess.run([str(install_dir / "server" / f"mizan-server{EXE}"), "update", "--yes", *(["--force"] if force else [])],
                       env=env, text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=900)
    print(r.stdout[-3000:], r.stderr[-3000:], sep="\n")
    # On Windows the command hands over and returns at once: wait for the outcome.
    log, last = home / "logs" / "update.log", {}
    deadline = time.time() + (600 if WINDOWS else 10)
    while time.time() < deadline and last.get("to") != newer:
        time.sleep(3)
        state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
        last = state.get("last_update") or {}
    said = log.read_text(encoding="utf-8", errors="replace")[-4000:] if log.exists() else ""
    if last.get("to") != newer:
        raise SystemExit(f"update: its outcome isn't in {state_file} ({r.returncode}), which holds {sorted(state)}:\n{said}")
    return newer, last, said


def check_update(env: dict, base: str, home: Path, install_dir: Path, tmp: Path, taken: int) -> None:
    """#89: update to a release one version newer, then run it: healthy, sign-in, version shown. `taken`: the
    database's port, which another program has all the while."""
    print("\n▸ update: to a newer release", flush=True)
    current = (install_dir / "VERSION").read_text(encoding="utf-8").strip()
    newer, last, said = update_to_newer(env, home, install_dir, tmp)
    if not last.get("ok"):
        raise SystemExit(f"update failed: {last.get('error')}\n{said}")
    if (install_dir / "VERSION").read_text(encoding="utf-8").strip() != newer:
        raise SystemExit("update: the program folder wasn't replaced")

    server = install_dir / "server" / f"mizan-server{EXE}"
    run_log = home / "run-updated.log"
    with open(run_log, "w") as out:
        proc = subprocess.Popen([str(server), "run"], env=env, stdout=out, stderr=subprocess.STDOUT)
    try:
        wait_healthy(base, proc, run_log)
        status, body = request(f"{base}/api/auth/login", {"username": "owner", "password": PASSWORD})
        if status != 200:
            raise SystemExit(f"update: sign-in after the update failed ({status}): {body[:300]!r}")
        check_modules("update", base, json.loads(body)["access_token"])
        st = json.loads(subprocess.run([str(server), "status", "--json"], env=env, text=True, encoding="utf-8",
                                       errors="replace", capture_output=True).stdout)
        if st.get("version") != newer or not (st.get("last_update") or {}).get("ok"):
            raise SystemExit(f"update: status doesn't show the update: {st}")
        if (port := listening_port(home)) == taken:
            raise SystemExit(f"update: the database listens on {port}, which another program has")
        print(f"✔ update: {current} → {newer}, healthy, sign-in, data kept, with the database on {port} while {taken} was taken", flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            proc.kill()
        pg_ctl = install_dir / "pgsql" / "bin" / f"pg_ctl{EXE}"
        subprocess.run([str(pg_ctl), "stop", "-D", str(home / "pg"), "-m", "fast"], capture_output=True)


def published_zip(tmp: Path) -> Path:
    """The version shops download today: the one most of them update from."""
    here = os.environ.get("MIZAN_SMOKE_PUBLISHED")  # its payload-*.zip, when it is already on this computer
    if here:
        archive = Path(here)
    else:
        with urllib.request.urlopen(f"{RELEASES}/latest", timeout=60) as r:
            tag = r.url.rsplit("/", 1)[-1]
        name = f"payload-{tag.removeprefix('v')}-{'windows' if WINDOWS else 'linux'}.zip"
        with urllib.request.urlopen(f"{RELEASES}/download/{tag}/SHA256SUMS.txt", timeout=60) as r:
            wanted = dict(reversed(line.split()) for line in r.read().decode().splitlines())[name]
        archive = tmp / name
        urllib.request.urlretrieve(f"{RELEASES}/download/{tag}/{name}", archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != wanted:
            raise SystemExit(f"published: {name} isn't what SHA256SUMS.txt says")
    return archive


def published(tmp: Path) -> Path:
    """The same, unpacked."""
    archive, folder = published_zip(tmp), tmp / "published"
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            path = Path(z.extract(info, folder))
            if (mode := (info.external_attr >> 16) & 0o777) and not info.is_dir():
                path.chmod(mode)
    return folder


@contextlib.contextmanager
def running(install_dir: Path, env: dict, base: str, home: Path, log: str) -> Iterator[None]:
    with open(home / log, "w") as out:
        proc = subprocess.Popen([str(install_dir / "server" / f"mizan-server{EXE}"), "run"], env=env, stdout=out, stderr=subprocess.STDOUT)
    try:
        wait_healthy(base, proc, home / log)
        yield
    finally:
        proc.terminate()
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            proc.kill()
        subprocess.run([str(install_dir / "pgsql" / "bin" / f"pg_ctl{EXE}"), "stop", "-D", str(home / "pg"), "-m", "fast"], capture_output=True)


@contextlib.contextmanager
def file_in_use(install_dir: Path, home: Path, seconds: float = 8) -> Iterator[None]:
    """Windows: a program file another program has open when the update comes to move the folder, and for a while after."""
    if not WINDOWS:
        yield
        return
    log, over = home / "logs" / "update.log", threading.Event()

    def hold() -> None:
        with open(install_dir / "VERSION", encoding="utf-8"):
            while not over.wait(0.5):
                if log.exists() and "trying again" in log.read_text(encoding="utf-8", errors="replace"):
                    over.wait(seconds)
                    return

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        yield
    finally:
        over.set()
        holder.join()


def check_published_update(tmp: Path) -> None:
    """A shop that installed the published version, tried it on the sample data, made some of it its own and sold."""
    install_dir, home, base = published(tmp), tmp / "from-published", "http://127.0.0.1:47902"
    was = (install_dir / "VERSION").read_text(encoding="utf-8").strip()
    print(f"\n▸ from the published version ({was}) to this build", flush=True)
    env = {**environment(tmp), "MIZAN_HOME": str(home), "MIZAN_ADMIN_PASSWORD": PASSWORD}
    r = subprocess.run([str(install_dir / "server" / f"mizan-server{EXE}"), "install", "--licence", licence("desktop"), "--port", "47902",
                        "--admin-username", "owner", "--no-service", "--demo", *TEST_ARGS],
                       env=env, text=True, encoding="utf-8", errors="replace", capture_output=True)
    if r.returncode != 0:
        raise SystemExit(f"{was}: install failed ({r.returncode}):\n{r.stdout[-2500:]}\n{r.stderr[-2500:]}")
    with running(install_dir, env, base, home, "run-published.log"):
        shop = Shop(base, PASSWORD, UNVERIFIED)
        mine = before(shop)
        sells(shop, mine)
        close_shift(shop)
    with file_in_use(install_dir, home):
        newer, last, said = update_to_newer(env, home, install_dir, tmp)
    if not last.get("ok"):
        raise SystemExit(f"{was} → this build: {last.get('error')}\n{said}")
    if WINDOWS and "trying again" not in (home / "logs" / "update.log").read_text(encoding="utf-8", errors="replace"):
        raise SystemExit(f"{was} → this build: a file was in use, and the update didn't wait for it\n{said}")
    with running(install_dir, env, base, home, "run-from-published.log"):
        walk(f"{was} updated to this build", Shop(base, PASSWORD, UNVERIFIED), mine)
    print(f"✔ {was} → {newer}: updated, and walked", flush=True)


def environment(tmp: Path) -> dict:
    """This process's, without a way to a Mizan already on this computer: its shortcuts and its user service are under the home folder."""
    if WINDOWS:
        return dict(os.environ)
    apart = {k: v for k, v in os.environ.items() if k not in ("XDG_RUNTIME_DIR", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "DBUS_SESSION_BUS_ADDRESS", "MIZAN_CONFIG")}
    (tmp / "home").mkdir(exist_ok=True)
    return {**apart, "HOME": str(tmp / "home")}


def listening_port(home: Path) -> int:
    return int((home / "pg" / "postmaster.pid").read_text(encoding="utf-8", errors="replace").splitlines()[3])


@contextlib.contextmanager
def port_taken(home: Path, install_dir: Path) -> Iterator[int]:
    """Another program has the database's port, as one that connects somewhere may."""
    subprocess.run([str(install_dir / "pgsql" / "bin" / f"pg_ctl{EXE}"), "stop", "-D", str(home / "pg"), "-m", "fast"], capture_output=True)
    port = json.loads((home / "config.json").read_text(encoding="utf-8"))["db_port"]
    with socket.socket() as other:
        if not WINDOWS:  # the database's own closed connections keep it for a minute
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        other.bind(("127.0.0.1", port))
        other.listen()
        yield port


@contextlib.contextmanager
def slow_restore(what: str, home: Path, seconds: int = 25) -> Iterator[None]:
    """The update inside fails, and putting the backup back takes longer than the system waits before it starts a crashed
    service again (10 s on Windows, 5 on Linux), as a big shop's does. So that start falls while the database is up for
    the restore every time: the old version came back on a database that was then stopped under it."""
    cfg = json.loads((home / "config.json").read_text(encoding="utf-8"))
    log, over, held = home / "logs" / "update.log", threading.Event(), []

    def failures() -> int:
        return log.read_text(encoding="utf-8", errors="replace").count("Update failed") if log.exists() else 0

    def hold() -> None:
        # The payload's own psql: one from the program's folder would keep it from being moved. Creating a database waits for the lock.
        cmd = [str(BUILD / "payload" / "pgsql" / "bin" / f"psql{EXE}"), "-h", "127.0.0.1", "-p", str(cfg["db_port"]), "-U", "mizan", "-d", "postgres",
               "-qtA", "-v", "ON_ERROR_STOP=1", "-c", f"BEGIN; LOCK TABLE pg_database IN SHARE MODE; SELECT 1 FROM pg_sleep({seconds}); "
               "SELECT 'waiting: ' || count(*) FROM pg_locks WHERE relation = 'pg_database'::regclass AND NOT granted; COMMIT"]
        while not over.wait(0.1):
            if failures() == before:
                continue
            r = subprocess.run(cmd, text=True, encoding="utf-8", errors="replace", capture_output=True,
                               env={**os.environ, "PGPASSWORD": cfg["db_password"], "PGCONNECT_TIMEOUT": "2"})
            if r.returncode == 0 and "waiting: 0" not in r.stdout:
                held.append(r.stdout.strip())
                return

    before = failures()
    holder = threading.Thread(target=hold)
    holder.start()
    try:
        yield
    finally:
        over.set()
        holder.join()
    if not held:
        raise SystemExit(f"{what}: the restore wasn't held, so a start in the middle of it wasn't tried")


def psql(home: Path, install_dir: Path, sql: str) -> str:
    cfg = json.loads((home / "config.json").read_text(encoding="utf-8"))
    r = subprocess.run([str(install_dir / "pgsql" / "bin" / f"psql{EXE}"), "-h", "127.0.0.1", "-p", str(listening_port(home)), "-U", "mizan",
                        "-d", "mizan", "-qtA", "-v", "ON_ERROR_STOP=1", "-f", "-"], input=sql, text=True, encoding="utf-8", errors="replace",
                       capture_output=True, env={**os.environ, "PGPASSWORD": cfg["db_password"], "PGCLIENTENCODING": "UTF8"})
    if r.returncode != 0:
        raise SystemExit(f"psql failed ({r.returncode}): {r.stderr[-1500:]}")
    return r.stdout.strip()


def check_restore(env: dict, home: Path, install_dir: Path) -> None:
    """A restore makes the database exactly what the backup held, whatever a newer version added since: what
    an update that fails after its migrations relies on."""
    print("\n▸ restore: over a database a newer version changed", flush=True)

    def run(*args: str) -> None:
        r = subprocess.run([str(install_dir / "server" / f"mizan-server{EXE}"), *args], env=env, text=True, encoding="utf-8",
                           errors="replace", capture_output=True)
        if r.returncode != 0:
            raise SystemExit(f"mizan-server {args[0]} failed ({r.returncode}):\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")

    run("backup")  # leaves PostgreSQL running
    backup = max((home / "backups").glob("mizan-*.dump"))
    psql(home, install_dir, "CREATE TABLE newer_version (user_id uuid PRIMARY KEY REFERENCES users(id)); "
         "INSERT INTO newer_version SELECT id FROM users; UPDATE users SET full_name = 'after the backup'")
    run("restore", str(backup))
    left = psql(home, install_dir, "SELECT coalesce(to_regclass('newer_version')::text, 'no table'), "
                "(SELECT count(*) FROM users WHERE full_name = 'after the backup'), (SELECT count(*) > 0 FROM users)")
    if left != "no table|0|t":
        raise SystemExit(f"restore: the database isn't what the backup held: {left}")
    print("✔ restore: the database is what the backup held", flush=True)


def check_jobs(env: dict, base: str, home: Path, install_dir: Path, jobs: list[str]) -> None:
    """A shop's computer that was off for days: on again, the server runs what it missed, each job once. A restart
    runs none of it again."""
    print("\n▸ scheduled jobs: after days off", flush=True)
    server = install_dir / "server" / f"mizan-server{EXE}"
    due = set(jobs) - {"enforce_subscription_expiry", "owner_billing_reminders"}  # Mizan Cloud's own
    psql(home, install_dir, """
        UPDATE tenants SET created_at = now() - interval '40 days';
        INSERT INTO expenses (tenant_id, amount, description, date, status, is_recurring, recurring_interval)
            SELECT id, 100, 'Rent', current_date - 35, 'draft', true, 'monthly' FROM tenants;
        INSERT INTO shifts (tenant_id, cashier_id, warehouse_id, status, initial_amount, started_at)
            SELECT t.id, (SELECT id FROM users LIMIT 1), (SELECT id FROM warehouses LIMIT 1), 'open', 0, now() - interval '2 days' FROM tenants t;
        INSERT INTO automation_job_logs (id, job_name, status, duration_ms, items_processed, message)
            VALUES (gen_random_uuid(), 'recurring_expenses', 'running', 0, 0, 'switched off in the middle');""")

    def runs() -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for line in psql(home, install_dir, "SELECT job_name, status FROM automation_job_logs ORDER BY start_time").splitlines():
            name, status = line.split("|")
            found.setdefault(name, []).append(status)
        return found

    for start in ("on again", "restarted"):
        log = home / f"run-jobs-{start.split()[0]}.log"
        with open(log, "w") as out:
            proc = subprocess.Popen([str(server), "run"], env=env, stdout=out, stderr=subprocess.STDOUT)
        try:
            wait_healthy(base, proc, log)
            if start == "restarted":
                time.sleep(30)  # it looks 10 seconds after it starts
            for _ in range(60):
                found = runs()
                if due <= {n for n, statuses in found.items() if "running" not in statuses}:
                    break
                time.sleep(2)
            expected = {n: ["failed", "success"] if n == "recurring_expenses" else ["success"] for n in due}
            found["community_webhooks"] = found.get("community_webhooks", [])[:1]  # hourly: its next one may come meanwhile
            if found != expected:
                raise SystemExit(f"scheduled jobs, {start}: {found}\nnot {expected}\n"
                                 f"{log.read_text(encoding='utf-8', errors='replace')[-3000:]}")
            left = psql(home, install_dir, "SELECT (SELECT count(*) FROM expenses WHERE description = 'Rent'), "
                                           "(SELECT count(*) FROM shifts WHERE status = 'open')")
            if left != "2|0":
                raise SystemExit(f"scheduled jobs, {start}: expenses and open shifts are {left}, not 2|0")
        finally:
            proc.terminate()
            try:
                proc.wait(30)
            except subprocess.TimeoutExpired:
                proc.kill()
    print(f"✔ scheduled jobs: {len(due)} ran once each after days off, none again after a restart", flush=True)


def contents_of_database(home: Path, install_dir: Path) -> dict[str, str]:
    """Every table → a hash of its rows, and the schema's own. A CHECK counts by its name: PostgreSQL writes
    the same rule in another form once it has been dumped and restored."""
    names = psql(home, install_dir, "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1").splitlines()
    rows = psql(home, install_dir, "\n".join(
        f"SELECT '{n}', md5(coalesce(string_agg(t::text, E'\\n' ORDER BY t::text), '')) FROM public.\"{n}\" t;" for n in names)
        + "\nSELECT 'the schema', md5(string_agg(c, E'\\n' ORDER BY c)) FROM (SELECT table_name || column_name || data_type AS c FROM "
        "information_schema.columns WHERE table_schema = 'public' UNION ALL SELECT conrelid::regclass || conname || "
        "CASE contype WHEN 'c' THEN '' ELSE pg_get_constraintdef(oid) END FROM pg_constraint WHERE connamespace = 'public'::regnamespace "
        "UNION ALL SELECT tablename || indexname FROM pg_indexes WHERE schemaname = 'public') s;")
    return dict(line.split("|", 1) for line in rows.splitlines())


def built_setup() -> Path:
    setup = next((BUILD / "dist").glob(f"MizanSetup-*{EXE}" if WINDOWS else "MizanSetup-*-linux"), None)
    if not setup:
        raise SystemExit("No dist/MizanSetup-* built")
    return setup


def setup_holding(archive: Path, out: Path) -> Path:
    """The Mizan Setup built here, with another payload in it (build.py, package_setup)."""
    built = built_setup().read_bytes()
    program, payload = built[: int.from_bytes(built[-24:-16], "little")], archive.read_bytes()
    out.write_bytes(program + payload + b"MZNSETUP" + b"".join(n.to_bytes(8, "little") for n in (len(program), len(payload), 0)))
    out.chmod(0o755)
    return out


class Till(threading.Thread):
    """A till that goes on selling. What it was told is sold must be there afterwards, whatever happened meanwhile."""

    def __init__(self, base: str) -> None:
        super().__init__(daemon=True)
        self.shop, self.sold, self.closed = Shop(base, PASSWORD, UNVERIFIED), [], threading.Event()
        self.branch = self.shop("GET", "/stock/warehouses")[0]["id"]
        if not any(s["status"] == "open" for s in self.shop("GET", "/shifts")):
            self.shop("POST", "/shifts/open", {"warehouse_id": self.branch, "initial_amount": "0"})
        self.goods = [p for p in self.shop.products() for _ in range(int(float(p["current_qty"] or 0)))]

    def run(self) -> None:
        for p in self.goods:
            sale = {"warehouse_id": self.branch, "local_id": str(uuid.uuid4()), "paid_amount": p["retail_price"],
                    "items": [{"product_id": p["id"], "qty": "1", "unit_price": p["retail_price"]}]}
            told = len(self.sold)
            while len(self.sold) == told:  # refused or no answer: Mizan is closed for the update. It sends the sale again, as a till does
                if self.closed.is_set():
                    return
                with contextlib.suppress(AssertionError, OSError):
                    self.sold.append(self.shop("POST", "/sales", sale)["id"])
                time.sleep(0.4)

    def close(self) -> list[str]:
        self.closed.set()
        self.join(90)
        return self.sold


def came_to_its_start(what: str, home: Path) -> None:
    """The broken version had changed the shop's data before it failed: going back means the backup too."""
    said = (home / "logs" / "update.log").read_text(encoding="utf-8", errors="replace").rsplit("Updating ", 1)[-1]
    if BROKEN_MIGRATION not in said or "didn't answer" not in said:
        raise SystemExit(f"{what}: it didn't fail at its start, after its migrations:\n{said[-3000:]}")


def check_shop_that_sells(tmp: Path) -> None:
    """The version shops run today, with its service, brought to this build while its till sells: by the update it is
    offered, and by a new Mizan Setup run over it. Then by one that can't start, and over a half replaced program."""
    print("\n▸ a shop that sells while it is updated", flush=True)
    if not os.environ.get("CI"):
        raise SystemExit("--service installs the real `mizan` service: only on a CI machine")
    install_dir = Path(os.environ["ProgramFiles"]) / "Mizan" if WINDOWS else Path("/opt/mizan")
    home = Path(os.environ["ProgramData"]) / "Mizan" if WINDOWS else Path("/var/lib/mizan")
    server, base = install_dir / "server" / f"mizan-server{EXE}", "http://127.0.0.1:47900"
    env = {**os.environ, "MIZAN_INSTALL_DIR": str(install_dir)}
    ours = (BUILD / "payload" / "VERSION").read_text(encoding="utf-8").strip()
    sold: list[str] = []

    def run(setup: Path, *args: str, **more: str) -> subprocess.CompletedProcess:
        r = subprocess.run([str(setup), "install", *args], env={**env, **more}, text=True, encoding="utf-8", errors="replace",
                           capture_output=True, timeout=1200)
        print(r.stdout[-2500:], r.stderr[-2500:], sep="\n", flush=True)
        return r

    def is_this_build() -> bool:
        """Its number may be the published one's: the program's own files say it."""
        return all((install_dir / f).read_bytes() == (BUILD / "payload" / f).read_bytes()
                   for f in (Path("web/index.html"), Path("server") / f"mizan-server{EXE}"))

    def whole(what: str, version: str) -> None:
        for _ in range(60):
            with contextlib.suppress(AssertionError, OSError):
                shop = Shop(base, PASSWORD, UNVERIFIED)
                break
            time.sleep(2)
        else:
            raise SystemExit(f"{what}: {base} doesn't answer or sign in")
        lost = []
        for sale in sold:
            try:
                shop("GET", f"/sales/{sale}")
            except AssertionError as e:
                lost.append(str(e))
        if lost:
            raise SystemExit(f"{what}: {len(lost)} of {len(sold)} sales are lost: {lost[:3]}")
        info = json.loads(subprocess.run([str(server), "status", "--json"], env=env, text=True, encoding="utf-8", errors="replace",
                                         capture_output=True).stdout)
        if info.get("version") != version or not info.get("service_running"):
            raise SystemExit(f"{what}: {version} doesn't run as a service: {info}")
        if left := [n for n in (".new", ".previous") if install_dir.with_name(install_dir.name + n).exists()]:
            raise SystemExit(f"{what}: {left} left behind")
        print(f"  ✔ {what}: {version} runs, with all {len(sold)} sales", flush=True)

    @contextlib.contextmanager
    def selling(what: str) -> Iterator[None]:
        till = Till(base)
        till.start()
        yield
        if len(new := till.close()) < 3:
            raise SystemExit(f"{what}: only {len(new)} sales were made during it: that proves nothing")
        sold.extend(new)

    def install_published() -> str:
        sold.clear()
        # As on a new computer: over the program an uninstall leaves, today's Setup asks its own version to replace it,
        # and the published one can't.
        for _ in range(30):
            if not install_dir.exists():
                break
            shutil.rmtree(install_dir, ignore_errors=True)  # on Windows it is let go a moment after the uninstall
            time.sleep(1)
        if run(old, "--licence", licence("desktop"), "--port", "47900", "--admin-username", "owner", "--demo", *TEST_ARGS,
               MIZAN_ADMIN_PASSWORD=PASSWORD).returncode:
            raise SystemExit("a shop that sells: the published version wasn't installed")
        return (install_dir / "VERSION").read_text(encoding="utf-8").strip()

    def remove() -> None:
        if subprocess.run([str(server), "uninstall", "--delete-data", "--yes"], env=env).returncode:
            raise SystemExit("a shop that sells: it wasn't uninstalled")

    old = setup_holding(published_zip(tmp), tmp / f"MizanSetup-published{EXE}")
    was = install_published()
    what = f"{was}, the update it is offered"
    with selling(what):
        newer, last, said = update_to_newer(env, home, install_dir, tmp, force=True)
    if last.get("ok") is not True:
        raise SystemExit(f"{what}: {last}\n{said}")
    whole(what, newer)
    if not is_this_build():
        raise SystemExit(f"{what}: the program isn't this build's")
    remove()

    was, what = install_published(), f"{was} → {ours}, by Mizan Setup"
    if is_this_build():
        raise SystemExit(f"{what}: the published program is this build's already, so this proves nothing")
    window = None
    if WINDOWS:  # the Mizan window stays open: any program that runs from the folder holds it
        (install_dir / "Mizan.exe").write_bytes((Path(os.environ["SystemRoot"]) / "System32" / "PING.EXE").read_bytes())
        window = subprocess.Popen([str(install_dir / "Mizan.exe"), "-n", "3600", "127.0.0.1"], stdout=subprocess.DEVNULL)
    with selling(what):
        if run(built_setup()).returncode:
            raise SystemExit(f"{what}: it failed")
    whole(what, ours)
    if not is_this_build():
        raise SystemExit(f"{what}: the program isn't this build's")
    if window:
        window.wait(5)  # Setup closed it, or this raises

    newer, archive = newer_payload(install_dir, tmp, broken=True)
    what = f"{newer} can't start, by Mizan Setup"
    tables = contents_of_database(home, install_dir)["the schema"]
    with selling(what), slow_restore(what, home):
        r = run(setup_holding(archive, tmp / f"MizanSetup-broken{EXE}"))
        if r.returncode == 0 or f"{ours} is back as it was" not in r.stdout + r.stderr:
            raise SystemExit(f"{what}: it answered {r.returncode}")
    came_to_its_start(what, home)
    whole(what, ours)
    if contents_of_database(home, install_dir)["the schema"] != tables:
        raise SystemExit(f"{what}: its tables are still there")

    # What a Setup before 1.0.5 left: it wrote over the running programs and stopped half way. The shop sells on.
    what = "a program left half replaced"
    (install_dir / "pgsql" / "bin" / f"pg_ctl{EXE}").write_bytes(b"half")
    with selling(what):
        if run(built_setup()).returncode:
            raise SystemExit(f"{what}: it wasn't mended")
    whole(what, ours)
    remove()


def check_failed_update(tmp: Path) -> None:
    """A shop's own install, service and all, offered a version that can't start."""
    print("\n▸ failed update: with the background service", flush=True)
    if not os.environ.get("CI"):
        raise SystemExit("--service installs the real `mizan` service: only on a CI machine")
    setup = built_setup()
    install_dir = Path(os.environ["ProgramFiles"]) / "Mizan" if WINDOWS else Path("/opt/mizan")
    home = Path(os.environ["ProgramData"]) / "Mizan" if WINDOWS else Path("/var/lib/mizan")
    server, base = install_dir / "server" / f"mizan-server{EXE}", "http://127.0.0.1:47900"
    env = {**os.environ, "MIZAN_INSTALL_DIR": str(install_dir), "MIZAN_ADMIN_PASSWORD": PASSWORD}

    def logs() -> str:
        return "\n".join(f"--- {f.name}\n{f.read_text(encoding='utf-8', errors='replace')[-2000:]}"
                         for f in sorted((home / "logs").glob("*")) if f.is_file())

    def signed_in() -> str:
        for _ in range(60):
            try:
                status, body = request(f"{base}/api/auth/login", {"username": "owner", "password": PASSWORD})
                if status == 200:
                    return json.loads(body)["access_token"]
            except OSError:
                pass
            time.sleep(2)
        raise SystemExit(f"failed update: {base} doesn't answer or sign in\n{logs()}")

    r = subprocess.run([str(setup), "install", "--licence", licence("desktop"), "--port", "47900", "--admin-username", "owner",
                        *TEST_ARGS],
                       env=env, text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=1200)
    print(r.stdout[-1500:], r.stderr[-1500:], sep="\n")
    if r.returncode != 0:
        raise SystemExit(f"failed update: the install failed ({r.returncode})\n{logs()}")
    status, body = request(f"{base}/api/products", {"name": "Kept", "retail_price": "10"}, token=signed_in())
    if status not in (200, 201):
        raise SystemExit(f"failed update: adding a product answered {status}: {body[:300]!r}")

    # What a restart writes by itself (jobs, sessions) says nothing about the update.
    before = contents_of_database(home, install_dir)
    # The administrator's commands run as root; the service must still read what they write.
    if subprocess.run([str(server), "backup-to", str(home / "copies")], env=env).returncode != 0:
        raise SystemExit("failed update: the folder for copies of the backups wasn't set")
    if subprocess.run([str(server), "restart"], env=env).returncode != 0:
        raise SystemExit("failed update: the service didn't restart")
    signed_in()
    after_restart = contents_of_database(home, install_dir)
    # The scheduled jobs' log neither: an hourly one may come during the update.
    quiet = {n: h for n, h in after_restart.items() if before.get(n) == h and n not in ("automation_job_logs", "automation_schedules")}
    if missing := {"the schema", "schema_migrations", "products", "tenants", "warehouses", "safes"} - set(quiet):
        raise SystemExit(f"failed update: a restart alone changed {sorted(missing)}")

    current = (install_dir / "VERSION").read_text(encoding="utf-8").strip()
    with slow_restore("failed update", home):
        newer, last, said = update_to_newer(env, home, install_dir, tmp, broken=True)
    print(said)
    if last.get("ok") is not False or last.get("stopped"):
        raise SystemExit(f"failed update: {newer} can't start and was recorded as {last}")
    came_to_its_start("failed update", home)
    if (now := (install_dir / "VERSION").read_text(encoding="utf-8").strip()) != current:
        raise SystemExit(f"failed update: the program folder holds {now}, not {current}")
    status, body = request(f"{base}/api/products", token=signed_in())
    if status != 200 or b"Kept" not in body:
        raise SystemExit(f"failed update: products answered {status} without the product: {body[:300]!r}")
    found = contents_of_database(home, install_dir)
    if changed := sorted(n for n, h in quiet.items() if found.get(n) != h):
        raise SystemExit(f"failed update: the data isn't what it was: {changed}")
    info = json.loads(subprocess.run([str(server), "status", "--json"], env=env, text=True, encoding="utf-8", errors="replace",
                                     capture_output=True).stdout)
    if not info.get("service_running") or info.get("version") != current:
        raise SystemExit(f"failed update: the service isn't running {current}: {info}")
    # The outcome is there for the shop to see, also once the service has written its own state again.
    state: dict = {}
    for _ in range(60):
        state = json.loads((home / "mizan" / "state.json").read_text(encoding="utf-8"))
        if (state.get("last_check_in_attempt_at") or "") > last["at"]:
            break
        time.sleep(2)
    else:
        raise SystemExit(f"failed update: the service hasn't checked in since: {state}")
    if (state.get("last_update") or {}).get("to") != newer or not state.get("update_available"):
        raise SystemExit(f"failed update: the service lost what the update wrote; its state holds {sorted(state)}")
    print(f"✔ failed update: {current} is running again; {len(quiet)} of {len(found)} tables compared, all as they were "
          f"({last.get('error')})", flush=True)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="mizan-smoke-"))
    if "--service" in sys.argv[1:]:
        check_shop_that_sells(tmp)
        check_failed_update(tmp)
        return 0

    server = BUILD / "payload" / "server" / f"mizan-server{EXE}"
    jobs = check_contents(server)

    # 1. Single device, from the payload folder.
    home = tmp / "desktop" / "new-account" / "mizan"  # none of the folders above it exist, as on a new account
    env = {**environment(tmp), "MIZAN_HOME": str(home), "MIZAN_ADMIN_PASSWORD": PASSWORD}

    def worked() -> None:
        shop = Shop("http://127.0.0.1:47900", PASSWORD, UNVERIFIED)
        walk("a new install", shop, before(shop))

    check("single device", [str(server), "install", "--licence", licence("desktop"), "--port", "47900", "--admin-username", "owner",
                            "--no-service", "--demo", *TEST_ARGS],
          env, "http://127.0.0.1:47900", home, server, lan=False, then=worked)

    # 2. LAN, from the one-file Mizan Setup.
    setup = built_setup()
    home, install_dir = tmp / "lan", tmp / "lan-program"
    env = {**environment(tmp), "MIZAN_HOME": str(home), "MIZAN_INSTALL_DIR": str(install_dir), "MIZAN_ADMIN_PASSWORD": PASSWORD}
    # The job the setup window runs, as it hands it to its elevated copy on Windows.
    options, progress = tmp / "options.json", tmp / "progress.jsonl"
    options.write_text(json.dumps({"licence": licence("lan"), "admin_password": PASSWORD, "admin_username": "owner",
                                   "install_dir": str(install_dir), "port": 8543, "demo": False, "extra_args": ["--no-service", *TEST_ARGS]}), encoding="utf-8")
    progress.touch()
    check("LAN (MizanSetup)", [str(setup), "--elevated-install", str(options), str(progress)],
          env, "https://127.0.0.1:8543", home, install_dir / "server" / f"mizan-server{EXE}", lan=True)
    check_restore(env, home, install_dir)
    check_jobs(env, "https://127.0.0.1:8543", home, install_dir, jobs)
    with port_taken(home, install_dir) as taken:
        check_update(env, "https://127.0.0.1:8543", home, install_dir, tmp, taken)
    check_published_update(tmp)

    print("\n✔ Smoke test passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
