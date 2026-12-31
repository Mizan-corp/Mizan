# ADR-019: Importing products, customers and suppliers from Excel or CSV

## Status
Accepted 2026-12-23. The owner approved building it: a business moving from paper or another
system could only type its catalogue and contacts one by one (the only file import was the
fingerprint attendance CSV, `hr/routes/hr.py`). Built in two pull requests: the engine with
products, then customers and suppliers.

## Decision

### One engine, importers in their modules
`app/platform/imports/` is an engine without a manifest (like `audit`): it has no records and no
routes of its own.

- `values.py` reads a cell the way a person meant it: Arabic-Indic and Persian digits, the Arabic
  decimal and thousands marks, thousands separators, a currency written next to the amount, a
  minus typed after the number, accounting brackets, numbers stored as text and text stored as
  numbers (a barcode as `6221000012345.0`, a phone `01012345678` as `1012345678`), trailing and
  non-breaking spaces and invisible direction marks. A number typed as text that can be read two
  ways ("1,500" is 1500 or 1.5) is never guessed: see the amendment of 28 Dec.
- `reader.py` turns an `.xlsx` (openpyxl, read-only) or `.csv` (UTF-8 or Windows-1256; comma,
  semicolon or tab) into a header row and data rows with their line numbers. Empty rows are
  skipped; the template's guide sheet is never data. Limits: **5 MB and 5,000 rows**; an old
  `.xls`, a broken file or an empty one is refused with a plain message.
- `spec.py`: an importer's columns (key, Arabic and English titles, other names, kind, limits,
  help) and options; headers are matched to columns by any of those names, whole or as one half
  of «عربي / English», after normalising letters (أ/إ/آ, ة/ه, ى/ي, diacritics, case, digits).
  Every cell becomes a value or a message in both languages («السطر 7: «سعر التجزئة» مش رقم: «abc»»).
- `workbook.py` writes the template (one data sheet with Arabic and English headers, required
  ones marked, text columns formatted as text, one example row; a sheet explaining every column
  in both languages) and the error file (the refused rows as they were, their problems, their
  line in the original file: fix and upload it again).
- `engine.py`: `preview` reads and checks the whole file and writes nothing; `run` does it in one
  transaction. Mode **`all`** (the default): any row with an error and nothing is written; a row the
  services refuse while applying rolls everything back. Mode **`valid`**, an explicit choice:
  rows with errors are left out, every other row runs in its own savepoint so one refused row
  is skipped alone. Both answer with the counts, the problems and the error file (base64).
- `routes.py`: `import_router(prefix, Importer, permission)` gives a module
  `GET <prefix>/template`, `POST <prefix>/preview` and `POST <prefix>/run` (multipart `file` and
  a `settings` JSON: `mapping`, `options`, `numbers`, `mode`). The upload is sent again with each call:
  nothing is stored on the server between preview and run.
- `parties.py`: what customers and suppliers share (contact columns, matching by phone or name,
  the opening balance rule).

An importer checks rows against the workspace (existing records, categories, warehouses,
permissions, the open month) and applies them **through the module's own paths**:

| Records | Module, routes | Writes through |
|---|---|---|
| Products | inventory, `/products/import` (`inventory`) | `Product` rows with the product service's checks (barcode free among active products, `typed_slug`/`ensure_slug_free`, `previous_addresses`, custom fields via `clean_extra`), audit and `product.updated` like the form; opening stock through `stock.record_movement` (`opening_stock`), like «رصيد افتتاحي» by hand |
| Customers | contacts, `/customers/import` (`customers`) | `Customer` rows (`customer.created` published), the default credit limit setting, opening balance through `service.adjust_balance` («تسوية الرصيد») |
| Suppliers | purchases, `/suppliers/import` (`purchases`) | the `suppliers` row, opening balance through `service.record_supplier_transaction` (debit, «مبلغ مستحق») |

### Products
Columns: name (required), English name, barcode, unit, retail, wholesale and cost prices,
category and subcategory **by name**, VAT code (خاضع / صفر / معفى, or standard / zero / exempt),
website address (slug), description, the workspace's own product fields, and **one opening stock
column per active warehouse the user works in** (the oldest also answers to a bare «الرصيد
الافتتاحي»). Options: find existing products by barcode (main or extra; without one, by name, see the
last amendment) or all of them by name; update them
or leave them; create missing categories and subcategories (off by default: a missing one is an
error on its row). Categories are made once, before any row, so a refused row can't take one
another row relies on. Updating changes only the filled cells.

Opening stock needs `inventory:opening` and an open month (`require_open_period`); without them
the file is refused as a whole, with the reason. It is valued at the row's cost, moves balances
and the average cost, and reaches the ledger as the hand path does (`stock.adjusted`: after the
opening entry, Dr inventory / Cr opening balance equity; before it, the opening entry takes it).
A product that already has movements in a warehouse gets no opening stock there and the row says
so: **importing the same file twice never doubles stock**.

### Customers and suppliers
Columns: name (required), phone, email, address, tax ID, the workspace's own fields, an opening
balance; customers add the credit limit (empty: the workspace's default), suppliers add the kind
(مورد / مصنع / موزع / خدمات) and notes. Existing records are found by phone (compared by digits,
`+20` or not) or by name, then updated (filled cells only) or left. Customers and suppliers get
two new columns, `email` and `tax_id` (migration `v147_parties_email_tax_id`), also on their forms
and APIs.

An opening balance is applied to a new record or to one without history (no documents, payments or
adjustments); otherwise the row warns and the balance is left alone, so it is never applied twice.
- Customer: positive = owes us, negative = paid in advance. `adjust_balance` records an «opening»
  adjustment (Dr receivables / Cr opening balance equity). Needs `finance` or a manager, as on the
  screen.
- Supplier: what we owed them, positive only (money a supplier owes us is recorded from their
  account). `record_supplier_transaction(..., opening=True)` records the debit with reference
  «رصيد افتتاحي»; the ledger posts it **Dr opening balance equity / Cr payables**. A debit entered
  by hand stays an expense (Dr other expenses) as before. Needs `finance`, as on the screen.

### The screen
«استيراد من Excel» next to «صنف جديد» / «عميل جديد» / «مورد جديد» opens one dialog
(`system/erp/frontend/src/components/import/ImportDialog.tsx`): download the template or upload a
file; review the matched columns (editable), the options, the counts (new / will update / left /
errors / warnings) and each row's problem; choose «كل السطور أو ولا حاجة» or «استورد السطور
السليمة بس»; import; see what was done and download the rows that were not imported. Arabic first,
English with the app's language. Every change of a column or option asks the server again.

## What is respected
- **Permissions**: the module's permission on every route; opening stock and balances need the
  same permissions as by hand; warehouses limited to the user's.
- **Workspace isolation**: every read and write runs in the request's bound workspace (RLS);
  another workspace's barcodes, names or categories are never matched (tested).
- **Read-only workspaces** (lapsed trial or paid period) refuse the POSTs like any write. There
  is no plan quota on products, customers or suppliers today; the import adds none.
- **Audit**: one `import` entry per run (counts, file name, options), plus the entries the paths
  already write (product updates, stock movements, balance adjustments).

## Consequences
- Imports reuse the services' rules, so a later rule (a new product check, a new posting) applies
  to imports too only where the importer calls that service; product creation builds the row with
  the product service's checks instead of calling `create_product`, which commits by itself.
- A file of 5,000 products is read, checked and applied in one request; it is not a background
  job. If larger files are needed, the engine is the place to add one.
- Not in this version: importing images, extra barcodes, prices per price list, or sales and
  purchase documents.

## Amendment, 23 Dec 2026: after the owner trial
- **Undo («تراجع عن الاستيراد»).** Each finished import is kept in `import_batches` (migration
  `v148_import_batches`) with what undoing it needs: the records it made, the fields it changed
  (old and new values), its opening stock movements and opening balances, the categories it made.
  `GET <prefix>/history` lists the latest imports with whether each can be undone and why not;
  `POST <prefix>/history/{id}/undo` undoes one in one transaction:
  opening stock and balances are removed and the ledger **reverses** the entries they posted
  (`import.undoing` → `posting.reverse_source`: the same lines swapped, never a loss or a
  write-off); stock balances, average cost and «يتتبع المخزون» go back; changed fields are put
  back unless changed again since (those are named); made records are deleted (one referred to
  elsewhere, e.g. a collection, is stopped instead); made categories go if nothing is filed under
  them. Audited (`import` / `undo`). It is refused, with the reason, once a record has anything
  after the import (a stock movement, an invoice, a purchase order, a receipt, a return, a website
  order, a payment, an adjustment, a supplier movement), when the ledger's opening entry was
  posted after the import (`import.undo_check`: reverse it first), in a closed month, without the
  permissions the import's stock or balances need, or when it was already undone.
- **Preview** lists the rows that will be written (line, new / update / left, and a few fields per
  importer: `preview_columns` / `preview_values`), not only the errors; **notes** say what the
  import does besides the rows (opening stock turns stock tracking on, `notes_for`).
- **Column matching** folds to one line when every required field is matched and no column of the
  file is left over.
- Opening balances are noted «استيراد من ملف «file»» (the line's label already says «رصيد افتتاحي»).

## Amendment, 28 Dec 2026: numbers with two readings
"0,500" was read as 500, and "1,500" always as 1500, so half a kilo typed with a comma entered the
stock as 500. Now:

- A group of thousands never starts with 0, so "0,500" is 0.5. "٬" counts as a comma, because people
  type it for both; "٫" is always the decimal mark. "1,8500" is refused, as in the forms.
- A column settles its own commas when one of them surely groups thousands ("1,250.50",
  "1,234,567") and none is surely the decimal mark ("12,5").
- Otherwise the preview's `numbers` asks **once for the whole column**, with how many of its
  numbers are unclear, up to three of them with their lines, and both readings. The person's answer
  (`settings.numbers`: `dot` or `comma`, the mark that opens the decimals) applies only to those; a
  number with one reading keeps it.
- Until every such column is answered `run` writes nothing, in either mode.
- A dot is the decimal mark, except beside a number like "1.250,50", where "1.500" is asked about too.
- A cell Excel holds as a number has one reading, so a normal `.xlsx` is asked nothing.

## Amendment, 30 Dec 2026: a file is imported once

A double click on «استورد N سطر» imported the file twice: both runs read the workspace before either
had saved, so each found the names free. Customers came out double with their opening balances.

- **A key per import.** The window sends a `client_id` with the run (the contract is
  `app/framework/idempotency.py`'s, scope `import.<entity>`). The same id again returns the first
  answer and writes nothing. An import that wrote nothing leaves its id free. The id is optional.
- **In turn.** Imports and undos of one kind wait for each other in a workspace (a lock held to the
  end of the transaction, taken before the records are read). A second file, from another tab or
  another person, then finds what the first one made, and the rules above apply to it as before.
- **The window** (`useWriteOnce`). Its button is dead from the press itself, and a press after a cut connection sends
  the same id. Another file, other choices, or the same file after a finished import get a new one.

## Amendment, 30 Dec 2026: products without a barcode

Products are found by barcode by default, so a row without one was never found: the same file imported again,
from another tab or on another day, added those products a second time with their opening stock. Now:

- **A row without a barcode is the product without a barcode that has its name,** once spaces and letter case are
  evened out, and its unit when the file gives one. Nothing looser: «أ» isn't «ا» here. It is then treated as a
  barcode's match is (updated or left, opening stock only where the product has none).
- **The preview's `same_names`** has every such row, and the window asks once for them: the same products (as it
  starts), or different products with the same name, to add as new.
- **When it can't be told which product a row is** (two products with the name, or the name again in the file), the
  row is an error and stays out. The person can say that those rows are new products too.
- **The answer** (`settings.as_new`: {line: how many products had the name when he was asked}) holds only while that
  many still have it. If another import adds them meanwhile, the row is asked about again, not added.

## Amendment, 31 Dec 2026: the shop sells while a file is imported

Every ledger entry takes its number from one row of the workspace, held to the end of the transaction. An import with opening
stock or balances took it with its first row, so with the books open every sale waited until the file was over, and was
refused after 15 seconds. The undo did the same. Now:

- **The entries are made as the rows are saved and written together, last** (`posting.holding`, which the days missing from
  the books already use). Nothing changes in what they say.
- **`import.saving`** goes around the rows of an import and around an undo (`events.around`): the ledger listens to it, and
  the import engine still knows nothing of the ledger.
- **The accounts of a shop that has just turned Accounting on** are copied before the first row, in a transaction of their own.
  The first entry copies them otherwise, and holds them to the end of the file the same way. They stay if the import is refused.
- **A row refused by itself** («استورد السطور السليمة بس») takes its entry with it (`Held.apart`).
- **What a sale still waits for:** the entries being written, at the end; and, for a product the shop has and never counted
  that gets its opening stock from the file, from that product's row to the end. New records are saved first and existing
  ones last, to keep that short. A new price or cost makes no sale wait.
- **The first sale after it** waited too, up to 15 seconds: its low-stock check added up all the shop's stock with a plan made for the
  few products there were before. It adds up only the products sold now, and after a file of 500 rows or more the database counts
  the importer's tables again (`fills`, `ANALYZE`), so the screens don't wait for it either.

## Amendment, 31 Dec 2026: an import carries on after its press is answered

5,000 products took 94 seconds on the server, and Cloudflare cuts a request after 125. The window then said that the import
failed while it went on. Now (`platform/imports/jobs.py`):

- **The press saves a job** (`import_jobs`) and is answered at once: `POST <prefix>/start`, and `POST <prefix>/history/{id}/undo/start`
  for an undo. The API process carries it out, with no new service. `GET <prefix>/jobs/{id}` says how far it has got.
- **One at a time for the whole server.** The next one waits, holding no connection to the database. In a workspace, a second import
  of the same kind is refused (409) while one is under way: what it was checked against is changing.
- **Once.** The press names its attempt (`client_id`), and an undo is named by its import. Sent again, it is the same job. The window
  opened again shows the one it began, or the one under way in the shop, whoever began it. An attempt that saved nothing can begin again
  under the same name.
- **Nothing is half true.** «done» is saved by the transaction that saves the records. An import that was refused, failed or was cut saved
  nothing, and says so.
- **When the server restarts in the middle,** nothing is saved. The job holds an advisory lock to the end of its transaction, so whoever asks
  next sees that nobody is carrying it out, and is told to begin again. The file isn't kept to go on by itself.
- **A file with too many rows is refused at the press,** before there is a job.
- `POST <prefix>/run` and `POST <prefix>/history/{id}/undo` still do everything in one request, for the pages that were open during the release and
  for programs.
