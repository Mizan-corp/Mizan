"""The workspace step's licence and password: any value works, and none is on a command line, which every user of
a Linux computer can read."""
import io
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

import app.onprem
from mizan_server import cli, engine, update
from mizan_server.layout import Config

GIVEN = {"licence": "-a-licence", "admin-password": "-starts-with-a-dash", "admin-username": "-nour", "admin-name": "-نور"}


@pytest.fixture()
def ran(monkeypatch):
    """The step's command lines. In its place runs a program that answers with what it was given."""
    lines = []
    real = subprocess.Popen

    class Popen(real):
        def __init__(self, args, **kwargs):
            lines.append([str(a) for a in args])
            code = "import json, sys; print(json.dumps({'ok': True, 'given': json.loads(sys.stdin.buffer.read())}))"
            super().__init__([sys.executable, "-c", code], **kwargs)

    monkeypatch.setattr(subprocess, "Popen", Popen)
    return lines


def test_an_install_hands_them_over_unseen(ran):
    result = engine._internal("setup-workspace", {**GIVEN, "demo": False}, {}, "workspace")
    assert result["given"] == {**GIVEN, "demo": False}
    assert not [a for a in ran[0] if a in GIVEN.values()]


def test_an_update_hands_them_over_unseen(ran, tmp_path, monkeypatch):
    state = types.SimpleNamespace(licence_key=lambda: GIVEN["licence"])
    monkeypatch.setitem(sys.modules, "app.onprem.state", state)
    monkeypatch.setattr(app.onprem, "state", state, raising=False)
    monkeypatch.setattr(update.secrets, "token_urlsafe", lambda n: GIVEN["admin-password"])
    update._migrate(Config(mode="desktop", install_dir=str(tmp_path / "program"), data_dir=str(tmp_path), http_host="127.0.0.1",
                           http_port=47800, tls=False, db_port=55432, db_password="x"))
    said = json.loads((tmp_path / "logs" / "migrate.out").read_text(encoding="utf-8"))
    assert said["given"] == {"licence": GIVEN["licence"], "admin-password": GIVEN["admin-password"]}
    assert not [a for a in ran[0] if a in GIVEN.values()]


def test_the_setup_window_hands_the_licence_over_unseen(monkeypatch):
    monkeypatch.setattr(sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(b"MZN1.key\n"), isatty=lambda: False))
    monkeypatch.setenv("MIZAN_ADMIN_PASSWORD", GIVEN["admin-password"])
    got = {}
    monkeypatch.setattr(engine, "install", lambda **given: got.update(given))
    assert cli.main(["install", "--json", "--licence-file", "-", "--admin-username=-nour", "--licence-public-key=-key"]) == 0
    assert got["licence_public_key"] == "-key"
    assert (got["licence_key"], got["admin_password"], got["admin_username"]) == ("MZN1.key", GIVEN["admin-password"], "-nour")


def test_the_step_takes_values_that_start_with_a_dash():
    """The real command: it gets as far as refusing the licence."""
    server = Path(__file__).resolve().parents[1]
    env = {**os.environ, "DATABASE_URL": "postgresql+asyncpg://x:x@127.0.0.1:1/x", "SECRET_KEY": "test-secret-key-not-for-production-32ch",
           "PYTHONPATH": os.pathsep.join([str(server), str(Path(app.onprem.__file__).resolve().parents[2])])}
    r = subprocess.run([sys.executable, "-m", "mizan_server", "setup-workspace"], input=json.dumps(GIVEN).encode(), env=env,
                       capture_output=True, cwd=server)
    assert b"expected one argument" not in r.stderr and b"usage:" not in r.stderr
    assert json.loads(r.stderr.decode("utf-8", "replace").strip().splitlines()[-1])["ok"] is False
