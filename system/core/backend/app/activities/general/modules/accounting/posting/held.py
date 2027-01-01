"""Posting rules for money taken before there is a bill (sales/services/held.py): owed to whoever paid it, in
«دفعات مقدمة من العملاء», until a sale uses it.

Taken (source 'held_payment', event 'confirm'): Dr the drawer / safe or bank account / wallet / default bank / Cr customer deposits
Paid before the shop had Mizan (method 'before'), dated the day it is written: Dr opening equity / Cr customer deposits. No money
of the shop's here took it.
Corrected: the reversing entry of the payment's.
Given back (source 'held_back', id: the held_uses row, event 'confirm'): Dr customer deposits / Cr where it came from,
or the other place it was given back from. What was paid before Mizan has no place of its own: one is always named
Put on his account: the receipt's entry (receipts.py), from customer deposits.
"""
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import payment_account, role, shift_warehouse, tenant_of, undo
from app.activities.general.modules.accounting.services.posting import cr, dr, post, today

BEFORE = "before"


def _memo(payment) -> str:
    return f"{payment.label} (مدفوع قبل ميزان، {payment.paid_on:%d/%m/%Y})" if payment.method == BEFORE else payment.label


async def _taken_lines(db: AsyncSession, tid, payment, bank=None) -> list:
    if payment.method == BEFORE:
        return [dr(await role(db, tid, "opening_equity"), payment.amount), cr(await role(db, tid, "customer_deposits"), payment.amount)]
    money = await payment_account(db, tid, payment.method, safe_id=payment.safe_id, wallet_id=payment.wallet_id, drawer_warehouse=payment.warehouse_id, bank=bank)
    return [dr(money, payment.amount), cr(await role(db, tid, "customer_deposits"), payment.amount)]


async def on_held_taken(db: AsyncSession, *, payment, user_id=None, **_) -> None:
    tid = tenant_of(payment)
    await post(db, tid, "held_payment", payment.id, "confirm", today(), await _taken_lines(db, tid, payment),
               memo=_memo(payment), warehouse_id=payment.warehouse_id, user_id=user_id)


async def on_held_cancelled(db: AsyncSession, *, payment, user_id=None, **_) -> None:
    tid = tenant_of(payment)
    await undo(db, tid, "held_payment", payment.id, "confirm", made_at=payment.created_at, lines=lambda bank: _taken_lines(db, tid, payment, bank),
               memo=f"تصحيح: {_memo(payment)}", warehouse_id=payment.warehouse_id, user_id=user_id)


async def on_held_given_back(db: AsyncSession, *, use, payment, user_id=None, **_) -> None:
    tid = tenant_of(use)
    if payment.method == BEFORE and not use.method:
        raise ValueError(f"held use {use.id}: money paid before Mizan is given back from a place that is named")
    wh = await shift_warehouse(db, use.shift_id) or use.warehouse_id
    place = use if use.method else payment  # another place than it went into, or the same
    money = await payment_account(db, tid, place.method, safe_id=place.safe_id, wallet_id=place.wallet_id, drawer_warehouse=wh)
    await post(db, tid, "held_back", use.id, "confirm", today(),
               [dr(await role(db, tid, "customer_deposits"), use.amount), cr(money, use.amount)],
               memo=f"رد: {_memo(payment)}", warehouse_id=wh, user_id=user_id)
