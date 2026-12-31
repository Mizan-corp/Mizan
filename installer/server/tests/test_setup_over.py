"""Mizan Setup on a computer that already runs Mizan: it goes through the update, or changes nothing."""
from __future__ import annotations

import base64
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from test_update import fakes, make_cfg, payload_zip  # noqa: F401 (a fixture)

from mizan_server import cli, engine, postgres, runner, service, update


def key(workspace: str, name: str = "صيدلية الأمل", mode: str = "desktop") -> str:
    body = base64.urlsafe_b64encode(json.dumps({"mode": mode, "workspace": {"id": workspace, "name": name}}).encode()).decode().rstrip("=")
    return f"MZN1.{body}.x"


@pytest.fixture()
def shop(tmp_path, fakes, monkeypatch):  # noqa: F811
    """A shop on 1.0.0, and Setup 1.1.0 unpacked beside it."""
    cfg = make_cfg(tmp_path)
    cfg.save()
    archive = tmp_path / "p.zip"
    archive.write_bytes(payload_zip("1.1.0"))
    staged = update.stage(cfg, archive, {"version": "1.1.0"})
    have = SimpleNamespace(cfg=cfg, staged=staged, licence=key("shop"), accepted=[], events=[], service=True, fakes=fakes)

    class LicenceError(ValueError):
        pass

    state = ModuleType("app.onprem.state")
    state.licence_key = lambda: have.licence
    state.read_state = lambda: {"last_update": fakes["records"][-1]} if fakes["records"] else {}
    licence = ModuleType("app.onprem.licence")
    licence.accept_key = have.accepted.append
    keys = ModuleType("app.platform.licensing.keys")
    keys.LicenceError = LicenceError
    onprem = ModuleType("app.onprem")
    onprem.state, onprem.licence = state, licence
    for module in (state, licence, keys, onprem):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(runner, "load_app_environment", lambda cfg: None)
    monkeypatch.setattr(engine, "install_root", lambda: have.staged)
    monkeypatch.setattr(service, "registered", lambda cfg: have.service)
    monkeypatch.setattr(service, "install", lambda cfg: have.events.append(("installed", "service")) or "systemd-user")
    have.run = lambda licence_key="": engine.install_over(
        licence_key=licence_key, data_dir=cfg.data, emit=lambda step, status, **d: have.events.append((step, status, d) if step in ("found", "done") else (step, status)))
    return have


def test_setup_updates_the_copy_that_runs(shop):
    done = shop.run()
    assert done["updated_from"] == "1.0.0" and done["version"] == "1.1.0" and done["url"] == "http://localhost:47800"
    assert (shop.cfg.install / "VERSION").read_text() == "1.1.0" and shop.fakes["migrate"] == 1
    assert shop.events[0] == ("found", "done", {"version": "1.0.0", "to": "1.1.0", "running": True, "install_dir": str(shop.cfg.install)})
    assert [s for s, status in [e[:2] for e in shop.events] if status == "running"] == ["check", "backup", "replace", "database", "start"]
    assert shop.accepted == [] and shop.fakes["service"][-1] == "start"


def test_one_that_was_stopped_is_started_too(shop):
    service.control(shop.cfg, "stop")
    assert shop.run() and shop.fakes["service"][-1] == "start"


def test_a_step_that_fails_leaves_the_old_copy_running(shop, monkeypatch):
    monkeypatch.setattr(engine, "_wait_healthy", lambda url, timeout=90: update.version_of(shop.cfg.install) == "1.0.0")
    with pytest.raises(engine.InstallError) as e:
        shop.run()
    assert (shop.cfg.install / "VERSION").read_text() == "1.0.0" and shop.fakes["restored"]
    assert shop.fakes["service"][-1] == "start"
    assert "1.0.0 is back as it was" in str(e.value) and e.value.step == "start" and e.value.details == {"kept": "1.0.0", "to": "1.1.0", "why": "no_answer", "stopped": False}


def test_an_old_copy_that_doesn_t_answer_isn_t_said_to_be_back(shop, monkeypatch):
    monkeypatch.setattr(engine, "_wait_healthy", lambda url, timeout=90: False)
    with pytest.raises(engine.InstallError) as e:
        shop.run()
    assert "is back as it was" not in str(e.value) and "restart the computer" in str(e.value)
    assert e.value.details == {"kept": "1.0.0", "to": "1.1.0", "why": "no_answer", "stopped": True}


def test_an_older_setup_changes_nothing(shop):
    (shop.cfg.install / "VERSION").write_text("1.2.0")
    with pytest.raises(engine.InstallError, match="newer than this Setup"):
        shop.run()
    assert not {"stop"} & set(shop.fakes["service"]) and shop.fakes["migrate"] == 0


@pytest.mark.parametrize("other", [key("another", "مخبز النور"), key("shop", mode="lan")], ids=["another shop's", "for a network"])
def test_a_licence_for_something_else_changes_nothing(shop, other):
    with pytest.raises(engine.InstallError, match="Nothing was changed"):
        shop.run(other)
    assert "stop" not in shop.fakes["service"] and (shop.cfg.install / "VERSION").read_text() == "1.0.0"


def test_a_renewed_licence_is_taken_once_the_new_version_runs(shop):
    renewed = key("shop") + "2"
    assert shop.run(renewed) and shop.accepted == [renewed]
    shop.accepted.clear()
    assert shop.run(shop.licence) and shop.accepted == []


def test_an_install_that_was_never_finished_is_left_to_a_new_one(shop, tmp_path):
    shop.licence = None
    assert shop.run() is None
    assert shop.fakes["service"][-1] == "status" and "stop" in shop.fakes["service"]  # nothing of it still runs
    assert (shop.cfg.install / "VERSION").read_text() == "1.0.0" and shop.fakes["migrate"] == 0
    assert engine.install_over(licence_key="", emit=lambda *a, **k: None, data_dir=tmp_path / "nothing") is None


def test_an_install_without_its_service_gets_one(shop):
    shop.service = False
    service.control(shop.cfg, "stop")
    assert shop.run()["service"] == "systemd-user" and ("installed", "service") in shop.events


def test_the_command_says_when_nothing_is_installed(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("MIZAN_CONFIG", raising=False)
    assert cli.main(["--data-dir", str(tmp_path), "install", "--over", "--json"]) == cli.NOTHING_HERE
    assert Path(tmp_path).exists() and capsys.readouterr().out == ""


def test_data_that_wasn_t_restored_isn_t_said_to_be_as_it_was(shop, monkeypatch):
    def in_use(cfg, source):
        raise postgres.PostgresError('database "mizan" is being accessed by other users')

    monkeypatch.setattr(postgres, "restore", in_use)
    monkeypatch.setattr(engine, "_wait_healthy", lambda url, timeout=90: update.version_of(shop.cfg.install) == "1.0.0")
    with pytest.raises(engine.InstallError) as e:
        shop.run()
    said = str(e.value)
    assert "as it was" not in said and "1.0.0 is installed again, on the data as the update left it" in said and "its backup is" in said
    assert e.value.details == {"why": "not_restored", "stopped": False, "to": "1.1.0"}


@pytest.mark.parametrize("answer, works", [(401, True), (429, True), (500, False), (503, False), (200, False)])
def test_sign_in_is_tried_with_a_name_nobody_has(monkeypatch, answer, works):
    asked = []

    class Page(BaseHTTPRequestHandler):
        def do_POST(self):
            asked.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))["username"]))
            self.send_response(answer)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    monkeypatch.setattr(engine.time, "sleep", lambda seconds: None)
    with ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        assert engine._signs_in(f"http://127.0.0.1:{server.server_port}") is works
        server.shutdown()
    assert asked[0][0] == "/api/auth/login" and asked[0][1].startswith("nobody-") and len(asked) == (1 if works else 3)
