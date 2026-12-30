"""Database backups: <data>/backups/mizan-YYYYmmdd-HHMMSS.dump (PostgreSQL custom
format), the newest 14 kept, optionally copied to another folder (USB, network
share). The time of the last backup is reported to Mizan Cloud on check-in."""
from __future__ import annotations

import contextlib
import json
import os
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

from mizan_server import postgres
from mizan_server.layout import Config

KEEP = 14
# The copy an update goes back to, until the update is over. The cleaning never takes it, an older version's neither
# (that is what runs after a failed update): every one so far looks for mizan-*.dump.
BEFORE_UPDATE = "before-update-"


def backup_dir(cfg: Config) -> Path:
    return cfg.data / "backups"


def list_backups(cfg: Config) -> list[Path]:
    return sorted(backup_dir(cfg).glob("mizan-*.dump"), reverse=True)


def kept_apart(cfg: Config) -> list[Path]:
    """Copies from before an update whose data wasn't put back, oldest first. Only a person deletes them."""
    return sorted(backup_dir(cfg).glob(f"{BEFORE_UPDATE}*.dump"))


def _ordinary(name: str) -> str:
    return name.replace(BEFORE_UPDATE, "mizan-", 1)


def among_the_others(copy: Path) -> None:
    """The update is over and the shop works: this copy is cleaned with the rest from now on."""
    with contextlib.suppress(OSError):  # it just stays longer
        os.replace(copy, copy.with_name(_ordinary(copy.name)))


def _record(cfg: Config, when: datetime) -> None:
    state = cfg.data / "mizan" / "state.json"
    try:
        data = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data["last_backup_at"] = when.isoformat()
    state.parent.mkdir(parents=True, exist_ok=True)
    tmp = state.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, state)


def run_backup(cfg: Config, copy_to: Path | None = None, *, keep: Path | None = None, before_update: bool = False) -> Path:
    """Back up now; also copy it to `copy_to`, else to the configured destination (#90).
    keep: a backup that stays even when it is the oldest (the one being restored).
    before_update: under a name the cleaning doesn't take, until `among_the_others`."""
    postgres.start(cfg)
    now = datetime.now(UTC)
    while any((backup_dir(cfg) / f"{start}{now:%Y%m%d-%H%M%S}.dump").exists() for start in ("mizan-", BEFORE_UPDATE)):
        now += timedelta(seconds=1)  # another one of this second: never write over a backup
    target = backup_dir(cfg) / f"{BEFORE_UPDATE if before_update else 'mizan-'}{now:%Y%m%d-%H%M%S}.dump"
    try:
        postgres.dump(cfg, target)
    except postgres.PostgresError:
        target.unlink(missing_ok=True)  # half a copy
        raise
    _drop_old(list_backups(cfg), keep)
    _record(cfg, now)
    destination = copy_to or (Path(cfg.backup_copy_to) if cfg.backup_copy_to else None)
    if destination:
        try:
            copy_backup(target, destination, keep)
            _record_copy(cfg, None)
        except OSError as e:
            # An unplugged drive or an unreachable share mustn't lose the backup itself.
            _record_copy(cfg, f"{destination}: {e}")
            if copy_to:
                raise
    return target


def _drop_old(newest_first: list[Path], keep: Path | None) -> None:
    for old in newest_first[KEEP:]:
        if not (keep and old.samefile(keep)):
            old.unlink(missing_ok=True)


def copy_backup(source: Path, destination: Path, keep: Path | None = None) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    copied = destination / _ordinary(source.name)
    partial = destination / (copied.name + ".part")
    shutil.copyfile(source, partial)
    os.replace(partial, copied)
    _drop_old(sorted(destination.glob("mizan-*.dump"), reverse=True), keep)
    return copied


def _record_copy(cfg: Config, error: str | None) -> None:
    state = cfg.data / "mizan" / "state.json"
    try:
        data = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data["backup_copy_error"] = error
    if error is None:
        data["last_backup_copy_at"] = datetime.now(UTC).isoformat()
    state.parent.mkdir(parents=True, exist_ok=True)
    tmp = state.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, state)


def restore_backup(cfg: Config, source: Path) -> None:
    if not source.exists():
        raise FileNotFoundError(source)
    # Keep what's there now, in case the restore was a mistake.
    run_backup(cfg, keep=source)
    postgres.restore(cfg, source)
