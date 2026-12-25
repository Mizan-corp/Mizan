"""A signed-in visitor's own orders, and the one rule that links an order to an
account (storefront accounts, design D7).

An order belongs to a customer in exactly two ways, and this module is the only
place that decides:

- the order carries that customer's `customer_id` (a signed-in checkout sets it,
  and the claim below writes it onto past guest orders at sign-in), or
- the order's `customer_phone` resolves to the same number as the account's
  verified phone, through app/platform/site/phone_match.py - the last ten digits
  of each side. That is how a guest order placed as 01012345678 and an account
  verified as +201012345678 are the same person, and it is the only other path
  the design allows.

Both readers use it: the visitor's order history here, and the merchant panel in
customers.py. The panel and the account page therefore show the same orders.

Every query runs inside the tenant binding the caller already holds and filters
on that workspace itself (row-level security is a second wall, not the only one):
an account at one merchant can never read or claim another merchant's orders,
even for the same phone.
"""
from __future__ import annotations

from sqlalchemy import or_, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.storefront.models import StorefrontOrder
from app.platform.site.phone_match import phone_digits, phone_tail_expr, phone_tail_sql
from app.platform.tenancy.context import current_tenant_id

ORDER_LIMIT = 20


def owner_condition(customer_id, phone_e164: str | None):
    """SQLAlchemy condition: this order belongs to this customer (D7).

    A phone too short to match contributes only the `customer_id` arm, never a
    tail comparison that could join two unrelated short numbers."""
    digits = phone_digits(phone_e164)
    if not digits:
        return StorefrontOrder.customer_id == customer_id
    return or_(StorefrontOrder.customer_id == customer_id,
               phone_tail_expr(StorefrontOrder.customer_phone) == digits)


_ORDERS_SQL = text(
    "SELECT order_number, status, total_amount, created_at, delivery_type"
    " FROM storefront_orders"
    f" WHERE tenant_id = :t AND (customer_id = :c OR {phone_tail_sql('customer_phone')} = :digits)"
    " ORDER BY created_at DESC NULLS LAST, order_number DESC"
    " LIMIT :limit"
)

_CLAIM_SQL = text(
    "UPDATE storefront_orders SET customer_id = :c"
    f" WHERE tenant_id = :t AND customer_id IS NULL AND {phone_tail_sql('customer_phone')} = :digits"
)


async def read_orders(db: AsyncSession, phone_e164: str | None,
                      customer_id=None) -> list[dict]:
    """The visitor's own orders, newest first. Empty when nothing can match."""
    digits = phone_digits(phone_e164)
    if not digits and customer_id is None:
        return []
    # A phone too short to match binds NULL, so the tail comparison is never true
    # and only the customer_id arm can match.
    rows = (await db.execute(_ORDERS_SQL, {
        "t": current_tenant_id.get(), "c": customer_id, "digits": digits or None, "limit": ORDER_LIMIT,
    })).all()
    if not rows:
        return []
    # The stage the visitor reads (ERP-GAPS G3): a stage the shop keeps from customers shows as the
    # last one before it they see, and a stage the shop renamed shows its new name.
    from app.framework.stages import for_customer, stages_for

    stages = await stages_for(db, "website_order")
    out = []
    for row in rows:
        order = dict(row._mapping)
        shown = for_customer(stages, order.get("status"))
        if shown is not None:
            order["status_shown"] = shown["id"]
            if shown["renamed"]:
                order["status_names"] = {"ar": shown["name"], "en": shown["name_en"] or shown["name"]}
        out.append(order)
    return out


async def claim_orders(db: AsyncSession, customer_id, phone_e164: str | None) -> int:
    """Link this customer's past guest orders to them (D7's claim).

    Runs when a visitor completes a sign-in: every order of this site whose phone
    resolves to the verified number and that is not linked yet gets the
    `customer_id`. Idempotent - a second sign-in finds nothing left to claim - and
    it never touches an order that already belongs to a customer. The caller owns
    the commit.
    """
    digits = phone_digits(phone_e164)
    if not digits:
        return 0
    result = await db.execute(_CLAIM_SQL, {"t": current_tenant_id.get(), "c": customer_id, "digits": digits})
    return int(result.rowcount or 0)
