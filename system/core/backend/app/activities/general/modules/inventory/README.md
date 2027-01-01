# Inventory & Supply

تتبع الأرصدة اللحظية، إدارة الفروع والمستودعات، تسويات الجرد، وأوامر الشراء والتوريد.

## Module ID
`inventory`

## Category
retail

## Dependencies
core

## Tax code (ADR-014 D6, step 6)
`products.tax_code`: `standard` (14 %), `zero` (0 %, still reported) or `exempt` (outside VAT);
default and every existing product `standard` (migration `v94_vat`, with a check constraint). It is a
field of the product form ("ضريبة القيمة المضافة"), in `ProductOut` and the create/update schemas.
Documents copy it onto their lines when they are made; changing it never changes a past document.

## Stock rules
- **One stock path:** stock changes only through `services/stock.apply_movement`, which writes the
  movement, updates `stock_balances` atomically and runs the variant's batch rules. Balances are never
  clamped: `stock_balances.qty` is always the sum of the product's movements in that warehouse.
- **A product also sold by a smaller unit** (`products.per_unit`: a box holds 3 strips) keeps its stock in that
  unit, whole numbers only. What is written on an invoice, a purchase or a request stays in the unit it was
  written in; `sale_items.small` marks a line in the smaller one. `services/small_unit.py` is the only place that
  turns one into the other, where a quantity comes in, and `apply_movement` refuses a plain number for such a
  product. Which column is in which unit: `test_which_quantities_are_in_the_small_unit.py`.
- **Out-movements are checked** (`sale`, `damage`, `adjustment_out`, `transfer_out`, `return_out`):
  the balance row is locked and a product the branch has counted can't go below zero (400, Arabic).
  Exceptions: the workspace switched off `prevent_negative_stock`, or the calling document passes
  `allow_negative` (offline sale sync). Transfers and dispatches always need the stock, whatever the
  setting. What a branch hasn't counted sells freely (below).
- **One lock order for what sells**, so that two documents never wait for each other in a circle (Postgres ends one of them and
  the cashier reads a 500): the customer, the document, the balances of all its products (`stock.lock_balances`,
  before the first one moves), the invoice's number, the wallet or the safe, then the ledger's entry number, which is
  held from the first movement that posts. `test_sale_lock_order.py` crosses each pair.
- **By hand** (`POST /stock/movements`, `POST /stock/adjustment/bulk`): only `adjustment_in`,
  `adjustment_out` and `damage` (posted to the ledger as `stock.adjusted`), and `opening_stock` with
  the `inventory:opening` permission. Purchases, sales, returns and transfers are refused (400): they
  come from their documents. Costs and prices are ≥ 0; the warehouse must be active and one the user
  works in. On a product the branch hasn't counted, `adjustment_in` and `adjustment_out` are refused
  (400): there is no number to adjust, and one written up would read as a gain.
- **Opening stock** is not posted while the ledger has no opening entry (the opening entry takes the
  stock in at average cost, ADR-014 D10); entered after it, it posts Dr inventory / Cr opening balance
  equity.
- **Goods that leave before their invoice** (`services/ahead.py`): a part put on a repair (`leave`, and `come_back` when
  it is taken off). The movement is a `sale` named after its record, and the invoice takes that movement
  (`put_on_sale`) instead of moving the goods again. Until then they are off the shelf and still the shop's in the books.
- **Goods and services:** `products.kind` is `stocked` or `service`. A service has no movement, no balance,
  no count and no line in any stock report. (`product_type` is something else: a garment's cut.)
- **A service's item** (`services/service_items.py`): a service of helpdesk's that has a price is sold as a product of kind
  `service`, named by `products.offering_id`. Its name, price, kind and whether it is on sale follow the service and are
  refused here, in the import too; category, barcode, VAT and wholesale price stay the shop's. `price_from`: `retail_price` is
  where it starts from, and what it costs is typed at each sale. The site leaves it out (`storefront/medicines.on_site`),
  as it shows the service.
- **Counted, per branch** (`warehouse_product_status`, v177): `tracked` means the branch knows its balance,
  since `known_since`, last counted at `counted_at`. Any other product there is **not counted yet**: it sells
  freely, never reads as zero or out of stock, is never low, and is listed as needing a count unless
  `products.never_count` is set. `products.stock_status` is `tracked` once any branch has counted it. SQL
  that adds up stock reads `stock.COUNTED_BALANCES`, never `stock_balances` alone.
  - A balance becomes known by a count, by opening stock or an adjustment, and by goods arriving where the
    product never moved before. A product whose first movement ever is a purchase is known in every branch:
    zero in the others. A return says nothing.
  - Selling more than is recorded where it isn't counted: the rest goes in first as opening stock at the
    same cost, so the balance is never below zero and the first count is never short by what was sold.
  - Sample products come counted. Removing the sample data (`samples.py`) keeps what the owner counted, to
    the unit, and takes the mark off the branches where nothing of his says the balance (`forget_unfounded`).
- **Counting** (`GET /inventory/stock/uncounted?warehouse_id=`, `POST /inventory/stock/counts`): anyone with
  `inventory`. The first count is opening stock at cost, never a gain or a shortage (`stock_movements.first_count` when it found less); a later one is an adjustment. The first
  count of a balance the shop only said it had (imported, typed as opening stock, the examples') is a first count too,
  down to that quantity (`stock.never_counted_openings`): what is missing beyond it is a shortage. A line
  that changes a number the books hold (a later count that differs, or a first one below what is recorded)
  needs `inventory:approve_count`. Without it that line answers `needs_approval`, isn't saved and is kept in
  the audit log; the other lines are saved. `first_only` leaves what was counted meanwhile as it is
  (`already_counted`): for saying there are none here of several products at once. Up to 5,000 lines a call:
  the statements don't grow with the lines, and the ledger gets one entry.
- **The first cost** (`stock.first_costs`): a product valued at 0 gets a cost, typed, bought at, imported or
  given in a count. What moved without one takes it, once, and `product.cost_found` tells the ledger and
  sales, which correct theirs. In a month closed by then the profit stays as it was (reporting, `_counted_on`). A later price for a product that has a cost changes nothing already recorded.
- **The typed cost** (`cost_price`) of a product that is there changes in one place, `stock.type_costs`: its page, a file and its undo, a
  receipt. While the product has no average its stock is valued at it, so a new one changes what the stock is worth: `product_cost_changes`
  keeps it for each branch, and `product.cost_changed` tells the ledger. What was sold keeps its cost.
- **A sale made offline before a count and sent after it** (`apply_movement(happened_at=)`) doesn't lower the
  counted number: `stock.missed_by_count`.
- **Transfers** (`transfers/`, `/inventory/transfers`): sent (`operations`, from a branch he works in), on the way, then
  received (`operations:receive` or `operations`, in the branch they went to), whole or in part. On the way = sent − arrived − back − lost: in
  no branch's stock and still the company's, so every sum of its stock adds `stock.ON_THE_WAY`, against the branch that sent it.
  What hasn't arrived can be taken back. A difference waits for `operations:approve`: found, never left, or lost, which
  is written off from the sending branch beside who is responsible. Each step sends the `version` it saw (409 when it changed).
  Goods the receiving branch had already counted (`in_count`) come in and go out again, off the account that count was posted to.
  `arrived: true` sends and receives in one step, as `POST /stock/transfer` and `/operations/dispatch` do.
  While goods are on the way neither branch can be stopped, and the product can't become a service.
  One message for each event (`transfers/messages.py`): goods coming, to who receives there, or to who reaches every branch when
  nobody does; a difference, to who may decide it. The note (`transfers/printing.py`, `/print/{id}`) is A4 or the roll, with no prices.
- **Stock reset** (`DELETE /stock/movements?warehouse_id=`): only while every movement of the
  warehouse is opening stock, an adjustment or damage, and none is in the ledger (the accounting
  module refuses through `stock.resetting` when one is posted or the opening entry is in force).
  The workspace average cost of the products concerned is rebuilt from their remaining movements.
- **Warehouses:** codes are unique per workspace (409); a warehouse holding stock (any non-zero
  balance) or an open shift can't be deactivated (409).
- **Goods that come in while the product is below zero** (over all branches) were partly sold already, at the average of
  then. The movement keeps how many (`already_sold`) and the change in their cost (`sold_cost_change`), told as
  `stock.sold_cost_changed`: it is cost of goods sold that day, never a change in an old sale. What is still missing keeps its old
  average. Goods sent back to the supplier take their part of it back (`stock._sent_back`).
- **Rounding:** the average has four places and every document two, so 120 pieces at 59.0083 leave at 59.01 and the books take 0.21 more
  than they were worth. Each movement keeps its part (`cost_rounding`; a changed cost too, `product_cost_changes.cost_rounding`), and once a
  night the shop's sum goes to the cost of goods sold: `services/cost_rounding.py`, run before the nightly check of the books, accounting on
  or off. It keeps a row for each branch in `cost_roundings` and tells `stock.cost_rounded`. It also runs when the books open (`accounting.opening`). What is moved is all that was left less all that
  was moved before, so it is safe to run twice, and a night that was missed or refused (a closed month) is made up by the next. Whatever
  records a movement with an amount that isn't quantity × cost to the piastre (a price with VAT) passes it as `value`.
- **Goods that came for nothing** (a cost of 0 that was typed: a supplier's gift, stock written up by hand) lower the average, with nothing
  in the ledger, and raise it when they go back. A cost left out isn't 0: that stock comes in at the average, and so does a 0 in a file.
  An average of 0 means "no cost yet" everywhere, so when all that is held came for nothing the average is `stock.FREE`, which is 0 to the
  piastre for any quantity and is never shown. Of a product that moved with no cost, free pieces wait with it for its first cost.
- **Valuation** (`GET /stock/valuation`) is at the weighted average cost (`avg_cost`, ADR-014 D5), the
  listed `cost_price` only for a product that never had a costed receipt; it needs `inventory` or
  `reports`. Of a product the branch hasn't counted it has only what is recorded
  (goods bought or received after it sold some), as the ledger does, and says how many such products there are (`uncounted`). Movements need `inventory`, low stock `inventory` or `purchases`.

## Who reads the catalogue (INV-8)
- Products (`GET /products`, `/products/{id}`, `/products/barcode/{code}`), categories, subcategories,
  collections and the stock balances (`/stock/balance/*`) need one of `inventory`, `purchases`,
  `operations`, `pos`, `sales`, `quotations`, `reports` (`services/products.READ_PERMISSIONS`): a
  cashier still finds what to sell, with its price and the branch's stock.
- Costs (`cost_price`, `avg_cost`, and the items' `cost_price` and `avg_cost` in collections) only to `inventory`,
  `purchases` or `reports` (`COST_PERMISSIONS`); for the others they are `null`. The till's scan
  (`/pos/scan/{code}`) follows the same rule.
- `current_qty` is what the branch has. For the till (`for_sale=true`, `/pos/scan`, `/pos/offline`) it is what can be sold:
  what an activity's batches hold that is expired or quarantined (the hook `inventory.not_for_sale`) is left out and
  given beside it, in `expired_qty` and `held_qty`.
- A product's movement log (`/products/{id}/movements`, with costs) needs `inventory`; its dates are
  `from_date` / `to_date` (`YYYY-MM-DD`, `to_date` included whole).

## Input and errors (INV-4, INV-11)
- Names and fields are bounded as their columns (category and subcategory names 128, product name
  256, code 32, barcode 64, unit 32…), trimmed; prices and quantities ≥ 0. Longer or negative input
  is a 422; unknown categories, subcategories, products, barcodes and collections are an Arabic 404.
- A category name is unique in the workspace, a subcategory name within its category (two categories
  may both have «أخرى»): a duplicate is a 409.
- A barcode belongs to one **active** product of the workspace, as its main barcode or one of its
  extra ones (409 naming the product that holds it). A deactivated product's main barcode may be
  given to a new one (it can't be reactivated while the barcode is taken). The partial unique index
  `uq_products_tenant_barcode_active` (v101) backs this up; it is made only where the workspace has
  no duplicates already, so old duplicates stay and the service refuses new ones.
  `GET /products/barcode/{code}` and the till's scan find active products only.
- Collections: each item a product of the workspace, once; at most 200 items; prices ≥ 0.
- `GET /products` pages by 50 (at most 500) and returns `total`; the stock comes from the maintained
  balances. `POST /products/bulk-reorder-level` takes 1 to 500 ids and a level ≥ 0.

## Screens (phase C, INV-9)
The inventory tabs (`InventoryHeader`): balances and valuation (`/inventory`), products (`/products`),
categories (`/inventory/categories`), adjustments and transfers (`/inventory/adjustments`),
collections (`/inventory/collections`), and a link to the branches' settings page (`/settings/branches`, `settings`).
- **Products:** filter by category and active / stopped (`GET /products?status=active|inactive|all`;
  stopped ones only for `inventory`, 403 otherwise). A product may have no category
  (`subcategory_id` optional on create; `clear_subcategory` on update takes it out of one); the
  picker groups subcategories by category. A product's card: stock per branch, extra barcodes
  (add, delete), its picture (upload; `DELETE /products/{id}/image` takes it off and deletes the
  file), its movement log (paged, by dates), its purchase prices (`purchases` or `finance`), and
  stopping it (`DELETE /products/{id}`, audited, never erased) or bringing it back
  (`PUT is_active`). `ProductOut` carries `image_url` (the till shows it).
- **Categories:** add, rename, move a subcategory to another category, delete one no active product
  uses (stopped products are left without a category).
- **Branches and stores** (a settings page, declared in `settings.json`): `GET /inventory/branches` (`settings`) lists them, stopped
  ones last, with who works in each, its own address and phone (printed instead of the shop's on what it sells), what keeps it from
  being stopped, and how many the plan has. They are changed through `/stock/warehouses`: add (audited; it gets a code by itself), edit, stop (`PUT is_active=false`: refused while it holds
  stock or an open shift) and bring back; bringing one back counts against the plan's branches like
  adding one (403 past the limit).
- **Transfers** (a tab of their own, `/inventory/transfers`; `transfers/` in the ERP): the list starts with what waits for this person (a decision, goods to receive, a
  branch's request), then what is on the way, then the past. In the menu and the tabs from the second place on (the screen's
  `needs: "branches"`). Someone who works in both places, with nobody else to receive, moves goods in one tap.
- **Adjustments:** adjustment in / out, damage (reason required), opening stock (with
  `inventory:opening`), batch and expiry for stock coming in; the branch's latest movements.
  Who has only `inventory`, not `operations`, still moves one product between two branches here.
- **Collections:** add, edit, delete, what one costs (its items at average cost, for those who see
  costs) and how many can be assembled in a branch. No selling price (see Collections).

## Settings (INV-10)
- `prevent_negative_stock` (on by default): see Stock rules.
- `enable_reorder_alerts` (on by default): when on, a sale that leaves a product short raises a `low_stock`
  notification, and the day's alert (`services/stock.tell_low_stock`, from
  `POST /notifications/generate-system-alerts`) reports all that is short. Off: neither.

## What is short (`services/stock.py`)
One number, the product's reorder point, asked twice:
- **All branches together** (`LOW_STOCK`): at or below it, or run out with no point set. It has to be bought: the purchase
  suggestions and the company overview read this alone.
- **One branch's shelf** (`SHORT_HERE`): the same, on what that branch counted. While all branches together have enough it is
  «خلص في الفرع ده» (`out_here`) or «قرّب يخلص في الفرع ده» (`low_here`), and a transfer solves it.

`GET /stock/low-stock?warehouse_id=` lists both for a branch. `GET /stock/low-stock/summary` counts them for a branch or for every branch
the user reads, with the branches that are short; the home and the nightly digest say this. Each branch's people get an alert
of their own shelves, and who reaches every branch gets one: what to buy, and which branches are short. In a shop
of one branch the two questions are one, and nothing is said twice.
- `valuation_method` was removed: it offered FIFO, which was never built. Stock is valued at the
  weighted average cost (ADR-014 D5) everywhere: valuation, the ledger, cost of sales.

## Collections: a stock-assembly helper, not sold (phase D)
A collection (`product_collections`, `collection_items`) is a named set of products and quantities
(a gift box's contents, a kit): the screen shows its items, its cost and how many a branch can
assemble (`GET /collections/{id}/availability`). It is **not sold**: the till and the sales invoice
sell products, and to sell a box its items are added to the invoice. Decided in phase D against
selling it as a bundle: a sale line is one product (`sale_items.product_id`), and prices are
checked per product, returns are made per product line, drafts and quotations are rebuilt from
product lines, and the invoice, the receipt and the offline till print and store product lines.
Selling a bundle (each item leaving stock at its own cost, the sale showing the collection, VAT
per item's code) needs a parent line or a grouping of lines that every one of those paths
understands: a sales/POS redesign, not a fix. The screen therefore offers no selling price; the
API still accepts `retail_price` / `wholesale_price` (kept for older clients and data), and a `PUT`
that doesn't send them keeps the stored ones (it used to zero them).

## Barcode labels
`services/labels.py`, `routes/labels.py`; for `inventory` or `purchases`. The screen's dialog is `LabelsDialog.tsx`.

- `GET /inventory/labels/print` (print token): a page that prints itself, on a label roll (38×25, 40×30,
  50×25, 50×30, 60×40 mm, one label a page) or an A4 label sheet (65, 24 or 21), from any place of a used one.
  A label holds the name, the bars and their digits, and, when asked, the price a customer pays (VAT in it)
  and the shop's name.
- The bars (`platform/printing/barcodes.py`) are EAN-13 or EAN-8 for a factory number and Code 128 for the
  rest, never finer than 0.25 mm. A code too long for a size is refused for it. The tests print to a PDF and
  read it with a scanner's library.
- `POST /inventory/labels/barcodes` gives a product that has no barcode one of the shop's own: ten random
  digits. No factory number has ten and scale labels have 13, so it is neither.

## Known limits
- Labels print the price of one unit, without naming the unit.
- A receipt's labels are counted from its quantities: 2.5 kg gives 3.
- The availability of a collection whose items are all services or not counted is answered as 999 (the
  screen says so).
- Workspaces whose balances were clamped at zero before this rule keep those rows: history is not
  rewritten. A clamped row shows `stock_balances.qty` above the sum of its movements; correct it with an
  adjustment after a count.
- `/stock/balance/breakdown/{id}` lists every warehouse's quantity (no costs) to anyone who reads the
  catalogue, without a branch filter.
- Product codes (`code`) are not unique.
