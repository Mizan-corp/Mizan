# Finance & Treasury (`finance`)

The money that isn't a sale: safes and bank accounts, payment wallets, expenses and their
approval, the daily cash book, and month-end closing. A core module of the `general` activity:
always on. Where money moves it posts to the ledger through events when the accounting module is
on (ADR-014; the posting rules are in `accounting/posting/finance.py`).

Permission: `finance` (declared here). Reports read with `finance` or `reports`.

## What it does

| Area | Routes | Who |
|---|---|---|
| Safes (a bank account is a safe of type `bank`) | `GET /safes` (balances only for `finance`/`reports`; `include_inactive`; `branch` puts its own first), `POST /safes`, `PUT /safes/{id}` (only the fields sent), `DELETE /safes/{id}` (stops an empty safe), `POST /safes/{id}/activate`, `GET /safes/{id}/history` | list: signed in; the rest: `finance` |
| Movements by hand | `POST /safes/{id}/deposit` (the shop's own money, or other income with `income`; names no shift), `POST /safes/{id}/withdraw` (the shop's own money; an expense is entered as one), `POST /safes/transfer` (wallet → safe) | `finance`; withdraw: `finance` and the manager flag |
| Cash with a person | who holds the shop's cash by name is a safe of type `person`, one for each (`holder_id`): `GET /safes?people=true`, `POST /safes/{id}/move` (to a safe, or to another person). `services/safes.py`: `hold` (a closing's cash, called by pos), `settle_held` (they say they never received it: to a safe, back to the drawer, or a shortage of that shift), `held_settled` and `held_shortages` (what those were, by shift) | `finance` |
| Wallets | `GET /wallets` (`branch` as in safes), `POST /wallets`, `PUT /wallets/{id}`, `DELETE /wallets/{id}` (stops an empty wallet), `POST /wallets/{id}/activate`, `POST /wallets/{id}/reset-balance`, `GET /wallets/{id}/history` | list: signed in; the rest: `finance` |
| Expenses | `GET /expenses` (paged: `page`, `page_size` ≤ 200; filters `status`, `search`, `expense_id`, dates, branch, vendor, category, `recurring`; `within_balance` in the answer: a safe pays no more than it holds), `POST /expenses` (dated today in the workspace's time zone when no date is given), `PUT /expenses/{id}`, `POST /expenses/{id}/approve` `{approved}` (approve: the money leaves its safe or wallet; or reject), `POST /expenses/{id}/cancel` (it comes back), `DELETE /expenses/{id}` (drafts and rejected only), `GET /expenses/summary` | `finance` (summary: `finance` or `reports`) |
| Vendors and categories | `/expense-vendors`, `/financial-categories` (type `income` or `expense`; a used category is stopped, not deleted) | `finance` (categories list: signed in; changing, stopping or deleting one: a general manager, `finance` and `admin`) |
| Reports | `GET /reports/ledger` (sale lines, returns and drawer movements of a range, paged; totals over the whole range), `GET /wallets/summary` (confirmed invoices per payment method), `GET /financial-ledger` (drawer movements by category) | `finance` or `reports` (`financial-ledger`: `finance`) |
| Periods | `GET /periods`, `POST /periods/{month}/close`, `POST /periods/{month}/reopen` `{reason}` | read: `finance` or an accounting permission; close and reopen: `accounting:close` or `finance`, by who reaches every branch |
| Users' access | `GET/PUT /permissions/{user_id}` | `users` |

## Rules

- **An expense's life**: a draft is approved (paid) or rejected; nothing else is decided. Approved
  is final (cancelling puts the money back and keeps it as cancelled; an expense of a closed month
  isn't cancelled, money that came back is income of today); a draft of a closed month is approved only
  as of today (`date_today`; its own date stays in the notes, and a recurring one goes on from it);
  rejected is closed too (not
  approved later, which would pay what was refused; enter it again as a new draft). After a
  decision only the notes and the recurrence change. A draft or a rejected expense can be deleted.
- **Owed to someone who left** (`expenses.correction_id`, `owed_to`): a cashier charged for a shortage that wasn't one, and who
  has no next salary, is owed it by a draft Mizan writes itself (`expenses.owe`, from hr's `services/shortages.py`). One for each correction;
  only its notes change. Approving it, when he is handed the money, takes it out of the safe and puts it on cash shortage,
  which the correction credited, so the profit ends as if the payment had never been entered. Cancelling it after that writes a new draft: it is still his.
  Every screen that would drop it says whose it is first.
- **A safe's balance** (`strict_safe_balance`, the module's setting, on by default): approving an
  expense larger than its safe's balance is refused (400), and a stopped safe pays nothing. A
  workspace that switches the setting off may take a safe below zero with an expense (only with an
  expense: withdrawals, supplier payments, salaries and advances never overdraw). Wallets never go
  below zero.
- **Recurring expenses** (`services/recurring.py`): an expense marked recurring (weekly, monthly
  by default, or yearly, optionally until an end date) gets its next occurrence every night when
  its date comes (`recurring_expenses` in the automation runner, nightly group of
  `deploy/server/mizan-cron.sh`): a new draft with the same vendor, category, branch, amount, VAT,
  description and source, dated that day, waiting for approval (no money moves by itself). Each
  occurrence is used once (`recurred_at`, under a row lock); the draft carries the series on
  (`recurred_from` points back). The series continues whatever an occurrence's status; it stops at
  its end date, when recurrence is switched off (allowed after a decision too), or when the latest
  draft is deleted. A run catches up missed occurrences. Months add like PostgreSQL's intervals
  (the 31st is followed by the last day of a shorter month, and stays there).
- **Categories**: one that an expense or a drawer movement carries is stopped, never deleted (the
  drawer movements' key would clear their category); an unused one is deleted. Whoever holds `finance` chooses one and
  adds one, of expenses or of income; only a general manager changes, stops or deletes one, in a shop of one branch too.

- **Balances change only through movements**, under a row lock, each logged with the document it
  belongs to (`services/safes.py`, `services/wallets.py`, `services/payments.py`). A safe or wallet
  holding money can't be stopped; a stopped one takes no movement.
- **A safe, a bank account or a wallet belongs to a branch, or to the whole company** (`warehouse_id`, empty: the company's, as
  every one is until somebody says; `services/accounts.py`). `offered` is the list every form asks for, and `must_reach` the
  check of what came back: whoever works in some branches uses theirs and the company's, and is refused another's (403,
  `account_elsewhere`), with `finance` too. `must_run` is the one for money going out, opening an account, changing it and its
  history: a branch's people put money into the company's and do none of that (`theirs` on each row says which). Until an account
  has a branch, who has no `finance` uses them all as before. Money that goes back where it came from isn't asked about, nor is a sale made
  offline, which happened already. The balances of the company's are hidden from who is limited to branches and holds `finance`, and once one account has a
  branch, from everyone limited. A till and a drawer offer only their branch's and the company's. The books don't change: an account's branch is
  who may use it, and each movement keeps the branch of its document. A person's (type `person`) has none.
- **Money never goes into no account.** Cash alone may name none: it has the drawer. A transfer, a card, a cheque or a wallet that names
  none is refused (`check`, 400 `account_missing`), whoever takes it. A transfer or a cheque from a page that didn't ask goes into the only
  bank account its branch can use, if there is exactly one (`into`). A sale a till made offline is recorded all the same, its payment
  with no account. On a screen, a way with no account to go into waits, and who has `finance` adds one there by its name
  (`components/AddAccount.tsx`).
- **A new workspace gets a main safe** (`ensure_default_safe`, called by
  `platform/tenancy/service.create_workspace` and the on-site setup), so expenses can be approved
  and receipts taken from the first day. Demo data brings its own.
- **Idempotent money writes** (`app/framework/idempotency.py`): deposit, withdraw, wallet → safe and
  wallet reset accept an `Idempotency-Key` header or a `client_id` in the body; a retry returns
  the first answer, the same key with another request is a 422. The screens send a `client_id`
  per attempt. Two requests with one key at once: the second waits for the first (the unique
  index) and gets its answer, with one movement (`tests/test_d_fixes.py`). Keys older than 7 days
  are deleted every night (job `idempotency_cleanup`, nightly group of `deploy/server/mizan-cron.sh`).
- **Branches**: reads that cover branches (`/reports/ledger`, `/wallets/summary`, `/expenses`,
  `/expenses/summary`, `/financial-ledger`) check `verify_warehouse_access` for the branch asked
  for; without one, who doesn't reach every branch sees only their own (`permissions/branches.py`). An expense of no branch is the
  company's: recorded, approved and cancelled by who runs it (`runs_company`).
- **Periods** (`services/periods.py`): every month from the first one the books know to the
  current month in the workspace's time zone (`app/platform/tenancy/clock.py`, Africa/Cairo; the
  same month `require_open_period` checks before a money write). With accounting on, the books start at the first journal entry
  (the same months as `/accounting/periods`); without it, at the first sale, expense, safe,
  wallet or drawer movement or customer receipt. Closing a month closes every earlier one with it, never the current one, and nothing is dated
  in or before a closed month, not even in a month that was never listed (nothing moved in it): `periods.closed_through`;
  reopening goes from the latest closed month back, with a reason, logged; a month of a fiscal
  year with a closing entry in force doesn't reopen.
- **Days are the workspace's days**: date filters run from the first day's midnight to the
  midnight after the last day, in Africa/Cairo. Dates and ids are typed query parameters (bad
  input is a 422, unknown ids a 404 with an Arabic message).
- **Amounts** are `Decimal` with at most 14 digits and 2 decimals.

## Files

| File | What |
|---|---|
| `routes/safes.py`, `routes/wallets.py`, `routes/expenses.py`, `routes/finance.py`, `routes/ledger.py`, `routes/periods.py` | The API above |
| `services/safes.py`, `services/wallets.py`, `services/payments.py`, `services/expenses.py` | Money movements (callers commit) |
| `services/categories.py` | The category of income nobody named one for, and those a module declares by a fixed key (`of_module`) |
| `services/ledger.py` | The daily ledger and `day_bounds` |
| `services/periods.py` | The months and their close/reopen rules |
| `services/accounts.py` | The safes and wallets a person may choose, and the checks of the one they named |
| `services/access.py` | Permissions and branch scoping of the reads |
| `models/` | `safes`, `safe_transactions`, `safe_deposits`, `payment_wallets`, `wallet_transactions`, `expenses`, `expense_vendors`, `financial_categories`, `accounting_periods` |

## Screen

`/finance` (`system/erp/frontend/src/activities/general/modules/finance/FinancePage.tsx`): the cash
book; safes and wallets (create, edit, stop, deposit, withdraw, transfer, history, a wallet's reset
with a confirmation and a client id; `components/TreasuryWorkspace.tsx`); expenses
(`components/ExpensesWorkspace.tsx`: paged and filtered, create and edit a draft, approve, reject
with a reason, cancel, delete, the recurrence; after a decision only the notes and recurrence);
categories and expense vendors (`components/CategoriesVendorsWorkspace.tsx`: create, edit, stop or
delete); and periods (`components/PeriodsWorkspace.tsx`). Amounts show the workspace's currency
(`system/erp/frontend/src/lib/currency.ts`). The rules the screens mirror are in `lib.ts` (tested).

## Not yet

- The manifest still lists the customers (`/customers`) and suppliers (`/suppliers`) screens, which
  belong to contacts and purchases: their screen ids are kept because saved role layouts name them.

## Dependencies
core. Tests: `system/erp/backend/tests/test_money_flows_finance.py`, `test_ready_finance.py`, `test_b_platform.py`, `test_c_finance.py`;
`e2e/api/test_expenses.py`, `test_finance.py`, `test_periods.py`, `test_shifts_safes.py`.

## Expense VAT (ADR-014 D6, step 6)
`expenses.tax_amount` is the input VAT included in `amount`, typed from the supplier's tax invoice
(optional, default 0). It is refused in a workspace that isn't VAT-registered and must be less than
the amount (`services/expenses.check_tax`, on create and update). The ledger posts the category's
account with `amount − tax_amount` and VAT input with the tax; the money leaving is `amount`.
