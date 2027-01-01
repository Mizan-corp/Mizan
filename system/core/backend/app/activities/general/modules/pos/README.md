# Point of Sale (POS)

إصدار الفواتير الفوري، دعم قارئ الباركود، الشاشات اللمسية، إدارة أدراج الكاشير والورديات.

## Module ID
`pos`

## Category
retail

## Dependencies
core, inventory, contacts (customer payments at the drawer), finance (safes and wallets).

## VAT (ADR-014 D6, step 6)
The point of sale shows the VAT the server will store (`system/erp/frontend/src/lib/vat.ts`, same rule
and the rates from `GET /settings/vat`): "منها ضريبة" when prices include VAT, the tax added to the
total to collect when they don't. The receipt (`/sales/{id}/receipt`, the sales module's) prints the stored amounts.

## Settings (POS-9)
Read by the server (`sales/services/checks.py`) and by the POS screen (`GET /pos/settings`, for whoever sells,
`usePosSettings` in the frontend's `pos/api.ts`, rules in `pos/lib.ts`):
- `require_active_shift` (default on): no POS sale without the user's open shift in the branch. The
  screen says so and offers to open one; with it off and no shift, only non-cash payments are
  offered (cash always needs the shift).
- `allow_price_override` (default off): with it on, `sales:override_price` holders may sell at another
  price than the product's; the screen then shows a price edit on each cart line (marked «سعر
  معدّل»), and no edit to anyone else.
- `auto_print_receipt` (default off): the screen opens the receipt (`/sales/{id}/receipt`) as soon as a
  sale is recorded, in a tab opened during the click or key press so the browser allows it.
- `fractional_units`: the units sold in fractions («متر، كجم…»). A product in one of them, or with a
  scale code, takes quantities like 2.335; any other is sold whole. Quantities are kept to three
  decimals everywhere, and the server refuses more rather than round them.
- A transfer and a cheque name the bank account they go into (`banks.ts`): the branch's or the company's, chosen when there is
  only one. Its name is on the payment's row in the shift's report, and never on the customer's paper.
- `enable_quick_numpad` (default on): shows or hides the numpad in the payment dialog.

## Without a connection
The till goes on selling when the server can't be reached (`lib/connection.ts`, `lib/offline.ts`,
`lib/saleSync.tsx` and `pos/offlineTill.ts` in `system/erp/frontend/src`).
- **What counts:** no answer, a timeout (12 s for a sale) or a gateway's 502-504 / 52x
  (`isUnreachable`). Any other answer is the server's, a refusal included, and nothing is saved.
- **What is kept on the device** (IndexedDB `mizan`): the branch's products with codes, prices and stock
  (`GET /pos/offline`, every 5 minutes and after each sale; no costs), and the last answers the screen
  needs (branches, shift, settings, VAT, customers, wallets, menu). Signing out drops them, and so does
  another user's sign-in; sales still to be sent are never dropped.
- **Sending:** the shell sends when the connection is back, when the app opens and after signing in.
  `local_id` makes a repeat harmless, per cashier; so a sale is only sent by the user who made it, and a
  colleague on the same device is told whose it is. A refused sale stays with the server's reason until
  someone sends it again or deletes it.
- **Prices:** each kept price is signed with its time (`pos/offline.py`). A sale made at it is taken at it
  for 7 days even if the price has changed; nothing else the till says about prices is trusted.
- **Stock and credit:** what the last sync says the server would refuse is refused at the counter. If the
  stock went elsewhere meanwhile, the sale is refused when sent, and says so.
- **Shifts:** a sale goes into the shift it was made in, even if that closed before the sale was sent: its
  cash was in the drawer when it was counted. The closed shift's expected cash and difference are worked out
  again (`recount.py`), the change goes to the ledger, and hr corrects what was decided about the cashier's pay.
  Whoever closed the shift and the supervisors are told, and its details say what arrived and what the
  difference was. A sale made after its shift was closed from another device goes into the cashier's open shift,
  or waits for one. A shift can be opened without a connection; closing or handing over one waits until this
  device's sales are sent.
- **A payment nobody took** (`never_taken.py`): undoing a customer's payment that was recorded in the drawer but never taken corrects the
  shortage of its closed shift today; the shift's own difference stays, and its details list each correction (`corrections`).
  What was deducted from the cashier for it is hr's to put right, and it says what that comes to before it is done.
- **The cashier's pay:** closing a shift, with a manager or not, or handing it over, touches nobody's pay. The difference stays on the shift;
  hr asks for the short ones ("shifts.short", `answers.py`), and whoever prepares the payroll decides (hr's README). Cash a closing put in
  somebody's name and the owner made a shortage since (finance's `safes.held_shortages`) counts in it, with whose name it was in.
- **Nobody counted it:** the nightly job closes a shift open for over 24 hours with its expected cash only: no
  counted figure, no difference, nothing in the ledger. The shift says so until a manager enters the count
  (`uncounted.py`). Its cash is in no total meanwhile, though the books still have it as cash: the home, the finance page
  and the overview say how much it is and open the count (`GET /shifts/uncounted`).
- **A refused sale taken off the device** (`let_go.py`, `POST /pos/offline/let-go`): deleted with a reason, or put back in
  the cart. The server never had it, so it writes what the device says of it in the audit trail, on its shift, and no figure
  counts it. It is deleted only once that is written.
- **Closing from another device:** each sync marks the user's open shift (`till_seen_at`). When its till hasn't
  been heard from for 10 minutes, or its cashier's access is stopped, the closing and hand-over dialogs say since
  when, on any other device: it may hold sales not sent yet. It doesn't stop the closing.
- **Time:** an invoice gets its number when it is sent and keeps the time it was sold: the till's clock,
  corrected by the server's at the last sync. The server takes it when it can be true, up to 7 days back
  (`sales/services/sold_at.py`); otherwise the invoice is dated when it arrived. Its notes say the till's
  time either way. A shift opened without a connection starts when it was opened, by the same rule.
- **A cashier whose access was stopped** can't sign in to send theirs: whoever approves at the counter sends them
  from the same device (`pos/stopped_till.py`, `sold_by` in `POST /sales`). They stay the cashier's, in the
  shift they were sold in; `sales.sent_by` is who sent them. Nobody sends for a colleague who can sign in.
  Those made after their shift was closed elsewhere go into a new shift the manager opens in their name
  (`shifts.opened_by`, and `shift.open_for` in the audit log).
- **Reopening the app** without a connection needs the service worker: a production build over HTTPS (or
  localhost).

## Shifts
- One open shift per cashier and branch: an advisory lock keyed with `hashtext()` in SQL serialises
  concurrent opens, and the partial unique index `uq_shifts_open_cashier_warehouse` refuses a second
  one. Opening checks the branch (exists, active, `verify_warehouse_access`) and the supervisor.
- Drawer rows by hand are only `deposit`, `expense` or `withdrawal`, paid `cash` or by `wallet`; the
  wallet, category and customer named are found in the workspace. A deposit or a withdrawal is the shop's
  own money, never profit; a deposit sent with `income` (or an income category) is other income, on the
  category «إيرادات أخرى», made at its first use. Sale and return rows come only from
  their documents, revenue delivery only from its route.
- Revenue delivery (drawer → safe) goes through the finance safes service (row lock, numbered `DEP-`
  document per workspace), into an active safe, never more than the drawer's expected cash, from the
  user's own shift (managers and `supervise`: a shift of a branch they reach), with a manager's
  password.
- A customer paying at the drawer lowers their balance without clamping at zero.
- **`shifts:own`** opens and closes one's own shift, lists one's own shifts and prints their reports, and nothing
  else: rows by hand, delivery to a safe and handing over need `shifts`. The standard receptionist holds it, so that
  whoever takes money at a desk has a shift for it. Roles a shop made or changed aren't touched:
  `migrate.py:tell_changed_roles` tells its owner once which of them take money without it.
- A row with `held_payment_id` is money taken before there is a bill, or given back (`sales/services/held.py`). It
  is cancelled by correcting that payment, never from here.

## The shift summary (POS-6)
`GET /shifts/{id}/summary` counts the shift's sales by their payment lines (`sale_payments`): a split
payment counts each part under its own method and wallet (it used to count the whole sale under the
first method); sales recorded before payment lines existed count whole under their payment method.
Money held from before the bill (method `held`) is in the breakdown but never in `sales_total` or `wallet_total`: it
came in when it was taken, on lines of its own (`held_taken_total`, `held_back_total`, `held_breakdown` by method,
`held_lines` with each payment and its reason).
`wallet_total` is what came in other than cash or on credit. `rounding_total` is the piastres let go, a part
of `discounts_total`.

## The shifts screen (POS-8)
`system/erp/frontend/src/activities/general/modules/pos/screens/ShiftsPage.tsx`: the open shift's summary
(expected cash before closing), drawer rows by hand with the expense category
(`/financial-categories`, type `expense`) and cash or wallet, cancelling a row, revenue delivery to a
safe with a manager's password, handing the drawer to a colleague, closing alone or with a manager
(who receives what isn't left for the next shift), the report, and the branch's history (paged,
with each shift's summary for its cashier and supervisors).
- A colleague's open shift is closed by who supervises shifts, from the shift's own dialog or straight from
  stopping their access on the users screen: always `close-with-manager`, with that manager's password.
- `GET /shifts/{id}/people` (the shift's cashier, managers and `supervise` holders, in reach):
  `approvers` (who can approve at the counter, `can_approve`) and `receivers` (who can take the drawer
  over: the rules of `transfer`, without an open shift in the branch).
- `DELETE /shifts/transactions/{id}` cancels a row entered by hand: those who approve at the counter
  (`supervise`, or the manager flag with `shifts`; it used to be the manager flag alone), in a branch
  they reach; audited (`cancel_drawer_tx`). A row of a closed month isn't cancelled: the answer names the
  opposite row to enter today. A row that took a customer's receipt is undone through
  contacts (`reverse_drawer_receipt`): the customer and the invoice the receipt paid owe the amount
  again (`sales.paid_amount` goes down), and the ledger entry is reversed, so the three agree. A row that gave a
  payment back after its own shift was closed (`give_from_drawer`) isn't cancelled: he pays again.

## Manager approvals (POS-4)
Closing with a manager (`/shifts/{id}/close-with-manager`) and revenue delivery take a manager's id
and password (`verify_approver` in `service.py`):
- **Who approves**: an active user of the workspace whose acting role holds `supervise` (managers by
  default), or who is flagged a manager (`users.is_manager`) and holds `shifts`. A manager may approve
  their own request (a one-person shop); the approval is in the audit log (`close_with_manager`,
  `revenue_delivery`).
- **Guessing is stopped**: 10 approval requests per user every 5 minutes; 5 wrong passwords by one
  user lock that user's approvals for 15 minutes (429); colleagues are not locked out. Counted in Redis when
  `REDIS_URL` is set, otherwise per process.

## Closing and handing over (POS-5)
- `next_day_drawer` (what stays for the next shift) is between 0 and the counted closing balance;
  closing with a manager deposits the rest.
- What was counted and isn't left (`rest.py`): the closing asks where it went, and never waits for an answer. A safe or a
  person's name puts it there; `deposit_received_by` stays the manager who approved with a password.
- `/shifts/{id}/transfer` hands the drawer only to an active user of the workspace, not the shift's
  own cashier, whose role holds `shifts` and who works in the shift's branch (assigned, or a manager /
  `supervise` holder), with no open shift there. The closed shift, the new one and the `HND-` handover
  document name people (no ids in notes); the document is made by whoever handed over, and audited.

## Reading drawers (POS-10)
`/shifts/current`, `/shifts/last-drawer`, `/shifts/{id}/summary` and `/shifts/{id}/transactions`
need `shifts`, `shifts:own` or `pos`; a shift of someone else only for managers and `supervise` holders, always
within the branches the user reaches. Errors are in Arabic.

## Two tills, one logic

`hooks/useTill.ts` (in the module's screens folder) is everything the till does: the cart, scanning and the keys, holding,
paying, selling without a connection, and a cart that survives a reload. Two looks use it, and share the open cart:

- `/pos` is `PosPage.tsx`, the till every shop has.
- `/pos/new` is `screens/TillPage.tsx`: the sale as an invoice with the payment beside it. Nothing links to it yet.

`components/PaymentPanel.tsx` takes the money for any bill, not only the till's: its caller passes the bill, makes the sale in
`save`, and says what follows. An amount is never filled in, and what was chosen is given back when it opens again.
With `held` it takes money before there is a bill (a table's share): cash, wallet or bank, to the piastre, and never on account.
