"""Updating an installed server (#89): staging, download checks, apply and roll back.

The service, PostgreSQL, migrations and health check are faked; files are real (tmp_path).
"""
import asyncio
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import types
import zipfile
from pathlib import Path

import pytest

from mizan_server import backup, closed, postgres, service, update
from mizan_server.layout import EXE, IS_WINDOWS, Config


REAL_CONTROL = service.control
REAL_BACKUP_NOW = update.backup_now


def make_cfg(tmp_path: Path, program: str = "1.0.0") -> Config:
    install = tmp_path / "program"
    (install / "server").mkdir(parents=True)
    (install / "VERSION").write_text(program)
    (install / "server" / f"mizan-server{EXE}").write_text("old")
    (install / "Mizan.exe").write_text("desktop app")  # not in payloads: must survive updates
    data = tmp_path / "data"
    (data / "logs").mkdir(parents=True)
    return Config(mode="desktop", install_dir=str(install), data_dir=str(data), http_host="127.0.0.1",
                  http_port=47800, tls=False, db_port=55432, db_password="x")


def payload_zip(version: str, *, executable: bool = True, with_server: bool = True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("VERSION", version)
        if with_server:
            info = zipfile.ZipInfo(f"server/mizan-server{EXE}")
            info.external_attr = (0o755 if executable else 0o644) << 16
            z.writestr(info, "new")
        z.writestr("web/index.html", "<html>new</html>")
    return buf.getvalue()


@pytest.fixture()
def fakes(monkeypatch, tmp_path):
    calls = {"service": [], "pg": [], "restored": None, "records": [], "migrate": 0, "backup": []}
    running = {"on": True}

    def control(cfg, action):
        calls["service"].append(action)
        if action in ("start", "stop"):
            running["on"] = action == "start"
            return True
        return running["on"]

    def backup_now(cfg, **_):
        calls["backup"].append((running["on"], cfg.install_dir))
        return tmp_path / "b.dump"

    monkeypatch.setattr(update, "backup_now", backup_now)
    monkeypatch.setattr(service, "control", control)
    monkeypatch.setattr(postgres, "start", lambda cfg: calls["pg"].append("start"))
    monkeypatch.setattr(postgres, "stop", lambda cfg: calls["pg"].append("stop"))
    monkeypatch.setattr(postgres, "end_sessions", lambda cfg: calls["pg"].append("end_sessions"))
    monkeypatch.setattr(postgres, "restore", lambda cfg, src: calls["pg"].append("restore") or calls.__setitem__("restored", src))
    monkeypatch.setattr(update, "_record", lambda outcome: calls["records"].append(outcome))

    def migrate(cfg):
        calls["migrate"] += 1

    monkeypatch.setattr(update, "_migrate", migrate)
    import mizan_server.engine as engine

    monkeypatch.setattr(engine, "_wait_healthy", lambda url, timeout=90: True)
    monkeypatch.setattr(engine, "_signs_in", lambda url: True, raising=False)
    return calls


def test_stage_unpacks_with_exec_bits_and_checks_the_version(tmp_path):
    cfg = make_cfg(tmp_path)
    archive = tmp_path / "p.zip"
    archive.write_bytes(payload_zip("1.1.0"))
    staged = update.stage(cfg, archive, {"version": "1.1.0"})
    assert (staged / "VERSION").read_text() == "1.1.0"
    if not IS_WINDOWS:
        assert os.access(staged / "server" / "mizan-server", os.X_OK)
    with pytest.raises(update.UpdateError):
        update.stage(cfg, archive, {"version": "1.2.0"})  # says 1.1.0 inside
    archive.write_bytes(payload_zip("1.1.0", with_server=False))
    with pytest.raises(update.UpdateError):
        update.stage(cfg, archive, {"version": "1.1.0"})


def test_download_checks_the_checksum(tmp_path):
    cfg = make_cfg(tmp_path)
    src = tmp_path / "release.zip"
    src.write_bytes(payload_zip("1.1.0"))
    good = {"version": "1.1.0", "platform": update.PLATFORM, "url": src.as_uri(),
            "sha256": hashlib.sha256(src.read_bytes()).hexdigest()}
    assert update.download(cfg, good).read_bytes() == src.read_bytes()
    bad = {**good, "version": "1.1.1", "sha256": "0" * 64}
    with pytest.raises(update.UpdateError):
        update.download(cfg, bad)
    assert not list((cfg.data / "updates").glob("*1.1.1*"))  # nothing half-downloaded left


def test_apply_replaces_the_program_and_keeps_the_desktop_app(tmp_path, fakes):
    cfg = make_cfg(tmp_path)
    archive = tmp_path / "p.zip"
    archive.write_bytes(payload_zip("1.1.0"))
    staged = update.stage(cfg, archive, {"version": "1.1.0"})
    assert update.apply(cfg, staged) is True
    assert (cfg.install / "VERSION").read_text() == "1.1.0"
    assert (cfg.install / "server" / f"mizan-server{EXE}").read_text() == "new"
    assert (cfg.install / "Mizan.exe").read_text() == "desktop app"
    assert not cfg.install.with_name("program.previous").exists()
    assert fakes["migrate"] == 1 and fakes["restored"] is None
    assert fakes["service"][:2] == ["status", "stop"] and "start" in fakes["service"]
    assert fakes["records"][-1] == {**fakes["records"][-1], "from": "1.0.0", "to": "1.1.0", "ok": True}


def test_a_failed_migration_rolls_back_program_and_database(tmp_path, fakes, monkeypatch):
    cfg = make_cfg(tmp_path)
    archive = tmp_path / "p.zip"
    archive.write_bytes(payload_zip("1.1.0"))
    staged = update.stage(cfg, archive, {"version": "1.1.0"})

    def broken(cfg):
        raise update.UpdateError("Migrations failed: boom")

    monkeypatch.setattr(update, "_migrate", broken)
    assert update.apply(cfg, staged) is False
    assert (cfg.install / "VERSION").read_text() == "1.0.0"
    assert (cfg.install / "server" / f"mizan-server{EXE}").read_text() == "old"
    assert fakes["restored"] == tmp_path / "b.dump"
    assert fakes["service"][-1] == "start"  # the old version runs again
    last = fakes["records"][-1]
    assert last["ok"] is False and "boom" in last["error"]


def test_an_unhealthy_new_version_rolls_back(tmp_path, fakes, monkeypatch):
    import mizan_server.engine as engine

    cfg = make_cfg(tmp_path)
    archive = tmp_path / "p.zip"
    archive.write_bytes(payload_zip("1.1.0"))
    staged = update.stage(cfg, archive, {"version": "1.1.0"})
    monkeypatch.setattr(engine, "_wait_healthy", lambda url, timeout=90: False)
    assert update.apply(cfg, staged) is False
    assert (cfg.install / "VERSION").read_text() == "1.0.0"


def test_a_roll_back_that_can_t_restore_still_starts_the_old_version(tmp_path, fakes, monkeypatch):
    cfg = make_cfg(tmp_path)
    archive = tmp_path / "p.zip"
    archive.write_bytes(payload_zip("1.1.0"))
    staged = update.stage(cfg, archive, {"version": "1.1.0"})

    def unreadable(cfg, source):
        raise postgres.PostgresError("pg_restore failed")

    monkeypatch.setattr(postgres, "restore", unreadable)
    import mizan_server.engine as engine

    monkeypatch.setattr(engine, "_wait_healthy", lambda url, timeout=90: False)
    assert update.apply(cfg, staged) is False
    assert (cfg.install / "VERSION").read_text() == "1.0.0"
    assert fakes["service"][-1] == "start"
    error = fakes["records"][-1]["error"]
    assert "didn't answer" in error and str(tmp_path / "b.dump") in error  # both what failed and where the data is


def test_nobody_is_connected_when_the_old_data_is_put_back(tmp_path, fakes, monkeypatch):
    cfg = make_cfg(tmp_path)
    archive = tmp_path / "p.zip"
    archive.write_bytes(payload_zip("1.1.0"))
    staged = update.stage(cfg, archive, {"version": "1.1.0"})

    def hung(cfg):
        raise update.UpdateError("The migrations were stopped at v9: it did nothing for 15 minutes")

    monkeypatch.setattr(update, "_migrate", hung)
    assert update.apply(cfg, staged) is False
    assert fakes["pg"][-4:] == ["start", "end_sessions", "restore", "stop"]
    assert fakes["service"][-1] == "start" and "v9" in fakes["records"][-1]["error"]


# ── A service the system starts again by itself ─────────────────────────────────────────────

class WindowsService:
    """WinSW and Windows' service manager as the smoke test's logs show them, on a clock of its own: a program that
    crashes is started again 10 s later, and a "stop" in between answers "already stopped" and doesn't call it off. A
    stop in the first moment of a start answers "stopped", and the program comes up, crashes and is started again."""
    CRASHES_AFTER, AGAIN_AFTER, STARTING = 2.4, 10.0, 0.6

    def __init__(self, cfg: Config, restore_takes: float):
        self.cfg, self.restore_takes = cfg, restore_takes
        self.now = 0.0
        self.runs = self.database = True
        self.crash = self.again = None
        self.starts: list[tuple[float, str]] = []
        self.answers_at_all = False  # the new version: it doesn't crash, answers the tills, and is never well
        self.sold: list[tuple[float, str]] = []
        self.up_at = self.judged_later = 0.0
        self.ran_into_it = False

    def program(self) -> str:
        file = self.cfg.install / "server" / f"mizan-server{EXE}"
        return file.read_text() if file.exists() else ""

    def come_up(self, by: str) -> None:
        self.starts.append((self.now, by))
        self.runs = self.database = True  # `run` starts the database, or uses the one it finds
        self.up_at = self.now
        self.crash = self.now + self.CRASHES_AFTER if self.program() == "new" and not self.answers_at_all else None

    def sell(self) -> None:
        """A till that never stops trying. A version that serves refuses while an update is under way (closed.py)."""
        if self.runs and self.database and self.crash is None and not closed.now(self.cfg):
            self.sold.append((self.now, self.program()))

    def sleep(self, seconds: float) -> None:
        end = self.now + seconds
        self.sell()
        while (due := min((t for t in (self.crash, self.again) if t is not None and t <= end), default=None)) is not None:
            self.now = due
            if due == self.crash:
                self.crash, self.runs, self.again = None, False, due + self.AGAIN_AFTER
            else:
                self.again = None
                if self.program() and not self.runs:
                    self.come_up("Windows")
            self.sell()
        self.now = end
        self.sell()

    def winsw(self, cmd: list[str], **_) -> subprocess.CompletedProcess:
        action = cmd[1]
        self.sleep(0.5)
        said = {"status": "Started" if self.runs else "Stopped", "start": "", "stop": ""}[action]
        if action == "start":
            if self.runs:
                said = "Service 'Mizan' has already started."
            else:
                self.come_up("the updater")
        elif action == "stop":
            said = "stopped successfully" if self.runs else "Service 'Mizan' has already stopped."
            self.runs = False
            if self.now - self.up_at >= self.STARTING:
                self.crash = None
        return subprocess.CompletedProcess([action], 0, said, "")

    def database_is(self, on: bool) -> None:
        self.sleep(1)
        self.database = on

    def back_up(self, cfg: Config, **_) -> Path:
        self.backed_up = self.now
        self.sleep(3)
        return self.cfg.data / "b.dump"

    def restore(self, cfg: Config, source: Path) -> None:
        assert self.database, "restored into a database that isn't running"
        self.restoring, self.ran_into_it = self.now, self.runs
        self.sleep(self.restore_takes)
        self.restored = self.now

    def works(self, url: str, timeout: float = 90) -> bool:
        until = self.now + timeout + (self.judged_later if timeout > 1 else 0)
        while self.now < until:
            if self.runs and self.database and self.program() == "old":
                return True
            self.sleep(1.5)
        return False


@pytest.fixture()
def windows(tmp_path, fakes, monkeypatch):
    """A Windows shop on 1.0.0, offered a 1.1.0 that can't start."""
    import mizan_server.engine as engine

    cfg = make_cfg(tmp_path)
    archive = tmp_path / "p.zip"
    archive.write_bytes(payload_zip("1.1.0"))
    staged = update.stage(cfg, archive, {"version": "1.1.0"})
    for program in (cfg.install, staged):
        (program / "server" / "mizan-service.exe").write_text("WinSW")

    def make(restore_takes: float) -> WindowsService:
        w = WindowsService(cfg, restore_takes)
        w.staged = staged
        clock = types.SimpleNamespace(sleep=w.sleep, monotonic=lambda: w.now, time=lambda: w.now)
        for module in (service, update):
            monkeypatch.setattr(module, "time", clock, raising=False)
        monkeypatch.setattr(service, "IS_WINDOWS", True)
        monkeypatch.setattr(service, "control", REAL_CONTROL)
        monkeypatch.setattr(service, "subprocess", types.SimpleNamespace(run=w.winsw, CompletedProcess=subprocess.CompletedProcess))
        monkeypatch.setattr(service, "close_app", lambda cfg: None)
        monkeypatch.setattr(postgres, "start", lambda cfg: w.database_is(True))
        monkeypatch.setattr(postgres, "stop", lambda cfg: w.database_is(False))
        monkeypatch.setattr(postgres, "restore", w.restore)
        monkeypatch.setattr(update, "backup_now", w.back_up)
        monkeypatch.setattr(engine, "_wait_healthy", w.works)
        return w

    return make


@pytest.mark.parametrize("restore_takes", [0.5, 4, 8, 12, 20, 45])
def test_the_old_version_has_its_database_whenever_windows_starts_it_again(windows, fakes, restore_takes):
    """The start Windows still owed fell while the database was up for the restore; then the database was stopped under
    it. Nobody could sign in, and the update had said that the old version was back."""
    w = windows(restore_takes)
    assert update.apply(w.cfg, w.staged) is False
    assert w.program() == "old" and w.runs and w.database
    assert w.starts[-1][1] == "the updater"
    last = fakes["records"][-1]
    assert (last["ok"], last["why"], last["stopped"]) == (False, "no_answer", False)


@pytest.mark.parametrize("new_version", ["crashes", "answers, but is never well"])
@pytest.mark.parametrize("somebody_starts_it", [False, True])
def test_nothing_is_sold_between_the_backup_and_the_end_of_the_restore(windows, monkeypatch, new_version, somebody_starts_it):
    """Such a sale is in the database that the backup replaces, and the till was told it was saved."""
    w = windows(20)
    w.answers_at_all = new_version != "crashes"
    if somebody_starts_it:
        restore = w.restore
        monkeypatch.setattr(postgres, "restore", lambda cfg, source: w.come_up("somebody") or restore(cfg, source))
    w.sleep(1)
    assert w.sold  # before the update it sells
    assert update.apply(w.cfg, w.staged) is False
    w.sleep(1)
    assert [sale for sale in w.sold if w.backed_up <= sale[0] < w.restored] == []
    assert w.sold[-1] == (w.now, "old") and not (w.cfg.data / "updating").exists()  # and it sells again


def test_the_new_version_sells_once_it_is_kept(windows, monkeypatch):
    w = windows(1)
    w.answers_at_all = True
    monkeypatch.setattr("mizan_server.engine._wait_healthy", lambda url, timeout=90: w.sleep(5) or True)
    assert update.apply(w.cfg, w.staged) is True
    assert not [sale for sale in w.sold if sale[1] == "new"]  # not while it was judged
    w.sleep(1)
    assert w.sold[-1] == (w.now, "new")


def test_a_server_refuses_tills_while_an_update_holds_it(tmp_path):
    cfg = make_cfg(tmp_path)

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})

    def ask(method: str, path: str) -> int:
        said = []

        async def send(message):
            said.append(message)

        asyncio.run(closed.guard(app, cfg)({"type": "http", "method": method, "path": path}, None, send))
        return said[0]["status"]

    asked = [("POST", "/api/sales"), ("GET", "/api/products"), ("GET", "/api/health"), ("POST", "/api/auth/login")]
    assert [ask(*a) for a in asked] == [200] * 4
    with closed.to_tills(cfg) as open_again:
        assert [ask(*a) for a in asked] == [503, 503, 200, 200]
        open_again()
        assert ask(*asked[0]) == 200


def test_an_updater_that_dies_doesn_t_leave_the_shop_closed(tmp_path):
    cfg = make_cfg(tmp_path)
    held = subprocess.Popen([sys.executable, "-c", "import sys, time; from pathlib import Path; from types import SimpleNamespace; from mizan_server import closed\n"
                             "with closed.to_tills(SimpleNamespace(data=Path(sys.argv[1]))): print('held', flush=True); time.sleep(60)", str(cfg.data)],
                            stdout=subprocess.PIPE, text=True, env={**os.environ, "PYTHONPATH": str(Path(update.__file__).parents[1])})
    assert held.stdout.readline() == "held\n" and closed.now(cfg)
    held.kill()
    held.wait(10)
    assert (cfg.data / "updating").exists() and not closed.now(cfg)


@pytest.mark.parametrize("later", [i / 4 for i in range(52)])
def test_no_moment_of_the_crashing_lets_a_start_into_the_restore(windows, fakes, later):
    """Wherever in the 12.4 s from one start to the next the updater gives the new version up."""
    w = windows(45)
    w.judged_later = later
    assert update.apply(w.cfg, w.staged) is False
    assert not w.ran_into_it and [start for start in w.starts if w.restoring <= start[0]] == [(w.up_at, "the updater")]
    assert w.runs and w.database and w.program() == "old" and fakes["records"][-1]["stopped"] is False


def test_a_start_from_outside_during_the_restore_is_made_good(windows, fakes, monkeypatch):
    w = windows(6)
    restore = w.restore

    def someone_starts_it(cfg, source):
        w.come_up("somebody")
        restore(cfg, source)

    monkeypatch.setattr(postgres, "restore", someone_starts_it)
    assert update.apply(w.cfg, w.staged) is False
    assert [by for _, by in w.starts[-2:]] == ["somebody", "the updater"]
    assert w.runs and w.database and fakes["records"][-1]["stopped"] is False


@pytest.fixture()
def copies(tmp_path, fakes, monkeypatch):
    """Real backup files of a database that is one line of text, on an update that is told how far it gets."""
    cfg = make_cfg(tmp_path)
    shop = types.SimpleNamespace(cfg=cfg, data="what the shop had", restores=False, answers=False)
    monkeypatch.setattr(update, "backup_now", REAL_BACKUP_NOW)
    monkeypatch.setattr(postgres, "running", lambda cfg: True)
    monkeypatch.setattr(postgres, "dump", lambda cfg, target: target.parent.mkdir(parents=True, exist_ok=True) or target.write_text(shop.data))
    monkeypatch.setattr(update, "_migrate", lambda cfg: setattr(shop, "data", "half updated"))
    monkeypatch.setattr("mizan_server.engine._wait_healthy", lambda url, timeout=90: shop.answers or update.version_of(cfg.install) == "1.0.0")

    def restore(cfg, source):
        if not shop.restores:
            raise postgres.PostgresError('database "mizan" is being accessed by other users')
        shop.data = source.read_text()

    archive = tmp_path / "p.zip"
    archive.write_bytes(payload_zip("1.1.0"))

    monkeypatch.setattr(postgres, "restore", restore)
    shop.update = lambda: update.apply(cfg, update.stage(cfg, archive, {"version": "1.1.0"}))
    return shop


def test_the_data_from_before_a_failed_update_outlives_everything_done_next(copies, fakes):
    assert copies.update() is False and copies.data == "half updated"
    first, = backup.kept_apart(copies.cfg)
    assert first.read_text() == "what the shop had" and str(first) in fakes["records"][-1]["error"]

    assert copies.update() is False  # a second try, whose own copy is of the half updated data
    assert len(backup.kept_apart(copies.cfg)) == 2 and str(first) in fakes["records"][-1]["error"]
    copies.answers = True
    assert copies.update() is True  # a third one that goes through
    for _ in range(3 * backup.KEEP):  # the daily ones
        backup.run_backup(copies.cfg)
    copies.restores = True
    ordinary = backup.list_backups(copies.cfg)
    assert len(ordinary) == backup.KEEP and first not in ordinary
    backup.restore_backup(copies.cfg, ordinary[0])  # someone puts back a wrong one
    assert first.read_text() == "what the shop had"
    backup.restore_backup(copies.cfg, first)  # and then the right one
    assert copies.data == "what the shop had" and first.exists()


def test_every_version_s_cleaning_passes_it_by(copies):
    """After a failed update the old version runs, with its own backup.py: the newest 14 of mizan-*.dump stay."""
    copies.update()
    first, = backup.kept_apart(copies.cfg)
    assert first not in (copies.cfg.data / "backups").glob("mizan-*.dump")


@pytest.mark.parametrize("ends", ["updated", "put back"])
def test_an_update_that_ends_well_keeps_no_copy_apart(copies, ends):
    copies.answers, copies.restores = ends == "updated", True
    assert copies.update() is (ends == "updated")
    assert backup.kept_apart(copies.cfg) == [] and [c.read_text() for c in backup.list_backups(copies.cfg)] == ["what the shop had"]


def test_an_update_that_is_cut_off_leaves_its_copy_apart(copies, monkeypatch):
    def power_cut(cfg):
        raise KeyboardInterrupt

    monkeypatch.setattr(update, "_migrate", power_cut)
    with pytest.raises(KeyboardInterrupt):
        copies.update()
    assert [c.read_text() for c in backup.kept_apart(copies.cfg)] == ["what the shop had"]


def test_half_a_copy_isn_t_kept(copies, monkeypatch):
    def full(cfg, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("what the")
        raise postgres.PostgresError("No space left on device")

    monkeypatch.setattr(postgres, "dump", full)
    assert copies.update() is False
    assert list((copies.cfg.data / "backups").iterdir()) == []


def test_a_copy_that_keeps_crashing_is_held_before_it_is_replaced(tmp_path, windows, monkeypatch):
    w = windows(1)
    (w.cfg.install / "server" / f"mizan-server{EXE}").write_text("new")  # crashes, as the new one does
    w.runs, w.again = False, 7.0
    monkeypatch.setattr("mizan_server.engine._wait_healthy", lambda url, timeout=90: timeout > 1)
    during = []

    def backup_now(cfg, **_):
        before = len(w.starts)
        w.sleep(15)
        during.extend(w.starts[before:])
        return tmp_path / "b.dump"

    monkeypatch.setattr(update, "backup_now", backup_now)
    assert update.apply(w.cfg, w.staged) is True
    assert during == []  # Windows didn't start it under the backup


def test_an_old_version_that_doesn_t_answer_isn_t_called_back_as_it_was(tmp_path, fakes, monkeypatch):
    import mizan_server.engine as engine

    cfg, staged = staged_update(tmp_path)
    monkeypatch.setattr(engine, "_wait_healthy", lambda url, timeout=90: update.version_of(cfg.install) == "1.0.0")
    monkeypatch.setattr(engine, "_signs_in", lambda url: False)
    assert update.apply(cfg, staged) is False
    assert (cfg.install / "VERSION").read_text() == "1.0.0" and fakes["records"][-1]["stopped"] is True


# ── Migrations that hang ─────────────────────────────────────────────────────────────────────

def session(pid: int, state: str = "active", wait: str | None = None, *, query: str = "ALTER TABLE sales", blocked_by=()) -> dict:
    return {"pid": pid, "state": state, "wait": wait, "changed": "12:00", "query": query, "blocked_by": list(blocked_by)}


def watch(tmp_path, monkeypatch, seconds: float, sessions, **limits) -> tuple[subprocess.Popen, float]:
    """_migrate over a program that names one migration, then takes `seconds`; `sessions`: what the database shows."""
    monkeypatch.setattr(update, "WATCH_EVERY", 0.05)
    for name, value in {"LOCK_WAIT": 60, "NOTHING_MOVES": 60, "OVERALL": 60, **limits}.items():
        monkeypatch.setattr(update, name, value)
    monkeypatch.setattr(postgres, "sessions", lambda cfg: sessions() if callable(sessions) else sessions)
    started = []
    real = subprocess.Popen

    def popen(args, **kwargs):
        kwargs["stdout"].write(b"step: v9_big_one (1 of 2)\n")
        kwargs["stdout"].flush()
        code = f"import time; time.sleep({seconds}); print('{{\"ok\": true}}')"
        started.append(real([sys.executable, "-X", "utf8", "-c", code], **kwargs))
        return started[-1]

    import app.onprem

    state = types.SimpleNamespace(licence_key=lambda: "key")
    monkeypatch.setitem(sys.modules, "app.onprem.state", state)
    monkeypatch.setattr(app.onprem, "state", state, raising=False)
    monkeypatch.setattr(subprocess, "Popen", popen)
    began = time.time()
    try:
        update._migrate(make_cfg(tmp_path))
    finally:
        monkeypatch.setattr(subprocess, "Popen", real)
        assert started[0].poll() is not None, "the migrations are still running"
    return started[0], time.time() - began


def test_a_long_migration_that_works_is_left_alone(tmp_path, monkeypatch):
    """Far past both limits, but its query runs."""
    _, took = watch(tmp_path, monkeypatch, 2, [session(1)], LOCK_WAIT=0.3, NOTHING_MOVES=0.3)
    assert took >= 2
    assert "Migrating: v9_big_one (1 of 2)" in (tmp_path / "data" / "logs" / "update.log").read_text(encoding="utf-8")


def test_one_that_ends_before_anybody_looks_is_in_the_log(tmp_path, monkeypatch):
    watch(tmp_path, monkeypatch, 0, [], WATCH_EVERY=60)
    assert "Migrating: v9_big_one (1 of 2)" in (tmp_path / "data" / "logs" / "update.log").read_text(encoding="utf-8")


def test_many_short_queries_count_as_work(tmp_path, monkeypatch):
    """Never caught running one, but the session's last change moves on."""
    ticks = iter(range(10_000))
    watch(tmp_path, monkeypatch, 1.5, lambda: [{**session(1, "idle in transaction"), "changed": str(next(ticks))}], NOTHING_MOVES=0.3)


def test_a_wait_for_a_lock_nobody_gives_up_is_stopped(tmp_path, monkeypatch):
    stuck = [session(1, wait="Lock", blocked_by=[2]), session(2, "idle in transaction", query="UPDATE sales SET x = 1")]
    with pytest.raises(update.UpdateError, match=r"v9_big_one.*lock held by: UPDATE sales SET x = 1"):
        watch(tmp_path, monkeypatch, 30, stuck, LOCK_WAIT=0.3)


def test_a_lock_held_by_a_query_that_works_is_waited_for(tmp_path, monkeypatch):
    watch(tmp_path, monkeypatch, 1.5, [session(1, wait="Lock", blocked_by=[2]), session(2)], LOCK_WAIT=0.3)


def test_migrations_that_do_nothing_are_stopped(tmp_path, monkeypatch):
    with pytest.raises(update.UpdateError, match="v9_big_one.*did nothing"):
        watch(tmp_path, monkeypatch, 30, [session(1, "idle in transaction")], NOTHING_MOVES=0.3)


def test_there_is_an_overall_limit(tmp_path, monkeypatch):
    with pytest.raises(update.UpdateError, match="v9_big_one.*wasn't finished"):
        watch(tmp_path, monkeypatch, 30, [session(1)], OVERALL=0.3)


# ── Files another program still has open (Windows) ─────────────────────────────────────────


def in_use(monkeypatch, name: str, folder: Path, times: float) -> list[Path]:
    """`os.replace` or `shutil.rmtree` refuses `folder` that many times, as Windows does while a file in it is open."""
    module = os if name == "replace" else shutil
    real, refused = getattr(module, name), []

    def locked(path, *args, **kwargs):
        if Path(path) == folder and len(refused) < times:
            refused.append(folder)
            if kwargs.get("ignore_errors"):
                return None
            raise PermissionError(5, "Access is denied")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(module, name, locked)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    return refused


def staged_update(tmp_path: Path) -> tuple[Config, Path]:
    cfg = make_cfg(tmp_path)
    archive = tmp_path / "p.zip"
    archive.write_bytes(payload_zip("1.1.0"))
    return cfg, update.stage(cfg, archive, {"version": "1.1.0"})


def test_a_program_folder_in_use_changes_nothing(tmp_path, fakes, monkeypatch):
    cfg, staged = staged_update(tmp_path)
    monkeypatch.setattr(update, "LET_GO", 0.05)
    in_use(monkeypatch, "replace", cfg.install, float("inf"))
    assert update.apply(cfg, staged) is False
    assert (cfg.install / "VERSION").read_text() == "1.0.0"
    assert fakes["migrate"] == 0 and fakes["service"][-1] == "start"
    error = fakes["records"][-1]["error"]
    assert "Nothing was changed" in error and "Mizan 1.0.0 is still installed" in error
    assert "Access is denied" not in error  # the log has it
    assert fakes["records"][-1]["why"] == "in_use" and fakes["records"][-1]["stopped"] is False


def test_files_let_go_of_a_moment_later_dont_stop_the_update(tmp_path, fakes, monkeypatch):
    cfg, staged = staged_update(tmp_path)
    refused = in_use(monkeypatch, "replace", cfg.install, 3)
    assert update.apply(cfg, staged) is True
    assert len(refused) == 3 and (cfg.install / "VERSION").read_text() == "1.1.0"
    log = (cfg.data / "logs" / "update.log").read_text(encoding="utf-8")
    assert log.count("trying again") == 1  # said once, not every second


def test_what_an_earlier_update_left_in_use_doesnt_leave_the_shop_stopped(tmp_path, fakes, monkeypatch):
    cfg, staged = staged_update(tmp_path)
    left = tmp_path / "program.previous"
    left.mkdir()
    monkeypatch.setattr(update, "LET_GO", 0.05)
    in_use(monkeypatch, "rmtree", left, float("inf"))
    assert update.apply(cfg, staged) is False
    assert (cfg.install / "VERSION").read_text() == "1.0.0" and fakes["service"][-1] == "start"


@pytest.mark.parametrize("times", [3, float("inf")], ids=["let go later", "never let go"])
def test_the_old_version_comes_back_over_files_still_in_use(tmp_path, fakes, monkeypatch, times):
    import mizan_server.engine as engine

    cfg, staged = staged_update(tmp_path)
    monkeypatch.setattr(engine, "_wait_healthy", lambda url, timeout=90: False)
    if times != 3:
        monkeypatch.setattr(update, "LET_GO", 0.05)
    in_use(monkeypatch, "rmtree", cfg.install, times)
    assert update.apply(cfg, staged) is False
    assert (cfg.install / "VERSION").read_text() == "1.0.0"
    assert (cfg.install / "server" / f"mizan-server{EXE}").read_text() == "old"
    assert fakes["restored"] and fakes["service"][-1] == "start"
    assert "didn't answer" in fakes["records"][-1]["error"]


def test_the_backup_is_taken_once_nothing_is_sold_any_more(tmp_path, fakes):
    cfg, staged = staged_update(tmp_path)
    assert update.apply(cfg, staged) is True
    assert fakes["backup"] == [(False, str(cfg.install))]  # the service was stopped: no sale can miss it


def test_programs_left_half_replaced_are_backed_up_with_the_new_version_s(tmp_path, fakes, monkeypatch):
    cfg, staged = staged_update(tmp_path)
    taken = update.backup_now

    def with_its_own(of, **_):
        if of.install == cfg.install:
            raise postgres.PostgresError("pg_ctl: not found")
        return taken(of)

    monkeypatch.setattr(update, "backup_now", with_its_own)
    assert update.apply(cfg, staged) is True
    assert fakes["backup"] == [(False, str(staged))] and cfg.install_dir != str(staged)


def test_a_database_its_half_replaced_program_cant_stop_is_stopped_all_the_same(tmp_path, fakes, monkeypatch):
    cfg, staged = staged_update(tmp_path)
    runs = {"on": True}

    def stop(of):
        if of.install == cfg.install and not (cfg.install / "web").exists():
            raise postgres.PostgresError("pg_ctl can't run")
        runs["on"] = False

    def backup_now(of, **_):
        assert not runs["on"]
        return tmp_path / "b.dump"

    monkeypatch.setattr(postgres, "stop", stop)
    monkeypatch.setattr(update, "backup_now", backup_now)
    assert update.apply(cfg, staged) is True


def test_without_a_backup_nothing_is_replaced(tmp_path, fakes, monkeypatch):
    cfg, staged = staged_update(tmp_path)

    def full(cfg, **_):
        raise postgres.PostgresError("No space left on device")

    monkeypatch.setattr(update, "backup_now", full)
    assert update.apply(cfg, staged) is False
    assert (cfg.install / "VERSION").read_text() == "1.0.0" and fakes["migrate"] == 0 and fakes["service"][-1] == "start"
    assert fakes["records"][-1]["error"].startswith("Nothing was changed") and "No space left" in fakes["records"][-1]["error"]
    assert fakes["records"][-1]["why"] == "disk"


def test_an_old_version_that_doesnt_start_again_is_said(tmp_path, fakes, monkeypatch):
    cfg, staged = staged_update(tmp_path)
    monkeypatch.setattr(update, "_migrate", lambda cfg: (_ for _ in ()).throw(update.UpdateError("Migrations failed: boom", why="database")))
    control = service.control
    monkeypatch.setattr(service, "control", lambda cfg, action: action != "start" and control(cfg, action))
    assert update.apply(cfg, staged) is False
    assert (fakes["records"][-1]["why"], fakes["records"][-1]["stopped"]) == ("database", True)


def test_the_version_is_written_last(tmp_path, fakes, monkeypatch):
    cfg, staged = staged_update(tmp_path)
    during = []
    monkeypatch.setattr(update, "_migrate", lambda cfg: during.append((cfg.install / "VERSION").exists()))
    assert update.apply(cfg, staged) is True
    assert during == [False] and (cfg.install / "VERSION").read_text() == "1.1.0"


def test_an_update_the_power_cut_off_gives_the_old_program_back(tmp_path, fakes):
    cfg, staged = staged_update(tmp_path)
    previous = tmp_path / "program.previous"
    os.rename(cfg.install, previous)
    (cfg.install / "server").mkdir(parents=True)
    (cfg.install / "server" / f"mizan-server{EXE}").write_text("half")
    update.mend(cfg)
    assert (cfg.install / "server" / f"mizan-server{EXE}").read_text() == "old" and not previous.exists()
    assert (cfg.install / "Mizan.exe").read_text() == "desktop app"
    update.mend(cfg)  # a whole program is left alone, whatever is beside it
    previous.mkdir()
    (previous / "VERSION").write_text("0.9.0")
    update.mend(cfg)
    assert (cfg.install / "VERSION").read_text() == "1.0.0"


def test_the_windows_service_s_settings_are_in_the_new_program(tmp_path, fakes):
    cfg, staged = staged_update(tmp_path)
    (cfg.install / "server" / "mizan-service.xml").write_text("<service/>")  # written at install: no release holds it
    assert update.apply(cfg, staged) is True
    settings = (cfg.install / "server" / "mizan-service.xml").read_text(encoding="utf-8")
    assert str(cfg.data / "config.json") in settings and str(cfg.install) in settings


def test_version_order():
    assert update._version_tuple("1.10.0") > update._version_tuple("1.9.3")
    assert update._version_tuple("1.0.1") > update._version_tuple("1.0.0-dev")
    assert json.dumps(update._version_tuple("2")) == "[2]"


def test_installs_without_a_service_are_updated_in_place(tmp_path, fakes, monkeypatch):
    cfg = make_cfg(tmp_path)
    archive = tmp_path / "p.zip"
    archive.write_bytes(payload_zip("1.1.0"))
    staged = update.stage(cfg, archive, {"version": "1.1.0"})
    monkeypatch.setattr(service, "control", lambda cfg, action: fakes["service"].append(action) and False)
    assert update.apply(cfg, staged) is True
    assert (cfg.install / "VERSION").read_text() == "1.1.0"
    assert not {"start", "stop"} & set(fakes["service"])  # never started or stopped


def test_apply_waits_for_the_command_that_started_it():
    import threading

    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.2)"])
    threading.Thread(target=proc.wait, daemon=True).start()  # reaped, as the shell does for the CLI
    started = time.time()
    update.wait_for_exit(proc.pid, timeout=10)
    assert 0.8 < time.time() - started < 8
