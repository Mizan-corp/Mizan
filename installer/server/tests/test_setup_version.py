"""Mizan Setup's window and its file's properties say the version it installs: `installer/VERSION`."""
import json
import re
from pathlib import Path

INSTALLER = Path(__file__).resolve().parents[2]
VERSION = (INSTALLER / "VERSION").read_text(encoding="utf-8").strip()


def test_the_setup_program_says_the_version_it_installs():
    setup, tauri = INSTALLER / "setup", INSTALLER / "setup/src-tauri"
    lock = json.loads((INSTALLER.parent / "package-lock.json").read_text(encoding="utf-8"))
    said = {
        "setup/package.json": json.loads((setup / "package.json").read_text(encoding="utf-8"))["version"],
        "package-lock.json": lock["packages"]["installer/setup"]["version"],
        "tauri.conf.json": json.loads((tauri / "tauri.conf.json").read_text(encoding="utf-8"))["version"],
        "Cargo.toml": re.search(r'^version = "(.+)"', (tauri / "Cargo.toml").read_text(encoding="utf-8"), re.M)[1],
        "Cargo.lock": re.search(r'name = "mizan-setup"\nversion = "(.+)"', (tauri / "Cargo.lock").read_text(encoding="utf-8"))[1],
    }
    assert said == dict.fromkeys(said, VERSION)
