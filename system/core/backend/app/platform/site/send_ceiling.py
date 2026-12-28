"""The ceiling on sign-in codes sent for one shop in an hour (settings.OTP_SENDS_PER_SHOP_HOUR).

The limits on asking for a code are per phone number and per address, and an address may ask for
many numbers; each code sent is a message somebody pays for. Over the ceiling a code is not sent: it
stays in the shop's list («حسابات العملاء»), marked `OVER`, for the shop to pass on, and the
visitor's page says the shop will. The hour is the clock's (UTC), as ratelimit.py counts it.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings

WINDOW_SECONDS = 3600
OVER = "over_ceiling"  # site_customer_codes.sent_via of a code the ceiling kept back


def counter_key(tenant_id) -> str:
    return f"code-sends:{tenant_id}"


async def last_reached(db: AsyncSession, tenant_id) -> dict | None:
    """The last hour of the past day in which the shop reached the ceiling: when, how many codes
    waited in the list instead, and when sending goes on. None when it didn't."""
    row = (await db.execute(text(
        "SELECT min(created_at) AS reached_at, count(*) AS kept FROM site_customer_codes"
        " WHERE tenant_id = :t AND sent_via = :over AND date_trunc('hour', created_at, 'UTC') ="
        " (SELECT date_trunc('hour', max(created_at), 'UTC') FROM site_customer_codes"
        "  WHERE tenant_id = :t AND sent_via = :over AND created_at > now() - interval '24 hours')"
    ), {"t": tenant_id, "over": OVER})).first()
    if row is None or row.reached_at is None:
        return None
    resumes = row.reached_at.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    return {"limit": settings.OTP_SENDS_PER_SHOP_HOUR, "reached_at": row.reached_at.isoformat(), "kept": int(row.kept),
            "resumes_at": resumes.isoformat(), "active": datetime.now(timezone.utc) < resumes}
