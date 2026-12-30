"""Updating an installed server to a newer release (#89, ADR-005 phase 2).

`mizan-server update` (run by an administrator on the server):
  1. the release Mizan Cloud offered at the last check-in (`--check` checks in first), verified
     with the licence public key (release prefix MZR1) and newer than this install;
  2. refuses while a till shift is open, unless --force (a LAN server mid-shift);
  3. downloads the release payload and checks its SHA-256;
  4. backs up the database;
  5. unpacks it outside the program folder (<data>/updates/<version>) and starts that version's
     `mizan-server apply-update` on its own, then follows it.

`apply-update` runs from the unpacked copy, so nothing it replaces is in use: it stops the
service, backs up again now that nothing is sold any more, moves the program folder aside (<program>.previous), copies the new one in (keeping
files the payload doesn't have, such as the desktop app), runs the migrations, writes VERSION, starts
the service and waits for it to answer. Any failure puts the previous folder back, restores the backup when
the migrations had started, and starts the old version again. Migrations that hang are a failure
too: they are followed while they run (`_watch`), and the log names each one. The outcome is kept in the
install's state (`last_update`), shown by `mizan-server status` and the app.

Mizan Setup run on a computer that has Mizan does the same (`engine.install_over`).
"""
from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import os
import secrets
import shutil
import signal
import subprocess
import time
import urllib.request
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from mizan_server import closed, postgres, service
from mizan_server.layout import EXE, IS_WINDOWS, Config, version

PLATFORM = "windows" if IS_WINDOWS else "linux"


# When the migrations count as hung. How long they take says little: on a slow computer with a big database
# one may rightly take hours. What counts is whether anything still moves.
WATCH_EVERY = 2.0
LOCK_WAIT = 5 * 60  # they wait for a lock and nothing else works: the service is stopped, nobody will let go of it
NOTHING_MOVES = 15 * 60  # no query running, started or ended, and no new step
OVERALL = 8 * 3600

# Windows doesn't move or delete a folder while a file in it is open. One stays open for a moment after its program
# ended, or while a virus scanner reads it, so "in use" is asked again for this many seconds before it is believed.
LET_GO = 120


class UpdateError(Exception):
    def __init__(self, message: str, why: str | None = None):
        super().__init__(message)
        self.why = why  # postgres.why


def _log(cfg: Config, message: str) -> None:
    line = f"{datetime.now(UTC).isoformat(timespec='seconds')} {message}"
    print(line, flush=True)
    try:
        (cfg.data / "logs").mkdir(parents=True, exist_ok=True)
        with open(cfg.data / "logs" / "update.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(p) if p.isdigit() else 0 for p in v.split("-")[0].split(".")) or (0,)


def offered_release() -> dict | None:
    """The verified release offer kept by the last check-in, if newer than this install."""
    from app.onprem import checkin, state
    from app.platform.licensing.keys import LicenceError

    offer = state.read_state().get("update_available") or {}
    if not offer.get("release"):
        return None
    try:
        release = checkin.verified_release(offer["release"])
    except LicenceError as e:
        raise UpdateError(f"The update offer isn't genuine: {e}") from None
    if release["platform"] != PLATFORM:
        raise UpdateError(f"The update offer is for {release['platform']}, not {PLATFORM}.")
    if _version_tuple(release["version"]) <= _version_tuple(version()):
        return None
    return release


def open_shifts(cfg: Config) -> int:
    """Till shifts still open (a LAN server shouldn't be updated mid-shift)."""
    started = not postgres.running(cfg)
    postgres.start(cfg)
    try:
        return postgres.open_shifts(cfg)
    finally:
        if started:
            postgres.stop(cfg)


def download(cfg: Config, release: dict) -> Path:
    folder = cfg.data / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"payload-{release['version']}-{release['platform']}.zip"
    if target.exists() and _sha256(target) == release["sha256"]:
        return target
    partial = target.with_suffix(".part")
    _log(cfg, f"Downloading {release['url']}")
    with urllib.request.urlopen(release["url"], timeout=60) as res, open(partial, "wb") as out:
        shutil.copyfileobj(res, out, 1024 * 1024)
    if _sha256(partial) != release["sha256"]:
        partial.unlink(missing_ok=True)
        raise UpdateError("The download doesn't match the release's checksum; nothing was changed.")
    os.replace(partial, target)
    return target


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def stage(cfg: Config, archive: Path, release: dict) -> Path:
    """Unpack the payload to <data>/updates/<version> (fresh), keeping executable bits."""
    target = cfg.data / "updates" / release["version"]
    if target.exists():
        shutil.rmtree(target)
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            path = Path(z.extract(info, target))
            mode = (info.external_attr >> 16) & 0o777
            if mode and not IS_WINDOWS:
                path.chmod(mode)
    staged_version = (target / "VERSION").read_text(encoding="utf-8").strip() if (target / "VERSION").exists() else ""
    if staged_version != release["version"] or not (target / "server" / f"mizan-server{EXE}").exists():
        raise UpdateError("The release payload is incomplete; nothing was changed.")
    for old in (cfg.data / "updates").iterdir():  # earlier releases' leftovers
        if old.is_dir() and old != target:
            shutil.rmtree(old, ignore_errors=True)
    return target


def backup_now(cfg: Config, *, to_go_back: bool = False) -> Path:
    """A database backup before updating (starting PostgreSQL for it if the service is stopped).
    to_go_back: the one a failed update puts back; it isn't cleaned away before the update is over."""
    from mizan_server.backup import run_backup

    started = False
    if not postgres.running(cfg):
        postgres.start(cfg)
        started = True
    try:
        return run_backup(cfg, None, before_update=to_go_back)
    finally:
        if started:
            postgres.stop(cfg)


def launch_apply(cfg: Config, staged: Path, backup: Path) -> None:
    """Start the release's own apply-update, detached. On Windows it waits for this process to end first:
    a running mizan-server.exe keeps its program folder from being moved."""
    exe = staged / "server" / f"mizan-server{EXE}"
    cmd = [str(exe), "--data-dir", str(cfg.data), "apply-update", "--from", str(staged), "--backup", str(backup)]
    if IS_WINDOWS:
        cmd += ["--wait-pid", str(os.getpid())]
    log = open(cfg.data / "logs" / "update.log", "a", encoding="utf-8")  # noqa: SIM115 (the child keeps it)
    if IS_WINDOWS:
        flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW
        subprocess.Popen(cmd, stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True)
    else:
        subprocess.Popen(cmd, stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True, close_fds=True)


def wait_for_exit(pid: int, timeout: float = 120) -> None:
    """Until process `pid` has ended (or `timeout`)."""
    if IS_WINDOWS:
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if handle:
            ctypes.windll.kernel32.WaitForSingleObject(handle, int(timeout * 1000))
            ctypes.windll.kernel32.CloseHandle(handle)
        return
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except OSError:
            return
        time.sleep(0.5)


def _record(outcome: dict) -> None:
    from app.onprem import state

    changes = {"last_update": outcome}
    if outcome.get("ok"):
        changes["update_available"] = None
    state.update_state(**changes)


def _wait_stopped(cfg: Config, whole: Path | None = None, timeout: float = 90) -> None:
    """Until the service and its database have stopped. whole: another version's program, whose pg_ctl also stops the
    database, for when the installed one was left half replaced and its own can't."""
    deadline = time.time() + timeout
    while time.time() < deadline and service.control(cfg, "status"):
        time.sleep(1)
    for program in filter(None, (cfg.install, whole)):
        with contextlib.suppress(postgres.PostgresError):
            postgres.stop(dataclasses.replace(cfg, install_dir=str(program)))


def _when_let_go(cfg: Config, step: Callable[[], None]) -> None:
    """Run `step`, which moves or deletes program files, until it goes through; its last OSError after LET_GO."""
    deadline, told = time.monotonic() + LET_GO, False
    while True:
        try:
            return step()
        except OSError as e:
            if time.monotonic() >= deadline:
                raise
            if not told:
                _log(cfg, f"The program's files are still in use ({e}); trying again for up to {LET_GO} seconds")
                told = True
            time.sleep(1)


def _migrate(cfg: Config) -> None:
    """The new version's schema and migrations (the install's own idempotent setup)."""
    from app.onprem import state

    key = state.licence_key()
    if not key:
        raise UpdateError("This install has no licence key.")
    exe = cfg.install / "server" / f"mizan-server{EXE}"
    args = [str(exe), "--data-dir", str(cfg.data), "setup-workspace"]
    # The password is only used when the workspace has no admin, which an installed one always has.
    given = {"licence": key, "admin-password": secrets.token_urlsafe(18)}
    env = {**os.environ, **cfg.app_environment(), "MIZAN_CONFIG": str(cfg.data / "config.json")}
    logs = cfg.data / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    out, err = logs / "migrate.out", logs / "migrate.err"
    with open(out, "wb") as o, open(err, "wb") as e:
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=o, stderr=e, env=env, start_new_session=not IS_WINDOWS,
                                creationflags=0x08000000 if IS_WINDOWS else 0)
        try:
            with contextlib.suppress(OSError), proc.stdin:  # ended already: its exit code says why
                proc.stdin.write(json.dumps(given).encode())
            _watch(cfg, proc, out)
        except BaseException:
            _end(proc)
            raise
    said, errors = (f.read_text(encoding="utf-8", errors="replace") for f in (out, err))
    lines = [ln for ln in said.splitlines() if ln.startswith("{")]
    result = json.loads(lines[-1]) if lines else {}
    if proc.returncode != 0 or not result.get("ok", False):
        raise UpdateError("Migrations failed: " + (result.get("error") or (errors or said).strip()[-500:]), why="database")


def _watch(cfg: Config, proc: subprocess.Popen, out: Path) -> None:
    """Follow the migrations until they end, naming each in the log. UpdateError when they have hung."""
    last, spent, quiet, told = time.monotonic(), 0.0, 0.0, 0.0
    before, logged, step = None, 0, "the start"
    while True:
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(WATCH_EVERY)
        ended = proc.poll() is not None  # asked before reading: what it wrote last is read too
        now = time.monotonic()
        passed, last = min(now - last, 15 * WATCH_EVERY), now  # a computer that slept hasn't been stuck
        spent += passed

        steps = [ln[6:] for ln in out.read_text(encoding="utf-8", errors="replace").splitlines() if ln.startswith("step: ")]
        for step in steps[logged:]:
            _log(cfg, f"Migrating: {step}")
        logged = len(steps)
        if ended:
            return
        found = postgres.sessions(cfg)
        waiting = [s for s in found if s["wait"] == "Lock"]
        working = any(s["state"] == "active" and s["wait"] != "Lock" for s in found)
        now_seen = (logged, [(s["pid"], s["changed"]) for s in found])
        quiet = 0.0 if working or now_seen != before else quiet + passed
        before = now_seen

        problem = None
        if waiting and quiet > LOCK_WAIT:
            holders = {pid for s in waiting for pid in s["blocked_by"]}
            held = "; ".join(s["query"] for s in found if s["pid"] in holders) or "another program"
            problem = f"waited {quiet / 60:.0f} minutes for a lock held by: {held}"
        elif quiet > NOTHING_MOVES:
            problem = f"did nothing for {quiet / 60:.0f} minutes"
        elif spent > OVERALL:
            problem = f"wasn't finished after {spent / 3600:.0f} hours"
        if problem:
            raise UpdateError(f"The migrations were stopped at {step}: it {problem}", why="database")
        if spent - told > 300:
            told = spent
            _log(cfg, f"Still at {step} after {spent / 60:.0f} minutes ({'waiting for a lock' if waiting else 'working' if working else 'quiet'})")


def _end(proc: subprocess.Popen) -> None:
    """Stop the migrations and whatever they started, and wait until they are gone."""
    if proc.poll() is not None:
        return
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        proc.wait(60)
    except subprocess.TimeoutExpired:
        pass  # its database sessions are ended before anything is put back


def _previous(cfg: Config) -> Path:
    return cfg.install.with_name(cfg.install.name + ".previous")


def mend(cfg: Config) -> None:
    """An update that was cut off (the power went) leaves the new program half copied, without its VERSION, and the
    old one whole beside it. The old one goes back, or the next update would take the half for it and delete the whole."""
    previous = _previous(cfg)
    if not (previous / "VERSION").exists() or (cfg.install / "VERSION").exists():
        return
    _log(cfg, f"An earlier update was cut off; putting {version_of(previous)} back")
    service.hold(cfg)
    _wait_stopped(cfg, previous)

    def put_back() -> None:
        if cfg.install.exists():
            shutil.rmtree(cfg.install)
        os.replace(previous, cfg.install)

    _when_let_go(cfg, put_back)


def _copy_program(staged: Path, install: Path) -> None:
    """All of it except VERSION: a folder that has one is a whole program."""
    shutil.copytree(staged, install, ignore=lambda folder, names: ["VERSION"] if Path(folder) == staged else [])


def _start(cfg: Config) -> bool:
    """Start the service afresh. One that came up while it was held uses a database that has been stopped since, and
    "start" leaves it so."""
    if service.control(cfg, "status"):
        _log(cfg, "Mizan had started by itself; stopping it first")
        service.hold(cfg)
        _wait_stopped(cfg)
    return service.control(cfg, "start")


def _local(cfg: Config) -> str:
    return f"{'https' if cfg.tls else 'http'}://127.0.0.1:{cfg.http_port}"


def _works(cfg: Config) -> bool:
    """The service answers, with its database, and signs people in."""
    from mizan_server.engine import _signs_in, _wait_healthy

    return _wait_healthy(_local(cfg)) and _signs_in(_local(cfg))


def _backup_stopped(cfg: Config, staged: Path) -> Path:
    """The backup a failed update goes back to: taken once the shop is stopped, so it holds the last sale."""
    try:
        return backup_now(cfg, to_go_back=True)
    except (postgres.PostgresError, OSError) as e:
        # Its own programs can't, e.g. a Setup before 1.0.5 stopped half way through replacing them.
        _log(cfg, f"{version_of(cfg.install)}'s own programs didn't back up ({e}); the new version's try")
        return backup_now(dataclasses.replace(cfg, install_dir=str(staged)), to_go_back=True)


def apply(cfg: Config, staged: Path, tell: Callable[[str], None] = lambda step: None, *, start: bool = False) -> bool:
    """Replace the program with `staged`; roll back on any failure. True if updated.
    `tell` hears each step's name. start: also when its service was stopped."""
    with closed.to_tills(cfg) as open_again:  # nothing sold from here on can be lost to the backup
        return _apply(cfg, staged, tell, start, open_again)


def _apply(cfg: Config, staged: Path, tell: Callable[[str], None], start: bool, open_again: Callable[[], None]) -> bool:
    from mizan_server.backup import among_the_others, kept_apart
    from mizan_server.engine import _wait_healthy

    mend(cfg)
    old_version = version_of(cfg.install)
    new_version = version_of(staged)
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    previous = _previous(cfg)
    tell("backup")
    _log(cfg, f"Updating {old_version} → {new_version}")

    # Installs without a service (--no-service, or run by hand) are updated in place; whoever
    # runs them starts the new version.
    managed = service.hold(cfg, steady=_wait_healthy(_local(cfg), timeout=1)) or start
    _wait_stopped(cfg, staged)

    def unchanged(message: str, why: str) -> bool:
        open_again()
        stopped = managed and not (_start(cfg) and _works(cfg))
        if stopped:
            message += " But it doesn't answer: restart the computer."
        _log(cfg, message)
        _record({"from": old_version, "to": new_version, "at": started_at, "ok": False, "error": message, "why": why, "stopped": stopped})
        return False

    try:
        backup = _backup_stopped(cfg, staged)
    except (postgres.PostgresError, OSError) as e:
        return unchanged(f"Nothing was changed: the database couldn't be backed up first ({str(e)[-200:]}). "
                         f"Mizan {old_version} is still installed, with all its data.",
                         "disk" if postgres.why(e) == "disk" else "backup")

    def set_aside() -> None:
        if previous.exists():
            shutil.rmtree(previous)
        os.replace(cfg.install, previous)

    tell("replace")
    service.close_app(cfg)
    try:
        _when_let_go(cfg, set_aside)
    except OSError as e:
        _log(cfg, f"The program's files stayed in use ({e})")
        among_the_others(backup)
        return unchanged(f"Nothing was changed: another program kept using Mizan's files. Mizan {old_version} is still installed, "
                         "with all its data. Close Mizan's windows on this computer, or restart it, then update again.", "in_use")

    migrated = False
    try:
        _copy_program(staged, cfg.install)
        for item in previous.iterdir():  # e.g. the desktop app, which the payload doesn't carry
            if item.name != "VERSION" and not (cfg.install / item.name).exists():
                (shutil.copytree if item.is_dir() else shutil.copy2)(item, cfg.install / item.name)
        service.carry(cfg, previous)
        if IS_WINDOWS:
            # As the installer does: PostgreSQL must be able to read its new programs.
            postgres.grant_windows_access(cfg)
        tell("database")
        postgres.start(cfg)
        migrated = True
        _migrate(cfg)
        postgres.stop(cfg)
        shutil.copy2(staged / "VERSION", cfg.install / "VERSION")
        if cfg.run_as:
            subprocess.run(["chown", "-R", f"{cfg.run_as}:{cfg.run_as}", str(cfg.data)], check=False)
        if managed:
            tell("start")
            if not _start(cfg):
                raise UpdateError("The service didn't start.", why="no_start")
            if not _works(cfg):
                raise UpdateError("The new version didn't answer.", why="no_answer")
    except Exception as e:  # anything: put the previous version back
        _log(cfg, f"Update failed ({e}); restoring {old_version}")
        if managed:
            service.hold(cfg)
        _wait_stopped(cfg)

        def put_back() -> None:
            if cfg.install.exists():
                shutil.rmtree(cfg.install)
            os.replace(previous, cfg.install)

        try:
            _when_let_go(cfg, put_back)
        except OSError as stuck:
            # Some file of the new version won't go: the old ones are copied over the rest, so the shop has its program.
            _log(cfg, f"The new version's files stayed in use ({stuck}); copying {old_version} over them")
            with contextlib.suppress(OSError):
                shutil.copytree(previous, cfg.install, dirs_exist_ok=True)
        error, restored = str(e)[:300], True
        if migrated:
            try:
                postgres.start(cfg)
                postgres.end_sessions(cfg)  # none of the new version's may still write
                postgres.restore(cfg, backup)
                postgres.stop(cfg)
            except postgres.PostgresError as failed:
                # The database is still the one the new version migrated, which the old one runs on too
                # (migrations stay backward compatible): start it, and say where the backup is.
                _log(cfg, f"The database wasn't restored ({failed}); its backup is {backup}")
                error += f" · the database wasn't restored; its backup is {backup}"
                if earlier := [str(copy) for copy in kept_apart(cfg) if copy != backup]:  # a second try's own backup is of what the first left
                    error += f" (from before earlier tries: {', '.join(earlier)})"
                restored = False
        open_again()  # the data is what it was: from here on nothing takes it back
        stopped = managed and not (_start(cfg) and _works(cfg))
        if restored and not stopped:
            among_the_others(backup)
        _log(cfg, f"Mizan {old_version} is installed again, but it doesn't answer" if stopped else f"Mizan {old_version} is back")
        _record({"from": old_version, "to": new_version, "at": started_at, "ok": False, "error": error,
                 "why": postgres.why(e), "stopped": stopped, "restored": restored})
        return False

    shutil.rmtree(previous, ignore_errors=True)
    among_the_others(backup)
    _log(cfg, f"Updated to {new_version}")
    _record({"from": old_version, "to": new_version, "at": started_at, "ok": True, "error": None})
    return True


def version_of(folder: Path) -> str:
    path = folder / "VERSION"
    return path.read_text(encoding="utf-8").strip() if path.exists() else "unknown"
