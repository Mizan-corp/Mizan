"""What a refused checkout used to keep of the visitor's details on the server (sf7 trial).

Since then the details stay in the visitor's own browser (website_api/checkout_cookie.py): nothing
writes `site_carts.checkout_draft` any more. The nightly job still clears it, for what the version
before had written; the two columns go with a later migration.
"""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

KEEP_MINUTES = 30


async def purge_expired(db: AsyncSession) -> int:
    """Clear every workspace's drafts older than KEEP_MINUTES (the nightly job `idempotency_cleanup`).
    Runs with no workspace bound, so the bypass is set for this transaction only. Returns how many
    carts it cleared."""
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    cleared = (await db.execute(text(
        "UPDATE site_carts SET checkout_draft = NULL, checkout_draft_at = NULL"
        " WHERE checkout_draft IS NOT NULL"
        " AND (checkout_draft_at IS NULL OR checkout_draft_at < now() - make_interval(mins => :m))"
    ), {"m": KEEP_MINUTES})).rowcount or 0
    await db.commit()
    return cleared
