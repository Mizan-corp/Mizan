"""The cutover checks the edge config in the order the box can actually satisfy.

The first run of the cutover on homie (2026-12-10) stopped at its own preflight, which was the
right outcome but for a fixable reason: it ran `nginx -t` on the real `active.conf` before it had
started anything, and nginx resolves an upstream name when it loads the config. The upstreams
are the slot containers, and those do not exist yet at that point, so the check failed on a
correct config and the cutover refused to move traffic.

Two things follow, and both are asserted here:

- the check that runs before anything is started stubs the upstreams, so it tests the syntax
  without needing a container that does not exist;
- the check against the real `active.conf` runs after the slots are up, on the network the edge
  uses, which is the only point where its names can resolve.

The upstreams themselves are the compose service names (`api-a`, `web-a`), not the container
names (`mizan-api-a-1`). Compose gives every container an alias for its service name, so that
name resolves whatever docker calls the container.

The script also detaches itself: the way onto this host is an SSH command with a 30 s wall
clock, and a cutover killed halfway is the state the script exists to avoid.
"""

from __future__ import annotations

from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
CUTOVER = (SERVER / "cutover-to-slots.sh").read_text(encoding="utf-8")
DEPLOY = (SERVER / "deploy.sh").read_text(encoding="utf-8")
ACTIVE = (SERVER / "edge" / "active.conf").read_text(encoding="utf-8")


def _index_of(text: str, needle: str) -> int:
    found = text.find(needle)
    assert found != -1, f"expected to find {needle!r}"
    return found


def test_the_pre_start_check_stubs_the_upstreams():
    stub_check = _index_of(CUTOVER, 'edge/active.conf.syntax')
    assert '--network none' in CUTOVER[stub_check - 400 : stub_check + 400]
    # The stubbed file is what gets mounted as active.conf for that check.
    assert "active.conf.syntax:/etc/nginx/active.conf:ro" in CUTOVER


def test_the_real_config_is_only_checked_after_the_slots_are_up():
    started = _index_of(CUTOVER, 'up -d --no-deps api-a api-b web-a web-b')
    waited = _index_of(CUTOVER, 'wait_for "$WEB_B"')
    real_check = _index_of(CUTOVER, '"$ROOT/edge/active.conf:/etc/nginx/active.conf:ro"')
    assert started < waited < real_check, "the real config check must follow the slots coming up"


def test_the_real_config_check_runs_on_the_edge_network():
    real_check = _index_of(CUTOVER, '"$ROOT/edge/active.conf:/etc/nginx/active.conf:ro"')
    window = CUTOVER[max(0, real_check - 400) : real_check]
    assert '--network "$NET"' in window, "without the network the upstream names cannot resolve"


def test_a_failed_real_check_puts_the_slots_back():
    real_check = _index_of(CUTOVER, '"$ROOT/edge/active.conf:/etc/nginx/active.conf:ro"')
    after = CUTOVER[real_check : real_check + 1200]
    assert 'docker compose -f "$SLOTS" stop api-a api-b web-a web-b' in after
    assert "legacy containers still serve" in after


def test_the_edge_upstreams_are_compose_service_names():
    assert "server api-a:8000;" in ACTIVE
    assert "server web-a:8080;" in ACTIVE
    # A container name in the edge config would stop resolving the day the naming changed.
    assert "mizan-api-a:" not in ACTIVE
    assert "mizan-web-a:" not in ACTIVE


def test_the_release_script_writes_service_names_too():
    assert 'server api-$NEXT:8000' in DEPLOY
    assert 'server web-$NEXT:8080' in DEPLOY
    assert "server mizan-api-$NEXT" not in DEPLOY


def test_the_cutover_detaches_by_default():
    assert "FOREGROUND=0" in CUTOVER
    assert "MIZAN_CUTOVER_DETACHED" in CUTOVER
    assert "nohup" in CUTOVER
    # The child must not detach again, or the run would fork forever.
    assert '"$SELF" "$@" --foreground' in CUTOVER


def test_the_log_is_the_record_of_a_detached_run():
    assert 'cutover.log' in CUTOVER
    # The caller is told how to follow the run and how to see it finished.
    assert "tail -f $LOG" in CUTOVER
    assert "Cut over" in CUTOVER
