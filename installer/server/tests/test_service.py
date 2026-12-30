"""The background service has one name on a computer (`mizan`), whichever install it runs."""
import os
from pathlib import Path

import pytest

from mizan_server import service
from mizan_server.layout import IS_WINDOWS, Config

pytestmark = pytest.mark.skipif(IS_WINDOWS, reason="systemd units")


@pytest.fixture()
def systemctl(tmp_path, monkeypatch):
    """A normal user's home folder and a systemctl that says yes to everything."""
    calls = []

    def answer(*args, user):
        calls.append(args)
        return service.subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    monkeypatch.setattr(service.shutil, "which", lambda name: name if name == "systemctl" else None)
    monkeypatch.setattr(service, "_systemctl", answer)
    return calls


def make(folder: Path) -> Config:
    return Config(mode="desktop", install_dir=str(folder / "program"), data_dir=str(folder / "data"), http_host="127.0.0.1",
                  http_port=47800, tls=False, db_port=55432, db_password="x")


def test_an_install_controls_its_own_service(tmp_path, systemctl):
    mine = make(tmp_path / "mine")
    assert service.control(mine, "status") is False  # none yet
    service.install(mine)
    assert service.control(mine, "status") and service.control(mine, "stop")
    assert systemctl[-2:] == [("is-active", "mizan"), ("stop", "mizan")]
    service.uninstall(mine)
    assert not service._unit_path(user=True).exists()


def test_another_install_s_service_is_left_alone(tmp_path, systemctl):
    service.install(make(tmp_path / "shop"))
    unit = service._unit_path(user=True).read_text(encoding="utf-8")
    systemctl.clear()
    second = make(tmp_path / "second")
    assert [service.control(second, a) for a in ("status", "stop", "start")] == [False, False, False]
    service.uninstall(second)
    assert systemctl == []
    assert service._unit_path(user=True).read_text(encoding="utf-8") == unit


@pytest.mark.parametrize("state, stops", [("running", True), ("auto-restart", True), ("dead", False)])
def test_holding_it_calls_off_a_start_systemd_has_pending(tmp_path, systemctl, monkeypatch, state, stops):
    mine = make(tmp_path / "mine")
    service.install(mine)
    systemctl.clear()

    def answer(*args, user):
        systemctl.append(args)
        done = {"is-active": 0 if state == "running" else 3}.get(args[0], 0)
        return service.subprocess.CompletedProcess(args, done, state if args[0] == "show" else "", "")

    monkeypatch.setattr(service, "_systemctl", answer)
    assert service.hold(mine) is stops
    assert (("stop", "mizan") in systemctl) is stops
