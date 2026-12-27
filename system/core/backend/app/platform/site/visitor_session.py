"""The signed-in storefront visitor, read from the session cookie (design D4).

One helper, used by the visitor route to decide which of the Account block's three
states to render. The cookie carries an opaque 256-bit token; this module hashes
it and looks the row up, so nothing outside the cookie ever holds the token.

Expiry slides: a session that is used stays alive for another thirty days, and the
write happens at most once an hour so a page view is not a write storm. The caller
owns the commit (the visitor route re-binds the tenant afterwards, because a commit
clears the transaction-local binding).
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.platform.tenancy.context import bound_tenant_id

SESSION_TTL_SECONDS = 30 * 24 * 60 * 60
_SLIDE_AFTER = timedelta(hours=1)


async def read_visitor(db: AsyncSession, token: str | None) -> tuple[dict | None, bool]:
    """(visitor, wrote) for a session token: the visitor's customer id, phone and
    name, or None. `wrote` is true when the sliding expiry was refreshed, so the
    caller knows it has a commit to make."""
    if not isinstance(token, str) or not token:
        return None, False
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    row = (await db.execute(text(
        "SELECT s.id AS session_id, s.customer_id, s.last_seen_at, c.phone_e164, c.name"
        " FROM site_customer_sessions s JOIN site_customers c ON c.id = s.customer_id"
        " WHERE s.tenant_id = :tid AND s.token_hash = :h AND s.expires_at > now()"
    ), {"tid": bound_tenant_id(), "h": token_hash})).first()
    if row is None:
        return None, False
    now = datetime.now(timezone.utc)
    wrote = row.last_seen_at is None or (now - row.last_seen_at) > _SLIDE_AFTER
    if wrote:
        await db.execute(text(
            "UPDATE site_customer_sessions SET last_seen_at = now(),"
            " expires_at = now() + make_interval(secs => :ttl) WHERE id = :id"
        ), {"id": row.session_id, "ttl": SESSION_TTL_SECONDS})
    return {"customer_id": row.customer_id, "phone_e164": row.phone_e164,
            "name": row.name}, wrote
