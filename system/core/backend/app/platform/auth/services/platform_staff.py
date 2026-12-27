"""Platform staff accounts: signing in, adding a teammate, and passwords (ADR-022).

The caller commits. Their two-step sign-in (admin_two_step.py) is theirs by id.

When the only admin has lost their password, on the server, from the API's container:

    python -m app.platform.auth.services.platform_staff <username>

It prints a temporary password and ends their sessions. Two-step sign-in, if it is on, stays on.
"""
from __future__ import annotations

import asyncio
import re
import secrets
import sys
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.auth.models.staff import PlatformStaff
from app.platform.auth.security import hash_password, verify_password
from app.platform.auth.sessions import sessions_end_now

USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,63}")
MIN_PASSWORD = 10


async def by_username(db: AsyncSession, username: str) -> PlatformStaff | None:
    return await db.scalar(select(PlatformStaff).where(func.lower(PlatformStaff.username) == username.strip().lower()))


async def active(db: AsyncSession, payload: dict) -> PlatformStaff:
    """The active staff member a session or a sign-in challenge names, or a 401."""
    try:
        staff = await db.get(PlatformStaff, uuid.UUID(str(payload.get("sub"))))
    except ValueError:
        staff = None
    if staff is None or not staff.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in to the admin panel")
    return staff


async def authenticate(db: AsyncSession, username: str, password: str) -> PlatformStaff:
    """The password is right and the account is on. One answer for everything else."""
    staff = await by_username(db, username)
    if staff is None or not verify_password(password, staff.password_hash) or not staff.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Wrong username or password")
    return staff


def temporary_password(staff: PlatformStaff) -> str:
    """A new password someone else hands them; their sessions end. They set their own in the panel."""
    password = "Mz-" + secrets.token_urlsafe(12)
    staff.password_hash, staff.own_password_at = hash_password(password), None
    staff.tokens_valid_after = sessions_end_now()
    return password


def own_password(staff: PlatformStaff, password: str) -> None:
    """The password they chose; every other session of theirs ends."""
    staff.password_hash, staff.own_password_at = hash_password(password), datetime.now(UTC)
    staff.tokens_valid_after = sessions_end_now()


async def add(db: AsyncSession, username: str, full_name: str) -> tuple[PlatformStaff, str]:
    """A new teammate and their temporary password. Someone removed before gets their account back, so the
    audit log keeps one name for them."""
    username = username.strip().lower()
    staff = await by_username(db, username)
    if staff is not None and staff.is_active:
        raise HTTPException(status_code=409, detail="Someone on the team already has that username")
    if staff is None:
        staff = PlatformStaff(id=uuid.uuid4(), username=username, password_hash="")
        db.add(staff)
    staff.full_name, staff.is_active = full_name.strip(), True
    password = temporary_password(staff)
    await db.flush()
    return staff, password


async def _recover(username: str) -> int:
    from app.db.base import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        staff = await by_username(db, username)
        if staff is None:
            print(f"No platform staff account is called {username}.")
            return 1
        password, staff.is_active = temporary_password(staff), True
        await db.commit()
    print(f"Temporary password for {staff.username}: {password}\nChange it on the panel's account page after signing in.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.platform.auth.services.platform_staff <username>")
    sys.exit(asyncio.run(_recover(sys.argv[1])))
