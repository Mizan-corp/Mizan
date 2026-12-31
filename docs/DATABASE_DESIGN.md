# Mizan ERP — Database Design & Multi-Tenancy

## 1. Multi-Tenancy Architecture
Mizan enforces a hybrid, multi-layered isolation model to ensure that no tenant can ever read or mutate another tenant's records:

1. **Application-Layer Scoping** (`app/platform/tenancy/context.py`):
   - All tenant-owned models inherit `TenantScoped` (`tenant_id` UUID, references `tenants`, not null, indexed).
   - A `before_flush` hook stamps the bound workspace's `tenant_id` on new rows (and refuses a row carrying another one).
   - Every ORM select, update and delete gets `tenant_id = <bound workspace>` added (`with_loader_criteria`). Every shape of query, one workspace after the other: `tests/test_tenant_filter_shapes.py`.

2. **Database-Layer Row-Level Security (RLS):**
   - RLS is enabled and forced on every workspace table: `USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')`.
   - `bind_tenant` sets `app.tenant_id` for the transaction, and every later transaction of the session sets it again (`after_begin`).
   - While a workspace is bound, transactions run as the **`mizan_app`** role (`SET LOCAL ROLE`), which can't bypass RLS: the login role may (Neon's owner, a local superuser), so raw SQL is isolated too (#112). Request code never runs DDL or writes platform rows while bound.
   - Work that spans workspaces (the scheduler, cross-workspace lookups such as an installation token or a theme's font) turns `app.bypass` on for that transaction only, and off again before binding a workspace.

## 2. Core Entity Relationship Overview

```
[Tenants] 1 ─── N [HealthcareOrganizations]
                       │ 1
                       ├─── N [Facilities / Hospitals]
                       │         │ 1
                       │         ├─── N [Buildings] ─── N [Floors] ─── N [Rooms/Beds]
                       │         └─── N [Departments] ─── N [Units] ─── N [ServiceLocations]
                       │
                       └─── N [Patients (Master Patient Index)]
                                 │ 1
                                 ├─── N [Appointments]
                                 ├─── N [Clinical Encounters (EMR)]
                                 ├─── N [Lab Orders]
                                 ├─── N [Prescriptions]
                                 └─── N [Inpatient Admissions]
```

In the clinic module, `clinic_appointments`, `clinic_encounters`, `clinic_prescriptions` and
`clinic_lab_orders` have a nullable `doctor_user_id` (→ `users`, `ON DELETE SET NULL`) next to the
free-text `doctor_name`: the clinician the record belongs to (v79; v79b linked existing records
whose `doctor_name` is exactly one active user's name, and put that user on the patient's care
team).

Since v85 (#36) `clinic_appointments` also has `department_id` (→ `clinic_departments`) and
`room_id` (→ `clinic_rooms`), both nullable with `ON DELETE SET NULL`; `department` keeps the
department's name. New bookings store `time_slot` as `HH:MM` (24h); older rows keep their free text
("10:30 AM"), which the booking rules still read. No two non-cancelled appointments overlap for the
same doctor or the same room on a date (checked by the API: each lasts its doctor's roster slot).

`clinic_encounters.blood_glucose` (v87, #42): blood glucose in mg/dL, nullable (not every visit
measures it), next to the other vitals; `GET /clinic/patients/{id}/vitals-history` charts them.

Besides the ERP's own records, every workspace has (all tenant-scoped, with RLS):

| Table | What it holds |
|---|---|
| `community_modules` | Developers' modules installed in the workspace (ADR-007): manifest, entities, approved scopes, the hash of the installation token, the webhook secret; key `(tenant_id, module_id)` |
| `ext_records` | Records of every community module's entities, as JSONB validated against the entity |
| `community_webhook_deliveries` | Webhooks to modules' servers: payload, status, attempts, next attempt, last error |
| `workspace_themes` | Theme packages installed in the workspace (ADR-010), with their font files; the chosen theme is `tenants.palette["name"]` |
| `workspace_files` | Every uploaded file, its size and original filename (`name`, migration v114) (#114); private files (kinds `clinic_signature`, `clinic_image`) have a `private:…` key in `url` (PRIVATE_UPLOAD_DIR, never served by URL) |
| `site_media` | An uploaded site photo's size as drawn (EXIF orientation applied), its focal point and its widths in AVIF and WebP (`widths`: `[{w, h, type, url, size}]`; PLAN M1-08a, v172). One row per `workspace_files` row of kind `site_image`, `product_image` or `logo` (`platform/site/photos.py`); each width is a `workspace_files` row of kind `<kind>_width` owned by the original's id, and `files.remove` deletes it with the original |
| `site_media_refs` | Which uploaded files a page's draft or published tree, or the site settings, names (v172). Written by a trigger on `site_pages` and `site_settings` at every save, whoever writes; the media library reads it before deleting a file |
| `clinic_care_team` | A patient's care team (#113): `patient_id` → `clinic_patients`, `user_id` → `users`, `role` (`attending`, `consultant`, `nurse`, `other`), `added_by`, `created_at`, `ended_at` (members are ended, not deleted); one active membership per (patient, user) |
| `clinic_access_grants` | Break-glass grants (#113): patient, user, `reason`, `starts_at`, `expires_at` (60 minutes), `revoked_at`, `reviewed_by`/`reviewed_at`/`review_note` |
| `clinic_access_log` | One row per read of clinical data (#113): `user_id`, `user_name`, `patient_id` (`NULL` for a list), `resource` (`patient`, `encounters`, `prescriptions`, `lab_orders`, `referrals`, `referral`, …), `how` (`all`, `setting`, `team`, `break_glass`, `queue`, `referral`), `rows`; no foreign key to the patient, so it outlives the record |
| `clinic_departments` | Department master (#36, v85): `code` (unique per workspace), `name`, `specialty_code`, `active`; a clinic with none gets the usual departments on its first read |
| `clinic_rooms` | Examination rooms (#36): `name`, `department_id` (→ `clinic_departments`, nullable: shared), `active` |
| `clinic_doctor_schedules` | Doctors' weekly rosters (#36): `doctor_user_id` → `users`, `department_id`, `room_id`, `weekday` (0 = Monday … 6 = Sunday), `start_time`/`end_time` (`HH:MM`), `slot_minutes`, `active`; rows of the same doctor or room don't overlap |
| `clinic_referrals` | Referrals (#45, v86): `referral_ref`, `patient_id`, `from_doctor_user_id`/`from_doctor_name`, `to_department_id` → `clinic_departments`, `to_doctor_user_id` (nullable: any doctor on the department's roster), `priority` (`routine`, `urgent`, `emergency`), `reason`, `triage_notes`, `status` (`pending`, `accepted`, `declined`, `completed`), `encounter_id`, `responded_by`/`responded_at`/`response_note`; accepting puts the receiving doctor on the care team |
| `clinic_consent_forms` | Signed consents (#43, v88): `consent_ref`, `patient_id`, `encounter_id`, `kind` (`procedure`, `surgery`, `data_sharing`, `other`), `title`, `body`, `signer_name`, `signer_relation` (`self`, `guardian`, `parent`, `spouse`, `other`), `signature_path` (the PNG's key in the private file store, never a URL or base64), `signed_at`, `witness_user_id`/`witness_name` (the clinician), `revoked_at`/`revoked_by`/`revoke_reason` (withdrawn, never deleted) |
| `clinic_images` | Medical images (#44, v89): `patient_id`, `encounter_id`, `modality` (`XR`, `US`, `CT`, `MRI`, `other`), `file_path` (the key in the private file store), `content_type` (`image/jpeg`, `image/png`, `image/webp`, `application/dicom`, read from the bytes), `size`, `original_name`, `notes`, `uploaded_by`/`uploaded_by_name` |
| `activity_changes` | Owners' requests to change the workspace's activity and the Mizan team's decisions (#107); read across workspaces by the owner and admin APIs with `app.bypass` |

### Money documents in sales, POS and stock (ADR-014 D4, D5; migration `v80`)

| Column | What it means |
|---|---|
| `sales.return_of` | A return is its own document: a `sales` row with status `returned`, number `RET-…`, its returned lines (at the cost they left at), its own totals (`total` = returned lines, `discount_amount` = its share of the sale's invoice discount, `net_total` = refunded) and refund lines in `sale_payments`, pointing to the sale it returns. The sale stays `confirmed` and its `returns_total` grows. Partial returns made before `v80` were linked from the "مرتجع جزئي من …" text of their notes and got their totals from their lines; full returns made before `v80` (the sale itself marked `returned`) are left as they were. |
| `sale_payments.safe_id` | The safe or bank account a payment went into when it didn't go through a drawer or a wallet. A transfer, a card or a cheque always has one; it is empty on those recorded before that was asked, and on a sale a till made offline with no account to name. A cancelled sale keeps its `sale_payments` rows; reports count only `confirmed` sales. |
| `held_payments` | Money taken for a module's record before there is a bill (`module`, `record`; `sales/services/held.py`): `amount`, `method`, `wallet_id`, `label` (what it is for), `customer_id` or `name`/`phone` as text, `warehouse_id`, `shift_id`, `request` (the press of the button, unique in the workspace). Never edited: a wrong one is cancelled with its reason, and the one that replaced it names it in `replaces_id`. |
| `held_uses` | What became of it, one row per payment and step: `kind` `sale` (`sale_id`; negative when a return puts it back), `back` (given back, with its reason and shift) or `account` (left on the customer's account). A payment's amount less its uses is what is still held. |
| `drawer_transactions.held_payment_id` | The drawer's row of such a payment: a deposit when taken, a withdrawal when given back. The deposits and withdrawals entered by hand leave these out. |
| `sales.local_id` | The POS's own id for a sale (a UUID made on the device, kept across retries and the offline queue; `v95`), or a module's request. Unique in the workspace: a sale sent again is the one already recorded. |
| `sales.from_module`, `from_record`, `from_part`, `from_live` | The module's record a sale is the invoice of (`sales/services/record.py`). One live sale per record and part (`uq_sales_from`); `from_live` goes false when it is cancelled or returned in full. |
| `sale_items.return_of_item_id` | On a return: the sale's line it takes back. NULL on returns made before it was kept. |
| `doc_counters` | Document numbers per workspace (`v95`, PLAT-6): one row per (workspace, prefix) — `INV`, `RET`, `QUO`, `DRF` (drafts; the invoice number comes on confirming), `DEP` — with the last number given, taken under a row lock (`app/platform/archive/numbering.py`). Seeded from the highest number each workspace already used from the old global `invoice_seq`. |
| `shifts` (open) | One open shift per (workspace, cashier, branch): partial unique index `uq_shifts_open_cashier_warehouse` (`v95`; older duplicate open shifts were closed with a note). |
| `drawer_transactions.cancelled_at`, `cancelled_by` | Drawer rows are cancelled, never deleted. Shift summaries, the ledger and the reports skip cancelled rows. Cancelling a sale cancels its drawer rows. |
| `drawer_transactions.customer_payment_id` | The customer receipt a drawer deposit recorded; cancelling the row adds a negative receipt and puts the debt back. |
| `products.avg_cost` | Weighted moving average cost, per workspace (not per branch), started from `cost_price`. Every costed receipt (purchase, opening stock, a return at the cost the line left at, an adjustment with a cost) recomputes it in `inventory.services.stock.apply_movement`; every other movement and every sale line (`sale_items.unit_cost`) is recorded at it, whatever the client sends. `cost_price` stays the last purchase price. A cost of 0 that was typed counts (goods that came for nothing); 0 here means "no cost yet", so stock that all came for nothing has `stock.FREE` instead, which is why the column has no fixed number of decimals. |
| `stock_movements.already_sold`, `stock_movements.sold_cost_change` | Of goods that came in while the product was below zero: the pieces sold before, and the change in their cost, which is cost of goods sold that day. Negative pieces on what went back to the supplier. Empty on movements older than 20261230_02. |
| `stock_movements.cost_rounding`, `product_cost_changes.cost_rounding` | What rounding left of it: the amount recorded, to the piastre, less what it changed in quantity × average, which has four places. Empty when nothing is left, on transfers, and on what is older than 20261231_03. |
| `cost_roundings` | Those, summed and moved to the cost of goods sold once a night, a row for each branch. `night_id` is the one time it was done, and one entry in the ledger. Never changed (`inventory/services/cost_rounding.py`). |
| `product_cost_changes` | A cost that changed what a product's stock is worth: typed (`products.cost_price`) while it has no average, or its first. A row for each branch that held some, with the pieces, the cost before and after, and the change in value. `change_id` is the one save of the one product, and one entry in the ledger; a first cost's rows are in the entry of that cost instead (`product.cost_found`). Never changed. |
| `pharmacy_controlled_returns` | What came back of a line of the register of controlled medicines (`pharmacy_controlled_logs`, never changed): a return or its sale's cancelling, with the batch, the quantity, the date and who did it (empty when nobody is recorded). A table of its own, so that nothing reads it as another dispensing. |

### Money documents: where the money went (ADR-014 D4, migration `v81_money_flows_finance`)

Every payment names the safe or wallet its money moved through, and safes and wallets change only
through `finance/services/safes.py`, `wallets.record_wallet_tx` and `finance/services/payments.py`
(`money_in` / `money_out`; payments other than expenses never take a safe or wallet below zero).
A bank account, used for bank transfers and cheques, is a safe with `safe_type = 'bank'`.

| Table | Columns | Meaning |
|---|---|---|
| `safes` | `safe_type` | `permanent`, `temporary` or `bank` (CHECK) |
| `safes`, `payment_wallets` | `warehouse_id` | The branch it belongs to; NULL is the whole company's. Who may use it, never where its movements are counted (`finance/services/accounts.py`) |
| `users` | `all_branches` | «كل الفروع»: what they manage, they manage in every branch, those opened later too; false is the branches in `user_warehouses` (ADR-025) |
| `safe_transactions` | `ref_type`, `ref_id` | The document behind each movement: `expense`, `expense_cancel`, `customer_payment`, `supplier_payment`, `purchase`, `payroll`, `hr_advance`, `hr_advance_cancel` |
| `wallet_transactions` | `tx_type`, `ref_id` | Same idea (`tx_type` carries the document kind); resetting a wallet is an `adjustment` row |
| `expenses` | `status`, `cancelled_at`, `cancelled_by`, `cancel_reason` | `draft` → `approved` (money leaves the safe/wallet) or `rejected`; an approved expense is `cancelled`, which puts the money back, never deleted. Approving needs a safe or wallet. Payroll expenses have `payment_method = 'payroll'` and are managed from payroll |
| `customers` | `is_active` | A customer with sales, payments or adjustments is deactivated, not deleted |
| `customers`, `suppliers` | `email`, `tax_id` (v147) | The contact's email and tax registration number (forms, APIs and the Excel import, ADR-019) |
| `import_batches` (new, v148) | `entity`, `file_name`, `mode`, `counts`, `record` (JSON), `status` (`done`/`undone`), `created_by(_name)`, `undone_at`, `undone_by(_name)` | Each finished Excel import and what undoing it needs (ADR-019) |
| `import_jobs` (new) | `entity`, `kind` (`import`/`undo`), `key`, `request_hash`, `status` (`waiting`/`running`/`done`/`stopped`), `result`, `error`, `created_by(_name)`, `ended_at` | An import or an undo that carries on after its press is answered: once per `key`, one under way per workspace and `entity` (unique). Kept 7 days after its end (ADR-019) |
| `customer_payments` | `method`, `safe_id`, `wallet_id`, `shift_id` | Where a receipt went: the cashier's open drawer (`shift_id`) or a safe/wallet. `customer_id` no longer cascades on delete. Amounts may be negative (reversals) |
| `customer_adjustments` (new) | `kind` (`opening`/`adjustment`), `amount` (signed), `balance_before`, `balance_after`, `note`, `created_by` | Every balance change that isn't a sale or payment (`PUT /customers/{id}/balance`) |
| `supplier_transactions` | `type`, `method`, `safe_id`, `wallet_id`, `purchase_id`, `created_by` | `type` is `debit` (we owe more: an invoice) or `credit` (a payment, from a safe/wallet). The unused duplicate `tx_type` column was dropped; `supplier_id` no longer cascades |
| `supplier_transactions` | `from_module`, `from_record`, `category_id`, `warehouse_id` | An amount a module owes someone (`purchases/owed.py`), one line per record (unique), and the category and branch it is an expense of. A `credit` with these is less owed, not a payment. Empty on every other line |
| `suppliers` | `type` = `person` | Someone a module owes; buying never offers him |
| `financial_categories` | `key` | A category a module declares, found by its key after the shop renames it (unique per workspace) |
| `purchase_orders` | `safe_id`, `wallet_id` | Where `amount_paid` comes from; it leaves at receipt |
| `hr_advances` | `safe_id`, `wallet_id`, `status`, `cancelled_at`, `cancelled_by`, `cancel_reason` (v97) | An advance (`record_type = 'سلفة'`) is paid out from here; `خصم` and `مكافأة` move no cash. A record is `cancelled`, never deleted: a cancelled advance's cash goes back (`hr_advance_cancel`) and its entry is reversed; payroll ignores cancelled records |
| `hr_payroll_periods` | `safe_id`, `wallet_id`, `paid_amount`, `expense_id`, `approved_amount` (v97) | Approving records the salaries expense (no money) and `approved_amount`; paying moves exactly `approved_amount` out once (refused if the entries no longer add up to it) and leaves the expense's amount alone; a paid month can't be reopened, reopening an approved one cancels `expense_id` |
| `hr_payroll_entries` | `base_pay` (v97) | The engine's prorated base salary for the days worked; an entry's manual adjustments compose the net from it. Entries change only while the month is `draft` or `review` |

### Clinic invoices (ADR-014 D4; migration `v82`)

`clinic_invoices.sale_id`: a clinic invoice is one `sales` row (the patient's share), made at its first payment. Every payment is a `sale_payments` line on it, and cash goes into the cashier's open drawer. A payment can't be zero or more than what is left. Before, each payment made a new sale with the same invoice number; the migration links each invoice to the first of those.

### Goods whose price isn't known yet (`purchases/migrations/20261231_01_price_not_known_yet.sql`)

| Column | Meaning |
|---|---|
| `purchase_order_items.unit_cost`, `purchase_receipt_items.unit_cost`, `purchase_return_items.unit_cost` | NULL: not known yet (on a return: it went back before it was); 0: free |
| `purchase_receipt_items.sent_back` | The pieces of the line that went back to the supplier while it had no price |
| `purchase_receipts.prices_only` | Nothing arrived with it: it is the price of goods that had, typed later |
| `purchase_receipts.held` | What its goods with no price came in at; negative on the receipt that brings the price, which takes it off again |
| `purchase_receipts.first_cost`, `purchase_receipts.sold_cost_change` | On the price's receipt: what its goods were already worth through their product's first cost, found since they came; what more those sold cost (less, when negative) |
| `purchase_returns.held`, `purchase_returns.first_cost` | What returned goods with no price are taken off at, from either of those |

### Purchase returns (ADR-014 D3, step 3; migration `v91_purchase_returns`)

Tenant tables with RLS. A return sends received goods of a purchase order back to the supplier.

| Table | Columns | Meaning |
|---|---|---|
| `purchase_returns` | `return_number` (`PRT-000001`, per workspace), `po_id`, `supplier_id`, `warehouse_id`, `total` (at the cost the goods came in at), `refund_amount`, `safe_id`, `wallet_id`, `notes`, `created_by` | One return document. `refund_amount` is the part the supplier paid back into the safe or wallet; the rest (`total − refund_amount`) lowers the supplier's balance, recorded as a `credit` row in `supplier_transactions` (reference = the return number) |
| `purchase_return_items` | `return_id`, `product_id`, `qty`, `unit_cost` | The lines. Per product, returns can't exceed what the order received minus what earlier returns took |
| `stock_movements.movement_type` | new value `return_out` | The stock leaving with a return, at the line's cost (not the average); the product's average cost is recalculated without those units. The enum value is added with `ALTER TYPE … ADD VALUE IF NOT EXISTS` |

`products` and the ledger need nothing else: stock adjustments, payroll, advances and clinic invoices are posted from
events and add no columns. The standard chart gains two roles, `inventory_loss` (expense 54) and
`insurance_receivables` (asset 127); existing workspaces get them the first time a rule needs them.

### The ledger (ADR-014 D1, D2, D7, D9, D10; migrations `v90_accounting_ledger`, `v92_accounting_settings`, `v93_accounting_journal_drafts`, module `accounting`)

Tenant tables with RLS (`tenant_isolation`, USING and WITH CHECK). Money is `numeric(14,2)`.
Written only by `accounting/services/posting.py` (`post` / `reverse`), in the transaction of the
document that caused them. Posting starts when a workspace enables the module (no backfill); the
opening entry (D10, `source_type = 'opening'`) and the year-end closing entry (D7, `source_type =
'year_end'`) are posted by `services/opening.py` and `services/closing.py` through the same service. The
reports (D8) only read these tables.

| Table | Columns | Meaning |
|---|---|---|
| `acc_accounts` | `code` (unique per workspace), `name`, `name_en`, `type` (`asset`/`liability`/`equity`/`income`/`expense`), `parent_id`, `is_group`, `role` (unique per workspace when set), `active` | The chart of accounts, copied from `accounting/charts/eg_standard.json` on first use. Posting rules find accounts by `role`; group accounts take no postings |
| `acc_entries` | `number` (`JE-000001`, per workspace), `date`, `source_type`, `source_id`, `event` (unique together per workspace), `memo`, `warehouse_id`, `created_by`, `reverses_id` | One journal entry. Never updated (trigger `acc_entries_immutable`) and never deleted by the app; corrected by a reversing entry (`event = 'reverse'`, `reverses_id`). `warehouse_id`/`created_by` carry no foreign key so deleting a branch or user never touches posted rows |
| `acc_lines` | `entry_id`, `account_id`, `debit`, `credit` (exactly one positive, CHECK), `party_type` (`customer`/`supplier`/`employee`), `party_id`, `warehouse_id` | The entry's lines. The deferred constraint triggers `acc_lines_balanced` / `acc_entries_balanced` refuse, at commit, an entry whose debits ≠ credits or total 0; `acc_lines_immutable` refuses updates |
| `acc_money_accounts` | `kind` (`safe`/`wallet`/`drawer`/`default_bank`), `ref_id`, `account_id` (unique per workspace, kind, ref) | The sub-account of each safe (bank safes under the bank group, others under the cash group), payment wallet, branch cashier drawer (`ref_id` = warehouse) and the default bank account, created on first use |
| `acc_settings` | `fiscal_year_start` (1-12, default 1), `start_date` (set by the opening entry); one row per workspace (`uq_acc_settings_tenant`), created on first write | The first month of the fiscal year (D7) and the date the ledger starts (D10). Defaults apply while there is no row |
| `acc_days_by_hand` | `day`, `said_by`, `said_at`; one row per day (`uq_acc_days_by_hand`) | A day the shop says it entered in the books itself while Accounting was off: what was recorded on it until then is no longer offered (accounting README, Missing days) |
| `acc_drafts` | `date`, `memo`, `warehouse_id`, `status` (`draft`/`posted`, CHECK), `entry_id` (the entry it became), `created_by`, `updated_by`, `posted_by`, `posted_at` | A manual journal entry being written (D9, migration `v93_accounting_journal_drafts`). Kept apart from `acc_entries` (immutable, balanced at commit): a draft is edited and may be unbalanced. Posting writes an entry with source `manual` / the draft's id / event `post` and keeps the draft read-only; only drafts are deleted |
| `acc_draft_lines` | `draft_id` (cascade), `position`, `account_id`, `debit`, `credit` (≥ 0, CHECK), `party_type` (`customer`/`supplier`/`employee`, CHECK), `party_id`, `warehouse_id` | A draft's lines, replaced as a whole on each save |
| `financial_categories` | `account_id` | The account a category posts to; none → other income / other expenses |
| `accounting_periods` | `reopened_by`, `reopened_at`, `reopen_reason` | The latest closed month closes every month before it, with a row or without; reopening needs a reason (also in the audit log) and later months reopened first. Posting into a closed month is refused by the posting service |

### VAT on documents (ADR-014 D6, step 6; migration `v94_vat`)

No new tables. The settings (`vat_registered`, `tax_number`, `prices_include_vat`) are rows of
`store_settings`; the rates and the rule are in `app/platform/settings/vat.py`. Every amount is
stored when the document is made and never recomputed; existing rows keep tax 0 and a `NULL` line
code / net ("recorded before VAT data"), so history is not rewritten.

| Table | Columns | Meaning |
|---|---|---|
| `products` | `tax_code` varchar(16) NOT NULL DEFAULT `'standard'`, CHECK in (`standard`, `zero`, `exempt`) | The product's VAT code; every existing product became `standard` |
| `sale_items`, `purchase_order_items`, `purchase_return_items` | `tax_code` (NULL: no VAT on the document), `tax_rate` numeric(5,2) default 0, `tax_amount` default 0, `net_amount` (NULL before v94) | The line's code and rate at the time of the document, its VAT, and its value after every discount without VAT; `net_amount + tax_amount` is what the line costs. Return lines copy the original line's code and rate and take its value and VAT in proportion |
| `sales` | `tax_amount` numeric(12,2) NOT NULL DEFAULT 0 | The sum of the lines' VAT; `net_total − tax_amount` is the value before VAT. Return documents carry their own |
| `purchase_orders` | `tax_amount` NOT NULL DEFAULT 0, `prices_include_vat` boolean (NULL until received) | The order's VAT at receipt and whether its unit costs included VAT |
| `purchase_returns` | `tax_amount` numeric(14,2) NOT NULL DEFAULT 0 | The VAT in `total` |
| `expenses` | `tax_amount` numeric(14,2) NOT NULL DEFAULT 0 | Input VAT included in `amount` (registered workspaces only, less than `amount`) |

### Papers that print by themselves (migration `printing/20261229_01_papers`)

Tenant tables with RLS. A paper is written in the transaction of what it tells of, by `printing/papers.py`.

| Table | Columns | Meaning |
|---|---|---|
| `print_papers` | `key` (unique per workspace), `branch_id`, `place`, `place_name`, `title`, `lang`, `body`, `test`, `sent_by`, `sent_at`, `asked_at`, `times`, `page`, `printed_at`, `dropped_at`, `told_at`, `known_at` | One paper for a place with a printer. `times` counts the copies handed to a device, `page` is the open page that has it, `dropped_at` means nobody needs it any more, `told_at` that its sender's screen said it is late, `known_at` that somebody told the place themselves (it then prints headed so). `sent_at` is the time of the order. Deleted after 7 days |
| `print_stations` | `branch_id`, `place` (key with the workspace), `device`, `page`, `seen_at`, `works_at` | Which open page prints for a place. Silent for 90 seconds, it is free for another. `works_at`: somebody saw its test paper come out |

## 3. Platform Tables (not tenant-scoped)

These belong to Mizan itself, not to a workspace, and have no RLS policy. Only the owner,
admin and website APIs (and the system API's sign-in) read them.

| Table | What it holds |
|---|---|
| `tenants` | Every workspace: slug, sector, plan, limits, trial/paid-until, status, `deployment_mode` (`cloud_saas`, `desktop`, `lan`) |
| `owner_accounts` | Business owners (ADR-004): one owner, many workspaces; their own credentials, email (with `email_verified_at`) and phone |
| `tenant_billing_invoices` | Subscription invoices per workspace |
| `payment_transactions` | Paymob transactions, one per callback, idempotent on Paymob's id |
| `licences` | One per single-device/LAN workspace (ADR-005): mode, `valid_until` (extended on payment), `revoked_at` |
| `installations` | Each on-site install that checked in: host name, OS, version, last IP, last backup, first/last seen |
| `platform_audit_logs` | Every change made in the admin panel |
| `sys_roles` (`tenant_id IS NULL`) | The platform's standard roles and their permissions (workspaces' own roles have a `tenant_id`) |
| `revoked_tokens` | Signed-out sessions (by token id), until they would have expired anyway (#77) |
| `owner_codes` | One-time codes emailed to owners: verify the address, reset the password (#71, #72); an HMAC of the code, expiry, tries, used |
| `owner_email_log` | Emails that must go out once (receipts, trial and renewal reminders), by (kind, ref) |
| `developer_users`, `developer_teams`, `developer_team_members` | The developer portal (ADR-007): developers (separate from owners), teams (a team's handle is its modules' namespace) and their members |
| `developer_keys` | Teams' signing keys and the certificates Mizan issued; `revoked_at` makes cloud installs refuse their packages |
| `developer_cli_tokens` | `mizan` CLI tokens (only their SHA-256) |
| `site_analytics_daily` | The public website's cookieless counters (ADR-016): per day, kind (`pageview`/`event`), name, path, language and referring host, a count. Nothing about visitors |
| `marketplace_versions` | Every package version developers sent to the marketplace (#105): the `.mzm` bytes, SHA-256, manifest, review status and note, and Mizan's `MZP1` countersignature once approved |
| `marketplace_items` | Listings: the current approved version, `listed`/`delisted` with a reason, install count |

On site, the install's private PostgreSQL holds one workspace and the same schema; the
licence and installation identity live in files under the data folder
(`app.onprem.state`), not in these tables.

## 4. Migration Rules
How to write one, step by step: [writing-a-migration.md](writing-a-migration.md).

- **A migration is a file in its owner's own folder** (ADR-022 D11, `app/framework/migrations.py`):
  `migrations/<yyyymmdd>_<nn>_<what>.sql` in a module (`activities/<activity>/modules/<id>/`), a connector
  (`integrations/<id>/`) or a platform part (`platform/<part>/`; the framework's own tables are
  `platform/core`'s). It is recorded as `<owner>/<file name>`.
- **The order** is the old list first (`MIGRATIONS` in `app/db/migrations.py`, history, which takes no new
  entry), then every file by date and number; on a tie, a dependency's before its dependants'.
- **One that needs Python** holds a single line, `python:<module>:<function>`, naming an `async def fn(db)` in
  its owner's folder. There are no `.py` migrations: on-site servers ship no `.py` files.
- **Refused before anything runs, and by a test:** another form of name, two files of one owner with the same
  date and number, a file that creates or alters another owner's table (from the models), a `python:` line that
  names code outside its owner's folder.
- **Refused in CI, against the base commit** (`scripts/check_migrations.py`): a merged file edited, renamed or
  deleted, a new one dated before its owner's newest or in the future, an entry added to or taken out of the old
  list. A branch that waited gives its file a new date.
- **Refused at a release and at a shop's update, before anything is touched:** a database with migrations this code
  should know and doesn't, when there is something to run on it. Another version changed it. With nothing to run it
  passes, so a release can go back to older code. A local stack only warns.
- Deleting a module's folder deletes its files and never its tables: their ids stay recorded. Dropping the
  tables is a migration in `platform/core/migrations/`, or in the module that takes its place, one release later.
- **One executor applies them everywhere:** `app/db/migrate.py` (`python -m app.db.migrate`). The
  release runs it through `python manage.py db migrate --production` (`deploy/server/deploy.sh`),
  local stacks and CI through `python manage.py db migrate`, on-site installs and updates through
  `app.onprem.setup`. Nothing runs migrations over HTTP or from a request handler.
- Each pending migration runs in **one transaction** together with its `schema_migrations` row,
  sent whole as psql sends a file (no statement splitting, no bind parameters). The first failure
  rolls that migration back, stops the run and fails the command: nothing is skipped and nothing
  is recorded that did not apply (SYSTEM-REVIEW R2; the old runner skipped "already exists" and
  similar errors and recorded the migration anyway).
- A migration's transaction runs **without the statement timeout** every connection otherwise carries
  (`app/db/base.py`: a request's statement is cancelled after 15 s so a slow database cannot drain the
  connection pool). `app/db/migrate.py` lifts it with `SET LOCAL statement_timeout = 0` around the
  baseline, the foundation SQL and each migration, so a `CREATE INDEX` or a backfill over a real
  table is not killed; nothing that serves a request lifts it.
- Every migration must be **idempotent by its SQL**, never by error handling: `CREATE TABLE IF NOT
  EXISTS`, `ADD COLUMN IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`, `DROP POLICY IF EXISTS` before
  `CREATE POLICY`, guarded `DO` blocks. It runs on a new database (built from the baseline, the
  models' tables and the foundation SQL, where the models' tables already have their final shape)
  and on an upgraded one.
- **Every new database starts from the baseline** (`app/db/baseline_schema.sql`: the legacy tables,
  enum types and sequences that predate the models), then the models' tables, the foundation SQL
  and the migrations. Docker compose loads the baseline on the db container's first start; on any
  other empty database (made by hand, a new server, an on-site install) the executor loads it first
  (`app.db.migrate.bootstrap`, which `manage.py db migrate`'s local schema step also runs). A
  database with the models' tables but neither the baseline nor a recorded migration was built by
  `create_all` alone, and the executor refuses it. A database that older code built that way (it
  has migrations recorded but no `purchase_seq`) gets a warning: recreate it empty and migrate.
- On-site installs run the same migrations during setup and on every repair/update, so migrations
  must also work on a fresh, single-workspace database. A failing migration fails the update, which
  restores the backup it took.
- Production is migrated by the release (`deploy/server/deploy.sh`), before the new code serves: a
  migration must work with the code that's still running.
- CI (the Unit tests job) runs the release's step on an empty database and on a database the pull
  request's base commit built (`scripts/check_migrations.py`); a failing migration fails the job.
- **The migrations and the models must build one schema.** The same job builds a database the way a
  new install does (the models' tables first, then the migrations) and one the way the server has
  it (each migration makes its own tables), and compares them (`app/db/schema_diff.py`): tables,
  columns (type, default, NOT NULL), indexes, unique, check and foreign-key constraints, enum
  labels, row-level security and policies. Index and constraint names are ignored. Run it with
  `python scripts/check_migrations.py --server postgresql://postgres:postgres@localhost:5433`.
  Fix a difference with a migration that brings both shapes to one (the helpers in
  `v163_schema_convergence` act only where a database differs), or with the model. A new table's
  migration does both at once when its `CREATE TABLE` gives the model's defaults, NOT NULLs and
  indexes. A difference that has to stay goes in `ALLOWED` in `app/db/schema_diff.py`, keyed as the
  check prints it, with the reason as the value; an entry that no longer matches fails the check
  too, so it is removed. Open follow-up from v163: it dropped the NOT NULL that only the models
  declared (81 columns, `created_at` and similar) because the server never had it; adding it back
  needs a look at the server's rows first.
- **Models must match their migrations.** Local stacks, CI and on-site setup also create tables
  from the models (`create_all`) before migrations run, so a model declares the same primary key
  and database defaults (`server_default`, e.g. `gen_random_uuid()`) as its migration; otherwise
  those databases differ from production.
- **Production never runs `create_all`** (SYSTEM-REVIEW R4). A production boot (`APP_ENV=production`,
  the server's API slots) checks that every table the models declare exists and refuses to start
  when one is missing (`app.factory.prepare_tables`); the release's migrate step refuses first
  (`--check-drift` covers missing tables as well as columns). A new model's table therefore comes
  from a migration, and so does its row-level security: a `TenantScoped` table's migration enables
  and forces RLS and creates the `tenant_isolation` policy, as v45 did for the tables of its day.
  Before this, a boot made such tables after the migrations had run, with no RLS; v164 brought every
  `TenantScoped` table to v45's state. CI checks it twice, in the Unit tests job:
  - **from the migrations' text** (`system/erp/backend/tests/test_rls_by_migration.py`): every
    `TenantScoped` table is named by a migration that enables and forces RLS and creates the policy,
    after the migration that creates the table. v45's loop over the catalog doesn't count: a database
    built from empty runs it after `create_all`, so there it secures every table and a missing RLS
    migration never shows;
  - **on a database** the base commit built and booted, then upgraded by the branch's migrations
    (`scripts/check_migrations.py`, `python -m app.db.migrate --check-rls`).

  Known exceptions, owned by E1-01:
  `storefront_configs` and `storefront_coupons` carry `tenant_id` but are not `TenantScoped`.
- Local stacks and CI still create missing tables at boot, and on-site setup runs `create_all`
  before the migrations on every install and update: on-site databases were built from the models,
  not only from migrations, and about 170 model tables are created by no migration, so an update
  from an older version gets them that way. Their RLS comes from the migrations that run after it
  (v164 for the tables up to it, a new table's own migration after that).
- Platform tables (no `tenant_id`) are written only outside a bound workspace (#112).
