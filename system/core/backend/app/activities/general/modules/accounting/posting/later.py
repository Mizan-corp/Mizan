"""The posting rules run from what was recorded (#794): each record the books lack (services/gap.py) goes through the
rule that would have posted it then, dated the day it happened. What an event carried and its record doesn't is
worked out here; nothing is posted by a rule of its own."""
import json
import uuid
from decimal import Decimal
from functools import cache
from types import SimpleNamespace

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting import clinic, finance, held as held_money, inventory, payroll, pos, purchases, receipts, sales
from app.activities.general.modules.accounting.services import posting
from app.activities.general.modules.accounting.services.gap import UNDO, UNDONE, Missing
from app.core.exceptions import BusinessError
from app.db.base import Base


@cache
def _of(table: str):
    """The class of another module's records, by their table, as the SQL here names them: the books import no other module."""
    return next(m.class_ for m in Base.registry.mappers if m.local_table.name == table)


async def _get(db: AsyncSession, table: str, record):
    return await db.get(_of(table), record)


async def _row(db: AsyncSession, tid, sql: str, **params) -> dict:
    return dict((await db.execute(text(sql), {"t": tid, **params})).mappings().one())


async def _sale(db, tid, m, by) -> None:
    await sales.on_sale_confirmed(db, sale=await _get(db, "sales", m.id), user_id=by)


async def _sale_return(db, tid, m, by) -> None:
    back = await _get(db, "sales", m.id)
    await sales.on_sale_returned(db, sale=await _get(db, "sales", back.return_of), returned=back, user_id=by)


async def _recounts(db, tid, shift_id=None, sale_id=None) -> list[dict]:
    rows = (await db.execute(text("""
        SELECT a.entity_id AS shift_id, a.details FROM audit_log a
        LEFT JOIN sales s ON s.tenant_id = :t AND s.invoice_number = CAST(a.details AS json) ->> 'invoice'
        WHERE a.tenant_id = :t AND a.entity_type = 'shift' AND a.action_type = 'recount'
          AND (a.entity_id = :shift OR s.id = :sale) ORDER BY a.created_at"""), {"t": tid, "shift": shift_id, "sale": sale_id})).all()
    return [{"shift_id": r.shift_id, **json.loads(r.details)} for r in rows]


async def _shift(db, tid, m, by) -> None:
    shift = await _get(db, "shifts", m.id)
    later = await _recounts(db, tid, shift_id=m.id)
    closed_with = Decimal(later[0]["was"]) if later else shift.difference
    await pos.on_shift_closed(db, user_id=by, shift=SimpleNamespace(
        id=shift.id, tenant_id=tid, warehouse_id=shift.warehouse_id, closed_by=shift.closed_by, difference=closed_with))


async def _shift_recount(db, tid, m, by) -> None:
    change = (await _recounts(db, tid, sale_id=m.id))[0]
    shift = await _get(db, "shifts", change["shift_id"])
    await pos.on_shift_recounted(db, sale=await _get(db, "sales", m.id), was=Decimal(change["was"]), shift=SimpleNamespace(
        tenant_id=tid, warehouse_id=shift.warehouse_id, difference=Decimal(change["difference"])))


async def _drawer(db, tid, m, by) -> None:
    tx = await _get(db, "drawer_transactions", m.id)
    await pos.on_drawer_transaction(db, tx=tx, shift=await _get(db, "shifts", tx.shift_id), user_id=by)


async def _revenue_delivery(db, tid, m, by) -> None:
    tx = await _get(db, "drawer_transactions", m.id)
    safe = await _row(db, tid, "SELECT safe_id FROM safe_deposits WHERE tenant_id = :t AND shift_id = :s AND created_at = :at AND amount = :a LIMIT 1",
                      s=tx.shift_id, at=tx.created_at, a=tx.amount)
    await pos.on_revenue_delivered(db, tx=tx, shift=await _get(db, "shifts", tx.shift_id), user_id=by, **safe)


async def _customer_payment(db, tid, m, by) -> None:
    await receipts.on_customer_payment(db, payment=await _get(db, "customer_payments", m.id), user_id=by)


async def _customer_refund(db, tid, m, by) -> None:
    """Only the audit log says that nobody had taken the money, and how much of the shift's shortage that explained."""
    back = await _get(db, "customer_payments", m.id)
    never_taken = await db.scalar(text("""
        SELECT CAST(a.details AS json) ->> 'shortage_corrected' FROM audit_log a WHERE a.tenant_id = :t AND a.entity_type = 'customer_payment'
           AND a.action_type = 'never_taken' AND a.entity_id = :id LIMIT 1"""), {"t": tid, "id": back.reverses_id})
    await receipts.on_customer_payment_reversed(db, payment=await _get(db, "customer_payments", back.reverses_id), reversal=back, user_id=by,
                                                shortage=None if never_taken is None else Decimal(never_taken))


async def _held(db, tid, m, by) -> None:
    await held_money.on_held_taken(db, payment=await _get(db, "held_payments", m.id), user_id=by)


async def _held_back(db, tid, m, by) -> None:
    use = await _get(db, "held_uses", m.id)
    await held_money.on_held_given_back(db, use=use, payment=await _get(db, "held_payments", use.payment_id), user_id=by)


async def _customer_adjustment(db, tid, m, by) -> None:
    await receipts.on_customer_adjustment(db, adjustment=await _get(db, "customer_adjustments", m.id), user_id=by)


async def _expense(db, tid, m, by) -> None:
    await finance.on_expense_approved(db, expense=await _row(db, tid, "SELECT * FROM expenses WHERE tenant_id = :t AND id = :id", id=m.id), user_id=by)


async def _safe_deposit(db, tid, m, by) -> None:
    d = await _row(db, tid, "SELECT safe_id, shift_id, amount, income, notes, doc_number FROM safe_deposits WHERE tenant_id = :t AND id = :id", id=m.id)
    note = d.pop("notes") or ""
    number = d.pop("doc_number")
    await finance.on_safe_deposited(db, movement_id=m.id, user_id=by, note=note if d["shift_id"] else f"{number} {note}".strip(), **d)


async def _safe_withdrawal(db, tid, m, by) -> None:
    await finance.on_safe_withdrawn(db, movement_id=m.id, user_id=by, **await _row(
        db, tid, "SELECT safe_id, amount, note FROM safe_transactions WHERE tenant_id = :t AND id = :id", id=m.id))


async def _safe_move(db, tid, m, by) -> None:
    await finance.on_safe_moved(db, movement_id=m.id, user_id=by, **await _row(db, tid, """
        SELECT o.safe_id AS from_safe_id, i.safe_id, o.amount, o.note FROM safe_transactions o JOIN safe_transactions i ON i.tenant_id = :t
           AND i.tx_type = 'deposit' AND i.created_at = o.created_at AND i.ref_type = o.ref_type AND i.ref_id = o.ref_id AND i.amount = o.amount
         WHERE o.tenant_id = :t AND o.id = :id LIMIT 1""", id=m.id))


async def _held_settled(db, tid, m, by) -> None:
    r = await _row(db, tid, """
        SELECT d.safe_id, d.amount, d.ref_type, d.ref_id, s.name FROM safe_transactions d JOIN safes s ON s.tenant_id = :t AND s.id = d.safe_id
         WHERE d.tenant_id = :t AND d.id = :id""", id=m.id)
    await finance.on_held_settled(db, movement_id=m.id, safe_id=r["safe_id"], amount=r["amount"], to=r["ref_type"].removeprefix("held_"),
                                  shift=await _get(db, "shifts", r["ref_id"]), name=r["name"], user_id=by)


async def _wallet_transfer(db, tid, m, by) -> None:
    await finance.on_wallet_to_safe(db, movement_id=m.id, user_id=by, **await _row(
        db, tid, "SELECT wallet_id, ref_id AS safe_id, -amount AS amount, note FROM wallet_transactions WHERE tenant_id = :t AND id = :id", id=m.id))


async def _wallet_reset(db, tid, m, by) -> None:
    await finance.on_wallet_reset(db, movement_id=m.id, user_id=by, **await _row(
        db, tid, "SELECT wallet_id, -amount AS old_balance FROM wallet_transactions WHERE tenant_id = :t AND id = :id", id=m.id))


async def _purchase(db, tid, m, by) -> None:
    await purchases.on_purchase_received(db, user_id=by, purchase=await _row(db, tid, """
        SELECT r.po_id AS id, r.tenant_id, p.po_number, r.supplier_id, r.warehouse_id, r.total, r.tax_amount, r.amount_paid, r.safe_id, r.wallet_id,
               r.receipt_number, r.seq AS receipt_seq, r.held, r.first_cost, r.sold_cost_change
        FROM purchase_receipts r JOIN purchase_orders p ON p.tenant_id = :t AND p.id = r.po_id WHERE r.tenant_id = :t AND r.id = :id""", id=m.id))


async def _supplier_chosen(db, tid, m, by) -> None:
    await purchases.on_supplier_chosen(db, user_id=by, purchase=await _row(db, tid, """
        SELECT p.id, p.tenant_id, p.po_number, p.supplier_id, p.warehouse_id,
               (SELECT CAST(a.details AS json) ->> 'amount' FROM audit_log a WHERE a.tenant_id = :t AND a.entity_type = 'purchase'
                 AND a.action_type = 'supplier' AND a.entity_id = p.id LIMIT 1) AS left
        FROM purchase_orders p WHERE p.tenant_id = :t AND p.id = :id""", id=m.id))


async def _sold_cost(db, tid, m, by) -> None:
    await inventory.on_sold_cost_changed(db, movements=[await _get(db, "stock_movements", m.id)], user_id=by)


async def _cost_rounding(db, tid, m, by) -> None:
    kept = _of("cost_roundings")
    rows = (await db.execute(select(kept).where(kept.tenant_id == tid, kept.night_id == m.id).order_by(kept.warehouse_id))).scalars().all()
    await inventory.on_cost_rounded(db, night_id=m.id, rows=rows, user_id=by)


async def _cost_change(db, tid, m, by) -> None:
    change = _of("product_cost_changes")
    changes = (await db.execute(select(change).where(change.tenant_id == tid, change.change_id == m.id))).scalars().all()
    await inventory.on_cost_changed(db, changes=changes, user_id=by)


async def _first_cost(db, tid, m, by) -> None:
    """What moved without a cost until then, and what each branch had of it at that moment."""
    moved = (await db.execute(text("""
        SELECT id, product_id, warehouse_id, movement_type::text AS kind, qty, unit_cost, sale_id, ref_type, ref_id, first_count, created_at
          FROM stock_movements WHERE tenant_id = :t AND cost_found_at = :at ORDER BY id"""), {"t": tid, "at": m.at})).all()
    on_hand = (await db.execute(text("SELECT product_id, warehouse_id, qty, cost_after FROM product_cost_changes "
                                     "WHERE tenant_id = :t AND created_at = :at AND product_id = ANY(:ids) ORDER BY product_id, warehouse_id"),
                                {"t": tid, "at": m.at, "ids": list({x.product_id for x in moved})})).all()
    costs = {x.product_id: x.unit_cost for x in moved} | {h.product_id: h.cost_after for h in on_hand}
    await inventory.on_cost_found(db, costs=costs, movements=moved, on_hand=on_hand, user_id=by, at=m.at, source=m.id)


async def _purchase_return(db, tid, m, by) -> None:
    await purchases.on_purchase_returned(db, user_id=by, purchase_return=await _row(
        db, tid, "SELECT * FROM purchase_returns WHERE tenant_id = :t AND id = :id", id=m.id))


async def _supplier(db, tid, m) -> dict:
    """With what only the audit log says: that a charge was the balance owed before Mizan."""
    return await _row(db, tid, """
        SELECT x.*, EXISTS (SELECT 1 FROM audit_log a WHERE a.tenant_id = :t AND a.entity_type = 'supplier' AND a.action_type = 'opening'
                            AND a.entity_id = x.supplier_id AND a.created_at = x.created_at) AS opening
        FROM supplier_transactions x WHERE x.tenant_id = :t AND x.id = :id""", id=m.id)


async def _supplier_payment(db, tid, m, by) -> None:
    await purchases.on_supplier_payment(db, transaction=await _supplier(db, tid, m), user_id=by)


async def _supplier_charge(db, tid, m, by) -> None:
    await purchases.on_supplier_charge(db, transaction=await _supplier(db, tid, m), user_id=by)


async def _supplier_owed(db, tid, m, by) -> None:
    await purchases.on_supplier_owed(db, line=await _supplier(db, tid, m), day=m.day, user_id=by)


async def _stock(db, tid, m, by) -> None:
    """Those that had no cost then were worth nothing: they are in the entry of their product's first one."""
    first, move = await _get(db, "stock_movements", m.id), _of("stock_movements")
    together = (await db.execute(select(move).where(
        move.tenant_id == tid, move.created_at == first.created_at,
        move.warehouse_id == first.warehouse_id, move.cost_found_at.is_(None)).order_by(move.id))).scalars().all()
    await inventory.on_stock_adjusted(db, movements=together, user_id=by)


async def _payroll(db, tid, m, by) -> None:
    await payroll.on_payroll_approved(db, user_id=by, **await _row(
        db, tid, "SELECT id AS period_id, month, expense_id FROM hr_payroll_periods WHERE tenant_id = :t AND expense_id = :id", id=m.id))


async def _payroll_paid(db, tid, m, by) -> None:
    await payroll.on_payroll_paid(db, user_id=by, **await _row(
        db, tid, "SELECT id AS period_id, month, safe_id, wallet_id FROM hr_payroll_periods WHERE tenant_id = :t AND id = :id", id=m.id))


async def _hr_advance(db, tid, m, by) -> None:
    await payroll.on_hr_advance_paid(db, user_id=by, **await _row(
        db, tid, "SELECT id AS advance_id, employee_id, amount, safe_id, wallet_id, note FROM hr_advances WHERE tenant_id = :t AND id = :id", id=m.id))


async def _clinic_payment(db, tid, m, by) -> None:
    r = await _row(db, tid, """
        SELECT c.id, c.invoice_ref, c.patient_name, COALESCE(c.patient_amount, 0) AS patient_amount, COALESCE(c.insurance_amount, 0) AS insurance_amount,
               s.warehouse_id, p.amount, p.method,
               (SELECT COALESCE(SUM(b.amount), 0) FROM sale_payments b WHERE b.tenant_id = :t AND b.sale_id = p.sale_id
                 AND (b.created_at, b.id) < (p.created_at, p.id)) AS paid_before,
               (SELECT d.shift_id FROM drawer_transactions d WHERE d.tenant_id = :t AND d.ref_id = p.sale_id AND d.created_at = p.created_at LIMIT 1) AS shift_id
        FROM sale_payments p JOIN clinic_invoices c ON c.tenant_id = :t AND c.sale_id = p.sale_id JOIN sales s ON s.tenant_id = :t AND s.id = p.sale_id
        WHERE p.tenant_id = :t AND p.id = :id""", id=m.id)
    shares = {k: Decimal(str(r[k])) for k in ("patient_amount", "insurance_amount", "paid_before")}
    await clinic.on_clinic_invoice_paid(db, user_id=by, invoice={**r, **shares, "id": uuid.UUID(str(r["id"])), "tenant_id": tid},
                                        payment={**r, "id": m.id})


RULES = {
    "sale": _sale, "sale_return": _sale_return, "shift": _shift, "shift_recount": _shift_recount, "drawer": _drawer,
    "revenue_delivery": _revenue_delivery, "customer_payment": _customer_payment, "customer_adjustment": _customer_adjustment,
    "customer_refund": _customer_refund, "held": _held, "held_back": _held_back, "supplier_chosen": _supplier_chosen,
    "expense": _expense, "safe_deposit": _safe_deposit, "safe_withdrawal": _safe_withdrawal,
    "safe_move": _safe_move, "held_settled": _held_settled, "wallet_transfer": _wallet_transfer,
    "wallet_reset": _wallet_reset, "purchase": _purchase, "purchase_return": _purchase_return, "supplier_payment": _supplier_payment,
    "supplier_charge": _supplier_charge, "supplier_owed": _supplier_owed, "stock": _stock, "sold_cost": _sold_cost, "cost_change": _cost_change, "cost_rounding": _cost_rounding,
    "first_cost": _first_cost,
    "payroll": _payroll, "payroll_paid": _payroll_paid, "hr_advance": _hr_advance,
    "clinic_payment": _clinic_payment,
}


async def _sale_undone(db, tid, m, by) -> None:
    await sales.on_sale_cancelled(db, sale=await _get(db, "sales", m.id), user_id=by)


async def _customer_payment_undone(db, tid, m, by) -> None:
    await receipts.undo_receipt(db, await _get(db, "customer_payments", m.id), memo="عكس تحصيل من عميل", user_id=by)


async def _held_undone(db, tid, m, by) -> None:
    await held_money.on_held_cancelled(db, payment=await _get(db, "held_payments", m.id), user_id=by)


async def _drawer_undone(db, tid, m, by) -> None:
    await pos.on_drawer_cancelled(db, tx=await _get(db, "drawer_transactions", m.id), user_id=by)


async def _expense_undone(db, tid, m, by) -> None:
    await finance.on_expense_cancelled(db, expense=await _row(db, tid, "SELECT * FROM expenses WHERE tenant_id = :t AND id = :id", id=m.id), user_id=by)


async def _payroll_undone(db, tid, m, by) -> None:
    """Of a month approved before the opening entry only the last figures are kept: what is taken back is never more than it began with."""
    await payroll.on_payroll_reopened(db, user_id=by, before_opening=True, **await _row(db, tid, """
        SELECT p.id AS period_id, p.month, x.id AS expense_id FROM expenses x JOIN hr_payroll_periods p ON p.tenant_id = :t
           AND (p.expense_id = x.id OR x.notes LIKE 'HR payroll month ' || p.month || '%') WHERE x.tenant_id = :t AND x.id = :id LIMIT 1""", id=m.id))


async def _hr_advance_undone(db, tid, m, by) -> None:
    await payroll.on_hr_advance_cancelled(db, advance_id=m.id, user_id=by)


def _import_undone(kind: str):
    source, event, _rows = UNDONE[kind]

    async def rule(db, tid, m, by) -> None:
        await posting.reverse_source(db, tid, source, m.id, event, user_id=by, memo="تراجع عن استيراد من ملف")
    return rule


RULES |= {kind + UNDO: rule for kind, rule in {
    "sale": _sale_undone, "customer_payment": _customer_payment_undone, "held": _held_undone, "drawer": _drawer_undone,
    "expense": _expense_undone, "payroll": _payroll_undone, "hr_advance": _hr_advance_undone,
    **{k: _import_undone(k) for k in UNDONE if k.startswith("import_")}}.items()}


async def read_ahead(db: AsyncSession, tenant_id, records: list[Missing], held: posting.Held) -> list:
    """The sales and returns of a day at once, rather than one at a time. Keep what it returns until they are posted:
    `db.get` finds a row that is still in use."""
    ids = [m.id for m in records if m.kind in ("sale", "sale_return")]
    if not ids:
        return []
    with posting.holding(held):
        await sales.read_ahead(db, ids)
    sale = _of("sales")
    return list((await db.execute(select(sale).where(sale.tenant_id == tenant_id, sale.id.in_(ids)))).scalars())


async def post(db: AsyncSession, tenant_id, m: Missing, user_id, held: posting.Held) -> None:
    """Makes one missing entry on its day; `posting.write` writes them. What was undone needs the entry it undoes: without it nothing is
    posted, and that is an error, or the books would take one side of it."""
    with posting.dated(m.day), posting.holding(held):
        await RULES[m.kind](db, tenant_id, m, user_id)
        if m.kind.endswith(UNDO):
            source = UNDONE[m.kind.removesuffix(UNDO)][0]
            if not any((source, m.id, event) in held.entries for event in ("reverse", "cancel", "reopen")):
                raise BusinessError("القيد الأصلي للحركة دي مش في الدفاتر")


async def worth_an_entry(db: AsyncSession, tenant_id, m: Missing) -> bool:
    """Whether its rule has anything to post. Nothing is written."""
    point, held = await db.begin_nested(), posting.Held()
    try:
        with posting.dated(m.day), posting.holding(held):
            await RULES[m.kind](db, tenant_id, m, None)
        return bool(held.entries)
    except BusinessError:
        return True  # its day says what stops it
    finally:
        await point.rollback()
