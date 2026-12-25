"""Shared anonymous rate limiting for the public website routes, kept in the database.

An in-memory counter is per process: a second instance or a restart resets it. This
counts in `site_rate_hits` instead, so every instance shares one count.

Shape of the table: (bucket, window_start, hits), primary key (bucket, window_start),
no tenant column. A visitor has no workspace yet when the limit is applied. The
bucket is `<window seconds>:<sha256 of the caller's key>`, so a raw IP address is never
stored and a row carries its own window length.

Counting is fixed windows and one atomic upsert per call (INSERT ... ON CONFLICT DO
UPDATE ... RETURNING hits), so concurrent requests cannot both read the same count.
A caller can burst up to twice its limit across a window boundary, as with the
in-memory limiter this replaces.

Growth is capped. Rows are only useful for their own window, so a row older than two
of its own windows is deleted. Each caller prunes its own window class, at most once
every PRUNE_EVERY_SECONDS per process. A 60 second class therefore holds at most two
minutes of rows. Worst realistic case on a 2 GB box: a flood of 200 requests a
second from distinct addresses is at most 24,000 live rows in that class, about
3 MB with its index. One-hour classes (a workspace-wide limit) add one row per
active workspace per hour.

One class is longer than an hour: the per-phone verification window is 24 hours,
so a number's thirty attempts cannot be reset by waiting out an hour or by
hitting a second instance. A fixed 24-hour window is one row per key per day, and
two days are kept, so a phone-site pair that verifies every day holds two rows.
The key carries the phone number, but the bucket is its SHA-256, so the table
never stores one.

Retention is two of a class's own windows: two minutes for the 60 second classes,
two hours for the one-hour class, two days for the 24-hour class. On a 2 GB box
the whole table stays small: a 200 request/second flood from distinct addresses
is about 24,000 rows in the 60 second class (about 3 MB with the index), and the
24-hour class adds at most two rows per phone-site pair that ever verifies.

If the database cannot be reached the limit falls back to the caller's in-memory
counter, so a database problem never blocks real visitors. That is logged once when
it starts and once when it recovers, never per request. Each fallback store is an
app.core.ratelimit.BoundedHits, so it holds a fixed number of keys however many
addresses call.

Callers key on app.core.client_ip.client_ip(request), never on a forwarding header
the client can write.
"""
import hashlib
import logging
import time

from sqlalchemy import text

logger = logging.getLogger(__name__)

MAX_WINDOW_SECONDS = 24 * 60 * 60
PRUNE_EVERY_SECONDS = 30

_last_prune: dict[int, float] = {}
_degraded = False


def _open_session():
    from app.db.base import AsyncSessionLocal
    return AsyncSessionLocal()


def bucket_for(key: str, window: int) -> str:
    return f"{window}:{hashlib.sha256(key.encode('utf-8')).hexdigest()}"


async def allow(key: str, window: int, limit: int, fallback) -> bool:
    """True when this call is within `limit` calls per `window` seconds for `key`.

    `fallback` is a zero-argument callable returning the same answer from an
    in-memory counter; it is used only when the database cannot be reached.
    """
    global _degraded
    if not 0 < window <= MAX_WINDOW_SECONDS:
        raise ValueError("window must be between 1 and 86400 seconds")
    now = time.time()
    window_start = int(now) // window * window
    bucket = bucket_for(key, window)
    try:
        async with _open_session() as session:
            hits = (await session.execute(text(
                "INSERT INTO site_rate_hits (bucket, window_start, hits) VALUES (:b, :w, 1)"
                " ON CONFLICT (bucket, window_start) DO UPDATE SET hits = site_rate_hits.hits + 1"
                " RETURNING hits"), {"b": bucket, "w": window_start})).scalar_one()
            mono = time.monotonic()
            if mono - _last_prune.get(window, -PRUNE_EVERY_SECONDS) >= PRUNE_EVERY_SECONDS:
                _last_prune[window] = mono
                await session.execute(text(
                    "DELETE FROM site_rate_hits WHERE window_start < :cutoff AND bucket LIKE :prefix"),
                    {"cutoff": window_start - 2 * window, "prefix": f"{window}:%"})
            await session.commit()
        if _degraded:
            _degraded = False
            logger.info("site rate limit: database counter recovered")
        return int(hits) <= limit
    except Exception as exc:  # fail open to the in-memory counter, noisily once
        if not _degraded:
            _degraded = True
            logger.warning("site rate limit: database counter unavailable (%s); "
                           "using the in-memory limit until it recovers", type(exc).__name__)
        return fallback()
