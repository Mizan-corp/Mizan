"""What root writes in the data folder stays readable by the service, which runs as the folder's own user."""
import importlib
import json
import os
import sys
import types
from pathlib import Path

import pytest

from mizan_server import layout
from mizan_server.layout import Config


@pytest.fixture()
def as_root(monkeypatch):
    """Root as far as the code asks; what it hands over, and to whom."""
    given: dict[str, tuple[int, int]] = {}
    monkeypatch.setattr(layout, "IS_WINDOWS", False)
    monkeypatch.setattr(os, "geteuid", lambda: 0, raising=False)
    monkeypatch.setattr(os, "chown", lambda path, uid, gid: given.__setitem__(Path(path).name, (uid, gid)), raising=False)
    return given


def test_the_settings_an_administrator_saves(tmp_path, as_root):
    Config(mode="lan", install_dir=str(tmp_path / "p"), data_dir=str(tmp_path), http_host="0.0.0.0", http_port=8443,
           tls=True, db_port=55432, db_password="x").save()
    assert as_root == {"config.tmp": (tmp_path.stat().st_uid, tmp_path.stat().st_gid)}
    assert json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))["http_port"] == 8443


def test_the_outcome_an_update_records(tmp_path, as_root, monkeypatch):
    settings = types.SimpleNamespace(MIZAN_DATA_DIR=str(tmp_path), MIZAN_LICENCE="")
    monkeypatch.setitem(sys.modules, "app.core.config", types.SimpleNamespace(settings=settings))
    monkeypatch.delitem(sys.modules, "app.onprem.state", raising=False)
    state = importlib.import_module("app.onprem.state")
    state.update_state(last_update={"ok": False})
    assert as_root == {"state.tmp": (tmp_path.stat().st_uid, tmp_path.stat().st_gid)}
    assert state.read_state() == {"last_update": {"ok": False}}
    monkeypatch.delitem(sys.modules, "app.onprem.state")
