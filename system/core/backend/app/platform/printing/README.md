# printing

What every printed document shares, and the ones that haven't moved to their module yet (/print/… and
/print/pdf/…: `router.py` re-exports `routes/`: shifts, inventory, dispatch, archive).
A module builds and serves its own documents (sales: `services/invoices.py`, `receipts.py`; purchases: `printing.py`).
The template engine and paper profiles: `engine.py`,
`config.json`.

## Opening a document
The screens ask for a print token (`POST /auth/print-token`, 60 seconds, `scope: print`) and open the
document in a new tab with `?token=` (`openPrintDoc`, `system/erp/frontend/src/lib/documents.ts`). A session
token is refused, and a print token opens nothing but documents (#154).

## Who prints what (`guard` in `routes/__init__.py`)
Each document needs its permission and a branch the user works in (a manager, `supervise` or
`reports:finance` reach every branch). An unknown document, or another workspace's (RLS), is a 404.

| Route | Permission | Branch |
|---|---|---|
| `/sales/{id}/document` (sales; also `/print/sale/{id}`) | `sales`, `pos` or `accounting:view` | the sale's |
| `/sales/{id}/receipt` (sales; also `/print/receipt/{id}`) | as the sale's document | the sale's |
| `/purchases/{id}/document` (purchases; also `/print/purchase/{id}`) | `purchases` | the order's |
| `/print/shift/{id}` | the shift's own cashier, or a manager / `supervise` | the shift's |
| `/print/dispatch/{doc_number}` | `operations` or `inventory` | a branch the goods left or reached |
| `/print/handover/{doc_number}` | one of the two cashiers, or a manager / `supervise` | the shift's |
| `/hr/payroll/report/employee/{id}?report_type=ticket` (hr, `services/slip.py`) | `payroll` | none: an employee has no branch |
| `/print/archive/{id}` | `archive` | the one the document names, if any |
| `/repairs/tickets/{id}/receipt` | `repairs:view` or `repairs:manage`, with the `repairs` module on (its own `receipt.py`) | none: tickets have no branch |
| `/repairs/tickets/{id}/invoice/print` | the same, with stock and sales on: the ticket's own invoice, as sales prints it | the same |
| `/inventory/labels/print` | `inventory` or `purchases` (inventory's own `labels.py`) | none: products have no branch |
| `/print/inventory/{warehouse_id}` | `inventory` or `reports`; costs only with `reports:finance` (the sheet of `/reports/inventory/print`) | that branch |

A dispatch prints from its archived document and the stock movements it made; a hand-over from the
archived `shift_handover` document (the tables these routes read before never existed).

## A4 documents (`sheet.py`)
One family: `heading`, `party`, `lines`, `sums` and `foot` are its parts, `page` puts them together. They take
plain text and escape it (`Html` marks a piece that is ready), in the shop's own colour (`shop_on_paper`),
with its fonts inside the page (`typefaces.py`) and the total in words (`amount_words.py`, Egyptian pounds).
- A document that fits one page has its foot at the bottom; a longer one repeats its headings, numbers its
  pages and keeps its last line, the total and the foot together: give `sums` and `foot` to `lines(end=…)`, which
  puts them in the table's last body (Chrome forgets `break-before: avoid` after a table that has crossed a page).
  The page's script tells which it is; for a PDF, `html_to_pdf` does.
- A line's unit goes through `unit`: Mizan's own units are in the paper's language, a unit the shop made up is as typed. After a
  count it goes through `beside`: a made-up unit with a number in it stands apart, «30 × كرتونة 24».
- The logo the shop uploaded goes inside the page, at the size it prints: a PDF can't read `/uploads/…`.
- A sheet laid out another way (the repairs' intake receipt, two copies on one A4) starts from `BASE` and `heading`, and
  is put together with `style`, `shell` and `when_ready`.
- WeasyPrint draws the PDFs: no logical properties (the CSS writes START and END, replaced by each language's
  sides), no `margin-top: auto`, and a number that must keep its order goes through `code()`.
- The shift, dispatch, hand-over, archive and stock sheets still use `wrap()` and `top_band()`.

## Receipt rolls (`roll.py`)
A workspace has one roll width, 80 or 58 mm (Settings › Receipts, or F10 at the till). Every receipt prints on it, a
module's own included: `roll_width(db)` reads it, `set_roll_width(db, …)` changes it for all of them, and
`roll_page(width)` is the head of a page that measures itself, sets `@page` to the roll's width and its own
length, and opens the print dialog. Don't keep another width, or another way to size a page.

The parts of a receipt are in `receipt.py`, as a sheet's are in `sheet.py`: `heading`, `about`, `items`, `sums`,
`foot` and `page`. The print head knows black or nothing, so there are no greys and no hairlines, the logo goes in as
black as it gets, and the bars are the widest a scanner reads off that roll. The till's receipt is the sales
module's (`sales/services/receipts.py`).

## Escaping (PLAT-5)
Every text that comes from the workspace (the store's name and address, customers, suppliers,
products and units, users, branches, notes, document numbers, status labels) is escaped with `h()`;
`top_band()` and `wrap()` escape what they are given. The PDF footer goes into a CSS string with
quotes, backslashes and angle brackets removed, and the file name keeps only safe characters. PDFs
load nothing but data: URIs and Mizan's own https hosts (`pdf_url_fetcher`, #153).

## Errors
Routes use `PrintRoute`: a browser tab (`Accept: text/html`) gets a refusal, an expired token, a
missing document or a bad link as an Arabic page with the same status; API clients keep the JSON.
`paper_size` is `A4` (default: the workspace's setting) or a receipt roll (`80mm`).

Tests: `system/erp/backend/tests/test_print_documents.py`, `test_invoice_pdf.py`, `test_sale_document.py`; `e2e/api/test_print.py`.

## Papers that print by themselves (`papers.py`, `stations.py`)
A device beside a printer keeps one page open and prints the papers of its places (a kitchen, a bar). The paper is the module's; the
station only prints it.
- A module names its places in its own `papers.py` (`PAPERS = Papers(places)`) and calls `send_paper(…)` in the transaction of what the paper
  tells of. `key` is its name for the paper: sent twice, it is one paper. `withdraw(key)` takes back one that no device has had and
  nobody told the place of; when it answers False, print another paper that says so. `drop_waiting(place)` is for a place that stops printing.
- One open page prints for a place. Another waits, and takes over when the first is closed or silent for 90 seconds, or by hand.
- A page gets one paper at a time and reports it with its next question. A paper that may be out already, or is asked for again, is headed
  «نسخة تانية».
- What waited over 15 minutes waits for somebody's yes.
- What isn't out in a minute is told to its sender (`GET /print/papers/late`). Whoever manages the branch gets it too after three minutes, or
  at once when there is nobody to tell (from the website, or the sender's screen is off). One «قلتلهم» closes it for everyone.
- A paper they told the kitchen of still prints, headed «اتبلّغتوا بيها», so the dish isn't made twice. Every paper has the time of the order, in
  large type when it prints more than 5 minutes after it. Give `ordered_at` when that isn't the moment of sending.
- Printed means given to the printer. Nothing here sees an empty roll, so no screen may claim more.
- **Not proven yet:** no real receipt printer has been seen printing without a window. Until one has, on Windows, no shop, page or guide is told that
  papers "print by themselves", and the page that explains it says that we haven't tried it.
- Whoever holds the place's own permission may open the page, in the branches they work in. Papers are deleted after 7 days.
- **The page** is `/print` (`system/erp/frontend/src/platform/printing`), over the whole window. The strip for late papers is in the app's shell, over any
  screen. A screen that sends a paper invalidates `LATE` (its `api.ts`) after sending, so that a late one is told to whoever sent it. A shop that
  prints nothing this way is asked about once, when Mizan opens.
