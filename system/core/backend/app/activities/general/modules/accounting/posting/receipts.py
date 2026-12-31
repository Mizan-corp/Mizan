"""Posting rules for what customers owe (ADR-014 D3).

Customer receipt (source 'customer_payment', event 'confirm'):
    Dr the safe / wallet / branch drawer (or the default bank for bank and cheque) / Cr receivables (party)
Receipt reversed (into a safe or wallet): the reversing entry of the receipt's.
Receipt into a drawer given back after its shift closed ('customer_payment' of the reversal): Dr receivables (party) / Cr where it left from
One nobody took, of a closed shift (the same source): Dr receivables (party) / Cr cash shortage, and cash surplus for what is over it
Balance adjustment (source 'customer_adjustment', event 'confirm'), amount = the signed change:
    opening    : up: Dr receivables / Cr opening balance equity;  down: the opposite
    adjustment : up: Dr receivables / Cr other income;  down: Dr other expenses / Cr receivables
"""
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import payment_account, role, shift_warehouse, tenant_of, undo
from app.activities.general.modules.accounting.services.posting import cr, dr, post, today


async def _receipt_lines(db: AsyncSession, tid, payment, wh, bank=None) -> list:
    amount = Decimal(str(payment.amount or 0))
    if amount <= 0:
        return []
    money = await payment_account(db, tid, payment.method, safe_id=payment.safe_id, wallet_id=payment.wallet_id,
                                  drawer_warehouse=wh, bank=bank)
    return [dr(money, amount), cr(await role(db, tid, "receivables"), amount, party_type="customer", party_id=payment.customer_id)]


async def on_customer_payment(db: AsyncSession, *, payment, user_id=None, **_) -> None:
    tid = tenant_of(payment)
    wh = await shift_warehouse(db, payment.shift_id)
    await post(db, tid, "customer_payment", payment.id, "confirm", today(), await _receipt_lines(db, tid, payment, wh),
               memo="تحصيل من عميل" + (f" — {payment.note}" if payment.note else ""), warehouse_id=wh,
               user_id=user_id or payment.created_by)


async def undo_receipt(db: AsyncSession, payment, *, memo: str, user_id=None) -> None:
    tid, wh = tenant_of(payment), await shift_warehouse(db, payment.shift_id)
    await undo(db, tid, "customer_payment", payment.id, "confirm", made_at=payment.created_at, lines=lambda bank: _receipt_lines(db, tid, payment, wh, bank),
               memo=memo, warehouse_id=wh, user_id=user_id)


async def on_customer_payment_reversed(db: AsyncSession, *, payment, reversal, user_id=None, shortage=None, **_) -> None:
    """A receipt into a safe or wallet undone: the reversing entry of the receipt's. One into a drawer that was closed since
    is given back from elsewhere: an entry of its own, so that drawer's account stays as it was counted."""
    if shortage is not None:
        tid, amount, wh = tenant_of(payment), -Decimal(str(reversal.amount)), await shift_warehouse(db, payment.shift_id)
        await post(db, tid, "customer_payment", reversal.id, "confirm", today(),
                   [dr(await role(db, tid, "receivables"), amount, party_type="customer", party_id=payment.customer_id),
                    cr(await role(db, tid, "cash_shortage"), shortage), cr(await role(db, tid, "cash_surplus"), amount - shortage)],
                   memo=reversal.note, warehouse_id=wh, user_id=user_id)
        return
    if payment.shift_id:
        tid, amount, wh = tenant_of(payment), -Decimal(str(reversal.amount)), await shift_warehouse(db, reversal.shift_id)
        money = await payment_account(db, tid, reversal.method, safe_id=reversal.safe_id, wallet_id=reversal.wallet_id, drawer_warehouse=wh)
        await post(db, tid, "customer_payment", reversal.id, "confirm", today(),
                   [dr(await role(db, tid, "receivables"), amount, party_type="customer", party_id=payment.customer_id), cr(money, amount)],
                   memo=reversal.note, warehouse_id=wh, user_id=user_id)
        return
    await undo_receipt(db, payment, memo="عكس تحصيل من عميل", user_id=user_id)


async def on_customer_adjustment(db: AsyncSession, *, adjustment, user_id=None, **_) -> None:
    delta = Decimal(str(adjustment.amount or 0))
    if not delta:
        return
    tid = tenant_of(adjustment)
    receivables = await role(db, tid, "receivables")
    party = {"party_type": "customer", "party_id": adjustment.customer_id}
    amount = abs(delta)
    if adjustment.kind == "opening":
        equity = await role(db, tid, "opening_equity")
        lines = ([dr(receivables, amount, **party), cr(equity, amount)] if delta > 0
                 else [dr(equity, amount), cr(receivables, amount, **party)])
        memo = "رصيد افتتاحي لعميل"
    elif delta > 0:
        lines = [dr(receivables, amount, **party), cr(await role(db, tid, "other_income"), amount)]
        memo = "تسوية رصيد عميل (زيادة)"
    else:
        lines = [dr(await role(db, tid, "other_expenses"), amount), cr(receivables, amount, **party)]
        memo = "تسوية رصيد عميل (تخفيض)"
    if adjustment.note:
        memo += f" — {adjustment.note}"
    await post(db, tid, "customer_adjustment", adjustment.id, "confirm", today(), lines, memo=memo,
               user_id=user_id or adjustment.created_by)
