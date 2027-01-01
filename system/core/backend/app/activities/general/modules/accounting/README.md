# Accounting (double-entry ledger)

`accounting`: a business module of the `general` activity, depending on `finance`. Off by default:
the owner enables it (ADR-014, answer 2). Design: [ADR-014](../../../../../../../docs/decisions/ADR-014-double-entry-accounting.md).
Every step of D12 is built: the ledger core and the posting rules for sales, returns, POS and
drawers, customer receipts, safes and wallets and expenses (step 2); purchases, supplier
payments, purchase returns, stock adjustments, payroll, HR advances, clinic invoices and the
manager's shift deposit (step 3); the reports (D8), the opening entry (D10) and the year-end
closing (D7) (step 4); manual journal entries (D9), reversals by hand (D1), the nightly
reconciliation check (D8) and the screens (step 5); VAT on documents, its postings and the VAT
report (D6, step 6).

## Parts

| File | What |
|---|---|
| `models.py` | `acc_accounts`, `acc_entries`, `acc_lines`, `acc_money_accounts` (migration `v90_accounting_ledger`); `acc_drafts`, `acc_draft_lines` (`v93_accounting_journal_drafts`) |
| `charts/eg_standard.json` | The standard Egyptian chart (Arabic + English), copied into a workspace on first use |
| `services/chart.py` | `ensure_chart` (idempotent copy), `add_missing_accounts` (accounts the standard chart gained since, added by role; used when a role is missing and by the chart read), `account_by_role`, `money_account` (safe / wallet / branch drawer sub-accounts, created lazily), `default_bank_account`, `category_account` |
| `services/posting.py` | `post()` and `reverse()`: the only writers of entries |
| `services/ledger.py` | Reads: account tree, entries, entry detail (its `trial_balance` calls `reports.trial_balance`) |
| `services/reports.py` | The reports of D8 and the reconciliation, from the ledger tables only |
| `services/opening.py` | The opening entry (D10): plan, preview, post |
| `services/drawers.py` | The cash in the drawers when the books open, and what was taken out at a closing and written in no safe |
| `services/gap.py`, `posting/later.py`, `services/catch_up.py` | Missing days (below): the records with no entry, the rule that posts each, and a day's totals, posting, and the shop's word that it entered it |
| `services/closing.py` | The year-end closing entry (D7) and its reversal |
| `services/settings.py` | `acc_settings` (migration `v92_accounting_settings`): `fiscal_year_start`, `start_date` |
| `services/journal.py` | Manual journal entries (D9): drafts, the posting rules, keeping the operational balances along; reversing manual and opening entries (D1) |
| `services/nightly.py` | The nightly reconciliation check (D8), run by the automation job `accounting_reconciliation` |
| `services/vat.py` | The VAT report (D6): output and input VAT from the ledger, the documents' VAT by tax code |
| `posting/*.py` | One posting function per event: `sales`, `pos`, `receipts`, `finance` (step 2); `purchases`, `inventory`, `payroll`, `clinic` (step 3) |
| `listeners.py` | The events it listens to (`app/framework/events.py`): they run only in workspaces where accounting is active, in the document's transaction |
| `router.py` | The API (below) |

## The posting service

`post(db, tenant_id, source_type, source_id, event, date, lines, memo, warehouse_id, user_id)`:
lines of zero are dropped; every line is debit or credit; debits = credits > 0; no group or
stopped account; the month of `date` must not be closed (Arabic `BusinessError` otherwise). The
same `(source_type, source_id, event)` returns the existing entry. It flushes, never commits.
`reverse(db, entry, date, user_id)` posts the opposite lines with `event = 'reverse'` and
`reverses_id`. A source has one reversal: reversing the same entry again returns it, and reversing another entry of
that source is refused, as it would stay in the books unseen. So what may be undone together with something else
gets a source of its own (`sold_cost` beside `stock_movement`). The database also refuses an unbalanced entry at commit (deferred constraint
trigger) and any update of a posted entry or line.

Entry numbers (`JE-000001`…) count per workspace (ACC-1): each post takes the next value of the
workspace's `JE` row in `doc_counters` with `UPDATE … RETURNING`; that row's lock, held until the
post's transaction ends, makes two posts at once get distinct consecutive numbers, and a rolled
back post gives its number back. A workspace without the row gets it on its first post, after the
highest number it already used (migration `v107_d_fixes` made it for every workspace with entries).
It replaced an advisory lock and a `MAX(number)` scan of the workspace's entries on every post.

Every sale of the workspace waits for that row while another transaction holds it. So a transaction that posts many
entries makes them first, inside `with holding(Held())`, where `post()` and `reverse()` check everything as always but
write nothing and take no number, and calls `write()` last: it takes all their numbers in one step and writes them.
Whatever is refused on the way leaves the numbers untouched. A part with a savepoint of its own goes in `held.apart()`, which
forgets its entries when it is refused. An Excel import and its undo are written this way (`import.saving`).

**The shop's own money moving is never profit:** cash put in or taken out of a drawer or a safe by hand goes
through the owner's current account (role `owner_current`, equity), unless whoever enters it says it is income.
Entries written before this rule stay on other income and other expenses: nothing recorded says which were
really income. One journal entry (Dr other income / Cr the owner's current account) moves them.

Posting dates: events that happen now (sale, return, cancel, receipt, drawer, shift, safe and
wallet movements) post on today's date in Africa/Cairo; an approved expense posts on its own
`date` (today if that date is in the future); a reversal posts on the day of the cancellation.

## Posting rules (as built)

| Event (who emits it) | Entry (source / event) | Debit | Credit |
|---|---|---|---|
| `sale.confirmed` (sales: POS sale, draft or quotation confirmed) | `sale` / `confirm` | each `sale_payments` line: its safe (`safe_id`), its wallet, the branch drawer (cash), the default bank (bank, cheque, card), receivables with the customer as party (credit), or customer deposits (held: paid before the bill) | sales = the payment lines' total (the sale's `net_total`, after discounts) less the sale's `tax_amount`; VAT output = `tax_amount` (step 6) |
| …its cost (same entry) | | cost of goods sold = Σ `sale_items.unit_cost × qty` | inventory |
| `sale.returned` (full or partial return document) | `sale_return` / `confirm` | sales returns = the refund total less the return's `tax_amount`; VAT output = `tax_amount` | each refund line, as above |
| …cost of the return (same entry) | | inventory | cost of goods sold |
| `sale.cancelled` | `sale` / `reverse` | the sale's entry, reversed | |
| …goods whose cost was found after it was posted | `sale` / `cost_undone` | inventory, what they have in their product's `cost` entry | cost of goods sold |
| `customer_payment.received` (customers screen, or a drawer deposit for a customer) | `customer_payment` / `confirm` | the safe / wallet / drawer of its shift's branch / default bank | receivables (party: customer) |
| `customer_payment.reversed` (`POST /customers/payments/{id}/reverse`, a receipt into a safe or wallet) | `customer_payment` / `reverse` | the receipt's entry, reversed | |
| the same, one nobody took, of a closed shift (`shortage`) | `customer_payment` / `confirm` | receivables (party) | cash shortage; cash surplus for what is over the shortage |
| `held.taken` (money taken before there is a bill, `sales/services/held.py`) | `held_payment` / `confirm` | the branch drawer / wallet / default bank | customer deposits (25, role `customer_deposits`) |
| the same, paid before the shop had Mizan (method `before`) | `held_payment` / `confirm`, dated the day it is written | opening equity: no money here took it | customer deposits |
| `held.cancelled` (it was entered wrong) | `held_payment` / `reverse` | the entry, reversed | |
| `held.given_back` | `held_back` (id: the `held_uses` row) / `confirm` | customer deposits | where it came from; paid before Mizan, the place somebody named (refused with none) |
| `customer_adjustment.created`, kind `opening` | `customer_adjustment` / `confirm` | receivables (party) — or opening balance equity when the balance goes down | opening balance equity — or receivables |
| …kind `adjustment`, balance up | | receivables (party) | other income |
| …kind `adjustment`, balance down | | other expenses | receivables (party) |
| `drawer.transaction_added`, type `deposit` (not a sale, return or receipt) | `drawer_tx` / `confirm` | the branch drawer (or the wallet when paid to a wallet) | the owner's current account; with a category, its account, else other income |
| …type `withdrawal` | | the owner's current account (with a category, its account) | the drawer (or the wallet) |
| …type `expense` | | the category's account, else other expenses | the drawer (or the wallet) |
| `drawer.transaction_cancelled` | `drawer_tx` (or `customer_payment`) / `reverse` | the row's entry (or its receipt's), reversed | |
| `drawer.revenue_delivered` (drawer → safe) | `drawer_tx` / `revenue_delivery` | the safe | the branch drawer |
| `shift.closed` (close, close with manager, hand-over) with a difference | `shift` / `close` | short: cash shortage; over: the drawer | short: the drawer; over: cash surplus |
| `shift.recounted` (a sale arrived after its shift closed) | `sale` / `shift_difference` | cash surplus, as far as the shift was over; the rest cash shortage | the drawer |
| `expense.approved` (not payroll) | `expense` / `approve` | the category's account, else other expenses (`amount` − `tax_amount`); VAT input = `tax_amount` | the safe or wallet it was paid from (`amount`) |
| `expense.approved` of what a correction owes a cashier who left (`correction_id`) | `expense` / `approve` | cash shortage | the safe or wallet it was paid from |
| `expense.cancelled` | `expense` / `reverse` | the approval, reversed | |
| `safe.deposited` from a shift flow (closing with a manager) | `safe_movement` / `deposit` | the safe | that shift's branch drawer |
| …by hand (`POST /safes/{id}/deposit`, which names no shift) | | the safe | the owner's current account; other income when sent with `income` |
| `safe.withdrawn` (`POST /safes/{id}/withdraw`) | `safe_movement` / `withdraw` | the owner's current account | the safe |
| `safe.deposited` for a shift, into the safe of somebody who took its cash by name (`safes.hold`) | `safe_movement` / `deposit` | their own account, beside the safes | that shift's branch drawer |
| `safe.moved` (`POST /safes/{id}/move`) | `safe_movement` / `move` | the safe it went to | the safe, or the person, it came from |
| `safe.held_settled` (`safes.settle_held`) | `safe_movement` / `held_drawer`, `held_shortage` | the shift's branch drawer, or cash shortage | the person's account |
| `wallet.transferred_to_safe` (`POST /safes/transfer`) | `wallet_movement` / `transfer` | the safe | the wallet |
| `wallet.balance_reset` (`POST /wallets/{id}/reset-balance`) | `wallet_movement` / `reset` | other expenses (positive balance) or the wallet | the wallet or other income |

Safe and wallet movements that belong to a document (a sale into a safe, an expense, a receipt…)
are posted with that document only, never twice. VAT lines appear only for documents that carry VAT
(step 6, below); a workspace that isn't VAT-registered posts exactly as before.

### Step 3: purchases, stock, payroll and clinics

Every rule is idempotent through `(source_type, source_id, event)` and posts today's date, in the
document's transaction. The modules emit generic events and never import accounting.

| Event (who emits it) | Entry (source / event) | Debit | Credit |
|---|---|---|---|
| `purchase.received` (`receive_purchase`, once per goods receipt) | `purchase` (the order) / `receive` for its first receipt, `receive-2`, `receive-3`… for the next (PUR-4), which may be the price of goods that came without one | inventory (the lines without VAT); VAT input (the order's `tax_amount`, step 6); and, for the amount paid at receipt, payables (party: supplier) | payables (party: supplier) for the whole invoice; and, for the amount paid, the safe or wallet it left from. Goods whose price isn't known yet: inventory against `goods_unpriced` (26) at what they came in at; their price takes that off again, and the difference is inventory for what is left and cost of goods sold for what was sold |
| `supplier.payment` (`POST /suppliers/{id}/transactions`, `credit`) | `supplier_tx` / `payment` | payables (party: supplier) | the safe or wallet |
| `supplier.charge` (the same route, `debit`) | `supplier_tx` / `charge` | other expenses | payables (party: supplier) |
| `purchase.returned` (`POST /purchases/{id}/returns`) | `purchase_return` / `confirm` | payables (party: supplier) for what lowers the balance; the safe or wallet for a refund | inventory (at the cost the goods came in at, without VAT); VAT input (the return's `tax_amount`). Goods with no price yet: `goods_unpriced` against inventory |
| `stock.adjusted` (`apply_movement` of type `adjustment_out` or `damage`; a count of many products is one entry) | `stock_movement` / `adjust` | inventory shortage and damage (`inventory_loss`) | inventory, at the movement's unit cost (the average cost when none was given) |
| …of goods lost on a transfer (`ref_type` `transfer_lost`) | | goods lost in transfer (`transfer_loss`; before the account was there, `inventory_loss`) | inventory |
| …of a branch's first count that found less than was recorded (`first_count`), only once the opening entry is in force | | opening balance equity | inventory |
| …`adjustment_in` | | inventory | other income |
| …`opening_stock`, only once the ledger's opening entry is in force (before it, the opening entry takes the stock in) | | inventory | opening balance equity |
| `stock.sold_cost_changed` (goods came in after they were sold, the stock being below zero, or went back to the supplier since) | `sold_cost` / `confirm` (id: the movement's) | cost of goods sold, what they cost more than they were sold at (the other way when less) | inventory |
| `stock.cost_rounded` (what rounding left in the stock, once a night when it isn't 0.00), only once the opening entry is in force | `cost_rounding` / `confirm` (id: the night's, `cost_roundings.night_id`) | cost of goods sold, a line for each branch (the other way when the stock was short of it) | inventory |
| `product.cost_found` (a product valued at 0 gets its first cost) | `stock_movement` / `cost`, dated that day | inventory (on hand, and out for a website order or a repair not invoiced yet), cost of goods sold (what was sold without a cost), inventory shortage and goods lost in transfer (written off) | opening balance equity; other income (written up). Before the opening entry: inventory instead of equity |
| `product.cost_changed` (a new typed cost on stock valued at it: the product has no average yet), only once the opening entry is in force | `cost_change` / `confirm` (id: the save's, `product_cost_changes.change_id`), dated that day | inventory, the change on what each branch holds, below zero too (the other way when the cost goes down) | opening balance equity (`COST_CHANGED_AGAINST`) |
| `import.undoing` (an Excel import undone) | the same source / `reverse`, naming the file | what its opening stock and balances posted, reversed | |
| …opening stock that took its cost later | `stock_movement` / `cost_undone` | opening balance equity, what these pieces put in the `cost` entry they share with other movements | inventory |
| `stock.resetting` (a warehouse's stock reset) | refuses (409) when one of its movements is posted, also as a part of a product's first-cost entry held by another warehouse's movement, or the opening entry is in force | | |
| `payroll.approved` (`approve_payroll_period`) | `payroll` (id: the approval's salaries expense) / `approve` | salaries expense = what was earned; cash shortage (goes back for a shift's shortage, on its branch) | salaries payable per employee (net, party: employee); employee advances per employee (advances recovered, party: employee); cash shortage (deducted for a shift's shortage, on its branch); other income (the other deductions) |
| `payroll.reopened` (reopening an approved, unpaid month) | `payroll` / `reverse` | the approval's entry, reversed | |
| the same, for a month approved before the opening entry | `payroll` / `reopen` | salaries payable per employee (what the opening entry carried of it); employee advances per employee (what the month had taken back, owed again) | opening balance equity |
| `payroll.paid` (`pay_payroll_period`) | `payroll` (id: the period) / `pay` | salaries payable per employee (party: employee) | the safe or wallet it was paid from |
| `hr_advance.paid` (`POST /hr/advances`, kind سلفة) | `hr_advance` / `pay` | employee advances (party: employee) | the safe or wallet |
| `hr_advance.cancelled` (`POST /hr/advances/{id}/cancel`, an advance) | `hr_advance` / `reverse` | the advance's entry, reversed | |
| the same, for an advance given before the opening entry | `hr_advance` / `cancel` | the safe or wallet | employee advances (party: employee), up to what the opening entry or a manual one put there; opening balance equity for the rest |
| a sale, a customer's payment, an expense, a drawer row or money taken before the bill, from before the opening entry and cancelled (or corrected) after it: it has no entry of its own to reverse (`posting/common.py` `undo`) | the document's / `cancel` | its lines the other way round, for what the opening entry counted: the safe, wallet or drawer, receivables, inventory, customer deposits | opening balance equity for the rest: sales, cost, expense, VAT, bank money with no account named, and a sale's cash that no drawer has |
| the sample data removed (`samples.py`), once the opening entry is in force | `samples` / `remove` (`opening.follow`) | opening balance equity for the sample stock, cash and customer balances the opening entry took in | inventory, the safe or wallet, receivables (party) |
| `clinic.invoice_paid` (`POST /clinic/invoices/{id}/pay`) | `clinic_invoice` / `revenue`, once | receivables (the patient's share not yet paid, no party); insurance receivables (the insurer's share) | sales (patient's + insurer's share) |
| …each payment | `clinic_payment` (id: the `sale_payments` row) / `confirm` | cash: the drawer of the branch of the cashier's open shift; bank, card, wallet…: the default bank | receivables |
| `safe.deposited` from `close_shift_with_manager` | `safe_movement` / `deposit` | the safe | the shift's branch drawer |

Decisions where the design was open:
- A supplier **debit** entered by hand ("we owe more" without goods: a service invoice, a fee) is
  an expense: Dr other expenses / Cr payables. An opening supplier balance should come in through
  the opening entry (step 4), not as a manual debit.
- A purchase order with no supplier posts its payables with no party; a supplier put on it later takes over
  what was left unpaid (event `supplier`: Dr payables with no party / Cr payables with the supplier).
- Purchase returns leave stock at the line's cost (`return_out`, a new movement type), recalculating the
  workspace average without those units; the supplier is owed less by the value, minus any refund taken
  into a safe or wallet. A return can't take more than the order received and not yet returned, nor more
  than the warehouse holds; a manual `return_out` stock movement is refused (use the return).
- Payroll: earned = the pay of the days worked, less lateness and leaving early, plus overtime, extra days and
  bonuses. A day not worked is no salary, so it is neither an expense nor income. What the net leaves out of
  what was earned is "withheld": advances up to that amount are recovered (the rest stays an asset), the remainder
  (deductions خصم) is other income, but what was deducted for a shift's shortage: the closing posted all of it as a
  loss, and that much was got back. An entry from before the pay of the days worked was kept (`base_pay`) counts
  from the full salary. `whole_salaries` is the split, for the entry and for the profit report of a shop without
  books. Each approval is keyed by its salaries expense,
  so a reopened and re-approved month has its own entry. A month whose net total is 0 posts nothing.
  Deductions and bonuses move no cash and post nothing by themselves.
- Stock adjustments: opening stock before the opening entry is left to it (step 4), after it posts
  to opening balance equity; stock can no longer be entered by hand as a purchase, sale, return or
  transfer (inventory refuses them); purchases, sales, returns
  are posted with their documents; transfers between branches post nothing (one inventory account).
  A product with no cost at all (average and list cost 0) adjusts with nothing to post.
- Clinics: revenue is posted once, at the first payment the ledger sees, with the patient's whole unpaid
  share as a receivable that each payment then clears (so the invoice can be paid in parts). Payments
  made before accounting was enabled are not part of it. The chart's `insurance_receivables` (127) sits
  beside the customers' receivables account (122), not under it, because 122 takes postings.
- Manager's shift deposit: the request names no safe, so the cash taken out is deposited (with the
  shift, through `finance.services.safes.deposit`) only when there is one place for it: the branch's only
  cash safe, or the company's only one when the branch has none (`accounts.cash_safe`); otherwise it stays recorded as `deposit_amount` on the shift and nothing moves.

Not posted yet (later steps of D12): insurance claim approval and payment
(the insurer's receivable stays open), cancelling a clinic invoice's sale, and money modules outside
general sales (hotel, storefront, school…). The pharmacy's `POST /pharmacy/batches`, which put bought
stock in with no purchase order, answers 410 since phase C: batches come in on the purchase receipt
(batch and expiry per line), which posts `purchase.received`.

### Step 6: VAT (D6)

The tax data lives on the documents (sales, purchases and finance modules; the rule and the rates
are in `app/platform/settings/vat.py`, the settings in `store_settings`, see
`app/platform/settings/README.md`); the ledger posts what they store:

| Document | VAT line | Side |
|---|---|---|
| Sale confirmed (POS, draft, quotation) | VAT output = `sales.tax_amount`; sales get `net_total − tax_amount` | credit |
| Sale return | VAT output = the return's `tax_amount`; sales returns get the refund less it | debit |
| Sale cancelled | the sale's entry reversed, VAT included | |
| Purchase received | VAT input = `purchase_orders.tax_amount`; inventory gets the value without VAT | debit |
| Purchase return | VAT input = `purchase_returns.tax_amount`; inventory is credited without VAT | credit |
| Expense approved | VAT input = `expenses.tax_amount`; the category's account gets `amount − tax_amount` | debit |

The chart has carried `vat_output` (23, liability) and `vat_input` (126, asset) since step 1;
`account_by_role` adds them through `add_missing_accounts` in a workspace that lacks them. The
average cost (D5) takes the purchase cost without VAT in a registered workspace (the movement's
`unit_cost` is the line's net value ÷ quantity, and `cost_price` is set to it too).

**The VAT report** (`GET /accounting/vat-report?from&to`, `accounting:view`; the "ضريبة القيمة
المضافة" tab of the reports screen, with a month picker): from the ledger, output VAT = credits − debits
on `vat_output` (split into sales, returns and other entries), input VAT = debits − credits on
`vat_input` (purchases, purchase returns, expenses, other), `net_payable` = output − input
(negative: a credit carried forward), and `by_month`. Beside it, `by_code` adds up the documents'
stored line values and VAT per tax code (sales, sale returns, purchases, purchase returns; expenses
as one row), by the Cairo date each was issued; cancelled sales are left out there (the ledger has
their reversal). The year-end closing never touches the VAT accounts, and the report ignores it.

## API (`/accounting`, guarded by the module)

| Route | Permission | What |
|---|---|---|
| `GET /accounting/accounts` | `accounting:view` | The chart as a tree |
| `POST /accounting/accounts` | `accounting:settings` | Add a sub-account under a group (`parent_id`, `name`, optional `code`, `is_group`); a number already used is a 409 (checked under the chart's lock) |
| `PUT /accounting/accounts/{id}` | `accounting:settings` | Rename; stop/resume an account no posting rule uses. A group stops only once its accounts are stopped (409); an account resumes only under a running group (409) |
| `PUT /accounting/categories/{id}/account` | `accounting:settings` | A financial category's account (income ↔ income, expense ↔ expense) |
| `GET /accounting/entries?from&to&source_type&account_id&page&page_size` | `accounting:view` | Entries, newest first, with totals and whether reversed |
| `GET /accounting/entries/{id}` | `accounting:view` | One entry and its lines |
| `GET /accounting/trial-balance?from&to&warehouse_id&include_zero&include_closing` | `accounting:view` | Opening, period debit and credit, closing per account, group roll-up, totals |
| `GET /accounting/income-statement?from&to&warehouse_id&include_closing` | `accounting:view` | Revenue to net profit |
| `GET /accounting/balance-sheet?as_of&warehouse_id&include_closing` | `accounting:view` | Assets, liabilities, equity at a date |
| `GET /accounting/general-ledger/{account_id}?from&to&warehouse_id&include_closing&page&page_size` | `accounting:view` | One account's lines with a running balance |
| `GET /accounting/party-statement/{customer\|supplier\|employee}/{id}?from&to&warehouse_id&page&page_size` | `accounting:view` | A party's lines with a running balance, and the operational balance to reconcile with |
| `GET /accounting/reconciliation` | `accounting:view` | The ledger against the operational balances (flags only) |
| `GET /accounting/parties?type=customer\|supplier\|employee&q&id&limit` | `accounting:view` or `accounting:journal` | The party picker: `[{id, name}]` by name, searched on the server (name, and phone for customers and suppliers), at most `limit` (≤ 50, default 20); `id` adds the party already chosen first |
| `GET /accounting/vat-report?from&to` | `accounting:view` | Output VAT, input VAT, net payable (ledger) and the documents' VAT by tax code (D6) |
| `GET /accounting/settings` | `accounting:view` | `fiscal_year_start`, `start_date` |
| `PUT /accounting/settings` | `accounting:settings` | `fiscal_year_start` (1-12); refused while a year-end closing is in force |
| `GET /accounting/opening/preview?date` | `accounting:view` | The opening entry's lines and totals, nothing posted |
| `POST /accounting/opening` `{date}` | `accounting:settings` | Post the opening entry |
| `GET /accounting/missing-days` | `accounting:view` | The days with something missing from the books: how many records of each kind, `waits_for` (the closed day that holds it), `said_by`, `said_at`; and `entries_by_hand`, those written since |
| `GET /accounting/missing-days/totals?day&day…` | `accounting:view` | For up to 31 of them, what posting each would move every account by, with its `token`; or the `problem` that stops it (`kind`, `why`, and `account` when that is a stopped one). Nothing is saved |
| `POST /accounting/missing-days/{day}` `{token}` | `accounting:settings` | Post the day, whole or not at all. 409 when its amounts aren't those the token was given for |
| `PUT /accounting/missing-days`, `PUT /accounting/missing-days/back` `{days}` | `accounting:settings` | The shop entered these days itself; put them back on the list |
| `POST /accounting/year-end?year=YYYY` | `accounting:close` | Post the year-end closing entry |
| `POST /accounting/year-end/reverse?year=YYYY` | `accounting:close` | Reverse a year's closing entry (the only way to reopen its months) |
| `GET /accounting/periods` | `accounting:view`, `:close` or `:settings` | Every month from the books' first one to the current month (newest first) with its status, who closed or reopened it and why, and `can_close` (with `closes_with`, the open months that close with it) / `can_reopen` (the latest closed one; D7); each fiscal year with its closing entry in force and its open months. Closing and reopening stay on `/periods` (finance) |
| `GET /accounting/drafts?status=draft\|posted&page&page_size` | `accounting:journal` | Manual entries: drafts, or those posted from here |
| `GET /accounting/drafts/{id}` | `accounting:journal` | A draft, its lines with account and party names, totals and `problems` (what stops it from being posted) |
| `POST /accounting/drafts`, `PUT /accounting/drafts/{id}` | `accounting:journal` | Save a draft `{date, memo, warehouse_id, lines: [{account_id, debit, credit, party_type, party_id, warehouse_id}]}`; empty lines are dropped; a posted one is refused |
| `DELETE /accounting/drafts/{id}` | `accounting:journal` | Delete a draft (never a posted one) |
| `POST /accounting/drafts/{id}/post` | `accounting:journal` | Post it (again: the same entry, `already: true`) |
| `POST /accounting/entries/{id}/reverse` `{date?, memo?}` | `accounting:journal` (manual) / `accounting:settings` (opening) | Reverse an entry by hand (below) |

**Branches** (ACC-3), as in the reports (`reporting/scope.py`): whoever reaches every branch
(`permissions/branches.py`) sees the whole company or the branch they pick. Anyone else holding
`accounting:view` sees only their branches (`user_warehouses`): the trial balance, income statement,
balance sheet, general ledger and party statement cover the branch they pick (403 for another, 404
for an unknown one) or, when they pick none, their only branch (with several: 403, pick one). The
company-wide reads (entries and an entry, the VAT report, the reconciliation, the opening preview)
are refused to them (403).

`GET /accounting/settings` also returns `opening_entry` (the one in force, or null: the screens
offer the opening wizard), `first_entry_date` and `year_end_closings`; `GET /accounting/entries/{id}`
also returns `reverses_entry`, `reversed_by_entry`, `created_by_name` and `source_ref` (the document's
number or description); `GET /accounting/accounts` gives each account its `money_kind` (safe, wallet,
drawer, default_bank) when it is a money sub-account. No route edits or deletes a posted entry.

## Manual journal entries (D9)

A draft (`acc_drafts`) is saved and edited freely, even unbalanced; posting writes a normal entry
through `posting.post` (source `manual`, the draft's id, event `post`, dated the draft's date) and
keeps the draft read-only with its `entry_id`. Posting is refused, with every reason in Arabic
(`problems` lists them before posting):

- fewer than two lines, a line both debit and credit, debits ≠ credits;
- a group or stopped account; **inventory** (use a stock adjustment, which moves the quantities too);
  a **cashier drawer's** account (its cash belongs to the open shift);
- **receivables without a customer** or **payables without a supplier** on the line; a party on an
  account that doesn't take one (a customer only on receivables, a supplier only on payables, an
  employee only on employee advances or salaries payable);
- a date in the future, in a closed month (the posting service), or before the opening entry in force.

Decision where the design was open: **the operational balances follow a manual entry**, in the same
transaction, so the sub-ledgers keep matching (D8's nightly check stays quiet): a receivables line
changes the customer's `balance` and records a `customer_adjustments` row (kind `adjustment`, note "قيد
يومية JE-…"); a payables line changes the supplier's `balance` with a `supplier_transactions` row
(`debit` when we owe more, `credit` when less; no safe, `reference_doc` = the entry number); a line on
a safe's or wallet's account moves it through `finance.services.payments` (`ref_type`
`acc_entry`; an overdraft is refused). No event is emitted, so nothing is posted twice.

## Reversing by hand (D1)

`POST /accounting/entries/{id}/reverse` writes the opposite entry (`event = 'reverse'`,
`reverses_id` = the original) through `posting.reverse`; asking again returns the first reversal
(`already: true`) and changes nothing more. Allowed for:

- a **manual entry** (`accounting:journal`): dated today unless a date is given; the operational
  balances it moved are moved back;
- the **opening entry** (`accounting:settings`): dated the opening's own date unless a date is given, so
  the ledger has no opening at all until a new one is posted from the then-current balances.

Refused for a year-end closing (use `/year-end/reverse`), for an entry posted by a document (cancel
the document: sale, expense, drawer row… so the document and its entry stay matched), and for a
reversal itself. The date can't be in the future, before the original, or in a closed month.

## Nightly reconciliation (D8)

The automation job `accounting_reconciliation` (`app/platform/automation_worker/runner.py`, in the
`nightly` group of `deploy/server/mizan-cron.sh`) runs `reports.reconciliation` in every workspace that
has accounting on and at least one entry. When the ledger and the operational balances differ, every
active user whose role holds `accounting:view` gets one notification (type `accounting_reconciliation`,
link `/accounting/reports?tab=reconciliation`, the differences in `data_json`), at most once in 20
hours. It changes nothing. One workspace failing doesn't stop the others.

## Screens (`system/erp/frontend/src/activities/general/modules/accounting/`)

Menus (manifest `screens`, placed after "finance" in every activity menu that has it) appear only
where the module is active and the role holds the screen's permission; the routes are guarded by the
module too (App.tsx), so a workspace without accounting sees nothing of it.

| Screen | Route | Permission | What |
|---|---|---|---|
| `screens/JournalPage.tsx` | `/accounting/journal` | view or journal | Posted entries with filters (date, source, account) and the entry detail (lines, source document link, reverses / reversed by, reverse); drafts and the manual entry form (balance shown as typed, party picker on receivables / payables / employee accounts, save, post) |
| `screens/AccountsPage.tsx` | `/accounting/accounts` | view (settings to edit) | The chart as a tree with today's balances; add a sub-account, rename, stop; the financial categories' accounts |
| `screens/ReportsPage.tsx` | `/accounting/reports?tab=` | view | Trial balance, income statement, balance sheet, general ledger (paged, running balance), party statement, reconciliation, VAT (`tab=vat`: per month or range); date range and branch; CSV and print |
| `screens/PeriodsPage.tsx` | `/accounting/periods` | close or settings | Months (closing one closes those before it, and says which; reopen with a reason), fiscal years (close, reverse the closing), the fiscal year's first month, the opening entry |
| `screens/MissingDaysPage.tsx` | `/accounting/missing-days` (no menu entry: from the line under the tabs) | view (settings to post) | The days missing from the books, by month, what each month would move every account by, and one button that posts them |
| `screens/OpeningPage.tsx` | `/accounting/opening` | settings | The opening wizard: start date, preview (lines, products skipped for having no cost), post. Every accounting screen shows a reminder while no opening entry is in force |

Export is in the browser (`lib.ts`): CSV with a byte-order mark so Excel reads the Arabic, and a
printable RTL page of the same table; nothing new on the server. The form's checks (`lineIssues`)
mirror the server's rules and are tested in `__tests__/lib.test.ts`; the server checks again.

## Reports (D8)

Every report reads `acc_accounts`, `acc_entries` and `acc_lines` only, takes a date range and an
optional branch (`warehouse_id` on the lines: a line with no branch, such as a customer receipt into a
safe, is left out of a branch report, so a branch trial balance or balance sheet need not balance
and says so with `balanced: false` / `difference`), and returns JSON with Arabic and English names.
Balances are debit minus credit; reports show them in the account's natural direction. The shapes are
typed in `system/erp/frontend/src/activities/general/modules/accounting/api.ts`.

- **Trial balance.** Per account (groups roll their children up, `level` for indentation): `opening`
  = debit − credit of entries before `from`; `debit` / `credit` in `from..to`; `closing` = opening +
  debit − credit, also split into `closing_debit` / `closing_credit`. Accounts with no lines at all
  are hidden unless `include_zero`. `totals` add the postable accounts; `balanced` is true when
  period debits = credits and the opening and closing sides agree.
- **Income statement** (period only; the year-end closing is left out unless `include_closing=true`).
  Sections are chosen by role and group, never by code: `revenue` = income accounts except sales returns
  and the "other income" group; `sales_returns` = role `sales_returns` (debit − credit); `net_sales` =
  revenue − returns; `cogs` = role `cogs`; `gross_profit` = net sales − cogs; `operating_expenses` =
  the group holding `salaries_expense` (so sub-accounts added there count); `operating_profit` = gross
  profit − operating expenses; `other_income` = the group holding `other_income`; `other_expenses` =
  every other expense (cash shortage, other expenses, custom); `net_profit` = operating profit + other
  income − other expenses. Lines list non-zero accounts.
- **Balance sheet** at `as_of` (default today; every entry up to it). Assets = debit − credit, liabilities
  and equity = credit − debit. Equity adds the profit not yet closed into retained earnings, computed
  from the income and expense accounts: `prior_years_profit` (before the fiscal year of `as_of`, which
  starts on `fiscal_year_start`) and `current_year_profit` (from that start to `as_of`). With the
  year-end entry posted both are zero for the closed year. `balanced` is `|assets − (liabilities +
  equity)| < 0.01`; otherwise `difference` is the gap.
- **General ledger** of an account (a group takes its sub-accounts): lines in date, entry-number order;
  `balance` runs from `opening_balance` (before `from`) in the account's natural direction; each line
  carries `entry_id`, `number`, `source_type` / `source_id` / `event`, `memo`, `party_*`, `warehouse_id`.
  Paged; `closing_balance` and the totals cover the whole range.
- **Party statement** for a customer, supplier or employee: the lines carrying that party. The balance
  is what the party owes us (debit − credit) for a customer or employee and what we owe them (credit −
  debit) for a supplier, the sign of `customers.balance` / `suppliers.balance`; `ledger_balance` is the
  whole ledger's, `difference` = operational − ledger and `matches` says whether they agree.
- **Reconciliation** (a check; it changes nothing): receivables vs Σ `customers.balance`, payables vs Σ
  `suppliers.balance`, each safe/bank and each wallet vs its money account, inventory vs Σ on-hand
  quantity × average cost (`products.avg_cost`, else `cost_price`; below zero too, and `below_zero` says how many products are; difference under 1.00 is rounding from before
  `cost_roundings`), with what left for a repair or a website order that has no invoice yet (`reports.goods_out`) and what rounding left
  since last night (`reports.rounding_left`),
  customer deposits vs the money still held with no bill,
  and up to 50 customers/suppliers whose own balance differs. Cashier drawers are not compared: a
  drawer's cash is the open shift's, which the ledger only learns from the opening entry. Employee
  advances are not compared. A workspace that never posted an
  opening entry will show differences until it does.

## Opening entry (D10)

`GET /accounting/opening/preview` shows it; `POST /accounting/opening` posts it as source `opening`,
event `opening` (`accounting:settings`). The start date goes to `acc_settings.start_date`.

Lines (each is the operational balance **less what the ledger already holds** for that account or party,
so on an empty ledger it is the balance itself and after documents were already posted it adds only the
missing part):

| Section | Debit | Credit | Party / branch |
|---|---|---|---|
| customers | receivables, customer balance > 0 | receivables, balance < 0 | customer |
| suppliers | payables, balance < 0 | payables, balance > 0 | supplier |
| employees | employee advances: what no approved month has taken back, not cancelled and not settled outside the payroll | | employee |
| salaries | | salaries payable: the net of every month approved and not paid yet | employee |
| safes, banks, wallets | its money account (created if needed) | | |
| drawers | each branch's drawer: the open shifts' initial amount + cash sales and deposits − returns, expenses, withdrawals, revenue delivery (wallet rows excluded, cancelled rows excluded), and what a closed shift left there if no later one opened on it; one nobody counted, what it should hold less what a later one opened on it with, until its count (`services/drawers.py`) | | branch |
| customer_deposits | | customer deposits: the money held with no bill yet | |
| goods_unpriced | | goods received whose price isn't known yet, at what they came in at | |
| inventory | inventory: Σ on-hand quantity × average cost per branch, less what it sold below zero, with what left for a repair or a website order not invoiced yet (a product with no cost is skipped and listed in `skipped_no_cost`) | | branch |
| equity | opening balance equity (role `opening_equity`) when credits exceed debits | the same when debits exceed credits | |

Rules: the date can't be in the future, must be on or before the first existing entry of the workspace
(opening entries themselves don't count), and its month must be open; only one opening entry may be in
force: a second POST is refused until the first is reversed through the normal reversal, then a new one
is built from the then-current balances (each round has its own source id, so the same call is
idempotent). A shop that opened its books before staff's balances were carried corrects it with a manual entry, for
what stood that day: Dr employee advances (the employee) / Cr opening balance equity for what they owed, and Dr opening
balance equity / Cr salaries payable (the employee) for an approved salary not paid yet.

## Missing days

While Accounting is off, what the shop records gets no entry. Nothing keeps a history of on and off: a record made after the
opening entry was posted, and that has no entry of its own, is missing (`services/gap.py`). So is what undid a record, when the undoing has
none. Every kind the ledger posts has its query there and its rule in `posting/later.py`, which hands the record to the listener that would
have posted it, with its own day. **A new posting rule needs both,** or what it misses while Accounting is off is never found.

- **A day is posted whole or not at all,** and only as it was shown: the totals come from the same code, not saved, and the token holds them.
- **A closed month keeps its days,** and a day that goes on from one of its records waits with it.
- **A record that can't be posted** (its account is stopped) leaves its day out, and the others go in.
- **Entered by hand:** a shop that wrote those days itself says so (`acc_days_by_hand`), and they are left out until it takes it back. What
  is recorded on them later shows up by itself.
- **The search reads every record since the opening entry,** so only the accounting pages ask for it, never the home or a sale.
- **What can't be given back:** a branch's stock reset meanwhile deletes its movements, and a salary month approved and reopened leaves no
  figures. «المطابقة» shows what remains.

## Year-end closing (D7)

Fiscal year `YYYY` starts on the first day of month `fiscal_year_start` of YYYY and ends a year less a day
later (the calendar year by default). `POST /accounting/year-end?year=YYYY` needs every month from the
year's start (or the first entry's month, if later) to its end to be closed, and the year to be over.
It posts one entry dated the last day (source `year_end`, event `close`; the only entry allowed into a
closed month): each income and expense account's balance for the year (per branch) is cleared and the
profit or loss goes to retained earnings (role `retained_earnings`), per branch. It is refused when the
year is already closed; `POST /accounting/year-end/reverse` reverses it. While a closing is in force the
months it covers can't be reopened (`/periods/{month}/reopen`) and `fiscal_year_start` can't change.
Reports take `include_closing=false` to show the closed year's profit.

Permissions (D11): `accounting:view`, `accounting:journal`, `accounting:close`,
`accounting:settings`; the accountant role holds all four, the manager holds view, the admin
everything. Periods (`/periods`, in finance) close and reopen with `accounting:close` or `finance`, by who reaches every branch.
