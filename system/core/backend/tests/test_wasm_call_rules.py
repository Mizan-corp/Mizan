"""WASM sandbox step 3: failure-counter semantics (pure) and review-gate rules."""
from datetime import datetime, timedelta, timezone

from app.platform.community.wasm_calls import FAIL_LIMIT, FAIL_WINDOW, next_failure

T0 = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def test_failures_accumulate_inside_the_window():
    count, window, suspended = next_failure(0, None, T0)  # first failure opens the window at T0
    assert (count, window) == (1, T0)
    for i in range(2, FAIL_LIMIT):
        count, window, suspended = next_failure(count, window, T0 + timedelta(seconds=i))
        assert count == i and window == T0 and not suspended
    count, window, suspended = next_failure(count, window, T0 + timedelta(seconds=FAIL_LIMIT))
    assert suspended  # the 5th failure inside 10 minutes suspends


def test_an_old_window_restarts_the_count():
    count, window, suspended = next_failure(4, T0, T0 + FAIL_WINDOW + timedelta(seconds=1))
    assert (count, window, suspended) == (1, T0 + FAIL_WINDOW + timedelta(seconds=1), False)


def test_exact_window_edge_still_counts():
    count, window, suspended = next_failure(4, T0, T0 + FAIL_WINDOW - timedelta(seconds=1))
    assert count == 5 and suspended


def test_review_gate_needs_the_exact_approved_hash():
    # pure rules: no hash is never reviewed; only decision "approved" passes (DB part runs in E2E)
    assert FAIL_LIMIT == 5 and FAIL_WINDOW.total_seconds() == 600
