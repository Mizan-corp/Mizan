"""The company overview: sales and gross profit per branch, stock value, debts, cash. Company-wide, so
it needs `reports:finance` and the right to see every branch.

Stock comes from the maintained balances (`stock_balances`, one row per product and branch) rather
than a sum over every movement ever made (REP-14); the cash in the open drawers is what each
shift's close expects (`pos.service.compute_summary`'s rule: every row but the wallet's), per
drawer with its cashier (REP-9).
Money is a decimal string (REP-15)."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.reporting import service as rs
from app.activities.general.modules.inventory.services.stock import IN_ALL_BRANCHES, LOW_STOCK, VALUED_BALANCES, on_the_way_from, uncounted_products
from app.activities.general.modules.reporting.scope import FINANCE, Scope, company_scope, day_range, today
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.permissions.branches import in_order
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/admin", tags=["admin"])

D = Decimal
TOP = 10


@router.get("/overview")
async def company_overview(from_date: date | None = None, to_date: date | None = None,
                           db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(FINANCE))):
    await company_scope(db, user)
    fd, td = from_date or today(), to_date or today()
    start, end = day_range(fd, td)
    v = await rs._vat_sql(db)
    tid = bound_tenant_id()
    params = {"tid": tid, "start": start, "end": end}

    # 1. Net sales (less returns, without VAT), their cost and gross profit per branch.
    branches = (await db.execute(text(f"""
        WITH made AS NOT MATERIALIZED (SELECT s.* FROM sales s WHERE s.tenant_id = :tid AND {rs.DOCS} AND s.created_at >= :start AND s.created_at < :end),
        docs AS (
            SELECT s.warehouse_id, COUNT(*) FILTER (WHERE s.status = 'confirmed') AS invoice_count, SUM({rs.SIGN} * {v['doc']}) AS revenue,
                   SUM({rs.SIGN} * {v['delivery']}) AS delivery,
                   SUM({rs.SIGN} * {v['doc']}) FILTER (WHERE s.is_credit) AS credit_sales,
                   SUM({rs.SIGN} * {v['doc']}) FILTER (WHERE NOT s.is_credit AND COALESCE(s.payment_method, 'cash') <> 'cod') AS cash_sales
            FROM made s GROUP BY s.warehouse_id
        ), costs AS (  -- by branch, apart: fetched for each invoice they took most of the page's time
            SELECT s.warehouse_id, SUM({rs.SIGN} * si.qty * COALESCE(si.unit_cost, 0)) AS cost
            FROM made s JOIN sale_items si ON si.sale_id = s.id GROUP BY s.warehouse_id
        )
        SELECT w.id, w.name, w.warehouse_type,
               COALESCE(d.invoice_count, 0) AS invoice_count, COALESCE(d.revenue, 0) AS revenue, COALESCE(d.delivery, 0) AS delivery,
               COALESCE(d.revenue - d.delivery - COALESCE(c.cost, 0), 0) AS gross_profit,
               COALESCE(d.credit_sales, 0) AS credit_sales, COALESCE(d.cash_sales, 0) AS cash_sales
        FROM warehouses w LEFT JOIN docs d ON d.warehouse_id = w.id LEFT JOIN costs c ON c.warehouse_id = w.id
        WHERE w.tenant_id = :tid
        ORDER BY revenue DESC
    """), params)).mappings().all()
    uncosted = await rs.uncosted_sales(db, start, end, Scope(None))
    late = await rs.late_costs(db, start, end, Scope(None))
    branches_data = [{**dict(b), **{k: rs.money(b[k]) for k in ("revenue", "delivery", "credit_sales", "cash_sales")},
                      "gross_profit": rs.money(b["gross_profit"] - late.change(b["id"])),
                      "uncosted_sales": uncosted[b["id"]]["sales"] if b["id"] in uncosted else "0.00"} for b in branches]

    # 2. Stock per warehouse at the average cost (the ledger's valuation) and at retail: of what each has
    #    recorded, with how many products it hasn't counted (`uncounted`). Units are of the counted ones.
    uncounted, on_the_way = await uncounted_products(db), await on_the_way_from(db)
    stock = (await db.execute(text(f"""
        SELECT w.id, w.name, w.warehouse_type,
               COALESCE(SUM(b.qty * COALESCE(NULLIF(p.avg_cost, 0), p.cost_price, 0)), 0) AS stock_cost_value,
               COALESCE(SUM(b.qty * COALESCE(p.retail_price, 0)), 0) AS stock_retail_value,
               COALESCE(SUM(b.qty) FILTER (WHERE b.counted), 0) AS total_units
        FROM warehouses w LEFT JOIN {VALUED_BALANCES} b ON b.warehouse_id = w.id LEFT JOIN products p ON p.id = b.product_id
        WHERE w.tenant_id = :tid
        GROUP BY w.id, w.name, w.warehouse_type
        ORDER BY stock_cost_value DESC
    """), {"tid": tid})).mappings().all()
    stock_data = [{**dict(s), "stock_cost_value": rs.money(s["stock_cost_value"]),
                   "stock_retail_value": rs.money(s["stock_retail_value"]), "total_units": rs.qty(s["total_units"]),
                   "uncounted": uncounted.get(s["id"], 0),
                   # What it sent and hasn't arrived: in no branch's figures above, and still the company's.
                   "on_the_way_value": rs.money(on_the_way.get(s["id"], (0, 0))[1])}
                  for s in stock]

    # 3. Low stock items (all warehouses together).
    low_stock = (await db.execute(text(f"""
        SELECT p.name, p.unit, p.reorder_point, COALESCE(b.qty, 0) AS total_qty
        FROM products p {IN_ALL_BRANCHES}
        WHERE p.tenant_id = :tid AND {LOW_STOCK}
        ORDER BY total_qty ASC, p.name LIMIT :top
    """), {"tid": tid, "top": TOP})).mappings().all()

    # 4. What customers owe us, as the Customers screen says it (an opening balance is on no invoice).
    customer_debts = (await db.execute(text(
        "SELECT id, name, phone, balance AS balance_due FROM customers WHERE tenant_id = :tid AND balance > 0 ORDER BY balance DESC LIMIT :top"),
        {"tid": tid, "top": TOP})).mappings().all()
    total_customer_debt = D((await db.execute(text(
        "SELECT COALESCE(SUM(balance), 0) FROM customers WHERE tenant_id = :tid AND balance > 0"), {"tid": tid})).scalar_one())

    # 5. What we owe suppliers.
    supplier_debts = (await db.execute(text(
        "SELECT id, name, phone, balance FROM suppliers WHERE tenant_id = :tid AND balance > 0 ORDER BY balance DESC LIMIT :top"),
        {"tid": tid, "top": TOP})).mappings().all()
    total_supplier_debt = D((await db.execute(text(
        "SELECT COALESCE(SUM(balance), 0) FROM suppliers WHERE tenant_id = :tid AND balance > 0"), {"tid": tid})).scalar_one())

    # 6. Cash in the open drawers, as each shift's close expects it: the opening amount, cash sales
    # and deposits in; refunds (stored as 'return_', the enum's name), expenses, withdrawals and
    # revenue deliveries out. A row paid by wallet doesn't touch the drawer.
    cash = (await db.execute(text(f"""
        SELECT w.name, u.full_name AS cashier, s.initial_amount,
               COALESCE((SELECT SUM(CASE WHEN CAST(dt.type AS text) IN ('sale', 'deposit') THEN dt.amount
                                         WHEN CAST(dt.type AS text) IN ('expense', 'withdrawal', 'return_', 'revenue_delivery') THEN -dt.amount
                                         ELSE 0 END)
                         FROM drawer_transactions dt
                         WHERE dt.shift_id = s.id AND dt.cancelled_at IS NULL AND COALESCE(dt.payment_method, 'cash') <> 'wallet'), 0) AS net_movement
        FROM shifts s JOIN warehouses w ON w.id = s.warehouse_id LEFT JOIN users u ON u.id = s.cashier_id
        WHERE s.tenant_id = :tid AND s.status = 'open'
        ORDER BY {in_order()}
    """), {"tid": tid})).mappings().all()
    cash_data = [{"name": c["name"], "cashier": c["cashier"], "initial_amount": rs.money(c["initial_amount"]),
                  "net_movement": rs.money(c["net_movement"]),
                  "expected": rs.money(D(str(c["initial_amount"] or 0)) + D(str(c["net_movement"] or 0)))}
                 for c in cash]
    total_safes = D((await db.execute(text(
        "SELECT COALESCE(SUM(balance), 0) FROM safes WHERE tenant_id = :tid AND is_active = true"), {"tid": tid})).scalar_one())

    total_revenue = sum((D(str(b["revenue"])) for b in branches_data), D(0))
    total_profit = sum((D(str(b["gross_profit"])) for b in branches_data), D(0))
    goods = total_revenue - sum((D(str(b["delivery"])) for b in branches_data), D(0))  # the profit's own base
    total_stock_cost = sum((D(str(s["stock_cost_value"])) for s in stock_data), D(0))
    total_stock_retail = sum((D(str(s["stock_retail_value"])) for s in stock_data), D(0))
    total_cash = sum((D(str(c["initial_amount"])) + D(str(c["net_movement"])) for c in cash_data), D(0))

    return {
        "period": {"from": fd.isoformat(), "to": td.isoformat()},
        "summary": {
            "total_revenue": rs.money(total_revenue),
            "total_profit": rs.money(total_profit),
            "profit_margin": round(float(total_profit / goods * 100), 1) if goods > 0 else 0,
            "total_stock_cost": rs.money(total_stock_cost),
            "total_stock_retail": rs.money(total_stock_retail),
            "total_customer_debt": rs.money(total_customer_debt),
            "total_supplier_debt": rs.money(total_supplier_debt),
            "total_cash_in_drawers": rs.money(total_cash),
            "total_safes_balance": rs.money(total_safes),
            # stock + cash + safes + what customers owe - what we owe suppliers
            "net_capital": rs.money(total_stock_cost + total_cash + total_safes + total_customer_debt - total_supplier_debt),
        },
        "uncosted": uncosted[None],
        "late_cost": late.line(),
        "closed": await rs.in_closed_month(db, fd),
        "branches": branches_data,
        "stock_per_warehouse": [s for s in stock_data if D(s["stock_cost_value"]) != 0 or D(str(s["total_units"])) != 0 or s["uncounted"]],
        "low_stock": [{**dict(r), "total_qty": rs.qty(r["total_qty"])} for r in low_stock],
        "customer_debts": [{**dict(r), "balance_due": rs.money(r["balance_due"])} for r in customer_debts],
        "supplier_debts": [{**dict(r), "balance": rs.money(r["balance"])} for r in supplier_debts],
        "cash_drawers": cash_data,
    }
