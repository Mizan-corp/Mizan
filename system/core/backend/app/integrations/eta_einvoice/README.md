# Tax authority e-receipts (planned)

Egyptian Tax Authority (ETA) e-receipts, then e-invoices. **Set-up only for now: nothing is sent to the
authority.** The plan is [ADR-018](../../../../../../docs/decisions/ADR-018-eta-e-invoicing-plan.md).

- **Off by default.** It is on for the workspace slugs in the server's `ETA_WORKSPACES` (`*` for all). In
  every other workspace its routes answer 404. No menu, module list or price page names it: the manifest says
  `planned`, so the module engine mounts nothing, and its router and its page are named by hand
  (`system_api/router.py`, `App.tsx`) until the module is offered.
- **`service.setup`** is what the shop registered with the authority (tax number, details, branches,
  item codes, tills, connection) and which of the six steps is still missing something. Only branches that sell need
  registering: showrooms, and any branch with a sale.
- **The connection** (client ID and secret) is kept by `app/framework/tenant_secrets.py`, encrypted under
  `TENANT_SECRETS_KEY`. No route gives it back.
- **Item codes** (`codes.py`): `for_products` gives a receipt's lines their code and unit. A product's own
  code is used once it is ready (a factory barcode at once, the shop's own `EG-` code when the authority
  approved it), else its category's group code. A product with neither is listed as lacking one, never
  guessed: one refused receipt refuses the whole batch it is in. Delivery is a line with a code of its own.
  Factory barcodes are offered, and used only when the shop says so; Mizan's own barcodes (10 digits) never are.
- **Units:** a unit with one meaning («كيلو») is matched by itself; one with several («علبة») is asked about.
- **The receipt itself** (`receipt.py`): `make` turns a sale or a return into the text to send and its UUID.
  Nothing calls it yet. `problems` says what the authority would refuse; the sale stands either way. The UUIDs in
  `tests/test_eta_receipt.py` come from the authority's own toolkit, and the test says how to ask it again.
- **From Excel** (`codes_import.py`, `/eta/codes/import`): the template carries the shop's own products and
  their codes, those without one first, so it is the export too.
- **Screens**, for `settings`, in `system/erp/frontend/src/integrations/eta_einvoice/screens/`: `/eta` (`EtaSetupPage.tsx`)
  and `/eta/codes` (`EtaCodesPage.tsx`).
- Tables (`migrations/`, and the platform's `tenant_secrets`): `eta_profile`, `eta_branches`, `eta_tills`, `eta_item_codes`, `eta_units`.
