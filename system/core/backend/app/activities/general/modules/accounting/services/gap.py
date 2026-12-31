"""Days missing from the books (#794): what was recorded while accounting was off.

Nothing is posted while the module is off, and nothing keeps when it was off. So a gap is found from the
records themselves: one made after the opening entry was posted (that entry took every balance before it
in) which has no entry of its own. A shop that never turned accounting off has none.

A record and its entry are saved in one transaction, so both have the same `created_at`. That is how money
moved by hand before its entry carried its id is told from money that was never posted.
"""
import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.sales import COST_FOUND_SINCE, RECORDED
from app.activities.general.modules.accounting.services import posting
from app.platform.tenancy.clock import TZ_NAME


@dataclass(frozen=True)
class Missing:
    """One entry to post: which rule (`kind`), of which record, when it was recorded and the day it belongs to."""
    kind: str
    id: uuid.UUID
    at: datetime
    day: date
    first: tuple[str, uuid.UUID] | None = None  # the record whose entry must be in the books before this one


# A shop has tens of thousands of sales, and all but a few have their entry: those are left out first (the array is made
# once, before the rest), and only the others are looked at one by one.
_WITHOUT = """ANY(ARRAY(SELECT x.id FROM sales x WHERE x.tenant_id = :t AND {which} AND NOT EXISTS (
        SELECT 1 FROM acc_entries e WHERE e.tenant_id = :t AND e.source_type = '{source}' AND e.event = 'confirm' AND e.source_id = x.id)))"""
# Worth an entry: money was taken, or goods left that had a cost then.
_WORTH = f"""(EXISTS (SELECT 1 FROM sale_payments p WHERE p.tenant_id = :t AND p.sale_id = s.id AND p.amount > 0)
             OR ROUND((SELECT SUM(ROUND(i.qty * COALESCE(i.unit_cost, 0), 2)) FROM sale_items i WHERE i.tenant_id = :t AND i.sale_id = s.id) - {COST_FOUND_SINCE}, 2) > 0)"""
# A draft is confirmed after it was made, and its payments are recorded then. One sold without a connection is
# dated the day it was sold, and is new to the books when it arrives. An old clinic invoice, whose sale names no module,
# posts its payments.
_SALE = f"""
    SELECT s.id, {RECORDED} AS at,
           CASE WHEN s.received_at <> s.created_at THEN s.created_at END AS on_at
    FROM sales s
    WHERE s.tenant_id = :t AND s.id = {_WITHOUT.format(source="sale", which="x.return_of IS NULL AND x.status IN ('confirmed', 'cancelled')")}
      AND {_WORTH} AND (s.from_module IS NOT NULL OR NOT EXISTS (SELECT 1 FROM clinic_invoices c WHERE c.tenant_id = :t AND c.sale_id = s.id))"""
# A customer's payment into a drawer is undone with its row there while the shift is open.
_IN_ITS_DRAWER = """EXISTS (SELECT 1 FROM drawer_transactions x WHERE x.tenant_id = :t AND x.customer_payment_id = p.id AND x.cancelled_at IS NOT NULL)"""
_BY_SALE = """EXISTS (SELECT 1 FROM sale_payments p WHERE p.tenant_id = :t AND p.safe_id = d.safe_id AND p.created_at = d.created_at)"""

_BY_A_CASHIER = """d.type IN ('deposit', 'expense', 'withdrawal') AND d.amount > 0
          AND d.ref_id IS NULL AND d.customer_payment_id IS NULL AND d.held_payment_id IS NULL"""

# kind: (source_type, event, its records). `on_at`: when the day it belongs to isn't the one it was recorded on.
RECORDS = {
    "sale": ("sale", "'confirm'", _SALE),
    "sale_return": ("sale_return", "'confirm'", f"""
        SELECT s.id, s.created_at AS at
        FROM sales s WHERE s.tenant_id = :t
          AND s.id = {_WITHOUT.format(source="sale_return", which="x.return_of IS NOT NULL AND x.status = 'returned'")} AND {_WORTH}"""),
    "shift_recount": ("sale", "'shift_difference'", """
        SELECT s.id, a.created_at AS at FROM audit_log a
        JOIN sales s ON s.tenant_id = :t AND s.invoice_number = CAST(a.details AS json) ->> 'invoice'
        WHERE a.tenant_id = :t AND a.entity_type = 'shift' AND a.action_type = 'recount'"""),
    # The difference it closed with, before any sale that arrived later changed it.
    "shift": ("shift", "'close'", """
        SELECT s.id, COALESCE(s.counted_at, s.closed_at) AS at FROM shifts s
        WHERE s.tenant_id = :t AND s.status = 'closed' AND COALESCE(
            (SELECT CAST(CAST(a.details AS json) ->> 'was' AS numeric) FROM audit_log a WHERE a.tenant_id = :t
             AND a.entity_type = 'shift' AND a.action_type = 'recount' AND a.entity_id = s.id ORDER BY a.created_at LIMIT 1),
            s.difference, 0) <> 0"""),
    "drawer": ("drawer_tx", "'confirm'", f"""
        SELECT d.id, d.created_at AS at FROM drawer_transactions d WHERE d.tenant_id = :t AND {_BY_A_CASHIER}"""),
    "revenue_delivery": ("drawer_tx", "'revenue_delivery'", """
        SELECT d.id, d.created_at AS at FROM drawer_transactions d
        WHERE d.tenant_id = :t AND d.type = 'revenue_delivery' AND d.amount > 0"""),
    "customer_payment": ("customer_payment", "'confirm'", """
        SELECT p.id, p.created_at AS at FROM customer_payments p WHERE p.tenant_id = :t AND p.amount > 0 AND p.reverses_id IS NULL"""),
    # Given back after the drawer that took it was counted, or never taken: an entry of its own (receipts.py).
    "customer_refund": ("customer_payment", "'confirm'", f"""
        SELECT r.id, r.created_at AS at FROM customer_payments r JOIN customer_payments p ON p.tenant_id = :t AND p.id = r.reverses_id
        WHERE r.tenant_id = :t AND p.shift_id IS NOT NULL AND NOT {_IN_ITS_DRAWER}"""),
    # Money taken before there is a bill, and what was given back of it. Its row in the drawer is this payment's.
    "held": ("held_payment", "'confirm'", "SELECT h.id, h.created_at AS at FROM held_payments h WHERE h.tenant_id = :t"),
    "held_back": ("held_back", "'confirm'", "SELECT u.id, u.created_at AS at FROM held_uses u WHERE u.tenant_id = :t AND u.kind = 'back'"),
    # Not the ones a manual journal entry made to keep the balance along (journal.py): it is their entry.
    "customer_adjustment": ("customer_adjustment", "'confirm'", """
        SELECT c.id, c.created_at AS at FROM customer_adjustments c WHERE c.tenant_id = :t AND c.amount <> 0
          AND NOT EXISTS (SELECT 1 FROM acc_entries e WHERE e.tenant_id = :t AND e.source_type = 'manual' AND e.created_at = c.created_at)"""),
    "expense": ("expense", "'approve'", """
        SELECT x.id, x.approved_at AS at, CAST(x.date AS timestamp) AT TIME ZONE :tz AS on_at FROM expenses x
        WHERE x.tenant_id = :t AND x.approved_at IS NOT NULL AND x.amount > 0 AND (x.safe_id IS NOT NULL OR x.wallet_id IS NOT NULL)
          AND x.payment_method IS DISTINCT FROM 'payroll' AND COALESCE(x.notes, '') NOT LIKE 'HR payroll month%'"""),
    # Not a delivery from a drawer, nor a sale's own money.
    "safe_deposit": ("safe_movement", "'deposit'", f"""
        SELECT d.id, d.created_at AS at FROM safe_deposits d WHERE d.tenant_id = :t AND d.amount > 0 AND NOT {_BY_SALE}
          AND NOT EXISTS (SELECT 1 FROM drawer_transactions r WHERE r.tenant_id = :t AND r.shift_id = d.shift_id
                          AND r.type = 'revenue_delivery' AND r.created_at = d.created_at)"""),
    # A cancelled sale's money leaves the safe with no document named: its cancelling reverses the sale's entry.
    "safe_withdrawal": ("safe_movement", "'withdraw'", """
        SELECT d.id, d.created_at AS at FROM safe_transactions d WHERE d.tenant_id = :t AND d.tx_type = 'withdraw' AND d.ref_type IS NULL
          AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.tenant_id = :t AND a.entity_type = 'sale' AND a.action_type = 'cancel'
                          AND a.created_at = d.created_at)"""),
    # Out of one safe and into another, or what somebody was said to hold, settled (finance/services/safes.py): the row it left by.
    "safe_move": ("safe_movement", "'move'", """
        SELECT d.id, d.created_at AS at FROM safe_transactions d WHERE d.tenant_id = :t AND d.tx_type = 'withdraw' AND d.ref_type IN ('safe_move', 'held_safe')"""),
    "held_settled": ("safe_movement", "d.ref_type", """
        SELECT d.id, d.ref_type, d.created_at AS at FROM safe_transactions d
        WHERE d.tenant_id = :t AND d.tx_type = 'withdraw' AND d.ref_type IN ('held_drawer', 'held_shortage')"""),
    "wallet_transfer": ("wallet_movement", "'transfer'", """
        SELECT w.id, w.created_at AS at FROM wallet_transactions w WHERE w.tenant_id = :t AND w.tx_type = 'safe_transfer'"""),
    "wallet_reset": ("wallet_movement", "'reset'", """
        SELECT w.id, w.created_at AS at FROM wallet_transactions w WHERE w.tenant_id = :t AND w.tx_type = 'adjustment'"""),
    "purchase": ("purchase", "CASE WHEN d.seq > 1 THEN 'receive-' || d.seq ELSE 'receive' END", """
        SELECT r.id, r.po_id AS source, r.seq, r.created_at AS at FROM purchase_receipts r
        WHERE r.tenant_id = :t AND (r.total > 0 OR r.amount_paid > 0 OR r.held <> 0 OR r.first_cost <> 0)"""),
    # What receipts left owed to nobody, once their order got a supplier (purchases/no_supplier.py).
    "supplier_chosen": ("purchase", "'supplier'", """
        SELECT a.entity_id AS id, a.created_at AS at,
               (SELECT r.id FROM purchase_receipts r WHERE r.tenant_id = :t AND r.po_id = a.entity_id ORDER BY r.seq LIMIT 1) AS receipt
        FROM audit_log a WHERE a.tenant_id = :t AND a.entity_type = 'purchase' AND a.action_type = 'supplier'
          AND CAST(CAST(a.details AS json) ->> 'amount' AS numeric) > 0"""),
    "sold_cost": ("sold_cost", "'confirm'", """
        SELECT m.id, m.created_at AS at FROM stock_movements m WHERE m.tenant_id = :t AND m.sold_cost_change <> 0"""),
    "cost_rounding": ("cost_rounding", "'confirm'", """
        SELECT DISTINCT r.night_id AS id, r.created_at AS at FROM cost_roundings r WHERE r.tenant_id = :t"""),
    # A new typed cost. The rows of a first one are with what moved before it (_FIRST_COST).
    # Not the price of goods that came without one: it is in that receipt's entry.
    "cost_change": ("cost_change", "'confirm'", """
        SELECT DISTINCT c.change_id AS id, c.created_at AS at FROM product_cost_changes c WHERE c.tenant_id = :t
           AND NOT EXISTS (SELECT 1 FROM purchase_receipts r WHERE r.tenant_id = :t AND r.id = c.change_id)
           AND NOT EXISTS (SELECT 1 FROM stock_movements m WHERE m.tenant_id = :t AND m.product_id = c.product_id AND m.cost_found_at = c.created_at)"""),
    "purchase_return": ("purchase_return", "'confirm'", """
        SELECT r.id, r.created_at AS at FROM purchase_returns r WHERE r.tenant_id = :t AND (r.total > 0 OR r.held <> 0 OR r.first_cost <> 0)"""),
    "supplier_payment": ("supplier_tx", "'payment'", """
        SELECT x.id, x.created_at AS at FROM supplier_transactions x WHERE x.tenant_id = :t AND x.type = 'credit' AND x.amount > 0
          AND x.from_module IS NULL AND x.purchase_id IS NULL AND (x.safe_id IS NOT NULL OR x.wallet_id IS NOT NULL)"""),
    "supplier_charge": ("supplier_tx", "'charge'", """
        SELECT x.id, x.created_at AS at FROM supplier_transactions x WHERE x.tenant_id = :t AND x.type = 'debit' AND x.amount > 0
          AND x.from_module IS NULL AND x.purchase_id IS NULL
          AND NOT EXISTS (SELECT 1 FROM acc_entries e WHERE e.tenant_id = :t AND e.source_type = 'manual' AND e.created_at = x.created_at)"""),
    # What a module owes someone (purchases/owed.py), below zero too. It is written on the day of the cost, which may be an
    # earlier one: the audit log has when it was recorded.
    "supplier_owed": ("supplier_tx", "'charge'", """
        SELECT x.id, COALESCE((SELECT MIN(a.created_at) FROM audit_log a WHERE a.tenant_id = :t AND a.entity_type = 'supplier' AND a.action_type = 'owe'
                               AND a.entity_id = x.supplier_id AND a.created_at >= x.created_at
                               AND CAST(CAST(a.details AS json) ->> 'amount' AS numeric) = CASE x.type WHEN 'debit' THEN x.amount ELSE -x.amount END),
                              x.created_at) AS at, x.created_at AS on_at
        FROM supplier_transactions x WHERE x.tenant_id = :t AND x.from_module IS NOT NULL"""),
    "payroll": ("payroll", "'approve'", """
        SELECT h.expense_id AS id, h.approved_at AS at FROM hr_payroll_periods h
        WHERE h.tenant_id = :t AND h.status IN ('approved', 'paid') AND h.expense_id IS NOT NULL AND h.approved_amount > 0"""),
    "payroll_paid": ("payroll", "'pay'", """
        SELECT h.id, h.paid_at AS at FROM hr_payroll_periods h WHERE h.tenant_id = :t AND h.status = 'paid' AND h.paid_amount > 0"""),
    "hr_advance": ("hr_advance", "'pay'", """
        SELECT h.id, h.created_at AS at FROM hr_advances h WHERE h.tenant_id = :t AND h.amount > 0 AND h.carried_from_period_id IS NULL
          AND (h.safe_id IS NOT NULL OR h.wallet_id IS NOT NULL)"""),
    "clinic_payment": ("clinic_payment", "'confirm'", """
        SELECT p.id, p.created_at AS at FROM sale_payments p JOIN clinic_invoices c ON c.tenant_id = :t AND c.sale_id = p.sale_id
        JOIN sales s ON s.tenant_id = :t AND s.id = p.sale_id AND s.from_module IS NULL
        WHERE p.tenant_id = :t AND p.amount > 0"""),
}
_BY_HAND = ("safe_movement", "wallet_movement")

# What undid a record: its entry is reversed, if it has one or is about to. `made`: one from before the opening entry has none, and the
# rule takes out what the opening entry had of it.
_IMPORTED = "SELECT a.entity_id AS id, a.created_at AS at FROM audit_log a WHERE a.tenant_id = :t AND a.action_type = 'undo_opening' AND a.entity_type ="
UNDONE = {
    "sale": ("sale", "confirm", """
        SELECT a.entity_id AS id, MAX(a.created_at) AS at, MAX(COALESCE(s.received_at, s.created_at)) AS made
        FROM audit_log a JOIN sales s ON s.tenant_id = :t AND s.id = a.entity_id AND s.status = 'cancelled'
        WHERE a.tenant_id = :t AND a.entity_type = 'sale' AND a.action_type = 'cancel' GROUP BY a.entity_id"""),
    "customer_payment": ("customer_payment", "confirm", f"""
        SELECT p.id, r.created_at AS at, p.created_at AS made FROM customer_payments r JOIN customer_payments p ON p.tenant_id = :t AND p.id = r.reverses_id
        WHERE r.tenant_id = :t AND (p.shift_id IS NULL OR {_IN_ITS_DRAWER})"""),
    "held": ("held_payment", "confirm", """
        SELECT h.id, h.cancelled_at AS at, h.created_at AS made FROM held_payments h WHERE h.tenant_id = :t AND h.cancelled_at IS NOT NULL"""),
    "drawer": ("drawer_tx", "confirm", f"""
        SELECT d.id, d.cancelled_at AS at, d.created_at AS made FROM drawer_transactions d
        WHERE d.tenant_id = :t AND d.cancelled_at IS NOT NULL AND {_BY_A_CASHIER}"""),
    "expense": ("expense", "approve", """
        SELECT x.id, x.cancelled_at AS at, x.approved_at AS made FROM expenses x WHERE x.tenant_id = :t AND x.cancelled_at IS NOT NULL
           AND x.payment_method IS DISTINCT FROM 'payroll' AND COALESCE(x.notes, '') NOT LIKE 'HR payroll month%'"""),
    "payroll": ("payroll", "approve", """
        SELECT x.id, x.cancelled_at AS at, x.approved_at AS made FROM expenses x WHERE x.tenant_id = :t AND x.cancelled_at IS NOT NULL
           AND (x.payment_method = 'payroll' OR x.notes LIKE 'HR payroll month%')"""),
    "hr_advance": ("hr_advance", "pay", """
        SELECT h.id, h.cancelled_at AS at, h.created_at AS made FROM hr_advances h WHERE h.tenant_id = :t AND h.cancelled_at IS NOT NULL"""),
    # An import undone takes its rows away: the audit log keeps which.
    "import_stock": ("stock_movement", "adjust", f"{_IMPORTED} 'stock'"),
    "import_sold_cost": ("sold_cost", "confirm", f"{_IMPORTED} 'stock'"),
    "import_customer": ("customer_adjustment", "confirm", f"{_IMPORTED} 'customer_adjustments'"),
    "import_supplier": ("supplier_tx", "charge", f"{_IMPORTED} 'supplier_transactions'"),
}
UNDO = "_undone"

# Goods counted together are one entry, whose source is one of them: the first row stands for them all. Goods nobody
# had counted, taken in with a sale made without a connection, carry the sale's time: they are new when it arrives. What had no cost then
# was worth nothing: it is in the entry of its product's first cost (_FIRST_COST).
_STOCK = """
    SELECT 'stock' AS kind, (ARRAY_AGG(m.id ORDER BY m.id))[1] AS id, COALESCE(MAX(s.received_at), m.created_at) AS at, CAST(NULL AS timestamptz) AS on_at,
           CAST(NULL AS uuid) AS receipt, false AS unsure
    FROM stock_movements m LEFT JOIN sales s ON s.tenant_id = :t AND s.id = m.sale_id
    WHERE m.tenant_id = :t AND COALESCE(s.received_at, m.created_at) > :since
      AND m.movement_type IN ('adjustment_in', 'adjustment_out', 'damage', 'opening_stock')
    GROUP BY m.created_at, m.warehouse_id
    HAVING SUM(ROUND(m.qty * COALESCE(m.unit_cost, 0), 2)) FILTER (WHERE m.cost_found_at IS NULL) > 0
       AND NOT EXISTS (SELECT 1 FROM acc_entries e WHERE e.tenant_id = :t AND e.source_type = 'stock_movement' AND e.event = 'adjust'
                       AND e.source_id = ANY(ARRAY_AGG(m.id)))"""
# The first cost of products that had none, found at one moment. Its entry is one of what moved without a cost; posted later, of
# what was on hand (product_cost_changes), which no undone import takes away.
_FIRST_COST = """
    SELECT 'first_cost' AS kind, d.id, d.at, CAST(NULL AS timestamptz) AS on_at, CAST(NULL AS uuid) AS receipt, true AS unsure FROM (
        SELECT COALESCE((SELECT (ARRAY_AGG(c.change_id ORDER BY c.change_id))[1] FROM product_cost_changes c WHERE c.tenant_id = :t AND c.created_at = m.cost_found_at),
                        (ARRAY_AGG(m.id ORDER BY m.id))[1]) AS id, m.cost_found_at AS at
        FROM stock_movements m WHERE m.tenant_id = :t AND m.cost_found_at > :since GROUP BY m.cost_found_at) d
    WHERE NOT EXISTS (SELECT 1 FROM acc_entries e WHERE e.tenant_id = :t AND e.source_type = 'stock_movement' AND e.event = 'cost'
                      AND (e.source_id = d.id OR e.created_at = d.at))"""


def _records(kind: str) -> str:
    source, event, rows = RECORDS[kind]
    own_day = "d.on_at" if " AS on_at" in rows else "CAST(NULL AS timestamptz)"
    entry = f"SELECT 1 FROM acc_entries e WHERE e.tenant_id = :t AND e.source_type = '{source}' AND e.event = {event} AND"
    same = f" AND NOT EXISTS ({entry} e.created_at = d.at)" if source in _BY_HAND else ""
    return f"""
    SELECT '{kind}' AS kind, d.id, d.at, {own_day} AS on_at, {"d.receipt" if " AS receipt" in rows else "CAST(NULL AS uuid)"} AS receipt, false AS unsure FROM ({rows}) d
    WHERE d.at > :since AND NOT EXISTS ({entry} e.source_id = {"d.source" if " AS source" in rows else "d.id"}){same}"""  # noqa: S608


def _undone(kind: str) -> str:
    source, event, rows = UNDONE[kind]
    entry = f"SELECT 1 FROM acc_entries e WHERE e.tenant_id = :t AND e.source_type = '{source}' AND e.source_id = d.id AND e.event"
    posted = f"(EXISTS ({entry} = '{event}') OR d.id IN (SELECT m.id FROM missing m WHERE m.kind = '{kind}'))"
    old = " AS made" in rows
    return f"""
    SELECT '{kind}{UNDO}' AS kind, d.id, d.at, CAST(NULL AS timestamptz) AS on_at, CAST(NULL AS uuid) AS receipt, {f"NOT {posted}" if old else "false"} AS unsure FROM ({rows}) d
    WHERE d.at > :since AND NOT EXISTS ({entry} IN ('reverse', 'cancel', 'reopen')) AND ({posted}{" OR d.made < :since" if old else ""})"""  # noqa: S608


_ALL = f"""
    WITH missing AS ({" UNION ALL ".join([*map(_records, RECORDS), _STOCK, _FIRST_COST])}),
    gone AS ({" UNION ALL ".join(map(_undone, UNDONE))})
    SELECT kind, id, at, receipt, unsure, CAST(LEAST(COALESCE(on_at, at), at) AT TIME ZONE :tz AS date) AS day
    FROM (SELECT * FROM missing UNION ALL SELECT * FROM gone) x ORDER BY at, kind LIKE '%{UNDO}', kind, id"""


async def missing(db: AsyncSession, tenant_id: uuid.UUID) -> list[Missing]:
    """Every entry the books lack, in the order things happened. None before there is an opening entry:
    posting it takes today's balances in."""
    opened, _ = await posting.active_source(db, tenant_id, "opening", "opening", "opening")
    if opened is None:
        return []
    # Compiling a query this long takes the database ten times longer than answering it (60,000 sales: 11.6 s, 1.2 without).
    await db.execute(text("SET LOCAL jit = off"))
    rows = await db.execute(text(_ALL), {"t": tenant_id, "since": opened.created_at, "tz": TZ_NAME})
    found = [(Missing(r.kind, r.id, r.at, r.day, ("purchase", r.receipt) if r.receipt else
                      (r.kind.removesuffix(UNDO), r.id) if r.kind.endswith(UNDO) else None), r.unsure) for r in rows]
    # What the opening entry had nothing of, and goods without a cost that left and came back, are worth no entry: their rule says so.
    from app.activities.general.modules.accounting.posting import later

    return [m for m, unsure in found if not unsure or await later.worth_an_entry(db, tenant_id, m)]
