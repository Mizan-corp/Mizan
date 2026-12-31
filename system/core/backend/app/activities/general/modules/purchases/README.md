# Purchases & Procurement

أوامر الشراء، استلام البضائع، سجل أسعار الموردين التاريخية، ومتابعة فواتير الشراء.

## Module ID
`purchases`

## Category
purchases

## Dependencies
core, inventory

## Permissions (PUR-1)
- `purchases`: orders (create, edit drafts, receive, return), invoice upload, quick products,
  suppliers (create, edit, (de)activate, delete), supplier prices, and the reads (orders, returns,
  price history, suggestions, a supplier's ledger). The storekeeper, accountant and manager roles hold
  it. Orders are for an active warehouse the user works in; unknown warehouses, suppliers and products
  are a 404.
- `finance`: money in or out of a safe or wallet: supplier payments and charges
  (`POST /suppliers/{id}/transactions`), paying on receipt (`amount_paid` > 0, also when planned on the
  order) and a refund on a return. A storekeeper receives with `amount_paid` = 0; the supplier is owed
  the total.
- The supplier list needs `purchases`, `finance` or `accounting:view` (the ledger's party picker,
  up to 1,000 a page); `search` matches the name or the phone.
- Reads of orders, their totals and costs, returns, price history, supplier prices, suggestions and a
  supplier's ledger need `purchases` or `finance` (PUR-5); a cashier reads none of them.

## The printed order (`printing.py`)
`/purchases/{id}/document` (and `/document/pdf`; once `/print/purchase/{id}`, which still answers) is the order for
the supplier, in Arabic or English, from the shared parts of a sheet (`platform/printing/README.md`): what was
ordered at what cost, with each product's code. Once some of it arrived it says how much, its value and what was
paid. A cancelled order says so beside its number (a draft doesn't: no state says an
order was sent, so the supplier's own copy is a draft), and the notes for the supplier are what the shop wrote in
the setting `supplier_note`, or nothing. Its lines are in the order they were added, as on the screen
(`purchase_order_items.line_no`; orders from before 28 Dec 2026 go by the product's name). The supplier's own invoice stays on the order's screen, where it was uploaded.

## Supplier ledger (PUR-5)
`GET /suppliers/{id}/ledger?page&page_size&newest_first` → `{supplier, items, total, page,
page_size, pages}`: the supplier's movements (invoices and charges as debits, payments and returns as
credits), oldest first unless `newest_first`, each with `balance`, what we owe after it, summed over
the whole account in one query so every page is right. `page_size` 1–500 (100 by default).

## Input and errors (PUR-3, PUR-6, PUR-7)
- Paging: `page` ≥ 1, `page_size` 1–200 on orders; ids are typed (a malformed one is a 422); unknown
  orders, suppliers, warehouses, products, subcategories and supplier prices are an Arabic 404.
- `SupplierIn`: name 1–128, phone 32, address 500, notes 2000; `type` one of `supplier`,
  `manufacturer`, `distributor`, `service`. Quick products: prices ≥ 0, in `Decimal`.
- Receiving (`POST /purchases/{id}/receive`), like creating an order or a return, is refused in a
  closed accounting month (`require_open_period`).
- Suggestions (`GET /purchases/suggestions`): active tracked products whose stock in all warehouses
  (`stock_balances`) is at or below their reorder point, lowest first, at most 500.
- Indexes for the filters used: `purchase_order_items(po_id)`, `(product_id)`,
  `supplier_transactions(supplier_id)`, `purchase_price_history(product_id)`,
  `purchase_orders(supplier_id)`, declared in the models and made by v101 where missing.

## An amount a module owes someone (`owed.py`)
A doctor's share of a visit, a technician's of a repair, a courier's fee. The module's own route decides who may; the
docstrings are the contract. In short:
- **`owe`** raises what we owe a person for one record of the module: one line per record, held by the database. The
  same call again gets the first line back; other figures are a 409. Below zero lowers it (a return, under a record id
  of its own), down to him owing us.
- **An expense of its own day and branch,** once, the same with accounting on or off, under a category the module
  declares by a fixed key (`finance/services/categories.py`). The shop may rename it, stop it or give it an account.
- **A closed month** doesn't refuse it: the line goes on the first open day after it and says which day it is for. With
  no open day up to today it is refused, as any other money is.
- **No money moves.** He is paid like a supplier (`POST /suppliers/{id}/transactions`).
- **`save_person`** makes the supplier record behind him (`type` `person`). Buying never offers him: he is in no order,
  Excel file, export or app's list, and his record is edited by his module only. `GET /suppliers?people=true` (and
  `/summary`) shows him to `finance` and `accounting:view`; whoever only buys gets a 403 there and a 404 on his account.

## Order lifecycle (PUR-4, phase C)
`draft` → `partial` (some arrived) → `received`; a draft can also be `cancelled`.
- **Draft:** `PUT /purchases/{id}` changes supplier (`clear_supplier` for a cash purchase), branch
  (one the user works in), notes and lines (one line per product: a product twice is a 400);
  `POST /purchases/{id}/cancel` keeps it as cancelled; `DELETE /purchases/{id}` erases it (nothing was
  received or paid with it). Anything but a draft is refused (400); all audited.
- **Goods receipts:** `POST /purchases/{id}/receive` takes what arrived now: per line (`item_id`, or
  `product_id`) the quantity (0: nothing this time; a line not listed arrives in full, i.e. what is
  left of it; never more than is left, 400), the unit cost (the order's when not given), batch and
  expiry; `amount_paid` with its safe or wallet (`finance`); `notes`. Each receipt is a document of
  its own (`purchase_receipts` / `purchase_receipt_items`, v104, numbered `GRN-000001` per workspace)
  that brings the stock in, owes the supplier its value (a debit on the supplier's account), pays what
  it says, records the price history, is archived as a purchase invoice, is audited, and posts its own
  `purchase.received` (the order's first receipt as event `receive`, the next as `receive-2`, …).
  The order's planned `amount_paid` is paid with its first receipt only; after that the order's
  `amount_paid` is what all its receipts paid. The order line keeps the totals of its receipts
  (`qty_received`, `net_amount`, `tax_amount`) and its ordered unit cost.
- **Without a supplier** (`no_supplier.py`): what is received is paid in full (`pay_all` pays its value with
  its VAT), or a supplier is chosen with it (`supplier_id`); anything less is a 400, since the rest would be
  owed to nobody. Orders received before that rule may have such a rest (`owed_to_nobody` on the order):
  `POST /purchases/{id}/supplier` puts a supplier on the order, once, and the rest goes on their account,
  dated that day (`purchase.supplier_chosen`).
- **Free goods:** a `unit_cost` of 0, on an order or a receipt, is a gift from the supplier (inventory/README.md).
- **A price nobody knows yet** (`pricing.py`): an order's `unit_cost` may be left out, and a receipt's line may say `price_later` whatever the
  order says. From a supplier the goods come in at what the product costs that day, he is owed nothing for them yet, and the receipt keeps
  their worth (`held`). Without a supplier it is refused (400): nobody could be owed the price later. More than the known total may be paid
  with such a receipt; it stays the supplier's credit.
  - `POST /purchases/{id}/prices` types the price of the lines it lists (`item_id`: a receipt's line; the order's `waiting`), the others go on
    waiting. It is a receipt too, with no goods in it (`prices_only`), dated the day it is typed: the supplier is owed its total, with that
    day's VAT, `held` goes back, and the difference changes the average of the pieces still here and is the cost of those sold since
    (`sold_cost_change`). What came first is sold first.
  - Goods returned before their price is known are the first to go back, at what they came in at, with nothing off the supplier's account.
  - `GET /purchases/waiting-for-price` lists the receipts that wait and what their goods are counted at (on `/purchases` too); closing a month
    says how many there are up to its end (`unpriced`) and goes on.
- **Closing:** `POST /purchases/{id}/close` makes a partly received order received with what arrived
  (the rest won't come); nothing is posted.
- **Returns** are allowed from a partly or fully received order, up to what its receipts brought in
  and wasn't returned, at the order's own average cost of what arrived (several receipts may have had
  different costs).
- **Reads:** `GET /purchases?status&supplier_id&search` (number or supplier name); `GET
  /purchases/{id}` adds `ordered_total`, each line's `qty_remaining`, `receipts` (with their lines),
  `payments` (the order's movements on the supplier's account) and `returns`. The VAT report by code
  takes purchases from the receipts on their own dates (orders received before v104 from their lines).
- **Screens:** `/purchases` (orders by state, search, paging), `/purchases/{id}` (the order, its supplier invoice upload and its
  actions; the receipt form with quantity, cost, batch and expiry per line), `/purchases/suggestions`
  (the chosen suggestions become a draft) and `/purchases/price-history` (a product's purchase costs
  and its suppliers' prices).
- Known limit: a supplier delivering more than ordered needs a new order for the extra.

## Settings
- `auto_update_purchase_price` (on by default): a receipt sets the product's listed cost
  (`cost_price`) to the purchase price (without VAT when registered). Off, the listed cost stays as it
  is; the price history still records the purchase price and the average cost (`avg_cost`) follows
  every receipt either way. Goods that came for nothing never change the listed cost.

## Order totals (PUR-2)
`GET /purchases` and `GET /purchases/{id}` return `total`: Σ quantity × unit cost of the lines, the
received quantities once received, the ordered ones before.

## Purchase returns (ADR-014 step 3)
`POST /purchases/{id}/returns` sends received goods back to the supplier (`GET` lists the returns and what
can still be returned per product). Stock leaves with a `return_out` movement at the line's cost, the
supplier's balance goes down by the value (or `refund_amount` goes into a safe or wallet), and the
ledger posts it when the accounting module is on. Receiving an order, paying a supplier and returns emit
`purchase.received`, `supplier.payment` / `supplier.charge` and `purchase.returned`.

## VAT (ADR-014 D6, step 6)
At receipt each line stores `tax_code` (the product's code then), `tax_rate`, `tax_amount` and
`net_amount` (its received value without VAT), and the order `tax_amount`. Whether the unit costs
include VAT is said by the receipt (`prices_include_vat`), else by the order, else by the workspace's
setting, and is kept on the order. The supplier is owed the value plus the VAT; stock, the average
cost and `cost_price` take the cost without VAT. A purchase return takes the order's own value and
VAT for that product in proportion to the quantity (`vat.portion`), never the product's code at the
time of the return, and stores them on `purchase_returns.tax_amount` and its lines. Orders received
while the workspace wasn't VAT-registered behave as before. The printed purchase invoice shows the
stored VAT and the workspace's tax number.
