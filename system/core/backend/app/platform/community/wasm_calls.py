"""WASM sandbox step 3: the review gate and the failure counter (design §3, §5).

- A code module version may run on a real workspace only when Mizan reviewed that exact package:
  a module_reviews row bound to the package's sha256. Re-signing or changing one byte needs a new
  review. (Step 5 wires this into the install/call path; nothing user-facing calls it yet.)
- Every failed call is counted per workspace: 5 failures inside 10 minutes suspend the module
  for that workspace (status "suspended"); a successful call clears the window. Re-enabling is
  the owner's explicit act (its endpoint comes with the install gate in step 5).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.community.models import CommunityModule, ModuleReview

FAIL_WINDOW = timedelta(minutes=10)
FAIL_LIMIT = 5


async def is_reviewed(db: AsyncSession, package_sha256: str | None) -> bool:
    """True when Mizan approved this exact package hash."""
    if not package_sha256:
        return False
    decision = await db.scalar(select(ModuleReview.decision).where(
        ModuleReview.package_sha256 == package_sha256))
    return decision == "approved"


def next_failure(count: int, window_start: datetime | None, now: datetime) -> tuple[int, datetime, bool]:
    """Pure counter: (new count, window start, suspended?) after one failure at `now`. A window
    older than FAIL_WINDOW restarts the count. Suspends at FAIL_LIMIT inside one window."""
    if window_start is None or now - window_start >= FAIL_WINDOW:
        count, window_start = 0, now
    count += 1
    return count, window_start, count >= FAIL_LIMIT


async def record_failure(db: AsyncSession, install: CommunityModule, now: datetime | None = None) -> bool:
    """Count one failed call; returns True when this failure suspended the module."""
    moment = now or datetime.now(timezone.utc)
    count, window, suspended = next_failure(install.fail_count, install.fail_window_start, moment)
    install.fail_count, install.fail_window_start = count, window
    if suspended and install.status == "active":
        install.status = "suspended"
    await db.flush()
    return suspended


async def record_success(db: AsyncSession, install: CommunityModule) -> None:
    """A healthy call closes the failure window."""
    if install.fail_count:
        install.fail_count, install.fail_window_start = 0, None
        await db.flush()
