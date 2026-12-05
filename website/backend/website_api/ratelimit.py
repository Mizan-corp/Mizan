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

If the database cannot be reached the limit falls back to the caller's in-memory
counter, so a database problem never blocks real visitors. That is logged once when
it starts and once when it recovers, never per request.
"""
import hashlib
import logging
import time

from sqlalchemy import text

logger = logging.getLogger(__name__)

MAX_WINDOW_SECONDS = 3600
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
        raise ValueError("window must be between 1 and 3600 seconds")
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
