"""The API container exits on its own when docker stops it.

Docker sends SIGTERM and then SIGKILL ten seconds later. uvicorn waits for open
connections to close before it exits, with no limit unless one is set. Whatever
proxies to the API keeps pooled keep-alive connections open to it, and uvicorn
only closes those after its own keep-alive timeout (30 s here) - longer than the
grace - so the old container ignored SIGTERM for the whole grace period and was
killed on every release. On the 2026-12-10 release the kill-to-die gap was
eleven seconds, which is eleven seconds of outage per deploy that no design
change would explain.

The image now bounds that wait, so the process exits by itself and docker never
has to kill it.
"""

from __future__ import annotations

from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[1] / "Dockerfile.api"


def test_the_api_bounds_its_graceful_shutdown():
    cmd = DOCKERFILE.read_text(encoding="utf-8")
    assert '"--timeout-graceful-shutdown", "3"' in cmd


def test_the_bound_is_shorter_than_dockers_stop_grace():
    # Docker's default is 10 s; a bound above it would never be reached and the
    # container would keep being killed. compose.yaml sets no stop_grace_period
    # on either api slot, so the default is what applies.
    cmd = DOCKERFILE.read_text(encoding="utf-8")
    value = int(cmd.split('"--timeout-graceful-shutdown", "')[1].split('"')[0])
    assert 0 < value < 10
