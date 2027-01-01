# Reporting engine

`reporting`, a module of the `general` activity (SRS XMOD-04, CORE-10): the fixed reports, the
Excel exports, the company overview and the dashboard's sales widgets. Custom and scheduled reports
are not built yet.

## Files
- `scope.py` — what a report may cover: the bound workspace, the user's branches, whole days in the
  workspace's time zone, and the `reports:finance` permission.
- `service.py` — the report queries (sales, top products, by cashier, profit, daily items, periodic
  ledger, cash flow, aging, the inventory sheet's data).
- `printing.py` — the printable inventory sheet (HTML, every name escaped with `printing.routes.h()`).
- `routes/reports.py` — `/reports/*`; `routes/export.py` — `/export/*` (Excel);
  `routes/admin_overview.py` — `/admin/overview`.
- Screens: `system/erp/frontend/src/activities/general/modules/reporting/screens/ReportsPage.tsx` (`/reports`, a tab each: daily,
  monthly, top products, by cashier, by custom field, the day's items, the periodic ledger; with
  `reports:finance`: profit, cash flow, aging, and the company overview for those who see every
  branch; the sales Excel export and the inventory sheet). The financial and ledger tabs are in
  `system/erp/frontend/src/activities/general/modules/reporting/components/` (filters, CSV export and
  print as the accounting reports do; the rows they export in `lib.ts`, tested); the widgets in
  `widgets.tsx`; the profit cards of the finance screen's cash movements tab.

## Permissions
| Route | Needs |
|---|---|
| `/reports/sales/daily`, `/reports/sales/trend` (the "today's revenue" widget) | `reports` or `pos` |
| `/reports/sales/monthly`, `top-products`, `by-cashier`, `/reports/ledger/daily-items`, `/reports/ledger/periodic`, `/reports/fields/{record}/{key}`, `/export/sales` | `reports` |
| `/reports/profit`, `/reports/profit/stock`, `/reports/profit/shifts`, `/reports/cash-flow`, `/reports/aging` | `reports:finance` |
| `/admin/overview` | `reports:finance` and every branch |
| `/reports/inventory/print` (print token) | `reports` or `inventory`; costs only with `reports:finance` |
| `/export/products`, `/export/stock` | `inventory` (stock costs only with `reports:finance`) |
| `/export/customers` / `suppliers` / `expenses` / `purchases` | `customers` / `purchases` / `finance` / `purchases` |

`reports:finance` is held by the standard admin, manager and accountant roles. Migration
`v98_ready_reporting` gave it to the workspaces' own roles that held `reports` together with
`finance` or `admin`.

## Branches
Whoever reaches every branch (`permissions/branches.py`) sees them all, or the one they pick. Anyone else, a branch manager too, sees only
the branches assigned to them (`user_warehouses`) when no branch is picked, and gets a 403 for
another branch; with no branch assigned their reports are empty. An unknown branch is a 404.
Expenses with no branch (company expenses, salaries), customers' and suppliers' payments and
suppliers' debts appear only in reports of every branch. Applies to every report and export.

## Dates
Dates are `date` parameters; a range covers both days fully (`>= from` and `< to + 1 day`), with day
boundaries in the workspace's time zone (`app/platform/tenancy/clock.py`: Africa/Cairo, the one the
ledger dates its entries in; there is no workspace time zone setting yet). `to` before `from` is a
400; a range longer than ten years is a 400.

## The figures
- **A sale's value** is its `net_total` (after line and invoice discounts) less its VAT
  (`sales.tax_amount`) when the documents carry VAT (ADR-014 step 6; until those columns exist the
  totals are used as they are, `service._vat_sql`). Returns are the return documents (ADR-014 D4),
  dated when made, and are taken off every sales figure (daily, monthly, trend, by cashier, top
  products, custom fields, the overview). Old full returns (the sale itself marked `returned`)
  count neither way. By cashier: the invoices a cashier issued less the returns they made, so the
  rows add up to the period's net sales.
- **A line's value** (top products, daily items): after its own discount and its share of the
  invoice discount, or `sale_items.net_amount` when stored.
- **Profit**: from the ledger (the income statement of the accounting module, summed over the
  user's branches) when the workspace has accounting and the period starts on or after the ledger's
  start (the opening entry's date, else the first entry's); `source: "ledger"`. Otherwise from the
  documents (`source: "operations"`), by the ledger's rules: sales less returns without VAT, the
  lines' cost, approved expenses dated in the period without their VAT, and the drawer's expense rows. Deposits and withdrawals entered by hand
  are the shop's own money moving: only one with a category counts, as other income or an expense.
  Expenses (paid from a safe or wallet) and drawer rows are separate records, so nothing is counted
  twice. Not in the operational figure: other income put in a safe and wallet resets entered by hand.
- **What drawers were short of** («عجز الورديات», an expense) **and over by** (other income) is in the profit either
  way (`_shift_differences`): what a shift closed or was counted with, and on its own day, in the shift's branch, what
  changed it later: a sale that arrived after closing, a payment found never taken, what a cashier who left is owed
  back, cash somebody was said to hold and the owner made a shortage of. The line is below zero where only corrections are in the dates. What a month's salaries were deducted for a
  shortage is less of it, in the shift's branch. `/reports/profit/shifts` lists what is behind the line; a month's
  salaries are there by branch, with nobody's name: whose pay it was is for whoever sees the payroll.
- **Salaries** are all that was earned, not only what was paid, split as the ledger's entry splits them
  (`whole_salaries`, accounting/posting/payroll.py): an advance is a cost through the salary it comes off, never when it is
  given; the other deductions are other income. A day not worked, and lateness, were not earned: they are in neither. A month
  nobody earned anything in isn't there. They have no branch. Without a ledger they are
  dated the first of their month (the day of the approval, once that month is closed), and in the ledger the day they
  are approved.
- **What the stock lost** (`stock_results`) is in the profit either way: shortages and damage («عجز وتلف المخزون»)
  and goods lost on a transfer («بضاعة ضاعت في النقل») are expenses; what a count or a hand adjustment adds
  is other income (`stock_surplus`), less what a transfer brought after a count that already had it. Each is
  the quantity at the movement's own cost, rounded per movement, on its date, in its branch. A branch's first
  count of a product is its opening stock and never here, more or less (`stock_movements.first_count`). Which
  movement is what is `service.STOCK_RESULT`, and it must stay as the ledger posts them
  (`accounting/posting/inventory.py`). `without_cost` counts the products in a line with no known cost: the line
  is there for them even at 0.00. A cost found later is on the movement's day from the documents and on the
  day it was found in the ledger. `/reports/profit/stock` lists the movements behind a line.
- **A closed month keeps the profit it was closed with** (`service._counted_on`). The first cost of goods it sold, lost or had over, found
  after it was closed, counts on the day it was found, as the ledger posts it, in the profit report and the overview alike. What was sold is on
  a line of its own there (`late_cost`, by the month it was sold in, inside `total_cogs`). The closed month still says that much of it has no
  cost (`uncosted`). Found before the month was closed, or in one opened again since, it is the month's own. What says so is
  `stock_movements.cost_found_at` against `accounting_periods.closed_at`: a cost found before r708 has no date, and stays on the day of its sale.
- **Goods sold before they came in** (below zero) were sold at the average of then. What they cost more or less once
  their price is known (`stock_movements.sold_cost_change`) is in the cost of goods sold on the day they came in, either way.
- **Rounding of the cost** (`cost_roundings.amount`, moved every night) is in the cost of goods sold of the day it was moved.
- **The two lists behind the lines** give `value` as what it adds to the line, as `expenses_detail` gives its amounts.
  The screen shows a cost below zero in both, so a list ends with its line's own number.
- **Cash flow** (REP-8), as `lines` keyed like the ledger's sources (`sale`, `sale_return`,
  `customer_payment`, `expense`, `supplier_tx`, `payroll`, `hr_advance`, `drawer_tx`,
  `safe_movement`…), each with what came in, went out and the net, and the totals:
  - from the ledger (`source: "ledger"`, accounting on and the period after the ledger's start): the
    money accounts' lines (every safe, bank account, wallet and drawer, `acc_money_accounts`),
    netted per document, so a move between the company's own accounts (a revenue delivery, a wallet
    emptied into a safe) nets to zero and isn't a flow, and a document cancelled in the period
    cancels out. With the opening and closing cash and each money account's opening, in, out and
    closing. The opening entry is the opening balance, not a flow. A branch covers its own lines.
  - from the documents (`source: "operations"`): sales paid other than on credit (per method),
    customers' payments, purchase refunds and drawer deposits in; refunds of returns, supplier
    payments (once each), goods paid for on receipt with no supplier (`purchase_no_supplier`, a line of
    its own from the ledger too), approved expenses other than salaries, salaries when paid
    (`hr_payroll_periods.paid_at`), advances paid (less the cancelled) and drawer expenses and
    withdrawals out; and either way what moved a safe or a wallet by hand (`safe_movement`,
    `wallet_movement`, `manual` for a journal entry) and what a drawer's count was over or short (`shift`).
    So the net is what the safes, the drawers and the wallets changed by, and money paid by bank or
    cheque, for which no safe is named: `test_cash_flow_matches_the_money.py` goes through every way
    money moves, and fails when the code has one it doesn't know. The former `incoming` / `outgoing` figures are kept in this mode.
- **Aging** (REP-10): open credit invoices issued by `as_of` with what was open on them that day:
  what payments settled and returns took off after `as_of` is added back, so a past date shows
  the past. Supplier invoices and payments up to `as_of`, payments settling the oldest invoices
  first. Aggregated in the database (REP-14): the totals cover every party, the 500 largest are
  listed, each customer with up to 50 open invoices.
- **Stock** (inventory sheet, stock export, overview): valued at the average cost (the listed cost
  while there is none), as the ledger values stock. The overview and the stock export read the
  maintained balances (`stock_balances`, one row per product and branch) instead of summing every
  movement (REP-14); the inventory sheet sums the branch's movements.
- **Sales with no cost** (`uncosted_sales`): goods sold before anyone wrote their cost count their whole price
  as profit, so the profit report and the overview answer `uncosted` (`sales`, `products`, `without_cost`,
  `product_ids`) and the screens say so and open those products. A service is never one: it has no cost and
  never will. Nor are goods that came for nothing beside others that have a cost. Goods nobody counts (`never_count`) are, until they get one.
- **The overview** (REP-9): sales and gross profit per branch, stock, debts (totals over everyone,
  the ten largest listed), safes, and the open drawers' cash as each shift's close expects it, per
  drawer with its cashier.
- **Money** is computed in `Decimal` and returned as a decimal string rounded to the piastre
  (`"1234.50"`, REP-15); margins are numbers (percent), quantities numbers.

## Exports
Arabic column titles, written even when there is no row (REP-12), number cells for money and
quantities, date cells, Arabic statuses and payment methods, the sales' VAT in its own column; at
most 50,000 rows. The product export's cost price, like the stock export's, only with
`reports:finance`.

## Printing and errors
`/reports/inventory/print` is the print system's document (`/print/inventory/{id}` prints the same
sheet): a browser tab gets a refusal or a missing branch as an Arabic page (`PrintRoute`). The screens
open prints and downloads through `system/erp/frontend/src/lib/documents.ts`, which shows the server's
Arabic message as a toast; a print or download nobody caught is still shown (`DocumentError`).

## Other modules' tables
Reports read other modules' tables with raw SQL, always with a workspace bound (RLS; `scope.require_workspace`,
called by `branch_scope`, `company_scope` and every export). They depend on these tables and columns
staying as they are; a change to one of them must update `service.py`, `routes/` and the tests here:

| Module | Tables |
|---|---|
| sales | `sales` (status, return_of, warehouse_id, cashier_id, customer_id, net_total, tax_amount, discount_amount, is_credit, paid_amount, created_at), `sale_items` (net_amount, unit_cost), `sale_payments` |
| pos | `shifts`, `drawer_transactions` (type, category_id, cancelled_at) |
| inventory | `products` (avg_cost, cost_price, retail_price), `categories`, `subcategories`, `stock_movements` (movement_type, `IN_TYPES`, unit_cost, ref_type, ref_id, first_count, sold_cost_change), `stock_transfers`, `stocktakes` (number), `stock_balances`, `warehouses` |
| purchases | `purchase_orders`, `purchase_order_items`, `purchase_returns`, `suppliers`, `supplier_transactions` |
| finance | `expenses` (status, date, payment_method, tax_amount, warehouse_id), `expense_vendors`, `financial_categories`, `safes` |
| contacts | `customers`, `customer_payments`, `customer_adjustments`, `customer_settlements` |
| hr | `hr_payroll_periods` (paid_at), `hr_advances` (cash advances paid and cancelled) |
| accounting | `acc_entries`, `acc_lines`, `acc_money_accounts`, `acc_accounts` (the ledger's start, cash flow), and `accounting/services/reports.income_statement` for profit |
| platform | `users`, `user_warehouses`, `store_settings` |

## Known limits
- What a drawer opens with is taken as money that was there already, not as cash flow.
- The periodic ledger covers the last 52 periods; the inventory sheet still sums the movements.
