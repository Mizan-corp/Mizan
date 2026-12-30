"""Closed to the tills while an update is under way.

Between an update's backup and its end nothing may be sold: if the update fails, the backup goes back, and what was sold
since is gone though the till was told it was saved. The new version answers before it has been judged, so a stopped
service isn't enough. The updater holds a lock on a file in the data folder, and the server answers 503 to everything but
its health and a sign-in while that is held. The system lets go of a lock with the process: an updater that dies, or a
power cut, never leaves the shop closed.
"""
from __future__ import annotations

import contextlib
import json
from collections.abc import Callable, Iterator
from pathlib import Path

from mizan_server.layout import IS_WINDOWS, Config

if IS_WINDOWS:
    import msvcrt
else:
    import fcntl

OPEN = {("GET", "/api/health"), ("POST", "/api/auth/login")}  # what the updater asks (update._works)
BODY = json.dumps({"detail": "يجري تحديث ميزان الآن. حاول مرة أخرى بعد دقيقة."}, ensure_ascii=False).encode()


def _file(cfg: Config) -> Path:
    return cfg.data / "updating"


def _held(f) -> bool:
    """Another process has the lock. Asking takes it for a moment, so `to_tills` waits for its turn."""
    try:
        if IS_WINDOWS:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        return True
    return False


@contextlib.contextmanager
def to_tills(cfg: Config) -> Iterator[Callable[[], None]]:
    """Closed until what it gives is called, or the block ends."""
    path = _file(cfg)
    f = open(path, "wb")  # noqa: SIM115 (held on purpose)
    path.chmod(0o644)  # the service's own user has to read it
    if IS_WINDOWS:
        msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
    else:
        fcntl.flock(f, fcntl.LOCK_EX)

    def open_again() -> None:
        if not f.closed:
            f.close()
            with contextlib.suppress(OSError):
                path.unlink()

    try:
        yield open_again
    finally:
        open_again()


def now(cfg: Config) -> bool:
    """An update holds the lock at this moment."""
    try:
        with open(_file(cfg), "r+b" if IS_WINDOWS else "rb") as f:
            return _held(f)
    except FileNotFoundError:
        return False
    except OSError:
        return True


def guard(app: Callable, cfg: Config) -> Callable:
    """The server's ASGI app, refusing while an update is under way."""
    async def guarded(scope, receive, send):
        if scope["type"] == "http" and (scope["method"], scope["path"]) not in OPEN and now(cfg):
            await send({"type": "http.response.start", "status": 503, "headers": [
                (b"content-type", b"application/json; charset=utf-8"), (b"content-length", str(len(BODY)).encode()), (b"retry-after", b"15")]})
            await send({"type": "http.response.body", "body": BODY})
            return
        await app(scope, receive, send)

    return guarded
