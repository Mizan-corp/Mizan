# Contacts & Partners (`contacts`)

Customers and suppliers, what they owe, and their statements. A core module of the `general`
activity. Suppliers' routes, payments and ledgers are served by the purchases module
(`/suppliers`); this module owns the customer side.

Permission: `customers` (declared here). Writing off debt, stopping and deleting customers and
reversing receipts need more (below).

## Customer routes

| Route | Who | What |
|---|---|---|
| `GET /customers` `?search&include_inactive&ids&limit&offset` | signed in | Customers by name (a bare list, 200 at once: the POS and every picker use it). `search`: every word of it somewhere in the name, or the number; `ids`: these only |
| `GET /customers/known` `?phone&name` | `customers` | Who the shop has already, asked before one is added at the till: by the number, however either was written, or by the name with no number; stopped ones too. Says how the number is kept, or why nobody could call it |
| `GET /customers/summary` `?search&include_inactive` | `customers` | The list's totals over the whole filter: count, debtors, total due, over the credit limit |
| `POST /customers`, `PUT /customers/{id}` | `customers` | Create; change only the fields sent (the name can't be emptied; the balance never changes here) |
| `GET /customers/{id}/account` | `customers` or `finance` | Totals of the statement: invoiced on credit, returned, paid, adjusted, balance due |
| `GET /customers/{id}/ledger` `?page&page_size&newest_first` | `customers` or `finance` | The statement: `{items, total, page, page_size, pages}` |
| `GET /customers/{id}/open-invoices` | `customers` | His credit invoices with something still owed on them, oldest first |
| `POST /customers/{id}/payments` | `customers` | A receipt: into a safe or wallet, or (cash, none chosen) the cashier's own open drawer in `warehouse_id`, the branch he works in: never one he has open in another, and with none open there it is refused. The answer says what it `settled` and what is `left` as his credit |
| `POST /customers/payments/{id}/reverse` `{reason, safe_id, shift_id, never_taken}` | `finance`; in an open drawer, who approves at the counter | Undo a receipt; one whose shift was closed says where the money left from, or that nobody took it |
| `GET /customers/payments/{id}/never-taken` | `finance` | What undoing one nobody took changes, or why it can't be (below) |
| `GET /customers/payments/give-back-from` | `finance` | The safes and open drawers it may leave from |
| `PUT /customers/{id}/balance` `{balance, note}` | `finance` or the manager flag, and every branch: a customer is the whole company's | Opening balance or correction, recorded as an adjustment |
| `POST /customers/{id}/deactivate`, `/activate`, `DELETE /customers/{id}` | as the balance | Stop or bring back; delete only without any transaction |

## Rules

- **The statement** is one query over credit invoices, returns, receipts (and their reversals) and
  adjustments, in date order, with the balance after each line computed over the whole
  statement (a page shows the right running balance). An invoice counts what it put on the
  customer's account: its credit payment lines (the net after the invoice discount); a return what
  it took off. `/account` sums the same lines, so the two always agree. A cancelled sale is left
  out (its cancellation took its credit back). Unknown customer: 404. Each invoice says what is still
  owed on it, each payment what it settled.
- **Payments settle invoices** (`settlements.py`, table `customer_settlements`): a payment settles the
  invoice the cashier chose, else his oldest debts first, partly if need be; an opening balance is a
  debt like an invoice, by its date (the statement calls it «رصيد قديم قبل ميزان»). Lowering a balance by hand settles the same way. What is left is
  his credit, which his next credit sale uses, so credit never waits beside an unpaid invoice, and the
  invoices (with what is left of amounts put on the account by hand) add up to `customers.balance`.
  Voiding a payment gives back exactly what it settled; returning or cancelling an invoice lets go of what
  it no longer needs, which goes to the next oldest debt. Rows are only added, a negative one undoes.
  It runs on the events of sales, receipts, the drawer and the journal (`listeners.py`), in their
  transaction, holding the customer's row. The ledger is per customer, so it doesn't change.
- **What is owed on a credit invoice** is `net_total - returns_total - paid_amount`: `paid_amount` is what
  was paid on it, at the sale or since, less what a return gave back.
- **A receipt against an invoice** needs a confirmed credit sale of that customer (not cancelled,
  not a return) with at least the amount still due; the sale is locked while it is checked.
- **Receipts are idempotent**: an `Idempotency-Key` header or a `client_id` in the body; a retry
  returns the first receipt.
- **Reversing a receipt** (`service.reverse_payment`): the money goes back out of the safe or
  wallet (refused if it isn't there), the customer owes the amount again, and so do the
  invoices it settled, the ledger entry is reversed (`customer_payment.reversed`), and a negative receipt
  pointing to the original (`reverses_id`, unique) records it. A receipt into a cashier's drawer is
  undone with its drawer movement, from the statement or the shift screen (`pos.service.cancel_movement`, which
  calls `service.reverse_drawer_receipt`), while the shift is open: the same negative receipt pointing to the original, the
  customer's balance and what is due on the invoices it settled go back up, and the
  ledger entry is reversed by the drawer's cancel. A receipt is reversed once, by either path
  (the other is a 409).
- **After that shift is closed** its drawer was counted with the money in it, so its figures stay. The money is given
  back today, by who has `finance`: `safe_id`, or `shift_id` for an open drawer of a branch they work in
  (`GET /customers/payments/give-back-from` lists both, with what each holds). Less in there than the payment is refused,
  unless the shop turned `strict_safe_balance` off. The ledger gets an entry of its own, not a reversing one. One paid by wallet goes
  back out of its wallet. 
- **A payment nobody took** (`never_taken`, `pos/never_taken.py`), found out after its shift was closed: the money was
  missing at the count, so the closing wrote a shortage, and it may have been deducted from the cashier. No money moves; today the customer owes it again, the
  shortage goes down by it (more than the shortage is a surplus, said before it is confirmed), and what was deducted from the
  cashier for it comes off a month still open, or goes back in the first salary not approved yet or, once he left, as a draft expense in his name
  (hr's README). The closed shift keeps its figures, an approved salary and a closed month aren't touched. Refused, with the way out: a
  shift with no shortage, one nobody counted, the shift's own cashier unless he is the owner, and whoever doesn't work in its branch.
- **Write-offs**: setting a balance records the difference (`customer_adjustments`, ADR-014 D4),
  posted to the ledger; lowering it writes off debt, so a cashier holding only `customers` can't.
- Amounts: receipts up to 12 digits, balances and limits up to 14, 2 decimals; `method` is one of
  `cash`, `bank`, `cheque`, `card`, `wallet`.

## Files

`routes/parties.py` (the API), `service.py` (receipts, reversal, adjustments, statement),
`models/party.py` (`customers`, `suppliers`), `models/customer_payment.py` (`customer_payments`,
`customer_adjustments`, `customer_settlements`), `settlements.py`, `listeners.py`, `schemas.py`,
`migrate.py` (v196: what was paid before v195 settles too; run again, it changes nothing). Migration `v99_ready_finance_contacts` added
`customer_payments.reverses_id`.

## Screen

`/customers` (`system/erp/frontend/src/activities/general/modules/contacts/screens/CustomersPage.tsx`): paged list with server
totals, create and edit, balance adjustment, stop, delete, receipts, and the statement with its
running balance and the reversal of receipts.

## Settings

- `default_credit_limit` (default 0: none): the credit limit a new customer gets when the request
  doesn't name one (`POST /customers` without `credit_limit`, and `/ext/v1/customers`);
  `credit_limit: null` sent on purpose means no limit. Over its limit a customer can't buy on
  credit (sales). The customers screen leaves the field out when it's empty on a new customer.

## Search

`GET /customers?search=` matches `name` or `phone` anywhere (`ILIKE '%…%'`). Migration
`v102_b_platform` adds trigram indexes (`ix_customers_name_trgm`, `ix_customers_phone_trgm`, GIN,
`pg_trgm`) where the server offers the extension, which serve that search; where it doesn't (an
on-site PostgreSQL without contrib), a btree on `(tenant_id, lower(name))` (`ix_customers_name_lower`),
which helps ordering and prefix searches only.

## Dependencies
core. Tests: `system/erp/backend/tests/test_money_flows_finance.py`, `test_ready_contacts.py`,
`test_payments_settle_invoices.py`, `test_b_platform.py`; `e2e/api/test_parties.py`.
