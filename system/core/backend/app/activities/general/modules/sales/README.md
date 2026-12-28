# Sales & Invoicing

إصدار أوامر البيع وعروض الأسعار، الفواتير الضريبية، المرتجعات، وتتبع مدفوعات العملاء.

## Module ID
`sales`

## Category
sales

## Dependencies
core, inventory, contacts (customers and their payments), finance (wallets, safes), pos (shifts and
the cash drawer). Installing sales from the module centre adds them, and what they need in turn
(`with_dependencies` in `app/framework/activation.py`).

## VAT (ADR-014 D6, step 6)
A sale's VAT is worked out once, when the document is made (POS sale, draft or quotation) and again
when a draft or quotation is confirmed (the invoice's time), by `app/platform/settings/vat.py`:
each line stores `tax_code` (the product's code then; `NULL` when the workspace isn't
VAT-registered), `tax_rate`, `tax_amount` and `net_amount` (its value after every discount,
without VAT), and the sale `tax_amount`. `net_total` stays what the customer pays: unchanged when
prices include VAT (the default), with the tax added on top when they don't. A return document
takes each original line's value and tax in proportion to the quantity returned, whatever the
product's code is now; returning everything gives back the sale's VAT to the piastre. Sales made
before (or without registration) keep the old return arithmetic. The printed invoice
(`/sales/{id}/document`, "فاتورة ضريبية") and its PDF show the stored figures and the tax
number, and nothing about VAT when the sale has no VAT data; nothing estimates 14 % of a total any
more. The module's old `default_tax_rate` setting, which nothing read, is gone: the rates live in
`vat.py` only.

## What the server decides (`services/checks.py`)
Whatever the client sends:
- **Prices** are the product's (wholesale in wholesale mode when it has one, else retail). Another
  price needs the POS setting `allow_price_override` **and** `sales:override_price` (managers).
  Discounts need `sales:discount` and stay within the role's maximum (`services/discounts.py`), a
  percentage of each line for its own discount and of the whole sale for everything taken off; the
  maximums are per workspace, one for each role that may give discounts, set in Settings › Staff › Roles by who has `users` (`settings.json`, `discount_limits`). Turning
  `allow_manual_discount` off stops them for everyone without `sales:override_price`. The amounts are
  the lines' `discount` and the sale's `discount_amount`, on the goods only; what a manager agreed on
  a quotation is sold as agreed, whoever confirms it.
- **Stock**: a sale can't take more than the branch holds while the inventory setting
  `prevent_negative_stock` is on (the default), except for `sales:negative_stock` holders; an allowed
  shortage is written to the audit log. The old client flags (`allow_negative_stock`,
  `is_offline_sync`) are gone and `local_id` no longer changes the check.
- **Shift**: a sale goes into the user's own open shift in the sale's branch (the `shift_id` sent must
  be that one). Cash needs one; with the POS setting `require_active_shift` on (the default) every POS
  sale and every confirmed draft does. Quotations confirmed into a safe or on credit need none.
- **What was received is what is recorded.** A sale that isn't on credit can't be paid less than its total: the
  rest goes on a customer's account or is a discount. A gap under 1 EGP (`ROUNDING_BELOW`) is rounding: the sale
  costs what was received, and the gap is in `rounding_amount`, a part of `discount_amount` that the cashier's
  maximum doesn't count. No amount, or 0, means the exact total. A credit sale paid in full is refused.
- **Branch**: writes check `verify_warehouse_access`; lists show only the user's branches
  (managers and `supervise`: all); reading needs `sales` or `pos`.
- **Ids** (branch, customer, wallets, products) are found in the workspace first (404 in Arabic).

## Website orders (M2-20, ADR-022 D4)
Completing a website order makes its invoice (`services/orders.py`, a listener of `site_order.completed`), so
it is in the reports, the books and the plan's count like any sale.
- `sales.source` says where a sale was sold: `till` (the shop, also from this screen), `website` or `phone`.
  `sales.order_id` names the order; an order has one live invoice at most (`uq_sales_order`).
- **Delivery** is `delivery_fee` (VAT inside, that VAT in `delivery_tax`): part of `net_total` and `tax_amount`,
  never a line. **The goods are `net_total - delivery_fee`**: discounts, returns and margins work on those. The
  books and the profit report count it as other income (`delivery_income`).
- **Stock** left when the order was taken on. The invoice keeps the cost each line left at and moves nothing.
- **Money** is one `cod` payment line, still to collect (`cod_receivable` in the books): no drawer, no cash flow.
- **Taking the order back** cancels the invoice; the goods come back when the order is cancelled. The invoice
  can't be cancelled here, and an order whose invoice has a return can't be taken back: either would return the
  goods twice.
- **A full return** refunds the delivery too; a partial one refunds goods only.
- Orders completed before M2-20 have no invoice. Taken back and completed again, they get one.

## Offline and retries
The POS sends `local_id`, a UUID made on the device and kept across retries and the offline queue
(`system/erp/frontend/src/lib/offline.ts`). It is stored in `sales.local_id`, unique per (workspace,
cashier); a sale sent again returns the sale already recorded.

`created_at` is when a sale was made, `received_at` when it reached the server: the same, except for one
made without a connection (`services/sold_at.py`). Its stock, payments, drawer and wallet rows and its ledger
entry are dated when it was made, so it counts in that day's reports. Its number follows the order of arrival.

A quotation or a draft is a sale of the moment it is confirmed: that becomes its `created_at`, and the day it was
written stays in `drafted_at`. It can't be confirmed while the current month is closed, like any sale.

## Numbers
Per workspace (`app/platform/archive/numbering.py`): `INV-000001` invoices, `RET-` returns, `QUO-`
quotations, `DRF-` drafts (a draft gets its invoice number only when it is confirmed).

## The sales screen (SAL-11)
`system/erp/frontend/src/activities/general/modules/sales/screens/SalesPage.tsx`:
- **Lists** come from `GET /sales/page` (`{items, total, page, page_size}`): the tab (`kind=invoices`:
  sales, returns, cancelled; `kind=quotations`: quotations and drafts), dates (the workspace's days,
  the last one whole), search and branch are filtered on the server before paging. `GET /sales`
  keeps answering a plain list (widgets, SDK) with the same filters.
- **Cards** come from `GET /sales/summary` (same filters): values net of VAT (`net_total -
  tax_amount`), return documents of the period taken off, as the reports count them; `outstanding`
  is what is still owed on the credit invoices (after their returns and payments).
- **Confirming a quotation** sends the money where the user chooses (`destination`): `drawer` (the
  user's own open shift in the quotation's branch), `safe` (`safe_id`, through the finance safes
  service), `wallet` (`wallet_id`, a wallet movement and a `wallet` payment line, posted to the
  wallet's account) or `credit` (the customer's account). Confirming a draft takes the money as the
  draft was saved, into the confirming user's own open shift. A quotation's sale is in that shift too when its
  money goes to the drawer, a wallet or the customer's account (the last two also without an open shift); one
  paid into a safe is in none.
- **Editing** (`PUT /sales/{id}`) and **deleting** (`DELETE /sales/{id}`) a draft or a quotation: a
  quotation by `quotations` or `sales` holders, a draft by `sales` or `pos` holders; confirmed
  documents are cancelled or returned, never edited. A line sent without `unit_price` is priced at
  the product's price now (another price needs the POS setting and `sales:override_price`).
- Every action is shown only to holders of its permission (`lib.ts` `saleActions`), and cancel,
  full and partial return and delete ask for confirmation first.

## Cancel and return
`sales:cancel` (manager, admin) cancels; `sales:return` (cashier, manager, admin) returns, refunding
cash from the user's own open shift in the sale's branch — never another cashier's.

A return is dated today, whatever month the sale is of. A sale of a closed month is returned, never cancelled
(nor its website order taken back a step): cancelling would change that month's reports. While this month is
closed, all three are refused.

## Audit
Every write logs its audit row inside its own transaction: create, draft, draft update
(`update_draft`), confirm draft, quotation create / update / confirm / delete, cancel, full and
partial return, allowed stock shortages.

## Balances
A customer's balance is never clamped at zero: below zero the workspace owes the customer, as the
ledger's receivables say.

## The A4 document
`services/invoices.py` builds one page for an invoice, a quotation or a return, in Arabic or English
(`?lang=`), from the shared parts of a sheet (`platform/printing/README.md`). `/sales/{id}/document` opens it to
print and `/sales/{id}/document/pdf` as a PDF, both with a print token and kept at their old `/print/sale/{id}`
and `/print/pdf/sale/{id}`; `/invoices/{id}/pdf` downloads the same page. At the foot of an invoice stands the
shop's own receipt note (the till's printer settings), and on every one its number as a barcode.

## The till's receipt
`services/receipts.py` builds one page for a sale, its return or a quotation on the workspace's roll (80 or 58 mm,
the till's printer settings), from the shared parts of a receipt. `/sales/{id}/receipt` opens it (once
`/print/receipt/{id}`, which still answers); the settings screen previews `sample()`. Both papers of a sale read it
through `services/papers.py`, so they say the same figures in the same words.

## Invoices (PDF and WhatsApp)
`GET /invoices/{id}/pdf` needs `sales` or `pos` and the sale's branch (404 for another workspace's
sale). `GET /invoices/{id}/messages` (`sales`, the sale's
branch): the message about it, written in both languages (`services/messages.py`). The screen opens
WhatsApp with it; whoever sends it attaches the PDF, since a document has no public link.
`POST /invoices/{id}/send` is refused (409): Mizan's mail isn't for shops' customers. A shop's own mail
server can bring it back.

## Errors
Every answer is in Arabic (cancel: «تم إلغاء الفاتورة», return: «تم إرجاع الفاتورة»); the offline
key lives in `sales.local_id`, never in the notes.
