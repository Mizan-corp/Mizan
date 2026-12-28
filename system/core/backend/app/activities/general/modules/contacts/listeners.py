"""Contacts: the events that change a customer's account (app/framework/events.py). In the transaction of the
document that raised each, his payments settle his invoices again (settlements.py)."""
from app.activities.general.modules.contacts import settlements


async def on_sale(db, *, sale, **_):
    """A credit sale made, returned or cancelled."""
    if sale.is_credit and sale.customer_id:
        await settlements.settle(db, sale.customer_id)


async def on_payment(db, *, payment, **_):
    """Money taken from a customer, on the Customers screen or into the drawer."""
    await settlements.settle(db, payment.customer_id, payment=payment)


async def on_payment_voided(db, *, payment, **_):
    await settlements.settle(db, payment.customer_id)


async def on_adjustment(db, *, adjustment, **_):
    await settlements.settle(db, adjustment.customer_id)


async def on_balance_changed(db, *, customer_id, **_):
    """An entry written by hand in the books."""
    await settlements.settle(db, customer_id)


LISTENERS = {
    "sale.confirmed": on_sale,
    "sale.returned": on_sale,
    "sale.cancelled": on_sale,
    "customer_payment.received": on_payment,
    "customer_payment.reversed": on_payment_voided,
    "customer_adjustment.created": on_adjustment,
    "customer.balance_changed": on_balance_changed,
}
