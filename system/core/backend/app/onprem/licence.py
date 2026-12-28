"""Is this install licensed? Expired or revoked → read-only, never locked out."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.platform.licensing import keys as licensing
from app.onprem import state


def current() -> dict:
    key = state.licence_key()
    if not key:
        return {"status": "missing", "payload": None}
    try:
        payload = licensing.verify(key)
    except licensing.LicenceError as e:
        return {"status": "invalid", "payload": None, "error": str(e)}
    if state.read_state().get("revoked"):
        status = "revoked"
    else:
        status = "active" if licensing.is_current(payload) else "expired"
    until = datetime.fromisoformat(payload["valid_until"])
    days_left = (until - datetime.now(UTC)).total_seconds() / 86400
    return {"status": status, "payload": payload, "valid_until": payload["valid_until"], "days_left": int(days_left // 1)}


def is_writable() -> bool:
    return current()["status"] == "active"


def accept_key(new_key: str) -> dict:
    """Install a new key (typed in, or from a check-in). It must be genuine and for
    this workspace; a key for another workspace is refused."""
    payload = licensing.verify(new_key)
    existing = current().get("payload")
    if existing and existing["workspace"]["id"] != payload["workspace"]["id"]:
        raise licensing.LicenceError("This key is for another workspace")
    state.save_licence_key(new_key)
    state.update_state(revoked=False)
    return payload


async def apply_plan() -> None:
    """Put the current key's plan on the shop's workspace, where the limits on users and branches are read:
    a renewed key may carry a bigger one."""
    from sqlalchemy import text, update

    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.models import Tenant

    payload = current().get("payload")
    if not payload or not payload.get("plan"):
        return
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await db.execute(update(Tenant).where(Tenant.id == uuid.UUID(payload["workspace"]["id"]))
                         .values(plan=payload["plan"], limits=payload.get("limits") or {}))
        await db.commit()
