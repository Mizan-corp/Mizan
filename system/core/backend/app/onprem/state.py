"""The install's identity and licence key, kept in MIZAN_DATA_DIR."""
from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import settings


def data_dir() -> Path:
    path = Path(settings.MIZAN_DATA_DIR).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write(name: str, text: str) -> None:
    path = data_dir() / name
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    # Written by root (an update, `sudo mizan-server …`), it stays the service's own user's: a file the
    # service can't read counts as empty, and its next check-in would write over everything in it.
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        folder = path.parent.stat()
        os.chown(tmp, folder.st_uid, folder.st_gid)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:  # Windows
        pass


def installation_id() -> uuid.UUID:
    path = data_dir() / "installation_id"
    if path.exists():
        try:
            return uuid.UUID(path.read_text(encoding="utf-8").strip())
        except ValueError:
            pass
    new = uuid.uuid4()
    _write("installation_id", str(new))
    return new


def licence_key() -> str | None:
    path = data_dir() / "licence.key"
    if path.exists():
        return path.read_text(encoding="utf-8").strip() or None
    return settings.MIZAN_LICENCE.strip() or None


def save_licence_key(key: str) -> None:
    _write("licence.key", key.strip())


def read_state() -> dict:
    path = data_dir() / "state.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def update_state(**changes) -> dict:
    state = {**read_state(), **changes}
    _write("state.json", json.dumps(state, ensure_ascii=False, indent=2))
    return state


def log_update(message: str) -> None:
    """A line in the install's update log (<data>/logs/update.log, next to MIZAN_DATA_DIR). The updater
    keeps a successful migration step's output to itself, so what the owner or support must be able to
    read later is written there directly. Never fails: a log line must not undo an update."""
    logging.getLogger("mizan.onprem.update").warning(message)
    try:
        folder = data_dir().resolve().parent / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / "update.log", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now(UTC).isoformat(timespec='seconds')} {message}\n")
    except OSError:
        pass
