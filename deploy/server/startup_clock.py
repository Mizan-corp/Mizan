"""Where a start spends its time.

`deploy/server/asgi.py` prints one line per product import, one per lifespan and one when the app
is ready to serve, because the start is the expensive part of a release on the server: it is why
the two-slot layout exists and why a release used to answer 502 for the length of a boot.

The numbers are seconds since the process started, read from the process's own age in /proc, so
they line up with what an operator sees in `docker logs --timestamps` instead of measuring from
the moment a module happened to be imported.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

PROC = Path("/proc")


def process_age_seconds(proc: Path = PROC) -> float | None:
    """Seconds since this process started, from /proc, or None when it cannot be read."""
    try:
        fields = (proc / "self" / "stat").read_text().rsplit(")", 1)[1].split()
        starttime = float(fields[19])  # field 22 of proc(5): start time in clock ticks
        uptime = float((proc / "uptime").read_text().split()[0])
        return uptime - starttime / os.sysconf("SC_CLK_TCK")
    except Exception:  # noqa: BLE001 - a missing /proc costs the accuracy of a log line, nothing else
        return None


class Clock:
    """Seconds since this process started, with a monotonic fallback when /proc is not readable."""

    def __init__(self, proc: Path = PROC) -> None:
        self.proc = proc
        self.age0 = process_age_seconds(proc)
        self.mono0 = time.monotonic()

    def seconds(self) -> float:
        age = process_age_seconds(self.proc)
        if age is not None and self.age0 is not None:
            return max(age - self.age0, 0.0)
        return time.monotonic() - self.mono0
