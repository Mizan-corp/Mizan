"""Weekly hours on real days: when a stretch begins and ends, and what is left of it. Plain dates and times, no database."""
from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime, time, timedelta

from app.platform.tenancy.clock import TZ

Span = tuple[datetime, datetime]
WEEK = 7 * 24 * 60


def on_day(starts: time, ends: time, day: date) -> Span:
    """A stretch on the day it begins. One that doesn't end after it begins goes on to the next day. In UTC, so
    adding minutes stays right on the night the clocks change."""
    after = day + timedelta(days=1) if ends <= starts else day
    return datetime.combine(day, starts, TZ).astimezone(UTC), datetime.combine(after, ends, TZ).astimezone(UTC)


def overlap(a: Span, b: Span) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def without(span: Span, closed: Iterable[Span]) -> list[Span]:
    """What is left of a stretch after the time off."""
    left = [span]
    for c in closed:
        left = [part for s, e in left for part in ((s, min(e, c[0])), (max(s, c[1]), e)) if part[0] < part[1]]
    return left


def starts_in(span: Span, minutes: int, every: int, taken: list[Span], now: datetime) -> Iterator[datetime]:
    """The times something of this length can start: counted from the start of the stretch, not past, over nothing taken."""
    length, step, at = timedelta(minutes=minutes), timedelta(minutes=every), span[0]
    while at + length <= span[1]:
        if at >= now and not any(overlap((at, at + length), t) for t in taken):
            yield at
        at += step


def same_hours(a: tuple[int, time, time], b: tuple[int, time, time]) -> bool:
    """Whether two weekly stretches (weekday, starts, ends) meet, round the end of the week too."""
    def minutes(weekday: int, starts: time, ends: time) -> tuple[int, int]:
        begin, end = (weekday * 1440 + t.hour * 60 + t.minute for t in (starts, ends))
        return begin, end if ends > starts else end + 1440

    (a0, a1), (b0, b1) = minutes(*a), minutes(*b)
    return any(a0 + shift < b1 and b0 < a1 + shift for shift in (-WEEK, 0, WEEK))
