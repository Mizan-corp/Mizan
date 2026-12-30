"""When something was counted, by the server's clock. No database here.

A device's clock may be wrong, and may be put right between counting and sending; then what it says is hours off, and
a sale after the count is taken for one before it (#798). What a count is placed by, in this order:

- The device's clock, when it hasn't changed: it was as far from the server's when it last heard from it, before the
  count, as it is now. Or when the page's own timer says the same.
- That timer. It stands still while a device sleeps, so it says the latest the count can have been.
- Nothing more: it was between the last time the device heard from the server and now.

In the last two the earliest is kept too. If the product moved in between, whoever approves is asked.
"""
from collections.abc import Sequence
from datetime import datetime, timedelta

# Two readings of one clock differ by what a slow line took. A smaller change of the clock isn't noticed.
SAME = timedelta(minutes=1)
A_MOMENT = timedelta(microseconds=1)


def _placed(e, sent_at: datetime, now: datetime) -> tuple[datetime, datetime | None]:
    """The latest `e` was counted, and the earliest where that isn't the same."""
    behind = now - sent_at
    by_clock = e.counted_at + behind
    heard = e.heard_at is not None and e.heard_by is not None
    if heard and abs(e.heard_at - e.heard_by - behind) <= SAME:
        return by_clock, None
    if e.age is None:
        return (now, e.heard_at) if heard else (by_clock, None)  # a page from before this says neither
    by_timer = now - timedelta(seconds=e.age)
    if abs(by_timer - by_clock) <= SAME:
        return by_clock, None
    return by_timer, e.heard_at if heard else min(by_clock, by_timer)


def place(entries: Sequence, sent_at: datetime, started_at: datetime, now: datetime) -> list[tuple[datetime, datetime | None]]:
    """(counted_at, counted_from) of each entry of one request, which come in the order they were counted: never
    before the stocktake began, never in the future, and none later than the one after it."""
    out, before = [], now
    for e in reversed(entries):
        at, since = _placed(e, sent_at, now)
        at = max(min(at, before), started_at)
        if since is not None:
            since = max(since, started_at)
        out.append((at, since if since is not None and since < at else None))
        before = at - A_MOMENT
    return out[::-1]
