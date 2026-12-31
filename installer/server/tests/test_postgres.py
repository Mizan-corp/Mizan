"""The database starts whatever another program does with its port."""
import json
import socket
import types

import pytest

from mizan_server import engine, layout, postgres
from mizan_server.layout import Config


@pytest.fixture()
def taken():
    """A port another program has."""
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        yield other.getsockname()[1]


@pytest.fixture()
def pg(tmp_path, monkeypatch):
    """A PostgreSQL that listens where it is told, or else on the port of its own settings."""
    cfg = Config(mode="desktop", install_dir=str(tmp_path / "program"), data_dir=str(tmp_path / "data"), http_host="127.0.0.1",
                 http_port=47800, tls=False, db_port=0, db_password="x")
    cfg.pgbin.mkdir(parents=True)
    for name in ("pg_ctl", "psql"):
        (cfg.pgbin / f"{name}{layout.EXE}").touch()
    cfg.pgdata.mkdir(parents=True)
    pid = cfg.pgdata / "postmaster.pid"
    started: list[int] = []
    free = postgres.port_free

    def run(cmd, **_):
        if cmd[1] == "status":
            return types.SimpleNamespace(returncode=0 if pid.exists() else 3, stdout="", stderr="")
        port = int(cmd[cmd.index("-o") + 1].removeprefix("-p ")) if "-o" in cmd else cfg.db_port
        started.append(port)
        if not fails(port):
            pid.write_text(f"123\n{cfg.pgdata}\n1767000000\n{port}\n\n127.0.0.1\n")
        return types.SimpleNamespace(returncode=int(fails(port)), stdout="", stderr="")

    def fails(port):
        return this.broken or not free(port)

    monkeypatch.setattr(postgres.subprocess, "run", run)
    this = types.SimpleNamespace(cfg=cfg, pid=pid, started=started, broken=False)
    return this


def test_a_port_another_program_has_doesnt_stop_the_shop(pg, taken):
    pg.cfg.db_port = taken
    pg.cfg.save()
    settings = (pg.cfg.data / "config.json").read_text()
    postgres.start(pg.cfg)
    [port] = pg.started
    assert port != taken and 1024 < port < 32768  # not one that is lent to whoever connects somewhere
    assert f"@127.0.0.1:{port}/" in pg.cfg.app_environment()["DATABASE_URL"]
    # Another command, which only read the settings, finds it too. They stay, so it goes back when it can.
    assert f"@127.0.0.1:{port}/" in Config.load(pg.cfg.data).database_url()
    assert str(port) in postgres._conn(Config.load(pg.cfg.data))
    assert (pg.cfg.data / "config.json").read_text() == settings


def test_it_goes_back_to_its_own_port(pg):
    pg.cfg.db_port = postgres.free_port(postgres.DB_PORT)
    pg.pid.write_text(f"123\n{pg.cfg.pgdata}\n1767000000\n1\n")  # what a computer that lost its power left
    assert pg.cfg.listening_port == 1
    pg.pid.unlink()
    postgres.start(pg.cfg)
    assert pg.started == [pg.cfg.db_port] and pg.cfg.listening_port == pg.cfg.db_port


def test_a_port_taken_just_before_it_starts(pg, taken, monkeypatch):
    pg.cfg.db_port = taken
    free, asked = postgres.port_free, []
    monkeypatch.setattr(postgres, "port_free", lambda port, *a: asked.append(port) or len(asked) == 1 or free(port, *a))
    postgres.start(pg.cfg)
    assert pg.started[0] == taken and pg.started[1] != taken and len(pg.started) == 2


def test_a_start_that_fails_for_something_else_isnt_repeated(pg):
    pg.cfg.db_port, pg.broken = postgres.free_port(postgres.DB_PORT), True
    with pytest.raises(postgres.PostgresError, match="pg_ctl start failed"):
        postgres.start(pg.cfg)
    assert len(pg.started) == 1


def test_a_program_windows_doesnt_start_is_a_postgres_error(pg, monkeypatch):
    def refuses(*_, **__):
        raise OSError("[WinError 216] This version of %1 is not compatible")

    monkeypatch.setattr(postgres.subprocess, "run", refuses)
    with pytest.raises(postgres.PostgresError, match="pg_ctl.* can't run"):
        postgres.stop(pg.cfg)


@pytest.mark.parametrize(("saved", "asks"), [
    ("https://mizan-co-owner-api.vercel.app/api", Config.cloud_url), ("https://mizan-co-owner-api.vercel.app/api/", Config.cloud_url),
    ("http://127.0.0.1:9000/api", "http://127.0.0.1:9000/api"), (None, Config.cloud_url)])
def test_the_cloud_address_of_1_0_1_is_replaced(pg, saved, asks):
    path = pg.cfg.save()
    kept = {k: v for k, v in json.loads(path.read_text()).items() if k != "cloud_url"}
    path.write_text(json.dumps({**kept, **({"cloud_url": saved} if saved else {})}))
    assert Config.load(pg.cfg.data).app_environment()["MIZAN_CLOUD_URL"] == asks


def test_a_new_account_has_none_of_the_folders_yet(tmp_path, monkeypatch):
    program = tmp_path / "program"
    for made in ("pgsql/bin", "web"):
        (program / made).mkdir(parents=True)
    (program / "web" / "index.html").touch()
    monkeypatch.setattr(engine, "install_root", lambda: program)
    monkeypatch.setattr(engine, "peek_licence", lambda key: {"mode": "desktop"})
    asked = []
    monkeypatch.setattr(engine.shutil, "disk_usage", lambda path: asked.append(path) or types.SimpleNamespace(free=0))
    with pytest.raises(engine.InstallError, match="At least 1 GB"):
        engine.install(licence_key="key", admin_password="Secret123!", data_dir=tmp_path / ".local" / "share" / "mizan", emit=lambda *a, **k: None)
    assert asked == [tmp_path]


@pytest.mark.parametrize("still_running", [False, True])
def test_a_database_that_ends_by_itself_before_it_is_told_to_is_stopped(pg, monkeypatch, still_running):
    """On an uninstall its service is removed first, and it may still be closing: running when asked, gone when told to stop."""
    told = []

    def pg_ctl(cmd, **_):
        told.append(cmd[1])
        up = cmd[1] == "status" and (still_running or told.count("status") == 1)
        return types.SimpleNamespace(returncode=0 if up else 1, stdout="", stderr='pg_ctl: PID file "postmaster.pid" does not exist')

    monkeypatch.setattr(postgres.subprocess, "run", pg_ctl)
    if still_running:
        with pytest.raises(postgres.PostgresError, match="does not exist"):
            postgres.stop(pg.cfg)
    else:
        postgres.stop(pg.cfg)
    assert told == ["status", "stop", "status"]
