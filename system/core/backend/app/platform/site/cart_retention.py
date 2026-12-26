"""How long a visitor's cart is kept (#521).

A cart is a browser cookie's hash and what it holds, and once a signed-in visitor changes it, their
customer id: personal data with no use once the visitor has left. An open cart is removed
`GUEST_DAYS` after its last change, or `CUSTOMER_DAYS` when a signed-in customer last changed it,
by the nightly job (`idempotency_cleanup`). Its items live on the row, so they go with it. A cart
that became an order is never touched: its cookie opens that order's confirmation.

The site's privacy text says so (`privacy_sentence`, added by the store kit's policies page).
"""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

GUEST_DAYS = 30
CUSTOMER_DAYS = 90


async def purge_abandoned(db: AsyncSession) -> int:
    """Remove every workspace's open carts past their days. Runs with no workspace bound, so the
    bypass is set for this transaction only. Returns how many carts it removed."""
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    removed = (await db.execute(text(
        "DELETE FROM site_carts WHERE status = 'open' AND order_number IS NULL"
        " AND COALESCE(updated_at, created_at)"
        "  < now() - make_interval(days => CASE WHEN customer_id IS NULL THEN CAST(:g AS int) ELSE CAST(:c AS int) END)"
    ), {"g": GUEST_DAYS, "c": CUSTOMER_DAYS})).rowcount or 0
    await db.commit()
    return removed


def privacy_sentence(lang: str, accounts: bool) -> str:
    """The privacy text's line on carts, for a site with a cart; the 90 days only where visitors
    can sign in."""
    if lang == "ar":
        return (f"السلة التي لا تُكمل بها طلبًا نحذفها بعد {GUEST_DAYS} يومًا من آخر تعديل عليها"
                + (f"، أو بعد {CUSTOMER_DAYS} يومًا إذا كنت مسجّلًا الدخول." if accounts else "."))
    return (f"A cart you leave without ordering is deleted {GUEST_DAYS} days after its last change"
            + (f", or {CUSTOMER_DAYS} days if you are signed in." if accounts else "."))
