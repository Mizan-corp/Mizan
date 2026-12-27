"""Deleting a visitor account (storefront accounts): from the Website tab, or by the visitor.

A visitor account is personal data: a phone number, a name, saved addresses, saved products and
sign-in sessions. Deleting one removes all of that in one transaction:

- the account (`site_customers`, with its typed fields in `extra`);
- its sessions, addresses and wishlist (`site_customer_sessions`, `_addresses`, `_wishlist_items`);
- its sign-in codes, which are keyed by the phone (`site_customer_codes`).

What it is linked to stays, unlinked:

- its carts lose the customer (`site_carts.customer_id`), so they are kept as a guest's, 30 days
  (platform/site/cart_retention.py);
- its orders lose the customer (`storefront_orders.customer_id`) and keep the name and phone the
  order recorded: they are the shop's records. A later sign-in with the same phone claims them
  again, as it claims any guest order on that phone (customer_orders.claim_orders).

Every statement names the workspace (#517). The caller owns the commit.
"""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def delete_customer(db: AsyncSession, tenant_id, customer_id) -> dict | None:
    """Delete the account `customer_id` of workspace `tenant_id`. None when there is no such
    account in that workspace; else how many rows each part lost (no phone, no name)."""
    p = {"t": str(tenant_id), "c": str(customer_id)}
    row = (await db.execute(text(
        "SELECT phone_e164 FROM site_customers WHERE tenant_id = :t AND id = :c FOR UPDATE"
    ), p)).first()
    if row is None:
        return None

    async def run(sql: str, **extra) -> int:
        return int((await db.execute(text(sql), {**p, **extra})).rowcount or 0)

    counts = {
        "orders_unlinked": await run(
            "UPDATE storefront_orders SET customer_id = NULL WHERE tenant_id = :t AND customer_id = :c"),
        "carts_unlinked": await run(
            "UPDATE site_carts SET customer_id = NULL WHERE tenant_id = :t AND customer_id = :c"),
        "sessions": await run("DELETE FROM site_customer_sessions WHERE tenant_id = :t AND customer_id = :c"),
        "addresses": await run("DELETE FROM site_customer_addresses WHERE tenant_id = :t AND customer_id = :c"),
        "wishlist": await run(
            "DELETE FROM site_customer_wishlist_items WHERE tenant_id = :t AND customer_id = :c"),
        "codes": await run("DELETE FROM site_customer_codes WHERE tenant_id = :t AND phone_e164 = :phone",
                           phone=row.phone_e164),
    }
    await run("DELETE FROM site_customers WHERE tenant_id = :t AND id = :c")
    return counts
