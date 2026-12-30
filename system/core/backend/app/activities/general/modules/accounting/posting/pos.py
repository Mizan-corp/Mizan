"""Posting rules for the cashier drawer (ADR-014 D3). Each branch has one drawer account.

Drawer row added by hand (source 'drawer_tx', event 'confirm'); rows of a sale, a return or a
customer receipt are posted with their document, not here:
    deposit:    Dr drawer (or the wallet it went to) / Cr the owner's current account
    withdrawal: Dr the owner's current account / Cr drawer (or wallet)
    expense:    Dr the category's expense account, else other expenses / Cr drawer (or wallet)
A deposit or a withdrawal is the shop's own money moving, unless its category says it is income (or an
expense): then the category's account, else other income (or other expenses).
Drawer row cancelled: the reversing entry of the row's entry (or of the customer receipt it held).
Revenue delivered to a safe (source 'drawer_tx', event 'revenue_delivery'):
    Dr the safe / Cr the drawer
Shift closed with a difference (source 'shift', event 'close'):
    short: Dr cash shortage / Cr drawer;  over: Dr drawer / Cr cash surplus
A sale that arrived after its shift closed (source 'sale', event 'shift_difference'): the change of that difference
"""
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import drawer_account, role, shift_warehouse, tenant_of, undo
from app.activities.general.modules.accounting.posting.receipts import undo_receipt
from app.activities.general.modules.accounting.services import chart
from app.activities.general.modules.accounting.services.posting import cr, dr, post, today

MANUAL_TYPES = ("deposit", "expense", "withdrawal")


def _v(obj, key):
    return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)


def _type(tx) -> str:
    t = _v(tx, "type")
    return getattr(t, "value", t)


async def _row_lines(db: AsyncSession, tid, tx, warehouse_id) -> list:
    kind = _type(tx)
    amount = Decimal(str(_v(tx, "amount") or 0))
    if kind not in MANUAL_TYPES or _v(tx, "ref_id") or _v(tx, "customer_payment_id") or amount <= 0:
        return []
    if _v(tx, "payment_method") == "wallet" and _v(tx, "wallet_id"):
        money = await chart.money_account(db, tid, "wallet", _v(tx, "wallet_id"))
    else:
        money = await drawer_account(db, tid, warehouse_id)
    if kind == "expense" or _v(tx, "category_id"):
        counter = await chart.category_account(db, tid, _v(tx, "category_id"), "income" if kind == "deposit" else "expense")
    else:
        counter = await role(db, tid, "owner_current")
    return [dr(money, amount), cr(counter, amount)] if kind == "deposit" else [dr(counter, amount), cr(money, amount)]


async def on_drawer_transaction(db: AsyncSession, *, tx, shift, user_id=None, **_) -> None:
    tid = tenant_of(shift)
    lines = await _row_lines(db, tid, tx, shift.warehouse_id)
    if not lines:
        return
    label = {"deposit": "دواخل درج", "expense": "مصروف من الدرج", "withdrawal": "مسحوبات من الدرج"}[_type(tx)]
    note = _v(tx, "note")
    await post(db, tid, "drawer_tx", _v(tx, "id"), "confirm", today(), lines,
               memo=f"{label}{' — ' + note if note else ''}", warehouse_id=shift.warehouse_id,
               user_id=user_id or _v(tx, "created_by"))


async def on_drawer_cancelled(db: AsyncSession, *, tx, user_id=None, **_) -> None:
    tid = tenant_of(tx)
    if _v(tx, "customer_payment_id"):
        paid = (await db.execute(text("SELECT * FROM customer_payments WHERE tenant_id = :t AND id = :id"),
                                 {"t": tid, "id": _v(tx, "customer_payment_id")})).one()
        await undo_receipt(db, paid, memo="إلغاء تحصيل من الدرج", user_id=user_id)
    else:
        wh = await shift_warehouse(db, _v(tx, "shift_id"))
        await undo(db, tid, "drawer_tx", _v(tx, "id"), "confirm", made_at=_v(tx, "created_at"), lines=lambda _bank: _row_lines(db, tid, tx, wh),
                   memo="إلغاء حركة درج", warehouse_id=wh, user_id=user_id)


async def on_revenue_delivered(db: AsyncSession, *, tx, shift, safe_id, user_id=None, **_) -> None:
    tid = tenant_of(shift)
    amount = Decimal(str(_v(tx, "amount") or 0))
    safe = await chart.money_account(db, tid, "safe", safe_id)
    drawer = await drawer_account(db, tid, shift.warehouse_id)
    await post(db, tid, "drawer_tx", _v(tx, "id"), "revenue_delivery", today(), [dr(safe, amount), cr(drawer, amount)],
               memo="توريد إيرادات الدرج إلى الخزنة", warehouse_id=shift.warehouse_id, user_id=user_id)


async def on_shift_closed(db: AsyncSession, *, shift, user_id=None, **_) -> None:
    diff = Decimal(str(shift.difference or 0))
    if not diff:
        return
    tid = tenant_of(shift)
    drawer = await drawer_account(db, tid, shift.warehouse_id)
    if diff < 0:
        lines = [dr(await role(db, tid, "cash_shortage"), -diff), cr(drawer, -diff)]
        memo = "عجز الدرج عند إغلاق الوردية"
    else:
        lines = [dr(drawer, diff), cr(await role(db, tid, "cash_surplus"), diff)]
        memo = "زيادة الدرج عند إغلاق الوردية"
    await post(db, tid, "shift", shift.id, "close", today(), lines, memo=memo, warehouse_id=shift.warehouse_id,
               user_id=user_id or shift.closed_by)


async def on_shift_recounted(db: AsyncSession, *, shift, sale, was, **_) -> None:
    """A sale that arrived after its shift closed: the surplus it left at the closing is taken back, and what is
    beyond that is a shortage."""
    now, tid = Decimal(str(shift.difference)), tenant_of(shift)
    zero = Decimal("0")
    await post(db, tid, "sale", sale.id, "shift_difference", today(), [
        dr(await role(db, tid, "cash_surplus"), max(was, zero) - max(now, zero)),
        dr(await role(db, tid, "cash_shortage"), max(-now, zero) - max(-was, zero)),
        cr(await drawer_account(db, tid, shift.warehouse_id), was - now),
    ], memo=f"تعديل فرق وردية مغلقة لوصول الفاتورة {sale.invoice_number}", warehouse_id=shift.warehouse_id, user_id=sale.created_by)
