"""A signed-in visitor's own orders (storefront accounts, design D7).

Orders carry the phone the visitor typed at checkout; an account is that phone
verified. The match is on the last ten digits of each side, so a guest order
placed as 01012345678 and an account verified as +201012345678 are the same
person - which is the only link the design allows, alongside the customer_id a
signed-in checkout will set in the next slice.

The query runs inside the tenant binding the visitor route already holds, so the
row-level security policy scopes it to this merchant's site: an account at one
merchant can never read another merchant's orders, even for the same phone.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

ORDER_LIMIT = 20

_ORDERS_SQL = text(
    "SELECT order_number, status, total_amount, created_at, delivery_type"
    " FROM storefront_orders"
    " WHERE right(regexp_replace(customer_phone, '[^0-9]', '', 'g'), 10) = right(:digits, 10)"
    " ORDER BY created_at DESC NULLS LAST, order_number DESC"
    " LIMIT :limit"
)


def phone_digits(phone_e164: str | None) -> str:
    """The digits a match is made on: a phone short of ten digits matches nothing."""
    digits = "".join(ch for ch in (phone_e164 or "") if ch.isdigit())
    return digits if len(digits) >= 10 else ""


async def read_orders(db: AsyncSession, phone_e164: str | None) -> list[dict]:
    """The visitor's own orders, newest first. Empty when the phone cannot match."""
    digits = phone_digits(phone_e164)
    if not digits:
        return []
    rows = (await db.execute(_ORDERS_SQL, {"digits": digits, "limit": ORDER_LIMIT})).all()
    return [dict(row._mapping) for row in rows]
