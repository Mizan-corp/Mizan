"""A refused checkout's draft (sf7 trial): what the visitor typed, kept briefly on their own cart.

When the checkout refuses an order (a phone the country profile does not take, no address, a zone
that went away), the visitor's name, phone, address, notes and delivery choice are kept on their
open cart (`site_carts.checkout_draft`) and the checkout page shows them again. It is personal
data, so it lives briefly:

- it is read once, by the browser holding the cart's cookie, and cleared as it is read (`take`);
- placing the order clears it (the cart's claim in the checkout);
- a draft older than `KEEP_MINUTES` is never shown, and the nightly job clears it (`purge_expired`).

It is kept rather than drawn in the POST's own response because the page is drawn by the visitor
route from the GET request (its query, cookies and page rate limit, two renderers): a refusal
redirects there, and a reload never sends the order again.
"""
import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

KEEP_MINUTES = 30


async def keep(db: AsyncSession, tenant_id, token_hash: str, draft: dict) -> None:
    """Keep `draft` on the visitor's open cart, stamped now."""
    await db.execute(text(
        "UPDATE site_carts SET checkout_draft = CAST(:d AS jsonb), checkout_draft_at = now()"
        " WHERE tenant_id = :t AND token_hash = :h AND status = 'open'"
    ), {"d": json.dumps(draft, ensure_ascii=False), "t": str(tenant_id), "h": token_hash})


async def take(db: AsyncSession, tenant_id, token_hash: str) -> dict | None:
    """The cart's draft, cleared in the same statement: shown once. None when there is none or it
    is older than KEEP_MINUTES (cleared all the same). The caller commits."""
    row = (await db.execute(text(
        "WITH old AS (SELECT id, checkout_draft AS d, checkout_draft_at AS at FROM site_carts"
        "  WHERE tenant_id = :t AND token_hash = :h AND status = 'open' AND checkout_draft IS NOT NULL FOR UPDATE)"
        " UPDATE site_carts c SET checkout_draft = NULL, checkout_draft_at = NULL FROM old WHERE c.id = old.id"
        " RETURNING old.d, old.at >= now() - make_interval(mins => :m) AS fresh"
    ), {"t": str(tenant_id), "h": token_hash, "m": KEEP_MINUTES})).first()
    if row is None or row.fresh is not True or not isinstance(row.d, dict):
        return None
    return row.d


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
