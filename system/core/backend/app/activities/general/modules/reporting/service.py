"""The reports. Every query runs while the workspace is bound (RLS) and takes a branch scope
(`scope.py`) and whole days in the workspace's time zone.

Sales figures (ADR-014 D4):
- A document's value is its `net_total` (after line and invoice discounts) less its VAT when the
  documents carry VAT (`sales.tax_amount`, ADR-014 D6; `_vat_sql`). Sales are the confirmed
  documents; returns are the return documents (`status = 'returned'` with `return_of`), dated when
  they were made, and are taken off. Old full returns (the sale itself marked `returned`, before
  D4) are neither a sale nor a return, as their totals already cancel out.
- Per line (top products, the daily items): the line's value after its own discount and its share
  of the invoice discount, or the stored `sale_items.net_amount` (without VAT) when there is one.

Profit: from the ledger when the workspace has the accounting module and the ledger covers the
period (the same figures as the income statement), otherwise from the documents (see
`_profit_from_operations`).
"""
import calendar
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.reporting.scope import TZ_NAME, Scope, day_range, day_start, today, week_start
from app.platform.settings.shop_name import shop_name
from app.platform.tenancy.context import bound_tenant_id

D = Decimal
ZERO = D("0")
CENT = D("0.01")

DOCS = "(s.status = 'confirmed' OR (s.status = 'returned' AND s.return_of IS NOT NULL))"
# The invoices counted: work a module billed at zero (Sale.nothing_paid) keeps its costs and is no sale.
SOLD = "s.status = 'confirmed' AND NOT (s.from_module IS NOT NULL AND s.net_total = 0)"
SIGN = "(CASE WHEN s.status = 'confirmed' THEN 1 ELSE -1 END)"
# What a module owes someone (purchases/owed.py): less owed is less spent.
OWED = "(CASE WHEN st.type = 'debit' THEN st.amount ELSE -st.amount END)"
LOCAL_DAY = f"(s.created_at AT TIME ZONE '{TZ_NAME}')::date"


def money(v) -> str:
    """Money in an answer: a decimal string rounded to the piastre ("1234.50"), never a float (REP-15)."""
    return str(D(str(v or 0)).quantize(CENT, rounding=ROUND_HALF_UP))


def qty(v) -> float:
    return float(D(str(v or 0)))


# ── VAT columns (ADR-014 D6) ──────────────────────────────────────────────────────────────────
# Step 6 adds sales.tax_amount, sale_items.net_amount and expenses.tax_amount. Until those columns
# exist the documents hold no VAT and their totals are used as they are.

_present: set[str] = set()


async def has_column(db: AsyncSession, table: str, column: str) -> bool:
    key = f"{table}.{column}"
    if key in _present:
        return True
    found = (await db.execute(text(
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = :t AND column_name = :c"), {"t": table, "c": column})).first() is not None
    if found:
        _present.add(key)
    return found


async def _vat_sql(db: AsyncSession) -> dict[str, str]:
    """SQL for a sale document's value and VAT (alias `s`), the value of a line (alias `si`) that was recorded without
    one, and an expense's amount without VAT (alias `e`)."""
    doc_tax = "COALESCE(s.tax_amount, 0)" if await has_column(db, "sales", "tax_amount") else "0"
    base = "(si.qty * si.unit_price - COALESCE(si.discount, 0))"
    shared = (f"(CASE WHEN SUM({base}) OVER (PARTITION BY s.id) = 0 THEN 0 ELSE {base} - "
              f"COALESCE(s.discount_amount, 0) * {base} / SUM({base}) OVER (PARTITION BY s.id) END)")
    exp_tax = "COALESCE(e.tax_amount, 0)" if await has_column(db, "expenses", "tax_amount") else "0"
    # `doc` is the whole document without VAT: its goods and its delivery fee (a website order's).
    return {"doc_tax": doc_tax, "doc": f"(COALESCE(s.net_total, 0) - {doc_tax})", "shared": shared,
            "delivery": "(s.delivery_fee - s.delivery_tax)",
            "expense": f"(e.amount - {exp_tax})"}


async def _lines_cte(db: AsyncSession, scope: Scope, params: dict) -> str:
    """The lines of the sales and returns made in [:start, :end): sign, qty, cost and value. A document's lines are written
    together, so either all of them keep their value or none does (from before VAT, or a clinic's): only those are shared out,
    which means sorting them."""
    v = await _vat_sql(db)
    columns = f"""s.id AS sale_id, si.id AS item_id, s.warehouse_id, s.cashier_id, si.product_id, si.unit_price, {SIGN} AS sign, si.qty,
               si.qty * COALESCE(si.unit_cost, 0) AS cost"""
    made = f"""FROM sale_items si JOIN sales s ON s.id = si.sale_id
        WHERE s.tenant_id = :tid AND {DOCS} AND s.created_at >= :start AND s.created_at < :end{scope.sql('s.warehouse_id', params)}"""
    return f"""lines AS (
        SELECT {columns}, si.net_amount AS value {made} AND si.net_amount IS NOT NULL
        UNION ALL
        SELECT {columns}, {v['shared']} AS value {made} AND si.net_amount IS NULL
    )"""


# ── sales ─────────────────────────────────────────────────────────────────────────────────────

async def _sales_totals(db: AsyncSession, start: datetime, end: datetime, scope: Scope,
                        tenant_id: uuid.UUID | None = None, samples: bool = True) -> dict:
    """Of the bound workspace, or of `tenant_id` for a caller with none bound (the nightly digest).
    `samples`: count the sample sales too, as the screens that show them do."""
    v = await _vat_sql(db)
    params: dict = {"tid": tenant_id or bound_tenant_id(), "start": start, "end": end}
    row = (await db.execute(text(f"""
        SELECT COUNT(*) FILTER (WHERE {SOLD}) AS invoices,
               COUNT(*) FILTER (WHERE s.status = 'returned') AS returns,
               COALESCE(SUM({v['doc']}) FILTER (WHERE s.status = 'confirmed'), 0) AS sales,
               COALESCE(SUM({v['doc']}) FILTER (WHERE s.status = 'returned'), 0) AS returned,
               COALESCE(SUM({SIGN} * {v['delivery']}), 0) AS delivery,
               COALESCE(SUM({SIGN} * {v['doc']}) FILTER (WHERE s.source = 'website'), 0) AS website,
               COUNT(*) FILTER (WHERE s.status = 'confirmed' AND s.source = 'website') AS website_invoices,
               COALESCE(SUM({SIGN} * {v['doc_tax']}), 0) AS tax, COALESCE(bool_or(s.is_demo), false) AS has_samples
        FROM sales s
        WHERE s.tenant_id = :tid AND {DOCS} AND s.created_at >= :start AND s.created_at < :end{scope.sql('s.warehouse_id', params)}
          AND (:samples OR NOT s.is_demo)
    """), {**params, "samples": samples})).one()
    # total = goods + delivery; the website's part is of both.
    return {"total_sales": money(row.sales - row.returned), "gross_sales": money(row.sales),
            "goods_sales": money(row.sales - row.returned - row.delivery), "delivery_sales": money(row.delivery),
            "website_sales": money(row.website), "website_invoice_count": row.website_invoices,
            "returns_total": money(row.returned), "tax_total": money(row.tax),
            "invoice_count": row.invoices, "returns_count": row.returns, "has_samples": row.has_samples,
            "warehouse_ids": scope.out()}


async def workspace_day_sales(db: AsyncSession, tenant_id: uuid.UUID, day: date, branches: tuple[uuid.UUID, ...] | None = None) -> dict:
    """A workspace's sales of a day over every branch, or over these, by the rule of the daily report and the home's
    card, without its sample sales. It names the workspace itself: the nightly digest runs with none
    bound (#517)."""
    return await _sales_totals(db, *day_range(day, day), Scope(branches), tenant_id, samples=False)


# What was taken off a document, its lines' discounts and its own, as given at the counter (with VAT where
# prices include it). A return gives its share back, so a period's figure is what customers kept.
async def _discounts(db: AsyncSession, start: datetime, end: datetime, scope: Scope) -> Decimal:
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end}
    made = f"{DOCS} AND s.created_at >= :start AND s.created_at < :end{scope.sql('s.warehouse_id', params)}"
    return await db.scalar(text(f"""
        SELECT (SELECT COALESCE(SUM({SIGN} * COALESCE(s.discount_amount, 0)), 0) FROM sales s WHERE s.tenant_id = :tid AND {made})
             + (SELECT COALESCE(SUM({SIGN} * si.discount), 0) FROM sale_items si JOIN sales s ON s.id = si.sale_id
                 WHERE s.tenant_id = :tid AND {made} AND si.discount <> 0)
    """), params)


async def daily_sales(db: AsyncSession, target_date: date, scope: Scope) -> dict:
    start, end = day_range(target_date, target_date)
    out = await _sales_totals(db, start, end, scope)
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end}
    items = (await db.execute(text(f"""
        SELECT COALESCE(SUM({SIGN} * si.qty), 0) FROM sale_items si JOIN sales s ON s.id = si.sale_id
        WHERE s.tenant_id = :tid AND {DOCS} AND s.created_at >= :start AND s.created_at < :end{scope.sql('s.warehouse_id', params)}
    """), params)).scalar_one()
    return {"date": target_date.isoformat(), **out, "total_items": qty(items),
            "discounts_total": money(await _discounts(db, start, end, scope))}


async def sales_trend(db: AsyncSession, days: int, scope: Scope) -> list[dict]:
    """Net sales (less returns) per day for the last `days` days, oldest first, zero days included."""
    last = today()
    first = last - timedelta(days=days - 1)
    v = await _vat_sql(db)
    params: dict = {"tid": bound_tenant_id(), "start": day_start(first), "end": day_start(last + timedelta(days=1))}
    rows = (await db.execute(text(f"""
        SELECT {LOCAL_DAY} AS day, COALESCE(SUM({SIGN} * {v['doc']}), 0) AS total,
               COUNT(*) FILTER (WHERE {SOLD}) AS invoices, bool_or(s.is_demo) AS has_samples
        FROM sales s
        WHERE s.tenant_id = :tid AND {DOCS} AND s.created_at >= :start AND s.created_at < :end{scope.sql('s.warehouse_id', params)}
        GROUP BY 1
    """), params)).all()
    by_day = {r.day: (r.total, r.invoices, r.has_samples) for r in rows}
    out = []
    for i in range(days):
        d = first + timedelta(days=i)
        total, count, has_samples = by_day.get(d, (ZERO, 0, False))
        out.append({"date": d.isoformat(), "total_sales": money(total), "invoice_count": count, "has_samples": has_samples})
    return out


async def monthly_sales(db: AsyncSession, year: int, month: int, scope: Scope) -> dict:
    last_day = calendar.monthrange(year, month)[1]
    start, end = day_range(date(year, month, 1), date(year, month, last_day))
    return {"year": year, "month": month, **await _sales_totals(db, start, end, scope),
            "discounts_total": money(await _discounts(db, start, end, scope))}


async def top_products(db: AsyncSession, date_from: date, date_to: date, scope: Scope, limit: int = 10) -> list[dict]:
    """Products by net revenue in the period: sold less returned, quantity and value."""
    start, end = day_range(date_from, date_to)
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end, "lim": limit}
    cte = await _lines_cte(db, scope, params)
    rows = (await db.execute(text(f"""
        WITH {cte}
        SELECT p.id, p.name, p.unit, SUM(l.sign * l.qty) AS qty, SUM(l.sign * l.value) AS revenue
        FROM lines l JOIN products p ON p.id = l.product_id
        GROUP BY p.id, p.name, p.unit
        HAVING SUM(l.sign * l.qty) <> 0 OR SUM(l.sign * l.value) <> 0
        ORDER BY revenue DESC, p.name
        LIMIT :lim
    """), params)).all()
    return [{"product_id": str(r.id), "product_name": r.name, "unit": r.unit, "qty": qty(r.qty),
             "revenue": money(r.revenue)} for r in rows]


async def sales_by_cashier(db: AsyncSession, date_from: date, date_to: date, scope: Scope) -> list[dict[str, Any]]:
    """Per cashier: their invoices' value after every discount, less the returns they made, so the
    rows add up to the period's net sales."""
    start, end = day_range(date_from, date_to)
    v = await _vat_sql(db)
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end}
    made = f"{DOCS} AND s.created_at >= :start AND s.created_at < :end{scope.sql('s.warehouse_id', params)}"
    rows = (await db.execute(text(f"""
        WITH off AS (SELECT s.cashier_id, SUM({SIGN} * si.discount) AS lines FROM sale_items si JOIN sales s ON s.id = si.sale_id
                      WHERE s.tenant_id = :tid AND {made} AND s.source <> 'website' AND si.discount <> 0 GROUP BY s.cashier_id)
        SELECT u.id, u.full_name,
               COUNT(*) FILTER (WHERE {SOLD}) AS invoices,
               COALESCE(SUM({v['doc']}) FILTER (WHERE s.status = 'confirmed'), 0) AS sales,
               COALESCE(SUM({v['doc']}) FILTER (WHERE s.status = 'returned'), 0) AS returned,
               COALESCE(SUM({SIGN} * COALESCE(s.discount_amount, 0)) FILTER (WHERE s.source <> 'website'), 0) + COALESCE(MAX(off.lines), 0) AS discounts
        FROM sales s JOIN users u ON u.id = s.cashier_id LEFT JOIN off ON off.cashier_id = s.cashier_id
        WHERE s.tenant_id = :tid AND {made}
        GROUP BY u.id, u.full_name
        ORDER BY COALESCE(SUM({SIGN} * {v['doc']}), 0) DESC, u.full_name
    """), params)).all()
    return [{"cashier_id": str(r.id), "cashier_name": r.full_name, "invoice_count": r.invoices,
             "gross_sales": money(r.sales), "returns_total": money(r.returned), "total_sales": money(r.sales - r.returned),
             "discounts_total": money(r.discounts)}
            for r in rows]


# ── profit ────────────────────────────────────────────────────────────────────────────────────

async def _ledger_start(db: AsyncSession, tenant_id: uuid.UUID) -> date | None:
    """The first day the ledger is complete from: the opening entry's date (accounting settings),
    else the first entry's. None while nothing is posted."""
    from app.activities.general.modules.accounting.services import settings as acc_settings

    start = (await acc_settings.get(db, tenant_id))["start_date"]
    if start:
        return start
    return (await db.execute(text("SELECT MIN(date) FROM acc_entries WHERE tenant_id = :t"), {"t": tenant_id})).scalar()


# A first cost found later (stock.first_costs) counts on its document's day, unless the month of that day was closed by then: a closed
# month keeps the profit it was closed with, so it counts on the day it was found, as the ledger posts it. Found before the month was
# closed, or in one opened again since, it is the month's own.
_FOUND_LATE = "m.cost_found_at > (SELECT MIN(COALESCE(c.closed_at, '-infinity')) FROM accounting_periods c WHERE c.tenant_id = :tid AND c.status = 'closed')"  # nothing, where no month is closed


def _counted_on(at: str, found: str) -> str:
    """SQL: when a cost `found` after the month of `at` was closed counts; NULL for one that counts on its own day. The day it was found
    is in an open month (the current one never closes); were it not, the first open day."""
    return f"""(SELECT GREATEST({found}, o.since) FROM (
        SELECT (to_date(MAX(c.month), 'YYYY-MM') + interval '1 month') AT TIME ZONE '{TZ_NAME}' AS since
          FROM accounting_periods c WHERE c.tenant_id = :tid AND c.status = 'closed' AND COALESCE(c.closed_at, '-infinity') < {found}) o WHERE {at} < o.since)"""


def _late_cte(scope: Scope, params: dict, more: str = "") -> str:
    """`late`: the lines sold (less returned) whose cost counts on a later day than theirs: `sold_at`, `counted_at` and `cost`. Their goods
    left under the document, or under the website order it came from."""
    return f"""late AS (
        SELECT si.id AS item_id, s.warehouse_id, s.created_at AS sold_at, d.counted_at, {SIGN} * ROUND(si.qty * si.unit_cost, 2) AS cost
          FROM (SELECT x.sale_id, x.product_id, MAX(x.found_at) AS found_at FROM (
                    SELECT m.sale_id, m.product_id, m.cost_found_at AS found_at FROM stock_movements m
                     WHERE m.tenant_id = :tid AND {_FOUND_LATE} AND m.sale_id IS NOT NULL AND m.movement_type::text IN ('sale', 'return_in')
                    UNION ALL
                    SELECT s.id, m.product_id, m.cost_found_at FROM stock_movements m JOIN sales s ON s.tenant_id = :tid AND s.order_id = m.ref_id
                     WHERE m.tenant_id = :tid AND {_FOUND_LATE} AND m.ref_type = 'site_order' AND m.movement_type::text = 'sale' AND s.return_of IS NULL) x
                 GROUP BY 1, 2) f
          JOIN sales s ON s.tenant_id = :tid AND s.id = f.sale_id AND {DOCS}{scope.sql('s.warehouse_id', params)}
          JOIN sale_items si ON si.sale_id = s.id AND si.product_id = f.product_id
         CROSS JOIN LATERAL (SELECT {_counted_on('s.created_at', 'f.found_at')} AS counted_at) d
         WHERE d.counted_at IS NOT NULL{more})"""


# In a report read from the ledger: the sale is in the books, and so is the entry of that cost (accounting/posting/inventory.py, on_cost_found).
_LATE_IN_BOOKS = """ AND (COALESCE(s.received_at, s.created_at) > (SELECT MAX(o.created_at) FROM acc_entries o WHERE o.tenant_id = :tid AND o.source_type = 'opening'
                  AND o.event = 'opening' AND NOT EXISTS (SELECT 1 FROM acc_entries r WHERE r.reverses_id = o.id))
              OR EXISTS (SELECT 1 FROM acc_entries e WHERE e.tenant_id = :tid AND e.source_type IN ('sale', 'sale_return') AND e.source_id = s.id))
         AND EXISTS (SELECT 1 FROM acc_entries e WHERE e.tenant_id = :tid AND e.source_type = 'stock_movement' AND e.event = 'cost' AND (e.created_at = f.found_at
              OR e.source_id IN (SELECT c.change_id FROM product_cost_changes c WHERE c.tenant_id = :tid AND c.created_at = f.found_at
                                 UNION ALL SELECT m.id FROM stock_movements m WHERE m.tenant_id = :tid AND m.cost_found_at = f.found_at)))"""


@dataclass(frozen=True)
class LateCosts:
    """What the goods sold in a closed month cost, found after it was closed, per branch. `left`: of those sold in the report's days, counted
    later. `came`: counted in its days, by the month they were sold in."""
    left: dict[uuid.UUID, Decimal]
    came: dict[uuid.UUID, dict[str, Decimal]]

    def change(self, branch: uuid.UUID | None = None) -> Decimal:
        """What the report's own lines are out by."""
        mine = [branch] if branch else {*self.left, *self.came}
        return sum((sum(self.came.get(b, {}).values(), ZERO) - self.left.get(b, ZERO) for b in mine), ZERO)

    def line(self) -> dict | None:
        """The report's line of its own, and what it opens; it is in the cost of goods sold."""
        months: dict[str, Decimal] = {}
        for found in self.came.values():
            for month, cost in found.items():
                months[month] = months.get(month, ZERO) + cost
        rows = [{"month": m, "amount": money(v)} for m, v in sorted(months.items()) if v]
        return {"amount": money(sum(months.values(), ZERO)), "months": rows} if rows else None


async def late_costs(db: AsyncSession, start: datetime, end: datetime, scope: Scope, ledger: bool = False) -> LateCosts:
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end}
    rows = (await db.execute(text(f"""
        WITH {_late_cte(scope, params, _LATE_IN_BOOKS if ledger else '')}
        SELECT x.warehouse_id, x.sold, to_char(x.sold_at AT TIME ZONE '{TZ_NAME}', 'YYYY-MM') AS month, SUM(x.cost) AS cost
          FROM (SELECT late.*, sold_at >= :start AND sold_at < :end AS sold, counted_at >= :start AND counted_at < :end AS counted FROM late) x
         WHERE x.sold <> x.counted GROUP BY 1, 2, 3
    """), params)).all()
    left: dict = {}
    came: dict = {}
    for r in rows:
        if r.sold:
            left[r.warehouse_id] = left.get(r.warehouse_id, ZERO) + D(r.cost)
        else:
            came.setdefault(r.warehouse_id, {})[r.month] = D(r.cost)
    return LateCosts(left, came)


async def in_closed_month(db: AsyncSession, day: date) -> bool:
    return bool(await db.scalar(text("SELECT EXISTS (SELECT 1 FROM accounting_periods c WHERE c.tenant_id = :tid AND c.status = 'closed' AND c.month >= :m)"), {"tid": bound_tenant_id(), "m": f"{day:%Y-%m}"}))


async def uncosted_sales(db: AsyncSession, start: datetime, end: datetime, scope: Scope) -> dict[uuid.UUID | None, dict]:
    """The goods sold (less returns) in [:start, :end) at no cost: their whole price counts as profit, so
    every report of profit says how much that is. Per branch, and under None for all of them: `sales`,
    how many `products`, `without_cost`, those that still have none (their first cost corrects the sales),
    and `product_ids`, the 100 of those that sold most, for a screen to open. A service costs nothing and is
    never here, sold or not, nor are goods that came for nothing beside others that have a cost; goods nobody counts
    (`never_count`) are, until they get a cost. A closed month's stay: a cost found since counts later (_counted_on)."""
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end}
    rows = (await db.execute(text(f"""
        WITH {await _lines_cte(db, scope, params)}, {_late_cte(scope, params)}, bare AS (
            SELECT l.warehouse_id, l.product_id, COALESCE(NULLIF(p.avg_cost, 0), p.cost_price, 0) = 0 AS no_cost, SUM(l.sign * l.value) AS sales
              FROM lines l JOIN products p ON p.id = l.product_id
             WHERE p.tenant_id = :tid AND p.kind <> 'service' AND (l.item_id IN (SELECT item_id FROM late WHERE counted_at >= :end) OR l.cost = 0
               AND NOT (COALESCE(NULLIF(p.avg_cost, 0), p.cost_price, 0) > 0 AND EXISTS (SELECT 1 FROM stock_movements m
                        WHERE m.tenant_id = :tid AND m.product_id = p.id AND m.unit_cost = 0
                          AND m.movement_type::text IN ('purchase', 'adjustment_in', 'opening_stock'))))
             GROUP BY 1, 2, 3 HAVING SUM(l.sign * l.qty) <> 0)
        SELECT warehouse_id, GROUPING(warehouse_id) = 1 AS everything, COALESCE(SUM(sales), 0) AS sales, COUNT(DISTINCT product_id) AS products,
               COUNT(DISTINCT product_id) FILTER (WHERE no_cost) AS without_cost, ARRAY_AGG(product_id ORDER BY sales DESC) FILTER (WHERE no_cost) AS ids
          FROM bare GROUP BY GROUPING SETS ((), (warehouse_id))
    """), params)).all()
    return {None if r.everything else r.warehouse_id: {"sales": money(r.sales), "products": r.products, "without_cost": r.without_cost,
                                                                   "product_ids": list(dict.fromkeys(r.ids or []))[:100]} for r in rows}


# The report's own lines, each opening what is behind it: what the stock lost and what the drawers were short of, with the
# role of the ledger's account they are in there.
OWN_LINES = {"loss": ("عجز وتلف المخزون", "Inventory shortage and damage", "inventory_loss"),
             "transfer_loss": ("بضاعة ضاعت في النقل", "Goods lost in transfer", "transfer_loss"),
             "shift_shortage": ("عجز الورديات", "Shift shortages", "cash_shortage")}


# What a movement `m` is to the profit, as the ledger posts it (accounting/posting/inventory.py): 'loss' (a count's
# shortage, damage), 'transfer_loss', 'surplus' (goods a count had that a transfer brought after it are taken off
# it: STOCK_SIGN), or NULL. Opening stock is none of them, nor is a first count that found less than was recorded.
STOCK_RESULT = """(CASE WHEN m.movement_type::text = 'adjustment_in' OR (m.movement_type::text = 'adjustment_out' AND m.ref_type = 'transfer_counted') THEN 'surplus'
        WHEN m.movement_type::text NOT IN ('adjustment_out', 'damage') OR m.first_count OR m.ref_type = 'transfer_first_count' THEN NULL
        WHEN m.ref_type = 'transfer_lost' THEN 'transfer_loss' ELSE 'loss' END)"""
STOCK_SIGN = "(CASE WHEN m.ref_type = 'transfer_counted' THEN -1 ELSE 1 END)"


def _stock_results(scope: Scope, params: dict) -> str:
    """FROM and WHERE of the stock movements `m`, of products `p`, that are a loss or a surplus in [:start, :end): `r.line`
    says which, `r.value` how much (NULL where no cost is known), as the ledger posts them. A movement whose own cost is
    NULL puts a balance right when sample goods are cleared (stock.settle_own_stock): no loss, and not in the ledger.
    One of a month closed before its cost was found has none there, and is again in the days that cost counts in (`m.counted_at`)."""
    return f"""FROM (SELECT own.*, own.created_at AS counted_at FROM stock_movements own
                WHERE own.tenant_id = :tid AND own.created_at >= :start AND own.created_at < :end AND own.cost_found_at IS NULL
               UNION ALL
               SELECT m.*, COALESCE({_counted_on('m.created_at', 'm.cost_found_at')}, m.created_at) FROM stock_movements m
                WHERE m.tenant_id = :tid AND m.cost_found_at IS NOT NULL AND m.created_at < :end) m
         JOIN products p ON p.id = m.product_id AND p.tenant_id = :tid
         CROSS JOIN LATERAL (SELECT {STOCK_RESULT} AS line, CASE WHEN m.counted_at >= :end OR COALESCE(m.unit_cost, 0) = 0 AND COALESCE(NULLIF(p.avg_cost, 0), p.cost_price, 0) = 0
                                   THEN NULL ELSE {STOCK_SIGN} * ROUND(m.qty * COALESCE(m.unit_cost, 0), 2) END AS value) r
         WHERE r.line IS NOT NULL AND m.unit_cost IS NOT NULL
           AND (m.created_at >= :start OR m.counted_at >= :start AND m.counted_at < :end){scope.sql('m.warehouse_id', params)}"""


async def stock_results(db: AsyncSession, start: datetime, end: datetime, scope: Scope) -> dict[str, tuple[Decimal, int]]:
    """Per line ('loss', 'transfer_loss', 'surplus'): its value, and how many products are in it with no known cost."""
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end}
    rows = (await db.execute(text(
        "SELECT r.line, COALESCE(SUM(r.value), 0) AS value, COUNT(DISTINCT m.product_id) FILTER (WHERE r.value IS NULL) AS without_cost "
        f"{_stock_results(scope, params)} GROUP BY r.line"), params)).all()
    found = {r.line: (D(r.value), r.without_cost) for r in rows}
    return {k: found.get(k, (ZERO, 0)) for k in ("loss", "transfer_loss", "surplus")}


@dataclass
class _Month:
    """An approved month's salaries: its expense, the day they count on, and how they split (accounting/posting/payroll.py)."""
    id: uuid.UUID
    day: date
    note: str
    month: str
    expense: Decimal = ZERO
    other: Decimal = ZERO
    shortages: dict[tuple[uuid.UUID, bool], Decimal] = field(default_factory=dict)  # (the shift's branch, back to them) → off its shortage


async def _salaries(db: AsyncSession, date_from: date, date_to: date, ledger: bool) -> list[_Month]:
    """The salaries in these dates: on their expense's day, or for a report from the ledger on the day it posted them. One approved
    before it kept its expense is found by the expense's note. An expense whose month isn't kept is left to be what was paid."""
    from app.activities.general.modules.accounting.posting.payroll import whole_salaries

    day = "en.date" if ledger else "e.date"
    posted = "JOIN acc_entries en ON en.tenant_id = :tid AND en.source_type = 'payroll' AND en.source_id = e.id AND en.event = 'approve'" if ledger else ""
    rows = (await db.execute(text(f"""
        SELECT e.id, {day} AS day, COALESCE(fc.name, 'مصروفات أخرى') AS note, p.id AS period_id, p.month
          FROM expenses e JOIN hr_payroll_periods p ON p.tenant_id = :tid AND p.status IN ('approved', 'paid')
           AND (p.expense_id = e.id OR p.expense_id IS NULL AND e.notes = 'HR payroll month ' || p.month)
          LEFT JOIN financial_categories fc ON fc.id = e.category_id {posted}
         WHERE e.tenant_id = :tid AND e.status = 'approved' AND {day} >= :df AND {day} <= :dt
    """), {"tid": bound_tenant_id(), "df": date_from, "dt": date_to})).all()
    months = {r.period_id: _Month(r.id, r.day, r.note, r.month) for r in rows}
    for s in await whole_salaries(db, list(months)):
        m = months[s.period_id]
        m.expense, m.other = m.expense + s.expense, m.other + s.other
        for branch, got in s.shortages:
            if got:
                m.shortages[branch, got < 0] = m.shortages.get((branch, got < 0), ZERO) + got
    return list(months.values())


def _shifts(scope: Scope, params: dict, amount: str, salaries: list[_Month]) -> str:
    """FROM and WHERE of what the drawers `c` were short of or over by in [:start, :end), on the day and in the branch the
    ledger posts it (accounting/posting/pos.py, receipts.py, finance.py). `c.kind`:
    - 'closed': the difference a shift closed with, or was counted with later. A sale that arrives after it writes over
      `shifts.difference`, so that is what the first of those says it was;
    - 'late_sale': what such a sale changed. Its cash was in the drawer: less over, and what is beyond that is short;
    - 'never_taken': a payment nobody took, found later, was part of the shortage. The shift itself keeps its difference;
    - 'owed': what a cashier who left had been charged for that, an approved expense (`amount`: its SQL);
    - 'held': cash that a closing said somebody took, and the owner made a shortage of (finance/services/safes.py, `settle_held`).
      Their name is the one they have now, or the one the safe kept once their account is gone;
    - 'salary': what a month's salaries were deducted for it, or gave back of that. It names no shift and nobody: whose pay it
      was is for whoever sees the payroll."""
    params["salaries"] = json.dumps([{"id": str(m.id), "day": str(m.day), "branch": str(branch), "amount": str(got), "month": m.month}
                                     for m in salaries for (branch, _), got in m.shortages.items()])
    return f"""FROM (
        SELECT s.id AS id, s.id AS shift_id, 'closed' AS kind, COALESCE(s.counted_at, s.closed_at) AS at, s.warehouse_id,
               GREATEST(-d.was, 0) AS short, GREATEST(d.was, 0) AS over, NULL AS ref
          FROM shifts s CROSS JOIN LATERAL (SELECT COALESCE(
               (SELECT CAST(CAST(a.details AS json) ->> 'was' AS numeric) FROM audit_log a WHERE a.tenant_id = :tid AND a.entity_type = 'shift'
                   AND a.action_type = 'recount' AND a.entity_id = s.id ORDER BY a.created_at LIMIT 1), s.difference, 0) AS was) d
         WHERE s.tenant_id = :tid AND s.status = 'closed'
        UNION ALL
        SELECT a.id, s.id, 'late_sale', a.created_at, s.warehouse_id, GREATEST(-d.now, 0) - GREATEST(-d.was, 0),
               GREATEST(d.now, 0) - GREATEST(d.was, 0), d.invoice
          FROM audit_log a JOIN shifts s ON s.tenant_id = :tid AND s.id = a.entity_id
         CROSS JOIN LATERAL (SELECT CAST(j ->> 'was' AS numeric) AS was, CAST(j ->> 'difference' AS numeric) AS now, j ->> 'invoice' AS invoice
                               FROM CAST(a.details AS json) j) d
         WHERE a.tenant_id = :tid AND a.entity_type = 'shift' AND a.action_type = 'recount'
        UNION ALL
        SELECT a.id, s.id, 'never_taken', a.created_at, s.warehouse_id, -CAST(j ->> 'shortage_corrected' AS numeric), CAST(j ->> 'over' AS numeric),
               (SELECT name FROM customers WHERE tenant_id = :tid AND id = CAST(j ->> 'customer_id' AS uuid))
          FROM audit_log a CROSS JOIN LATERAL CAST(a.details AS json) j JOIN shifts s ON s.tenant_id = :tid AND s.id = CAST(j ->> 'shift_id' AS uuid)
         WHERE a.tenant_id = :tid AND a.entity_type = 'customer_payment' AND a.action_type = 'never_taken'
        UNION ALL
        SELECT e.id, p.shift_id, 'owed', CAST(e.date AS timestamp) AT TIME ZONE '{TZ_NAME}', e.warehouse_id, {amount}, 0, e.owed_to
          FROM expenses e LEFT JOIN customer_payments r ON r.tenant_id = :tid AND r.id = e.correction_id
          LEFT JOIN customer_payments p ON p.tenant_id = :tid AND p.id = r.reverses_id
         WHERE e.tenant_id = :tid AND e.status = 'approved' AND e.correction_id IS NOT NULL
        UNION ALL
        SELECT x.id, s.id, 'held', x.created_at, s.warehouse_id, x.amount, 0, NULLIF(btrim(COALESCE(u.full_name, h.name)), '')
          FROM safe_transactions x JOIN shifts s ON s.tenant_id = :tid AND s.id = x.ref_id JOIN safes h ON h.tenant_id = :tid AND h.id = x.safe_id
          LEFT JOIN users u ON u.tenant_id = :tid AND u.id = h.holder_id
         WHERE x.tenant_id = :tid AND x.ref_type = 'held_shortage' AND x.tx_type = 'withdraw'
        UNION ALL
        SELECT m.id, NULL, 'salary', CAST(m.day AS timestamp) AT TIME ZONE '{TZ_NAME}', m.branch, -m.amount, 0, m.month
          FROM json_to_recordset(CAST(:salaries AS json)) AS m(id uuid, day date, branch uuid, amount numeric, month text)) c
         WHERE c.at >= :start AND c.at < :end{scope.sql('c.warehouse_id', params)}"""


async def _shift_differences(db: AsyncSession, start: datetime, end: datetime, scope: Scope, salaries: list[_Month]) -> tuple[Decimal, Decimal]:
    """What the drawers were short of, and what they were over by. The first is below zero where only corrections are in it."""
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end}
    r = (await db.execute(text(f"SELECT COALESCE(SUM(c.short), 0) AS short, COALESCE(SUM(c.over), 0) AS over "
                               f"{_shifts(scope, params, (await _vat_sql(db))['expense'], salaries)}"), params)).one()
    return D(r.short), D(r.over)


async def shifts_behind(db: AsyncSession, date_from: date, date_to: date, scope: Scope, page: int, size: int) -> dict:
    """The shifts the shortage line of the profit report adds up, the newest first: what each closed short of, what
    changed it later, and what salaries were deducted for them. `total_value` is of all of them."""
    start, end = day_range(date_from, date_to)
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end}
    ledger, _ = await _from_ledger(db, date_from)
    salaries = await _salaries(db, date_from, date_to, ledger)
    behind = _shifts(scope, params, (await _vat_sql(db))["expense"], salaries) + " AND c.short <> 0"
    of = (await db.execute(text(f"SELECT COUNT(*) AS n, COALESCE(SUM(c.short), 0) AS value {behind}"), params)).one()
    rows = (await db.execute(text(f"""
        SELECT x.*, w.name AS branch, u.full_name AS cashier, s.started_at, s.closed_at
          FROM (SELECT c.* {behind} ORDER BY c.at DESC, c.id, c.warehouse_id, c.short LIMIT :lim OFFSET :off) x
          LEFT JOIN shifts s ON s.tenant_id = :tid AND s.id = x.shift_id
          LEFT JOIN warehouses w ON w.tenant_id = :tid AND w.id = x.warehouse_id
          LEFT JOIN users u ON u.tenant_id = :tid AND u.id = s.cashier_id
         ORDER BY x.at DESC, x.id, x.warehouse_id, x.short"""), {**params, "lim": size, "off": (page - 1) * size})).mappings().all()
    return {"items": [{**dict(r), "value": money(r["short"])} for r in rows],
            "total": of.n, "total_value": money(of.value), "page": page, "pages": max(1, -(-of.n // size))}


async def stock_movements_behind(db: AsyncSession, line: str, date_from: date, date_to: date, scope: Scope, page: int, size: int) -> dict:
    """The stock movements a line of the profit report adds up, the newest first. `total_value` is of all of them. In a
    ledger's report the line can differ: a loss with no cost is posted on the day its cost is found, and an entry can be
    made by hand. `counted_at`: the day its cost was found, for one of a month closed before that."""
    start, end = day_range(date_from, date_to)
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end, "line": line}
    behind = _stock_results(scope, params) + " AND r.line = :line"
    of = (await db.execute(text(f"SELECT COUNT(*) AS n, COALESCE(SUM(r.value), 0) AS value {behind}"), params)).one()
    rows = (await db.execute(text(f"""
        SELECT x.*, w.name AS branch, u.full_name AS by_name, t.id AS transfer_id, t.number AS transfer_number, s.id AS stocktake_id, s.number AS stocktake_number
          FROM (SELECT m.id, m.created_at AS at, m.product_id, p.name, p.name_en, p.unit, m.movement_type::text AS kind, m.ref_type, m.ref_id,
                       m.qty * (CASE WHEN m.movement_type::text = 'adjustment_in' THEN 1 ELSE -1 END) AS qty, r.value, m.note, m.warehouse_id, m.created_by,
                       CASE WHEN m.created_at < :start THEN m.counted_at END AS counted_at
                       {behind} ORDER BY m.created_at DESC, m.id LIMIT :lim OFFSET :off) x
          LEFT JOIN warehouses w ON w.tenant_id = :tid AND w.id = x.warehouse_id
          LEFT JOIN users u ON u.tenant_id = :tid AND u.id = x.created_by
          LEFT JOIN stock_transfers t ON t.tenant_id = :tid AND x.ref_type IN ('transfer_lost', 'transfer_counted') AND t.id = x.ref_id
          LEFT JOIN stocktakes s ON s.tenant_id = :tid AND x.ref_type = 'stocktake' AND s.id = x.ref_id
         ORDER BY x.at DESC, x.id"""), {**params, "lim": size, "off": (page - 1) * size})).mappings().all()
    return {"items": [{**dict(r), "value": None if r["value"] is None else money(r["value"])} for r in rows],
            "total": of.n, "total_value": money(of.value), "page": page, "pages": max(1, -(-of.n // size))}


async def _from_ledger(db: AsyncSession, date_from: date) -> tuple[bool, date | None]:
    """Whether the profit from this day on is read from the ledger, and the day the ledger is complete from."""
    from app.framework.activation import get_active_modules

    if "accounting" not in await get_active_modules(db):
        return False, None
    start = await _ledger_start(db, bound_tenant_id())
    return start is not None and date_from >= start, start


async def profit_report(db: AsyncSession, date_from: date, date_to: date, scope: Scope) -> dict:
    uncosted = (await uncosted_sales(db, *day_range(date_from, date_to), scope))[None]
    stock = await stock_results(db, *day_range(date_from, date_to), scope)
    ledger, ledger_start = await _from_ledger(db, date_from)
    late = await late_costs(db, *day_range(date_from, date_to), scope, ledger)
    if ledger:
        out = await _profit_from_ledger(db, bound_tenant_id(), date_from, date_to, scope, stock)
    else:
        out = await _profit_from_operations(db, date_from, date_to, scope, stock, late)
    return {**out, "source": "ledger" if ledger else "operations", "ledger_start": ledger_start.isoformat() if ledger_start else None,
            "uncosted": uncosted, "late_cost": late.line(), "closed": await in_closed_month(db, date_from)}


def _expense_lines(lines: list[tuple[str, str | None, Decimal]], losses: dict[str, Decimal], stock: dict) -> list[dict]:
    """The report's expenses, the largest first. One of OWN_LINES names itself (`opens`), to open what is behind it, and
    says how many products in it have no known cost: it is there for them even at 0.00."""
    out = [(v, {"note": k, "note_en": en, "amount": money(v), "opens": None, "without_cost": 0}) for k, en, v in lines]
    for key, (name, name_en, _) in OWN_LINES.items():
        value, bare = losses[key], stock.get(key, (ZERO, 0))[1]
        if value or bare:
            out.append((value, {"note": name, "note_en": name_en, "amount": money(value), "opens": key, "without_cost": bare}))
    return [line for _, line in sorted(out, key=lambda x: -x[0])]


def _surplus(value: Decimal, stock: dict) -> dict | None:
    """What counts found over the record, which is in `other_income`."""
    return {"amount": money(value), "without_cost": stock["surplus"][1]} if value or stock["surplus"][1] else None


def _margins(out: dict, net_revenue: Decimal, gross: Decimal, net: Decimal) -> dict:
    out["gross_margin"] = round(float(gross / net_revenue * 100), 1) if net_revenue > 0 else 0
    out["net_margin"] = round(float(net / net_revenue * 100), 1) if net_revenue > 0 else 0
    return out


async def _profit_from_ledger(db: AsyncSession, tenant_id: uuid.UUID, date_from: date, date_to: date, scope: Scope, stock: dict) -> dict:
    """The income statement's figures (accounting/services/reports.py), summed over the branches of
    the scope. A branch report leaves out lines with no branch (as the income statement does)."""
    from app.activities.general.modules.accounting.services import reports as acc_reports

    targets = [None] if scope.everything else list(scope.warehouses or ())
    totals = dict.fromkeys(("revenue", "sales_returns", "cogs", "operating_expenses", "other_income", "other_expenses"), ZERO)
    expense_lines: dict[str, Decimal] = {}
    english: dict[str, str | None] = {}
    roles = {r.id: r.role for r in (await db.execute(text("SELECT id, role FROM acc_accounts WHERE tenant_id = :t AND role IS NOT NULL"), {"t": tenant_id})).all()}
    own = {role: key for key, (_, _, role) in OWN_LINES.items()}
    losses = dict.fromkeys(OWN_LINES, ZERO)
    for wh in targets:
        stmt = await acc_reports.income_statement(db, tenant_id, date_from, date_to, wh)
        for key in totals:
            totals[key] += D(str(stmt[key]["total"]))
        for key in ("operating_expenses", "other_expenses"):
            for line in stmt[key]["lines"]:
                if lost := own.get(roles.get(line["id"])):
                    losses[lost] += D(str(line["amount"]))
                    continue
                expense_lines[line["name"]] = expense_lines.get(line["name"], ZERO) + D(str(line["amount"]))
                english[line["name"]] = line["name_en"]
    net_revenue = totals["revenue"] - totals["sales_returns"]
    gross = net_revenue - totals["cogs"]
    expenses = totals["operating_expenses"] + totals["other_expenses"]
    net = gross - expenses + totals["other_income"]
    params: dict = {"t": tenant_id, "df": date_from, "dt": date_to}
    surplus = D((await db.execute(text(f"""
        SELECT COALESCE(SUM(l.credit - l.debit), 0) FROM acc_lines l JOIN acc_entries e ON e.id = l.entry_id AND e.tenant_id = :t
          JOIN acc_accounts a ON a.id = l.account_id AND a.tenant_id = :t
         WHERE l.tenant_id = :t AND a.role = 'other_income' AND e.source_type = 'stock_movement'
           AND e.date >= :df AND e.date <= :dt{scope.sql('l.warehouse_id', params)}"""), params)).scalar_one())
    out = {"from_date": date_from.isoformat(), "to_date": date_to.isoformat(), "warehouse_ids": scope.out(),
           "total_revenue": money(totals["revenue"]), "total_returns": money(totals["sales_returns"]),
           "net_revenue": money(net_revenue), "total_cogs": money(totals["cogs"]), "gross_profit": money(gross),
           "total_expenses": money(expenses), "other_income": money(totals["other_income"]),
           "expenses_detail": _expense_lines([(k, english[k], v) for k, v in expense_lines.items()], losses, stock),
           "stock_surplus": _surplus(surplus, stock),
           "net_profit": money(net)}
    return _margins(out, net_revenue, gross, net)


async def _profit_from_operations(db: AsyncSession, date_from: date, date_to: date, scope: Scope, stock: dict, late: LateCosts) -> dict:
    """From the documents, by the ledger's rules (ADR-014 D3) so both agree where they can:
    - revenue: the goods of confirmed sales, without VAT; returns: the return documents'. Delivery fees
      (website orders) are other income, so they don't raise the margin on the goods;
    - cost: the lines' unit cost (the average cost when sold), less the returned lines';
    - expenses: approved expenses dated in the period, without their VAT, plus the drawers' expense rows.
      Deposits and withdrawals by hand are the shop's own money moving: only one with a category is other
      income (or an expense);
    - salaries: all that was earned, not only what was paid (_salaries). An advance is a cost through the salary
      it comes off, never when it is given; what came off for a shift is less of its shortage; the other
      deductions are other income. A day not worked, and lateness, were not earned: they are in neither.
    - what the drawers were short of, and over by (other income), by _shifts. What a cashier who left is owed back of a
      shortage is an expense, and is on that line instead of its own.
      Expenses and drawer rows are separate records (an expense is paid from a safe or wallet, a drawer row from the drawer), so
      nothing is counted twice. A branch report leaves out expenses with no branch.
    - what a module owes someone (purchases/owed.py), on its own day and branch, paid or not.
    - what the stock lost and what counts found over the record (_stock_results), by the ledger's rules, dated when they
      happened. A product that gets its first cost later gives it to its old sales and movements: here they count on their
      day, in the ledger on the day the cost was found. Those of a month closed before that day count on it here too (_counted_on).
    Not included (the ledger has them): other income put in a safe and wallet resets entered by hand.

    Salaries have no branch, so a branch's report has only what they were deducted for its shifts. They are dated the first
    of their month (the day of the approval, once that month is closed), and in the ledger the day they are approved."""
    start, end = day_range(date_from, date_to)
    v = await _vat_sql(db)
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end}
    docs = (await db.execute(text(f"""
        SELECT COALESCE(SUM({v['doc']} - {v['delivery']}) FILTER (WHERE s.status = 'confirmed'), 0) AS sales,
               COALESCE(SUM({v['doc']} - {v['delivery']}) FILTER (WHERE s.status = 'returned'), 0) AS returned,
               COALESCE(SUM({SIGN} * {v['delivery']}), 0) AS delivery
        FROM sales s
        WHERE s.tenant_id = :tid AND {DOCS} AND s.created_at >= :start AND s.created_at < :end{scope.sql('s.warehouse_id', params)}
    """), params)).one()
    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    cogs = (await db.execute(text(f"""
        SELECT COALESCE(SUM({SIGN} * ROUND(si.qty * COALESCE(si.unit_cost, 0), 2)), 0)
        FROM sale_items si JOIN sales s ON s.id = si.sale_id
        WHERE s.tenant_id = :tid AND {DOCS} AND s.created_at >= :start AND s.created_at < :end{scope.sql('s.warehouse_id', params)}
    """), params)).scalar_one() + late.change()

    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    cogs += await db.scalar(text(f"""
        SELECT COALESCE(SUM(m.sold_cost_change), 0) FROM stock_movements m
        WHERE m.tenant_id = :tid AND m.sold_cost_change IS NOT NULL AND m.created_at >= :start AND m.created_at < :end{scope.sql('m.warehouse_id', params)}
    """), params)  # goods sold before they came in, once their price was known (stock.SoldBefore)
    cogs += await db.scalar(text(f"""
        SELECT COALESCE(SUM(r.sold_cost_change), 0) FROM purchase_receipts r
        WHERE r.tenant_id = :tid AND r.sold_cost_change <> 0 AND r.created_at >= :start AND r.created_at < :end{scope.sql('r.warehouse_id', params)}
    """), params)  # goods sold between their arrival and the day their price was typed (purchases/pricing.py)
    cogs += await db.scalar(text(f"""
        SELECT COALESCE(SUM(c.amount), 0) FROM cost_roundings c
        WHERE c.tenant_id = :tid AND c.created_at >= :start AND c.created_at < :end{scope.sql('c.warehouse_id', params)}
    """), params)  # what rounding left in the stock, moved every night (inventory/services/cost_rounding.py)

    salaries = await _salaries(db, date_from, date_to, ledger=False)
    params = {"tid": bound_tenant_id(), "df": date_from, "dt": date_to, "salaries": [m.id for m in salaries]}
    expense_rows = (await db.execute(text(f"""
        SELECT COALESCE(fc.name, 'مصروفات أخرى') AS note, SUM({v['expense']}) AS total
        FROM expenses e LEFT JOIN financial_categories fc ON fc.id = e.category_id
        WHERE e.tenant_id = :tid AND e.status = 'approved' AND e.date >= :df AND e.date <= :dt{scope.sql('e.warehouse_id', params)}
          AND e.correction_id IS NULL AND e.id <> ALL(:salaries)
        GROUP BY 1
    """), params)).all()
    short, over = await _shift_differences(db, start, end, scope, salaries)
    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    drawer_rows = (await db.execute(text(f"""
        SELECT CAST(dt.type AS text) AS kind, COALESCE(fc.name, NULLIF(dt.note, ''), 'مصروف من الدرج') AS note,
               SUM(dt.amount) AS total
        FROM drawer_transactions dt JOIN shifts sh ON sh.id = dt.shift_id
        LEFT JOIN financial_categories fc ON fc.id = dt.category_id
        WHERE dt.tenant_id = :tid AND dt.cancelled_at IS NULL
          AND (CAST(dt.type AS text) = 'expense' OR (CAST(dt.type AS text) IN ('withdrawal', 'deposit') AND dt.category_id IS NOT NULL))
          AND dt.ref_id IS NULL AND dt.customer_payment_id IS NULL AND dt.held_payment_id IS NULL
          AND dt.created_at >= :start AND dt.created_at < :end{scope.sql('sh.warehouse_id', params)}
        GROUP BY 1, 2
    """), params)).all()

    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    owed_rows = (await db.execute(text(f"""
        SELECT COALESCE(fc.name, 'مصروفات أخرى') AS note, SUM({OWED}) AS total
        FROM supplier_transactions st LEFT JOIN financial_categories fc ON fc.id = st.category_id
        WHERE st.tenant_id = :tid AND st.from_module IS NOT NULL
          AND st.created_at >= :start AND st.created_at < :end{scope.sql('st.warehouse_id', params)}
        GROUP BY 1
    """), params)).all()

    detail: dict[str, Decimal] = {}
    for r in [*expense_rows, *owed_rows]:
        detail[r.note] = detail.get(r.note, ZERO) + D(r.total)
    other_income = D(docs.delivery) + stock["surplus"][0] + over
    for m in salaries if scope.everything else ():
        if m.expense:
            detail[m.note] = detail.get(m.note, ZERO) + m.expense
        other_income += m.other
    for r in drawer_rows:
        if r.kind == "deposit":
            other_income += D(r.total)
        else:
            detail[r.note] = detail.get(r.note, ZERO) + D(r.total)
    losses = {"loss": stock["loss"][0], "transfer_loss": stock["transfer_loss"][0], "shift_shortage": short}
    expenses = sum(detail.values(), ZERO) + sum(losses.values(), ZERO)

    net_revenue = D(docs.sales) - D(docs.returned)
    gross = net_revenue - D(cogs)
    net = gross - expenses + other_income
    out = {"from_date": date_from.isoformat(), "to_date": date_to.isoformat(), "warehouse_ids": scope.out(),
           "total_revenue": money(docs.sales), "total_returns": money(docs.returned), "net_revenue": money(net_revenue),
           "total_cogs": money(cogs), "gross_profit": money(gross), "total_expenses": money(expenses),
           "other_income": money(other_income),
           "expenses_detail": _expense_lines([(k, None, v) for k, v in detail.items()], losses, stock),
           "stock_surplus": _surplus(stock["surplus"][0], stock),
           "net_profit": money(net)}
    return _margins(out, net_revenue, gross, net)


# ── inventory print ───────────────────────────────────────────────────────────────────────────

async def inventory_print_report(db: AsyncSession, warehouse_id: uuid.UUID, with_cost: bool) -> dict[str, Any]:
    """Every active product that has stock, with its quantity in the branch; with `with_cost`, valued at
    its average cost (its listed cost while it has none), as the ledger values stock. One the branch hasn't
    counted has no quantity (`qty` null) and is worth what is recorded of it; `summary.uncounted` says how many there are."""
    wh = (await db.execute(text("SELECT name FROM warehouses WHERE id = :id"), {"id": warehouse_id})).scalar_one()
    rows = (await db.execute(text("""
        SELECT p.name, p.unit, COALESCE(c.name, 'بدون تصنيف') AS category, COALESCE(sc.name, '') AS subcategory,
               CASE WHEN st.product_id IS NOT NULL THEN COALESCE(bal.qty, 0) END AS qty, GREATEST(bal.qty, 0) AS recorded,
               COALESCE(NULLIF(p.avg_cost, 0), p.cost_price, 0) AS cost, COALESCE(p.retail_price, 0) AS retail
        FROM products p
        LEFT JOIN subcategories sc ON sc.id = p.subcategory_id
        LEFT JOIN categories c ON c.id = COALESCE(p.category_id, sc.category_id)
        LEFT JOIN warehouse_product_status st ON st.product_id = p.id AND st.warehouse_id = :wh AND st.status = 'tracked'
        LEFT JOIN stock_balances bal ON bal.product_id = p.id AND bal.warehouse_id = :wh
        WHERE p.tenant_id = :tid AND p.is_active AND p.kind <> 'service'
        ORDER BY NULLIF(c.code, '') NULLS LAST, c.name NULLS LAST, NULLIF(sc.code, '') NULLS LAST, sc.name,
                 NULLIF(p.code, '') NULLS LAST, p.name
    """), {"tid": bound_tenant_id(), "wh": warehouse_id})).all()
    settings = {r.key: r.value for r in (await db.execute(text(
        "SELECT key, value FROM store_settings WHERE tenant_id = :tid"), {"tid": bound_tenant_id()})).all()}

    items, total_cost, total_retail = [], ZERO, ZERO
    for r in rows:
        q = D((r.recorded if r.qty is None else r.qty) or 0)
        retail_value = q * D(r.retail)
        total_retail += retail_value
        item = {"category": r.category, "subcategory": r.subcategory, "name": r.name, "unit": r.unit, "qty": None if r.qty is None else qty(q),
                "retail_price": money(r.retail), "retail_value": money(retail_value)}
        if with_cost:
            cost_value = q * D(r.cost)
            total_cost += cost_value
            item.update(cost_price=money(r.cost), cost_value=money(cost_value))
        items.append(item)
    summary = {"total_products": len(items), "uncounted": sum(1 for r in rows if r.qty is None), "total_retail_value": money(total_retail)}
    if with_cost:
        summary["total_cost_value"] = money(total_cost)
    return {
        "store": {"name": await shop_name(db, settings.get("store_name")), "address": settings.get("store_address", ""),
                  "phone": settings.get("store_phone", "")},
        "warehouse": wh, "generated_at": datetime.now(UTC).isoformat(), "with_cost": with_cost,
        "items": items, "summary": summary,
    }


# ── daily ledger items ────────────────────────────────────────────────────────────────────────

async def daily_items(db: AsyncSession, target_date: date, scope: Scope) -> dict[str, Any]:
    """The day's products: sold per price (quantity and value after every discount), the value
    returned that day per product, and the drawer expenses entered by hand."""
    start, end = day_range(target_date, target_date)
    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end}
    cte = await _lines_cte(db, scope, params)
    sold = (await db.execute(text(f"""
        WITH {cte}
        SELECT l.product_id, p.name, p.unit, l.unit_price AS price,
               COALESCE(SUM(l.qty) FILTER (WHERE l.sign > 0), 0) AS qty,
               COALESCE(SUM(l.value) FILTER (WHERE l.sign > 0), 0) AS total,
               COALESCE(SUM(l.value) FILTER (WHERE l.sign < 0), 0) AS returns
        FROM lines l JOIN products p ON p.id = l.product_id
        GROUP BY l.product_id, p.name, p.unit, l.unit_price
        ORDER BY total DESC, p.name
    """), params)).all()
    returns_by_product: dict = {}
    for r in sold:
        returns_by_product[r.product_id] = returns_by_product.get(r.product_id, ZERO) + D(r.returns)
    items, seen = [], set()
    for r in sold:
        if r.qty == 0 and r.total == 0:
            continue  # only returned at this price: added to the product's row below
        first = r.product_id not in seen
        seen.add(r.product_id)
        items.append({"product_id": str(r.product_id), "name": r.name, "unit": r.unit, "price": money(r.price),
                      "qty": qty(r.qty), "total": money(r.total),
                      "returns": money(returns_by_product[r.product_id] if first else ZERO)})
    for r in sold:
        if r.product_id not in seen:  # returned today, not sold today
            seen.add(r.product_id)
            items.append({"product_id": str(r.product_id), "name": r.name, "unit": r.unit, "price": money(r.price),
                          "qty": 0.0, "total": money(ZERO), "returns": money(returns_by_product[r.product_id])})
    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    expenses = (await db.execute(text(f"""
        SELECT COALESCE(NULLIF(dt.note, ''), 'مصروف') AS note, SUM(dt.amount) AS total
        FROM drawer_transactions dt JOIN shifts sh ON sh.id = dt.shift_id
        WHERE dt.tenant_id = :tid AND CAST(dt.type AS text) = 'expense' AND dt.cancelled_at IS NULL
          AND dt.created_at >= :start AND dt.created_at < :end{scope.sql('sh.warehouse_id', params)}
        GROUP BY 1 ORDER BY 2 DESC
    """), params)).all()
    return {"date": target_date.isoformat(), "warehouse_ids": scope.out(), "items": items,
            "expenses": [{"note": r.note, "total": money(r.total)} for r in expenses]}


# ── periodic ledger ───────────────────────────────────────────────────────────────────────────

# How each period is written, of a local time. A week is its first day, a Saturday (`week_start`); Postgres's begin on Monday.
PERIODS = {"weekly": "TO_CHAR(DATE_TRUNC('week', {at} + INTERVAL '2 days') - INTERVAL '2 days', 'YYYY-MM-DD')",
           "monthly": "TO_CHAR({at}, 'YYYY-MM')", "yearly": "TO_CHAR({at}, 'YYYY')"}
PERIOD_COUNT = 52


def _periods_since(period: str) -> date:
    t = today()
    if period == "weekly":
        return week_start(t) - timedelta(weeks=PERIOD_COUNT - 1)
    if period == "monthly":
        months = t.year * 12 + t.month - 1 - (PERIOD_COUNT - 1)
        return date(months // 12, months % 12 + 1, 1)
    return date(t.year - (PERIOD_COUNT - 1), 1, 1)


async def periodic_ledger(db: AsyncSession, period: str, scope: Scope) -> list[dict[str, Any]]:
    """The last 52 weeks / months / years, newest first: sales, returns (both without VAT, after
    every discount), expenses (approved expenses, drawer expenses and what modules owe people) and the net."""
    label = PERIODS[period]
    since = _periods_since(period)
    v = await _vat_sql(db)
    params: dict = {"tid": bound_tenant_id(), "since": day_start(since)}
    local = f"(s.created_at AT TIME ZONE '{TZ_NAME}')"
    sales = (await db.execute(text(f"""
        SELECT {label.format(at=local)} AS period, MIN({local}) AS first,
               COALESCE(SUM({v['doc']}) FILTER (WHERE s.status = 'confirmed'), 0) AS income,
               COALESCE(SUM({v['doc']}) FILTER (WHERE s.status = 'returned'), 0) AS returns
        FROM sales s
        WHERE s.tenant_id = :tid AND {DOCS} AND s.created_at >= :since{scope.sql('s.warehouse_id', params)}
        GROUP BY 1
    """), params)).all()
    params = {"tid": bound_tenant_id(), "since": day_start(since)}
    dlocal = f"(dt.created_at AT TIME ZONE '{TZ_NAME}')"
    drawer = (await db.execute(text(f"""
        SELECT {label.format(at=dlocal)} AS period, MIN({dlocal}) AS first, SUM(dt.amount) AS total
        FROM drawer_transactions dt JOIN shifts sh ON sh.id = dt.shift_id
        WHERE dt.tenant_id = :tid AND CAST(dt.type AS text) = 'expense' AND dt.cancelled_at IS NULL
          AND dt.created_at >= :since{scope.sql('sh.warehouse_id', params)}
        GROUP BY 1
    """), params)).all()
    params = {"tid": bound_tenant_id(), "since_d": since}
    approved = (await db.execute(text(f"""
        SELECT {label.format(at='CAST(e.date AS timestamp)')} AS period,
               MIN(CAST(e.date AS timestamp)) AS first, SUM({v['expense']}) AS total
        FROM expenses e
        WHERE e.tenant_id = :tid AND e.status = 'approved' AND e.date >= :since_d{scope.sql('e.warehouse_id', params)}
        GROUP BY 1
    """), params)).all()
    params = {"tid": bound_tenant_id(), "since": day_start(since)}
    olocal = f"(st.created_at AT TIME ZONE '{TZ_NAME}')"
    owed = (await db.execute(text(f"""
        SELECT {label.format(at=olocal)} AS period, MIN({olocal}) AS first, SUM({OWED}) AS total
        FROM supplier_transactions st
        WHERE st.tenant_id = :tid AND st.from_module IS NOT NULL AND st.created_at >= :since{scope.sql('st.warehouse_id', params)}
        GROUP BY 1
    """), params)).all()
    table: dict[str, dict] = {}
    for r in sales:
        table.setdefault(r.period, {"first": r.first, "income": ZERO, "returns": ZERO, "expenses": ZERO})
        table[r.period].update(income=D(r.income), returns=D(r.returns))
    for r in [*drawer, *approved, *owed]:
        row = table.setdefault(r.period, {"first": r.first, "income": ZERO, "returns": ZERO, "expenses": ZERO})
        row["expenses"] += D(r.total)
        row["first"] = min(row["first"], r.first)
    ordered = sorted(table.items(), key=lambda kv: kv[1]["first"], reverse=True)
    return [{"period": p, "income": money(r["income"]), "returns": money(r["returns"]), "expenses": money(r["expenses"]),
             "net": money(r["income"] - r["returns"] - r["expenses"])} for p, r in ordered]


# ── cash flow ─────────────────────────────────────────────────────────────────────────────────

async def cash_flow(db: AsyncSession, date_from: date, date_to: date, scope: Scope) -> dict[str, Any]:
    """Money that came in and went out in the period, by what moved it (REP-8). From the ledger's
    money accounts when the workspace has accounting and the ledger covers the period
    (`source: "ledger"`), otherwise from the documents (`source: "operations"`). Each `lines` row is
    a kind of document, keyed like the ledger's sources (sale, sale_return, customer_payment,
    expense, supplier_tx, payroll, hr_advance, drawer_tx, safe_movement…): what came in, what went
    out, the net."""
    from app.framework.activation import get_active_modules
    from app.platform.tenancy.context import current_tenant_id

    day_range(date_from, date_to)  # validates the range
    tenant_id = current_tenant_id.get()
    ledger_start = None
    if "accounting" in await get_active_modules(db):
        ledger_start = await _ledger_start(db, tenant_id)
        if ledger_start is not None and date_from >= ledger_start:
            out = await _cash_flow_from_ledger(db, tenant_id, date_from, date_to, scope)
            return {**out, "source": "ledger", "ledger_start": ledger_start.isoformat()}
    out = await _cash_flow_from_operations(db, date_from, date_to, scope)
    return {**out, "source": "operations", "ledger_start": ledger_start.isoformat() if ledger_start else None}


def _flow_lines(rows: dict[str, tuple[Decimal, Decimal]]) -> tuple[list[dict], Decimal, Decimal]:
    lines = [{"key": k, "in": money(i), "out": money(o), "net": money(i - o)}
             for k, (i, o) in sorted(rows.items(), key=lambda kv: -(kv[1][0] + kv[1][1])) if i or o]
    return lines, sum((i for i, _ in rows.values()), ZERO), sum((o for _, o in rows.values()), ZERO)


async def _cash_flow_from_ledger(db: AsyncSession, tenant_id: uuid.UUID, date_from: date, date_to: date,
                                 scope: Scope) -> dict[str, Any]:
    """The money accounts' lines (every safe, bank account, wallet and drawer, `acc_money_accounts`),
    netted per document: a document that brought money in (a sale) is an inflow, one that took it
    out (an expense) an outflow, and one that only moved it between the company's own accounts (a
    revenue delivery, a wallet emptied into a safe) nets to zero and isn't cash flow. A document and
    its reversal in the same period cancel out. The opening entry is the opening balance, not a
    flow. Goods paid for on receipt without a supplier are apart from those of a supplier. A branch report covers the
    lines of the branch (a safe without a branch is left out)."""
    params: dict = {"t": tenant_id, "df": date_from, "dt": date_to}
    branch = scope.sql("l.warehouse_id", params)
    rows = (await db.execute(text(f"""
        WITH moves AS (
            SELECT CASE WHEN e.source_type = 'purchase' AND NOT EXISTS (
                       SELECT 1 FROM acc_lines p WHERE p.tenant_id = :t AND p.entry_id = e.id AND p.party_type = 'supplier')
                   THEN 'purchase_no_supplier' ELSE e.source_type END AS source_type, e.source_id, SUM(l.debit - l.credit) AS net
            FROM acc_lines l
            JOIN acc_entries e ON e.id = l.entry_id
            JOIN acc_money_accounts m ON m.account_id = l.account_id AND m.tenant_id = e.tenant_id
            WHERE e.tenant_id = :t AND e.date >= :df AND e.date <= :dt AND e.source_type <> 'opening'{branch}
            GROUP BY 1, e.source_id
        )
        SELECT source_type, COALESCE(SUM(net) FILTER (WHERE net > 0), 0) AS incoming,
               COALESCE(-SUM(net) FILTER (WHERE net < 0), 0) AS outgoing
        FROM moves GROUP BY source_type
    """), params)).all()
    lines, total_in, total_out = _flow_lines({r.source_type: (D(r.incoming), D(r.outgoing)) for r in rows})

    params = {"t": tenant_id, "df": date_from, "dt": date_to}
    branch = scope.sql("l.warehouse_id", params)
    accounts = (await db.execute(text(f"""
        SELECT a.code, a.name, a.name_en, m.kind,
               COALESCE(SUM(l.debit - l.credit) FILTER (WHERE e.date < :df OR e.source_type = 'opening'), 0) AS opening,
               COALESCE(SUM(l.debit) FILTER (WHERE e.date >= :df AND e.source_type <> 'opening'), 0) AS incoming,
               COALESCE(SUM(l.credit) FILTER (WHERE e.date >= :df AND e.source_type <> 'opening'), 0) AS outgoing
        FROM acc_lines l
        JOIN acc_entries e ON e.id = l.entry_id
        JOIN acc_money_accounts m ON m.account_id = l.account_id AND m.tenant_id = e.tenant_id
        JOIN acc_accounts a ON a.id = l.account_id
        WHERE e.tenant_id = :t AND e.date <= :dt{branch}
        GROUP BY a.code, a.name, a.name_en, m.kind
        ORDER BY a.code
    """), params)).all()
    opening = sum((D(r.opening) for r in accounts), ZERO)
    return {
        "from_date": date_from.isoformat(), "to_date": date_to.isoformat(), "warehouse_ids": scope.out(),
        "lines": lines, "total_in": money(total_in), "total_out": money(total_out),
        "net_cash_flow": money(total_in - total_out),
        "opening_balance": money(opening), "closing_balance": money(opening + total_in - total_out),
        "accounts": [{"code": r.code, "name": r.name, "name_en": r.name_en, "kind": r.kind, "opening": money(r.opening), "in": money(r.incoming),
                      "out": money(r.outgoing), "closing": money(D(r.opening) + D(r.incoming) - D(r.outgoing))}
                     for r in accounts],
    }


# What moved a safe or a wallet with no document of its own, each move once and by its ledger source. A sale confirmed into
# a safe, a shift's cash, a cancelled sale's refund and an expense approved before movements carried their document (v81)
# have no document on the movement either: they are known by the moment they share with it (one transaction, one now()).
# A journal entry that moves money between two of them nets to zero.
_BY_HAND = """
    SELECT kind, SUM(GREATEST(net, 0)) AS incoming, -SUM(LEAST(net, 0)) AS outgoing FROM (
        SELECT 'safe_movement' AS kind, d.id, d.amount AS net FROM safe_deposits d
        WHERE d.tenant_id = :tid AND d.shift_id IS NULL AND d.created_at >= :start AND d.created_at < :end
          AND NOT EXISTS (SELECT 1 FROM sale_payments p WHERE p.tenant_id = :tid AND p.safe_id = d.safe_id AND p.created_at = d.created_at)
        UNION ALL
        SELECT 'safe_movement', t.id, -t.amount FROM safe_transactions t
        WHERE t.tenant_id = :tid AND t.tx_type = 'withdraw' AND (t.ref_type IS NULL OR t.ref_type = 'held_shortage') AND t.created_at >= :start AND t.created_at < :end
          AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.tenant_id = :tid AND a.entity_type = 'sale' AND a.action_type = 'cancel'
                          AND a.created_at = t.created_at AND a.created_at >= :start AND a.created_at < :end)
          AND NOT EXISTS (SELECT 1 FROM expenses e WHERE e.tenant_id = :tid AND e.safe_id = t.safe_id AND e.approved_at = t.created_at)
        UNION ALL
        SELECT 'wallet_movement', w.id, w.amount FROM wallet_transactions w
        WHERE w.tenant_id = :tid AND w.tx_type = 'adjustment' AND w.created_at >= :start AND w.created_at < :end
        UNION ALL
        SELECT 'manual', m.ref_id, SUM(m.net) FROM (
            SELECT ref_id, CASE WHEN tx_type = 'withdraw' THEN -amount ELSE amount END AS net FROM safe_transactions
            WHERE tenant_id = :tid AND ref_type = 'acc_entry' AND created_at >= :start AND created_at < :end
            UNION ALL
            SELECT ref_id, amount FROM wallet_transactions
            WHERE tenant_id = :tid AND tx_type = 'acc_entry' AND created_at >= :start AND created_at < :end) m
        GROUP BY m.ref_id
    ) moves GROUP BY kind"""


async def _cash_flow_from_operations(db: AsyncSession, date_from: date, date_to: date, scope: Scope) -> dict[str, Any]:
    """From the documents, each counted once:
    in: sales paid other than on credit or still to collect (cash on delivery), per payment method, customers' payments, purchase returns
    refunded by suppliers, deposits entered by hand in the drawers;
    out: refunds of sales returns, payments to suppliers (on receipt and later), goods bought without a
    supplier (paid on receipt), approved expenses other than salaries, salaries paid, advances paid to
    employees (less those cancelled), drawer expenses and withdrawals entered by hand;
    in or out: safe deposits and withdrawals, wallet resets and manual journal entries on a safe or a wallet, and
    what a drawer's count was over or short at its closing.
    So the net is what the safes, drawers and wallets changed by, plus what was paid by card or bank transfer
    with no safe named (test_cash_flow_matches_the_money.py goes through all of it).
    Moves between the company's own drawers, safes and wallets are not cash flow. Customers' and
    suppliers' payments, purchase refunds, salaries, advances, and what moves a safe or a wallet by hand have no
    branch: they appear only in the report of every branch."""
    start, end = day_range(date_from, date_to)
    v = await _vat_sql(db)
    whole = scope.everything

    async def scalar(sql: str, params: dict) -> Decimal:
        return D((await db.execute(text(sql), params)).scalar() or 0)

    params: dict = {"tid": bound_tenant_id(), "start": start, "end": end}
    by_method = (await db.execute(text(f"""
        SELECT sp.method, CAST(s.status AS text) AS status, COALESCE(SUM(sp.amount), 0) AS total
        FROM sale_payments sp JOIN sales s ON s.id = sp.sale_id
        WHERE s.tenant_id = :tid AND {DOCS} AND sp.method NOT IN ('credit', 'cod', 'held') AND s.created_at >= :start AND s.created_at < :end
              {scope.sql('s.warehouse_id', params)}
        GROUP BY 1, 2
    """), params)).all()
    sales_in = {r.method: D(r.total) for r in by_method if r.status == "confirmed"}
    refunds_out = sum((D(r.total) for r in by_method if r.status == "returned"), ZERO)
    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    credit_sales = await scalar(f"""
        SELECT COALESCE(SUM(sp.amount), 0) FROM sale_payments sp JOIN sales s ON s.id = sp.sale_id
        WHERE s.tenant_id = :tid AND s.status = 'confirmed' AND sp.method = 'credit' AND s.created_at >= :start AND s.created_at < :end
              {scope.sql('s.warehouse_id', params)}""", params)

    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    drawer = {r.kind: D(r.total) for r in (await db.execute(text(f"""
        SELECT CAST(dt.type AS text) AS kind, COALESCE(SUM(dt.amount), 0) AS total
        FROM drawer_transactions dt JOIN shifts sh ON sh.id = dt.shift_id
        WHERE dt.tenant_id = :tid AND CAST(dt.type AS text) IN ('deposit', 'expense', 'withdrawal') AND dt.cancelled_at IS NULL
          AND dt.ref_id IS NULL AND dt.customer_payment_id IS NULL AND dt.held_payment_id IS NULL
          AND dt.created_at >= :start AND dt.created_at < :end{scope.sql('sh.warehouse_id', params)}
        GROUP BY 1"""), params)).all()}

    p = {"tid": bound_tenant_id(), "start": start, "end": end}
    customer_payments = await scalar(
        # Cancelling one whose money nobody took names no safe, wallet or drawer: none moves (pos/never_taken.py).
        "SELECT COALESCE(SUM(amount), 0) FROM customer_payments "
        "WHERE tenant_id = :tid AND COALESCE(method, '') <> 'held' AND (reverses_id IS NULL OR num_nonnulls(safe_id, wallet_id, shift_id) > 0) "
        "AND created_at >= :start AND created_at < :end", p) if whole else ZERO
    supplier_payments = await scalar(
        # A return is a credit too: it takes goods off his account, not money out. So is a journal entry's (below, by hand).
        "SELECT COALESCE(SUM(st.amount), 0) FROM supplier_transactions st WHERE st.tenant_id = :tid AND st.type = 'credit' AND st.from_module IS NULL "
        "AND st.created_at >= :start AND st.created_at < :end AND NOT EXISTS (SELECT 1 FROM purchase_returns r "
        "WHERE r.tenant_id = :tid AND r.po_id = st.purchase_id AND r.return_number = st.reference_doc) AND NOT EXISTS "
        "(SELECT 1 FROM acc_entries e WHERE e.tenant_id = :tid AND e.number = st.reference_doc AND e.created_at = st.created_at)",
        p) if whole else ZERO
    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    no_supplier = await scalar(f"""
        SELECT COALESCE(SUM(r.amount_paid), 0) FROM purchase_receipts r WHERE r.tenant_id = :tid AND r.supplier_id IS NULL
          AND r.created_at >= :start AND r.created_at < :end{scope.sql('r.warehouse_id', params)}""", params)
    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    counted = (await db.execute(text(f"""
        SELECT COALESCE(SUM(GREATEST(sh.difference, 0)), 0) AS incoming, COALESCE(-SUM(LEAST(sh.difference, 0)), 0) AS outgoing
        FROM shifts sh WHERE sh.tenant_id = :tid AND sh.status = 'closed'
          AND COALESCE(sh.counted_at, sh.closed_at) >= :start AND COALESCE(sh.counted_at, sh.closed_at) < :end
          {scope.sql('sh.warehouse_id', params)}"""), params)).one()
    by_hand = {r.kind: (D(r.incoming), D(r.outgoing)) for r in (await db.execute(text(_BY_HAND), p)).all()} if whole else {}
    purchase_refunds = await scalar(
        "SELECT COALESCE(SUM(refund_amount), 0) FROM purchase_returns "
        "WHERE tenant_id = :tid AND created_at >= :start AND created_at < :end", p) if whole else ZERO
    payroll_paid = await scalar(
        "SELECT COALESCE(SUM(paid_amount), 0) FROM hr_payroll_periods WHERE tenant_id = :tid AND status = 'paid' "
        "AND paid_at >= :start AND paid_at < :end", p) if whole else ZERO
    # Advances paid out of a safe or wallet (a carried advance moved no cash), less the cancelled.
    advances_paid = await scalar("""
        SELECT COALESCE(SUM(amount) FILTER (WHERE created_at >= :start AND created_at < :end), 0)
             - COALESCE(SUM(amount) FILTER (WHERE status = 'cancelled' AND cancelled_at >= :start AND cancelled_at < :end), 0)
        FROM hr_advances WHERE tenant_id = :tid AND (safe_id IS NOT NULL OR wallet_id IS NOT NULL)""", p) if whole else ZERO
    # Money taken before there is a bill, and what was given back of it (sales/services/held.py). What was paid before the
    # shop had Mizan came in nowhere here.
    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    held_in = await scalar(f"""
        SELECT COALESCE(SUM(amount), 0) FROM held_payments h WHERE h.tenant_id = :tid AND h.cancelled_at IS NULL AND h.method <> 'before'
          AND h.created_at >= :start AND h.created_at < :end{scope.sql('h.warehouse_id', params)}""", params)
    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    held_out = await scalar(f"""
        SELECT COALESCE(SUM(amount), 0) FROM held_uses h WHERE h.tenant_id = :tid AND h.kind = 'back'
          AND h.created_at >= :start AND h.created_at < :end{scope.sql('h.warehouse_id', params)}""", params)
    params = {"tid": bound_tenant_id(), "df": date_from, "dt": date_to, "payroll_note": "HR payroll month%"}
    expenses_out = await scalar(f"""
        SELECT COALESCE(SUM(e.amount), 0) FROM expenses e
        WHERE e.tenant_id = :tid AND e.status = 'approved' AND e.date >= :df AND e.date <= :dt
          AND COALESCE(e.payment_method, '') <> 'payroll' AND COALESCE(e.notes, '') NOT LIKE :payroll_note
          {scope.sql('e.warehouse_id', params)}""", params)

    sales_paid = sum(sales_in.values(), ZERO)
    drawer_out = drawer.get("expense", ZERO) + drawer.get("withdrawal", ZERO)
    flows = {
        "sale": (sales_paid, ZERO), "sale_return": (ZERO, refunds_out), "customer_payment": (customer_payments, ZERO),
        "held_payment": (held_in, ZERO), "held_back": (ZERO, held_out),
        "purchase_return": (purchase_refunds, ZERO), "drawer_tx": (drawer.get("deposit", ZERO), drawer_out),
        "supplier_tx": (ZERO, supplier_payments), "purchase_no_supplier": (ZERO, no_supplier),
        "expense": (ZERO, expenses_out), "payroll": (ZERO, payroll_paid),
        "hr_advance": (max(ZERO, -advances_paid), max(ZERO, advances_paid)),
        "shift": (D(counted.incoming), D(counted.outgoing)), **by_hand,
    }
    lines, total_in, total_out = _flow_lines(flows)

    # The figures under their former names, for the callers that read them.
    incoming = {
        "cash_sales": money(sales_paid), "sales_by_method": {k: money(val) for k, val in sorted(sales_in.items())},
        "credit_sales": money(credit_sales), "customer_payments": money(customer_payments),
        "purchase_refunds": money(purchase_refunds), "drawer_deposits": money(drawer.get("deposit", ZERO)),
        "total_incoming": money(total_in),
    }
    outgoing = {
        "supplier_payments": money(supplier_payments), "expenses": money(expenses_out + drawer_out),
        "payroll": money(payroll_paid), "advances": money(max(ZERO, advances_paid)),
        "returns_to_customers": money(refunds_out), "total_outgoing": money(total_out),
    }

    params = {"tid": bound_tenant_id(), "df": date_from, "dt": date_to}
    cat_rows = (await db.execute(text(f"""
        SELECT COALESCE(fc.name, 'مصروفات أخرى') AS name, fc.color, SUM({v['expense']}) AS total
        FROM expenses e LEFT JOIN financial_categories fc ON fc.id = e.category_id
        WHERE e.tenant_id = :tid AND e.status = 'approved' AND e.date >= :df AND e.date <= :dt{scope.sql('e.warehouse_id', params)}
        GROUP BY 1, 2 ORDER BY 3 DESC
    """), params)).all()
    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    wh_rows = (await db.execute(text(f"""
        SELECT w.name, COALESCE(SUM({SIGN} * {v['doc']}), 0) AS total
        FROM sales s JOIN warehouses w ON w.id = s.warehouse_id
        WHERE s.tenant_id = :tid AND {DOCS} AND s.created_at >= :start AND s.created_at < :end{scope.sql('s.warehouse_id', params)}
        GROUP BY w.name ORDER BY 2 DESC
    """), params)).all()
    return {
        "from_date": date_from.isoformat(), "to_date": date_to.isoformat(), "warehouse_ids": scope.out(),
        "lines": lines, "total_in": money(total_in), "total_out": money(total_out),
        "net_cash_flow": money(total_in - total_out), "opening_balance": None, "closing_balance": None, "accounts": [],
        "incoming": incoming, "outgoing": outgoing, "sales_by_method": incoming["sales_by_method"],
        "details": {
            "expenses_by_category": [{"name": r.name, "color": r.color, "amount": money(r.total)} for r in cat_rows],
            "sales_by_warehouse": [{"warehouse": r.name, "amount": money(r.total)} for r in wh_rows],
        },
    }


# ── aging ─────────────────────────────────────────────────────────────────────────────────────

BUCKETS = ("0-30", "30-60", "60-90", "90+")
AGING_LIMIT = 500  # parties listed (the totals cover every party)
INVOICES_PER_CUSTOMER = 50  # a listed customer's open invoices shown, oldest first
BUCKET_SQL = """CASE WHEN CAST(:as_of AS date) - {day} < 30 THEN '0-30' WHEN CAST(:as_of AS date) - {day} < 60 THEN '30-60'
                     WHEN CAST(:as_of AS date) - {day} < 90 THEN '60-90' ELSE '90+' END"""


def _bucket(as_of: date, on: date) -> str:
    days = (as_of - on).days
    if days < 30:
        return "0-30"
    if days < 60:
        return "30-60"
    if days < 90:
        return "60-90"
    return "90+"


async def aging_report(db: AsyncSession, as_of: date, scope: Scope) -> dict[str, Any]:
    """What customers owe on credit invoices, and what we owe suppliers, by age at `as_of`, as it
    stood that day (REP-10): later documents don't count.
    - Customers: each credit invoice issued by `as_of` and what was still open on it then: what is
      owed on it now, and what payments settled of it (customer_settlements) or returns took off the
      account since; aged by the invoice's date.
      In the report of every branch, the part of each balance no open invoice explains (an opening
      balance, adjustments) is added (_balances_off_invoices), so
      the customers' total is what they owe, as receivables say.
    - Suppliers: invoices and payments up to `as_of`; payments settle the oldest invoices first, and
      what is left of each invoice is aged by its date. Suppliers have no branch: they appear only in
      the report of every branch.
    Aggregated in the database (REP-14): the totals cover every party, the first AGING_LIMIT parties
    (by debt) are listed, each customer with up to INVOICES_PER_CUSTOMER open invoices."""
    end = day_start(as_of + timedelta(days=1))
    params: dict = {"tid": bound_tenant_id(), "end": end, "as_of": as_of}
    branch = scope.sql("s.warehouse_id", params)
    open_invoices = f"""
        WITH inv AS (
            SELECT s.id, s.customer_id, s.invoice_number, {LOCAL_DAY} AS day, COALESCE(s.net_total, 0) AS total,
                   COALESCE(s.net_total, 0) - COALESCE(s.paid_amount, 0) - COALESCE(s.returns_total, 0)
                   + COALESCE((SELECT SUM(x.amount) FROM customer_settlements x
                               WHERE x.sale_id = s.id AND x.created_at >= :end), 0)
                   + COALESCE((SELECT SUM(sp.amount) FROM sales r JOIN sale_payments sp ON sp.sale_id = r.id
                               WHERE r.return_of = s.id AND r.status = 'returned' AND r.created_at >= :end
                                 AND sp.method = 'credit'), 0) AS remaining
            FROM sales s
            WHERE s.tenant_id = :tid AND s.is_credit AND s.customer_id IS NOT NULL AND s.status = 'confirmed' AND s.created_at < :end{branch}
        ), open AS (SELECT * FROM inv WHERE remaining > 0.005)
    """
    cust_rows = (await db.execute(text(f"""
        {open_invoices}
        SELECT c.id, c.name, {BUCKET_SQL.format(day='o.day')} AS bucket, SUM(o.remaining) AS amount
        FROM open o JOIN customers c ON c.id = o.customer_id
        GROUP BY c.id, c.name, 3
    """), params)).all()
    customers = _parties(cust_rows)
    if scope.everything:
        customers = await _balances_off_invoices(db, open_invoices, params, as_of, customers)
    listed = [c["id"] for c in customers[:AGING_LIMIT]]
    if listed:
        inv_rows = (await db.execute(text(f"""
            {open_invoices}
            SELECT customer_id, invoice_number, day, total, remaining FROM (
                SELECT o.*, ROW_NUMBER() OVER (PARTITION BY o.customer_id ORDER BY o.day, o.invoice_number) AS n
                FROM open o WHERE o.customer_id = ANY(:ids)
            ) x WHERE n <= :per ORDER BY customer_id, day
        """), {**params, "ids": listed, "per": INVOICES_PER_CUSTOMER})).all()
        by_id = {c["id"]: c for c in customers}
        for r in inv_rows:
            by_id[r.customer_id]["invoices"].append({"invoice": r.invoice_number, "date": r.day.isoformat(),
                                                     "total": money(r.total), "remaining": money(r.remaining),
                                                     "bucket": _bucket(as_of, r.day)})
    for c in customers:
        other = c.pop("_other", None)
        if other and c["id"] in listed:
            amount, day = other
            c["invoices"].append({"invoice": OFF_INVOICE, "date": day.isoformat(), "total": money(amount),
                                  "remaining": money(amount), "bucket": _bucket(as_of, day), "kind": "balance"})

    suppliers: list[dict] = []
    if scope.everything:
        supp_rows = (await db.execute(text(f"""
            WITH tx AS (
                SELECT st.supplier_id, st.type, st.amount, st.id, st.created_at,
                       (st.created_at AT TIME ZONE '{TZ_NAME}')::date AS day
                FROM supplier_transactions st WHERE st.tenant_id = :tid AND st.created_at < :end
            ), paid AS (
                SELECT supplier_id, SUM(amount) AS paid FROM tx WHERE type <> 'debit' GROUP BY supplier_id
            ), inv AS (
                SELECT tx.supplier_id, tx.day, tx.amount,
                       SUM(tx.amount) OVER (PARTITION BY tx.supplier_id ORDER BY tx.created_at, tx.id) AS running
                FROM tx WHERE tx.type = 'debit'
            ), open AS (
                -- Payments settle the oldest invoices first: what is left of an invoice is what the
                -- running total of invoices up to it exceeds the payments by, at most its amount.
                SELECT inv.supplier_id, inv.day,
                       LEAST(inv.amount, inv.running - COALESCE(paid.paid, 0)) AS remaining
                FROM inv LEFT JOIN paid ON paid.supplier_id = inv.supplier_id
            )
            SELECT s.id, s.name, {BUCKET_SQL.format(day='o.day')} AS bucket, SUM(o.remaining) AS amount
            FROM open o JOIN suppliers s ON s.id = o.supplier_id
            WHERE o.remaining > 0.005
            GROUP BY s.id, s.name, 3
        """), params)).all()
        suppliers = _parties(supp_rows, invoices=False)

    return {"as_of": as_of.isoformat(), "warehouse_ids": scope.out(),
            "customers": {"items": _finish(customers[:AGING_LIMIT]), "totals": _totals(customers), "count": len(customers)},
            "suppliers": {"items": _finish(suppliers[:AGING_LIMIT]), "totals": _totals(suppliers), "count": len(suppliers),
                          "included": scope.everything}}


OFF_INVOICE = "رصيد افتتاحي وتسويات"
# Each customer's balance at the end of a day, from the movements their statement shows (contacts
# service STATEMENT): credit invoices less their returns, receipts (and reversals), adjustments.
CUSTOMER_BALANCES = """
    , mv AS (
        SELECT s.customer_id AS cid, CASE WHEN s.status = 'returned' THEN -d.amount ELSE d.amount END AS signed
        FROM sales s
        LEFT JOIN LATERAL (SELECT SUM(sp.amount) FILTER (WHERE sp.method = 'credit') AS amount, COUNT(*) AS n
                           FROM sale_payments sp WHERE sp.sale_id = s.id) cr ON true
        LEFT JOIN LATERAL (SELECT SUM(si.qty * si.unit_price - si.discount) AS lines FROM sale_items si
                           WHERE si.sale_id = s.id) it ON true
        CROSS JOIN LATERAL (SELECT COALESCE(cr.amount, CASE WHEN cr.n = 0 AND COALESCE(s.is_credit, false)
                               THEN COALESCE(it.lines, 0) - COALESCE(s.discount_amount, 0) ELSE 0 END) AS amount) d
        WHERE s.tenant_id = :tid AND s.customer_id IS NOT NULL AND d.amount > 0 AND s.created_at < :end
          AND ((s.status = 'confirmed' AND s.return_of IS NULL) OR (s.status = 'returned' AND s.return_of IS NOT NULL))
        UNION ALL SELECT p.customer_id, -p.amount FROM customer_payments p WHERE p.tenant_id = :tid AND p.created_at < :end
        UNION ALL SELECT a.customer_id, a.amount FROM customer_adjustments a WHERE a.tenant_id = :tid AND a.created_at < :end
    ), bal AS (SELECT cid, SUM(signed) AS balance FROM mv GROUP BY cid),
    inv_open AS (SELECT customer_id AS cid, SUM(remaining) AS open FROM open GROUP BY customer_id),
    first_adj AS (SELECT customer_id AS cid, MIN(created_at) AS at FROM customer_adjustments
                  WHERE tenant_id = :tid AND amount > 0 AND created_at < :end GROUP BY customer_id)
"""


async def _balances_off_invoices(db: AsyncSession, open_invoices: str, params: dict, as_of: date,
                                 customers: list[dict]) -> list[dict]:
    """The part of each customer's balance that no open invoice explains: an opening balance (the
    Excel import, «تسوية الرصيد») or an adjustment. Without it a
    customer whose debt is an opening balance was missing from the report, and its total did not
    match receivables. What is owed beyond the open invoices is one more line, aged from the
    customer's first adjustment; a credit beyond them settles the oldest invoices first. A customer
    who owes nothing in the end is not listed. Stopped customers count like the others."""
    rows = (await db.execute(text(f"""
        {open_invoices}{CUSTOMER_BALANCES}
        SELECT c.id, c.name, b.balance - COALESCE(i.open, 0) AS other,
               (f.at AT TIME ZONE '{TZ_NAME}')::date AS day
        FROM bal b JOIN customers c ON c.id = b.cid
        LEFT JOIN inv_open i ON i.cid = b.cid LEFT JOIN first_adj f ON f.cid = b.cid
        WHERE abs(b.balance - COALESCE(i.open, 0)) > 0.005
    """), params)).all()  # noqa: S608
    by_id = {c["id"]: c for c in customers}
    for r in rows:
        other = D(r.other)
        c = by_id.get(r.id)
        if other > 0:
            if c is None:
                c = by_id[r.id] = {"id": r.id, "name": r.name, "total_debt": ZERO,
                                   "buckets": dict.fromkeys(BUCKETS, ZERO), "invoices": []}
            day = r.day or as_of
            c["buckets"][_bucket(as_of, day)] += other
            c["total_debt"] += other
            c["_other"] = (other, day)
        elif c is not None:
            credit = -other
            for b in reversed(BUCKETS):  # the oldest debt is settled first
                used = min(credit, c["buckets"][b])
                c["buckets"][b] -= used
                c["total_debt"] -= used
                credit -= used
    out = [c for c in by_id.values() if c["total_debt"] > D("0.005")]
    return sorted(out, key=lambda p: (-p["total_debt"], p["name"] or ""))


def _parties(rows, invoices: bool = True) -> list[dict]:
    """Rows of (id, name, bucket, amount) as one entry per party, the largest debt first."""
    out: dict = {}
    for r in rows:
        p = out.setdefault(r.id, {"id": r.id, "name": r.name, "total_debt": ZERO, "buckets": dict.fromkeys(BUCKETS, ZERO),
                                  **({"invoices": []} if invoices else {})})
        p["buckets"][r.bucket] += D(r.amount)
        p["total_debt"] += D(r.amount)
    return sorted(out.values(), key=lambda p: (-p["total_debt"], p["name"] or ""))


def _totals(items: list[dict]) -> dict:
    out = {b: money(sum((i["buckets"][b] for i in items), ZERO)) for b in BUCKETS}
    out["total"] = money(sum((i["total_debt"] for i in items), ZERO))
    return out


def _finish(items: list[dict]) -> list[dict]:
    return [{**i, "id": str(i["id"]), "total_debt": money(i["total_debt"]),
             "buckets": {b: money(v) for b, v in i["buckets"].items()}} for i in items]
