# ADR-018: Egyptian Tax Authority e-invoices and e-receipts (implementation plan)

## Status
Proposed 2026-12-23. A plan only, at the owner's request: nothing here is built. It fills the
`integrations/eta_einvoice` placeholder (its README says "Not built yet") and item 5 of
`docs/DEVELOPMENT_ROADMAP.md`. It reverses one line of `TASKS.md` ("E-receipts are the likely first
part"): the owner now wants B2B e-invoices first and e-receipts second.

Three things in the repo are wrong today and this ADR corrects them:
- `docs/PRODUCT_REQUIREMENTS.md` says "ETA e-Invoicing (UBL 2.1 JSON)". ETA does not use UBL. It
  has its own document structure, in JSON or XML (see R2).
- ADR-014 D6 points to "ETA e-invoicing (#91)", but #91 is the bring-your-own-database issue. No
  issue tracks ETA yet. Opening one is part of Phase 0.
- The thermal receipt preview (`ThermalReceiptSettingsModal.tsx`, line 405) draws a placeholder
  "Tax QR (TLV encoded)". TLV is the Saudi ZATCA format. The Egyptian receipt QR is a URL (R7). The
  placeholder must not be presented as an ETA QR.

## Revised 2026-12-28
Building has started, in small parts that stay off until a pilot shop's receipts are accepted
(`ETA_WORKSPACES`). Where this differs from the text below, this holds:
- **E-receipts first,** e-invoices after: receipts need no signing device and cover the till.
- **Mizan connects as the shop's accounting system (ERP),** not as an approved till.
- **One chain of receipts per till registered with ETA,** kept on the server.
- **A sale never waits for ETA and never fails because of it.** In an outage the customer gets the normal
  receipt, and the tax receipt once ETA accepts it.
- **Shops' ETA credentials** are encrypted under a key of their own, `TENANT_SECRETS_KEY`
  (`docs/SECURITY_STANDARDS.md` §3).

## Context

### What the law requires (research, sources at the end)
Everything below was read from the official ETA SDK (`sdk.invoicing.eta.gov.eg`) and `eta.gov.eg` on
2026-12-23. Each item cites its source in the "Sources" list as [S#]. Lines marked
**(uncertain)** come from secondary sources, or the official text leaves them open. Phase 0 checks
them in pre-production before we rely on them.

**R1. Who must comply.**
- **e-Invoice (B2B).** Ministerial Decision 188 of 2020 [S1]. ETA rolled it out in phases from
  November 2020. Decision 323 of 2022 (phase 8) added every company registered at a tax office, in
  every governorate, on a timetable that ran from September 2022 [S16].
- **e-Receipt (B2C).** Minister of Finance Decision 230 of 2022, amended by Decision 38 of 2024.
  The Head of ETA then issues one decision per wave, each with a list of named taxpayers. The waves
  run from phase 1 (289/2022) to phase 9, wave 1 (361/2025, from 15 Nov 2025) [S15].
- Secondary sources say phase 9, wave 2 started on 31 Dec 2025 **(uncertain)**.
- Secondary sources also say the simplified regime of Law 6 of 2025 (turnover up to EGP 20 M) is
  open only to businesses that issue e-invoices or e-receipts **(uncertain; confirm with an
  accountant)** [S20].
- A shop is bound only when a decision names it. Its owner checks on ETA's inquiry pages
  (`eta.gov.eg/ar/einvoice-inquiry`, `/ar/ereceipt-inquiry`) [S15].

**R2. Document types and versions** [S3]:
- **Invoice / credit note / debit note** (`i`/`c`/`d`), each in version **1.0**, which must be
  signed. Version **0.9** has the same structure with "signature validation disabled". It exists
  for trials and must not be used in production **(uncertain whether 0.9 is still accepted in
  production)**.
- **Export invoice, export credit note and export debit note**, each 1.0.
- **Receipts**, version **1.2** (1.0 and 1.1 are retired): receipt `s`, return receipt `r`,
  return without reference, and sector types such as Coffee & Restaurant, General Services,
  Retail, Transportation, Professional, Education and others, each with its own return type.
- Invoices may be sent as **JSON or XML**. Receipts are **JSON only** [S4, S9].

**R3. Invoice structure** [S5]:
- **Issuer:** type `B`, `id` (the RIN, 9 digits), name, and an address with the ETA `branchId`,
  `country=EG`, governorate, city, street and building number.
- **Receiver:** type `B`/`P`/`F`.
  - `B` needs the RIN.
  - `P` needs the national ID only at or above a threshold that ETA sets. Receipts v1.2: EGP
    150,000 [S9]. Invoices: commonly reported as EGP 50,000 **(uncertain)**.
  - `F` needs the foreign VAT ID.
- **Header fields:** `documentType`, `documentTypeVersion`, `dateTimeIssued` (in UTC, never in the
  future), `taxpayerActivityCode` (an ETA activity code [S7]) and `internalId` (our invoice number).
- **Each line:** `itemType` (`GS1` or `EGS`), `itemCode`, `unitType` (an ETA unit code), `quantity`,
  `unitValue{currencySold, amountEGP}`, `salesTotal`, `discount{rate, amount}`, `netTotal`,
  `taxableItems[{taxType, subType, rate, amount}]`, `itemsDiscount`, `total` and `internalCode`.
- **Document totals:** `totalSalesAmount`, `totalDiscountAmount`, `netAmount`, `taxTotals`,
  `extraDiscountAmount`, `totalItemsDiscountAmount` and `totalAmount`.
- Amounts may have up to 5 decimals.
- A credit note adds `references[]`: the ETA UUIDs of the invoices it corrects. It may only lower
  their amounts. It can't add lines, and the issuer and receiver must stay the same [S6, S10].

**R4. Tax types** [S8]:
- **Taxable types:** T1 VAT, T2/T3 table tax, T4 withholding (WHT), T5/T6 stamp, T7 entertainment,
  T8 resource development, T9 service charge, T10 municipality, T11 medical insurance, T12 other.
- **Non-taxable types:** T13–T20.
- **Subtypes under T1:**
  - V001 export
  - V002 export to free zones
  - V003 exempt
  - V004 not subject to VAT
  - V005–V008 special exemptions
  - V009 general goods
  - V010 other rates
- **Subtypes under T4:** W001–W016. T2 and T3 have Tbl01/02.
- A subtype may only be used with its own type.
- The line equations ETA checks (the "simple field validator" [S10]):
  - salesTotal = qty × amountEGP
  - netTotal = salesTotal − discount
  - T1 = (netTotal + taxable fees + valueDifference + T2/T3) × rate
  - line total = netTotal + taxes − itemsDiscount − WHT
  - Document totals are the sums of the lines.

**R5. Item codes** [S11, S12]:
- Every line needs a **GS1** code (a GTIN published in ETA's catalogue) or an **EGS** code that
  the taxpayer registers.
- **Registering an EGS code:** `POST /api/v1.0/codetypes/requests/codes` with:
  - `codeType=EGS`;
  - `parentCode` = a **GPC level-4 brick** (8 digits, e.g. `10000051`);
  - `itemCode` in the form `EG-<RIN>-<internal code>`;
  - Arabic and English names, and `activeFrom`.
- **An ETA employee approves each request.** The approval is asynchronous and can take days.
- **ETA checks that the taxpayer may use the code.** The receipts FAQ says so in so many words [S9]
  **(how GS1 usage is granted is uncertain)**.
- **Rate limits:** "search my code requests" is limited to 1 call every 5 s, and "search published
  codes" to 1 call every 10 s [S13].

**R6. Signing (e-invoices)** [S5, S14]:
- **The steps:** serialize the document in ETA's canonical form, take its SHA-256, and make a
  **CAdES-BES** signature with the taxpayer's **eSeal** (or an active representative's personal
  certificate) through a licensed provider.
- **The canonical form:** each field name in upper case and quoted, then its value. For an array,
  each item is prefixed with the array's name. Order is document order. The `signatures` element is
  left out [S14].
- **The CMS in ETA's own sample** [S14]:
  - detached;
  - eContentType `digestedData` (1.2.840.113549.1.7.5);
  - signed attributes: contentType, messageDigest, signingTime and **signingCertificateV2**;
  - sha256WithRSA;
  - the RIN in the certificate subject, OID 2.5.4.97 (`VATEG-<RIN>`).
- The signature goes into `signatures[{signatureType:"I", value:<base64>}]`. An intermediary adds an
  `S` signature over the document and the `I` signature.
- **Licensed providers:** ITIDA lists four providers of signatures and seals: Egypt Trust, MCDR,
  Fixed Misr and El-Delta [S18]. A seal is normally delivered on a **USB token**.
- **Remote signing:** Decree 467 of 2024 (amended executive regulations of Law 15/2004) accepts
  control of the key "remotely", not only by holding the token [S19]. No licensed provider is
  confirmed to offer a remote eSeal that ETA accepts **(uncertain)**.

**R7. e-Receipt specifics** [S9, S17]:
- **POS authentication:** `POST /connect/token` with `client_id`/`client_secret` of a **POS
  registered on the portal**, plus the headers `posserial`, `pososversion`, `posmodelframework` and
  `presharedkey`. Only taxpayers with the **B2C tag** may submit receipts.
- **Submitting:** receipts go in **batches** to `POST /api/v1/receiptsubmissions`.
  - Size: 1–500 receipts or 1.5 MB per batch, and at most 300 lines per receipt.
  - **The receipt's `uuid` is the SHA-256 (64 hex) of the serialized receipt.** It is computed with
    `uuid` left empty and includes `previousUUID`, the UUID of the **previous receipt of the same
    POS**. The first receipt of a POS has an empty `previousUUID`. Together they form a chain per
    device.
- **Correcting an invalid receipt:** resend it with a new UUID, the same `previousUUID`, and
  `referenceOldUUID` = the old UUID.
- **Time limits:**
  - receipts must arrive within **24 hours** of issue;
  - after that, a "late submission request" is needed;
  - amendment windows: 96 h with a reference, 72 h without;
  - a return receipt is accepted up to 540 days after the sale.
- **Batch signing is described but "will not be deployed … until a decision is provided by ETA"**.
  The toolkit says "Signing the submission is not required as this feature is disabled". So today
  **receipts need no token**.
- **QR on the printed receipt:**
  `{portal}/receipts/search/{uuid}/share/{dateTimeIssued UTC}#Total:{total},IssuerRIN:{rin}`.
- **The ETA toolkit:** ETA publishes an optional offline integration toolkit (Docker, NuGet or CLI,
  SQLite, one POS each). It generates UUIDs, validates locally and builds the QR [S17].

**R8. APIs and environments** [S2, S4, S16-faq]:

| | Pre-production | Production |
|---|---|---|
| Portal | `https://preprod.invoicing.eta.gov.eg` | `https://invoicing.eta.gov.eg` |
| System API | `https://api.preprod.invoicing.eta.gov.eg` | `https://api.invoicing.eta.gov.eg` |
| Identity | `https://id.preprod.eta.gov.eg` | `https://id.eta.gov.eg` |

The pre-production chain uses its own root CA, which the client must trust.

**Identity and the common API:**
- **Login:** `POST /connect/token` (OAuth2 client credentials, Basic auth). The token lasts 1 h:
  cache it, never fetch one per call.
- **Document types:** `GET /api/v1.0/documenttypes[/{id}]`. The response carries
  **workflowParameters**, such as "Rejection time limit in hours = 72". Read the cancel and reject
  windows from here instead of hard-coding them.
- **Notifications:** `GET /api/v1.0/notifications/taxpayer`.

**e-Invoice:**
- **Submit:** `POST /api/v1.0/documentsubmissions/`. The answer is 202 with `submissionUUID`,
  `acceptedDocuments[{uuid, longId, internalId}]` and `rejectedDocuments`.
- **Errors on submit:** 400 BadStructure / MaximumSizeExceeded, 403 IncorrectSubmitter, and 422
  DuplicateSubmission (the same payload within 10 min) with Retry-After.
- **Status:**
  - `GET /api/v1.0/documentsubmissions/{uuid}` gives `overallStatus` (in progress / valid / partially
    valid / invalid).
  - `GET /api/v1.0/documents/{uuid}/details` gives the status, the validation results and
    `publicUrl`.
  - `/raw` and `/pdf` also exist.
- **Cancel or reject:** `PUT /api/v1.0/documents/state/{uuid}/state` with
  `{status: "cancelled"|"rejected", reason}`.
  - The issuer cancels. The receiver rejects, once.
  - Errors: OperationPeriodOver, IncorrectState, and **ActiveReferencingDocuments** (cancel the
    credit note first).
- **Search:** `GET /api/v1.0/documents/search` and `/recent`.

**e-Receipt:**
- `GET /api/v1/receiptsubmissions/{uuid}/details`;
- `GET /api/v1/receipts/{uuid}/details`;
- `GET /api/v1/receipts/search`;
- `/share`.

**Callbacks (optional) [S4]:** the ERP may expose `PUT /notifications/documents` and
`PUT /notifications/receipts`, authenticated by a pre-shared ApiKey. ETA recommends callbacks over
polling, but polling Get Submission is the supported fallback.

**Rate limits [S13]:** 429 with Retry-After, and 503 under global load (retry after 1–3 s). Some
calls have limits of their own, e.g. Get Document at 2 per second and the PDF at 1 every 5 s. ETA
names re-polling every document and mass PDF downloads as anti-patterns.

**R9. Windows ETA leaves to configuration** **(uncertain values; read them at run time)**:
- The cancellation window and the buyer's rejection window. The SDK example says 72 h. Secondary
  sources say 24 h, 72 h or 7 days.
- The maximum age of an invoice at submission.

### What Mizan has today (read from `origin/master` 3b0c1201)
- **One document for every sale.** `sales` / `sale_items` (`activities/general/modules/sales/models/sale.py`)
  hold POS sales and wholesale invoices alike (`sale_mode` retail/wholesale).
  - Numbering is one `INV` sequence per workspace (`services/sales.py:51`).
  - Confirmed sales are never edited (`_NO_EDIT`, `services/sales.py:1001`).
  - A return is a sale of its own: status `returned`, numbered `RET`, with `return_of` pointing to
    the original (`services/sales.py:835`).
  - `cancel_sale` (`:926`) reverses stock and money and keeps the history.
- **VAT is stored per line and never recomputed** (ADR-014 D6, `platform/settings/vat.py`).
  - The settings are `vat_registered`, `tax_number` (9 digits, `clean_tax_number`) and
    `prices_include_vat` (on by default).
  - Products have `tax_code` `standard` (14 %), `zero` or `exempt`.
  - Each line stores `tax_code`, `tax_rate`, `tax_amount` and `net_amount` (the value after every
    discount, without VAT).
  - The invoice discount is shared over the lines before tax (`allocate`). Every value is rounded
    to the **piastre** (2 decimals). With VAT included, net = round(amount / 1.14) and tax =
    amount − net.
- **Events in the same transaction** (`framework/events.py`): `sale.confirmed`, `sale.returned` and
  `sale.cancelled` reach every active module that has a `listeners.py`. The ledger posts this way. A
  listener may refuse a change, which rolls the whole transaction back.
- **A durable outbox with retries exists for webhooks** (`platform/community/events.py`):
  `publish` writes in the caller's transaction, `deliver_soon` tries after the commit, and
  `deliver_due` (the hourly cron) retries with backoff. That cross-tenant job uses `app.bypass`.
- **Scheduled jobs.** In the cloud, `deploy/server/mizan-cron.sh` runs systemd timers that POST to
  `/modules/automation/cron/<job>` with `CRON_SECRET`. The groups are hourly, six-hourly, nightly,
  weekly and daily; nothing runs more often than hourly. On site, `installer/server/mizan_server/runner.py`
  runs its own loops (the daily backup).
- **Deployment modes** (ADR-005): `cloud_saas`, `desktop` and `lan`. Desktop and LAN run
  mizan-server on Windows or Linux, with their own PostgreSQL, a Windows service and offline
  licences. BYODB (ADR-009) is designed but not built.
- **Records ETA needs that are missing.** Customers (`contacts/models/party.py`) have only a name,
  phone and a free-text address: no tax ID, no national ID, no type, no structured address.
  Products have `barcode`, `code` and a free-text `unit` ("عدد"), but no ETA item code and no unit
  code. Warehouses (branches) have no ETA branch ID or address. The workspace has
  `store_name`, `store_address` and `store_phone`, but no activity code.
- **POS.** Shifts, cashiers and `pos_hardware` profiles (`workstation_name`, `show_tax_qr`) exist,
  but no registered POS "device". The browser keeps an offline sale queue
  (`system/erp/frontend/src/lib/offline.ts`) with `local_id` for idempotency.
- **Secrets.** Module settings are plaintext JSON in `store_settings` (`mod_settings_<id>`), hidden
  from `GET /settings` but not encrypted. There is no per-workspace secret store.

## Decision

### D1. Scope and order
1. **B2B e-invoices first.** Invoices (1.0, signed) for sales to customers of type `B`, credit notes
   from returns, and cancellation. Then sales to `P` and `F` customers where the owner's accountant
   says e-invoices apply (D10).
2. **e-Receipts second** (receipt 1.2 and return receipt), for workspaces named in an e-receipt
   decision, from the POS.
3. **Later**, each only when an owner asks: debit notes, export invoices, documents received from
   suppliers (the inbox and rejecting them), WHT (T4), table and stamp taxes, the ETA intermediary
   role, ETA callbacks, and remote signing providers.

EGP only to begin with. Foreign currency needs `amountSold` and `currencyExchangeRate`, which Mizan's
sales don't store.

### D2. Where it lives
- The work goes in the existing placeholder `integrations/eta_einvoice`, as a real module
  (manifest, permissions, migrations, listeners, screens), following ADR-006.
- **Permissions:** `eta:view`, `eta:settings` (credentials, signer, go-live), `eta:codes` (item
  codes) and `eta:resend` (retry, cancel at ETA).
- **Turning it on and off.** When the module is off, nothing is queued and sales work as today.
  Switching it off never deletes the history of sent documents.
- **Business rules stay where they are.** The module reads the stored sale, line and VAT values
  and adds no tax logic of its own (ADR-014 D6). It never changes a sale. The ETA status is its own
  record next to the sale.

### D3. Data model (new tables, all `TenantScoped` with RLS)
| Table | Holds |
|---|---|
| `eta_profile` (1 row) | `environment` (`preprod`/`prod`), `rin` (from `tax_number`), `issuer_name` (as registered at ETA), `default_activity_code`, `go_live_at`, B2C policy (D10), strict mode (D7), `signer_mode` (`agent`/`embedded`/`remote`) |
| `eta_branches` | `warehouse_id` → `eta_branch_id` (from the taxpayer profile page [S16-branch]), `activity_code` override, a structured address (governorate, city, street, building, postal code) |
| `eta_credentials` | One row per `kind` (`erp`, or `pos` + `eta_pos_device_id`) per environment: `client_id`, **encrypted** `client_secret`; for a POS, `pos_serial`, `os_version`, `model_framework` and an **encrypted** pre-shared key. `rotated_at`, last successful login |
| `eta_item_codes` | `product_id` → `item_type` (`GS1`/`EGS`), `item_code`, `unit_type`, `status` (`active`/`requested`/`rejected`), `gpc_brick` |
| `eta_code_requests` | The EGS requests sent: payload, ETA status, rejection reason, products covered |
| `eta_unit_map` | Mizan unit text → ETA unit code, with presets (عدد→EA, كجم→KGM, لتر→LTR, متر→MTR, علبة→BOX; to verify against [S8-units]) |
| `eta_documents` | One per document sent or to send. `source_type` (`sale`/`sale_return`), `source_id`, `doc_type` (`i`/`c`/`d`/`s`/`r`), `version`, `internal_id` (the invoice number), `environment`. The `payload` built and its `serialized_sha256`, `signature`, `signer_id`. `status` (D6). `submission_uuid`, `eta_uuid`, `long_id`, `public_url`. `errors` (raw JSON plus the Arabic text, D7). `references` (credit notes), `attempts`, `next_attempt_at`, `issued_at` (UTC), `submitted_at`, `validated_at`, `cancel_reason`. For receipts: `previous_uuid`, `reference_old_uuid`, `eta_pos_device_id`. **Unique** on (tenant, environment, source_type, source_id, doc_type) |
| `eta_document_events` | Every change of status (who, when, ETA's answer), never edited |
| `eta_pos_devices` (Phase 5) | A registered POS: name, the branch, `pos_serial`, `last_uuid` (the head of its chain), the `pos_hardware` workstation it maps to |
| `eta_signers` | Paired signer agents: name, `device_key` (public key), last seen, the certificate's subject, RIN and expiry, status |

**Customers: the general record, not the ETA module.** A tax number matters on any printed tax
invoice, not only for ETA. So the `contacts` module gets `party_type` (`B`/`P`/`F`, default `P`),
`tax_number` (9 digits, the same `clean_tax_number`), `national_id` (14 digits), `foreign_tax_id` and
a structured address (governorate from the 27, city, street, building). The old free-text `address`
stays. This is the one change outside the module. It is small, and it touches the customer form,
which other work may be changing: coordinate before building.

**Secrets.** A new `platform/secrets`: AES-256-GCM envelope encryption with a key from the
environment (`TENANT_SECRETS_KEY`, generated by the installer on site), a key id for rotation, and a
nonce per row. The API never returns a secret, only "محفوظ ••••1234". ETA's client secret and the
POS pre-shared key are the first users. Paymob, WhatsApp and webhook secrets can move to it later.

### D4. Item codes: the UX
Missing item codes are the most common reason an SME's first invoice is refused. The owner gets one
screen, **«أكواد المصلحة»** (inventory › products › ETA codes), with a chip for each product:
- `كود GS1` / `كود EGS معتمد` / `طلب قيد المراجعة` / `مرفوض` / `بلا كود`.

There are five ways to fill it, from most to least common:
1. **Import what the owner already has.** Many SMEs registered codes on the portal by Excel
   before. Mizan calls "search my EGS code usage requests" (within its rate limit, in the
   background), finds the approved codes, and matches them to products by `EG-<RIN>-<code>` =
   the product's `code`, or by name. The owner confirms each suggested match.
2. **Use the barcode as GS1.** When `barcode` is a valid GTIN (checksum, an Egyptian `622` prefix
   or any other), Mizan checks it once with "get code details by item code" and fills it in.
3. **Request EGS codes in bulk.**
   - The owner picks products, or a whole category, and a GPC brick.
   - To pick the brick, a search box looks through a GPC list bundled with Mizan (Arabic search
     words map to English brick names). ETA's own search is too rate-limited to type against.
   - Mizan proposes `EG-<RIN>-<product code>` with the Arabic and English names, sends one request
     per product, and polls until ETA approves.
   - Whether one EGS code may cover a whole category of near-identical items is the accountant's
     call (open question 3).
4. **Excel round trip.** Export the products without codes, fill in the codes, import them back.
5. **Units.** One mapping screen for the workspace's unit words to ETA unit codes, filled from the
   presets. A product's unit is mapped once, not on every product.

The sales screen warns at the moment it matters: a B2B invoice with a product that has no code
shows «المنتج X ليس له كود مصلحة: سجّله من أكواد المصلحة». Whether that blocks the invoice is
D7's strict mode.

### D5. Signing
| | **A. Mizan Signer on the shop's PC** | **B. Cloud HSM held by Mizan** | **C. Remote signing by a licensed provider** |
|---|---|---|---|
| Where the key is | The owner's USB token, on their PC | An HSM Mizan runs | The provider's HSM, under Decree 467/2024 |
| Works for cloud Mizan | Yes: the agent dials out over HTTPS; no open ports | Yes | Yes |
| Works on site | Yes. Desktop: built into mizan-server. LAN: the agent on the PC with the token | No (needs the internet) | Partly (needs the internet) |
| Legal and custody | The owner keeps sole control (Law 15/2004 Art. 18) | **Mizan holding SMEs' seals is a custody and liability risk.** Needs a provider willing to issue into our HSM, and FIPS 140-2/140-3 Level 3 hardware [S19] | Legal by the provider's licence **(uncertain that any offers ETA eSeals today)** |
| Cost to the owner | The token they already have | Provider fees plus our HSM | Provider fees |
| When the PC is off | Invoices wait as «في انتظار التوقيع» | Never waits | Never waits |

**Decision: A first, behind a `Signer` interface, so C can be added per provider later.** We won't
build B unless a provider and a lawyer approve it. The interface has two operations: `sign(digest,
signed attributes) → CMS`, and `certificate()` → subject, RIN and expiry. It has three
implementations: `agent`, `embedded` and `remote:<provider>`.

**What the Mizan Signer is:**
- A small Windows service with a tray icon. A Linux build too, because the code is the same.
- It is built like mizan-server: Python, PyInstaller and WinSW, so it reuses
  `.github/workflows/installers.yml`.
- It uses PKCS#11 (PyKCS11) with the token's driver. The common Egyptian tokens (ePass2003,
  SafeNet eToken and others) each come with a PKCS#11 DLL. The setup finds the driver or asks for
  it.
- It builds the CAdES-BES exactly like ETA's sample (R6) and is tested against it.

**Pairing and trust:**
- In Mizan, «ربط جهاز التوقيع» shows a one-time code. The agent sends that code and its own public
  key, and Mizan stores the agent in `eta_signers`.
- Every job afterwards is fetched over the agent's authenticated long poll and signed by its device
  key.

**What a signing job carries:**
- The job carries the document's **SHA-256 and a short summary** (number, customer, total), never
  the customer data in full.
- The agent keeps a local log of everything it signed and shows the latest invoices in the tray.
- It refuses jobs whose RIN differs from its certificate's, and it limits how fast it signs.

**The PIN:**
- Entered once when the service starts, or saved with Windows DPAPI if the owner ticks
  «تذكر الرقم السري».
- The token locks after a few wrong PINs, so the agent stops after one failure and shows the reason
  in Arabic.

**Watching the signer:**
- Mizan shows the signer's state on the ETA screen: «متصل», «غير متصل منذ…», «التوكن غير موصول» or
  «الشهادة تنتهي خلال 20 يوم».
- It also sends a notification 30 and 7 days before the certificate expires.

Receipts need no signature today (R7). If ETA turns batch signing on, the same `Signer` signs the
batch.

### D6. The pipeline: queue, retries, status
**States of an `eta_documents` row:**

    needs_data → queued → awaiting_signature → signed → submitted → valid
                                                     ↘ rejected_at_submit ↗ (fixed and resent)
                                          submitted → invalid (ETA's validation; fix, then resend)
                                              valid → cancel_requested → cancelled
                                              valid → rejected_by_buyer
                                              any (before submit) → dropped (the sale was cancelled first)

**The steps:**
1. **Queue.** `listeners.py` handles `sale.confirmed`, `sale.returned` and `sale.cancelled`.
   - It writes the row **in the sale's transaction**, like the ledger's postings and webhooks.
   - A sale confirmed before `go_live_at`, or with the module off, is not queued.
   - A row whose data is missing gets `needs_data`, with a list of what is missing. Fixing the
     customer or the product moves it on by itself.
2. **Build.** A pure function, sale → ETA JSON. It gets golden-file tests.
   - **Mapping the amounts** (VAT included or not, the shared invoice discount, R4's equations):
     - `amountEGP` = (the line's value before its own discount, without VAT) ÷ qty, to 5 decimals;
     - the line's discount plus its share of the invoice discount → `discount.amount`, which comes
       before tax, as in Mizan;
     - `netTotal` = the stored `net_amount`;
     - `T1/V009` at the stored `tax_rate`;
     - zero-rated and exempt lines → the T1 subtype the accountant chooses (open question 4);
     - `extraDiscountAmount` = 0, because Mizan's invoice discount is before tax.
   - **The rounding question.** Mizan rounds VAT to the piastre (tax = amount − round(amount/1.14)).
     ETA checks T1 = rate × netTotal at up to 5 decimals. A line can differ by up to 0.005 EGP, and
     **ETA's tolerance is not documented**. Phase 0 settles this in pre-production. If ETA rejects
     the difference, the e-invoice carries ETA's figure and the printed invoice shows both totals.
     We do not change how Mizan computes VAT.
3. **Serialize and hash** (R6), checked against ETA's published samples byte for byte.
4. **Sign** with the workspace's signer. The row waits in `awaiting_signature` until the agent
   takes the job.
5. **Submit.**
   - A per-workspace worker batches the signed documents, at most 50 per submission and under ETA's
     size limit. On `MaximumSizeExceeded` it halves the batch.
   - It uses one cached token per workspace and environment (1 h).
   - **Handling answers:**
     - **202:** the accepted documents get their uuid and longId, and are `submitted`.
     - **Rejected documents in the 202:** `rejected_at_submit`, with the errors.
     - **422 DuplicateSubmission and 429:** wait for Retry-After.
     - **503 and network errors:** back off for 1 s, 5 s, 30 s, 2 min, 10 min, 1 h, then every 6 h.
   - A batch whose answer was lost is never blindly sent again. The worker first searches ETA by
     date and `internalId`, to avoid duplicates.
6. **Status sync.**
   - Poll Get Submission with backoff (10 s, 30 s, 2 min…) until it is no longer "in progress".
   - For each invalid document, one call to Get Document Details for the validation steps.
   - Store `publicUrl`, which the printed invoice uses for its QR and link.
   - Never poll every document again and again (an ETA anti-pattern [S4]).
7. **Reconcile every night.** Search the last 3 days of documents sent, in pages. That picks up
   buyer rejections, cancellations declined, and anything the polling missed. In the cloud, ETA
   callbacks (`PUT /notifications/documents`) can later replace most of the polling. They need a
   public endpoint per workspace and are deferred.

**Where the workers run:**
- **Cloud:** `deliver_soon`-style right after the commit, plus a new **`eta_sync` group in
  `mizan-cron.sh` every 5 minutes** (the hourly group is too slow for a 24 h receipt window). The
  reconciliation runs in the nightly group.
- **The worker walks the workspaces that have work and binds each one** (`app.tenant_id`, with RLS
  on). It does not use `app.bypass`, so one bug can't mix two workspaces' invoices.
- **Fair limits:** each workspace has its own rate limits and its own backoff. A workspace whose
  credentials fail is paused and its owner told, without slowing the others.
- **On site:** the same job, run by a loop in `mizan_server/runner.py` next to the backup.

### D7. What the owner sees, in Arabic
- **On each sale:** a badge with the ETA state:
  - «لم تُرسل بعد»
  - «تحتاج بيانات»
  - «في انتظار التوقيع»
  - «مقبولة من المصلحة ✓»
  - «مرفوضة: اضغط للتفاصيل»
  - «ملغاة»
  - «رفضها العميل»

  Valid invoices print the ETA UUID and a QR of `publicUrl`.
- **The «الفواتير الإلكترونية» screen** has the tabs تحتاج بيانات / في الانتظار / مرفوضة / مقبولة /
  ملغاة, with a count on each. «إعادة الإرسال» needs `eta:resend`.
- **Errors in plain words.**
  - Mizan asks ETA for Arabic messages (ETA says messages come "in the user's preferred language"
    [S4]; whether `Accept-Language: ar` does it is **uncertain**).
  - Mizan's own map translates the common `propertyPath` and code pairs into advice, e.g. «كود
    الصنف EG-… غير مسجل لك لدى المصلحة: سجّله من أكواد المصلحة» or «الرقم الضريبي للعميل غير
    صحيح». ETA's raw text stays one click away for the accountant.
  - Messages are written for the owner, not the developer, and every one has an English version.
- **Alerts.** A notification for every refusal. A daily digest of the documents still waiting.
  Banners when the signer is offline, the token is missing, the certificate is expiring, or the
  credentials have failed.
- **Strict mode** (off by default). When it is on, confirming a B2B invoice whose data is missing
  is refused, with the reason. When it is off, the sale goes through and waits in «تحتاج بيانات».

### D8. Credit notes, cancellations, rejections
- **A return** (full or partial) of a sale that went to ETA becomes a **credit note** `c` with
  `references=[the invoice's uuid]`. Its lines are the returned lines, carrying the same codes and
  the amounts Mizan stored (ADR-014 D6 already makes returns proportional). It waits until the
  invoice is `valid`. A return of a sale from before go-live is sent without a reference, which v1.0
  allows (`references` is optional [S6]) **(confirm in pre-production)**.
- **Cancelling an invoice ETA accepted:**
  - Mizan's «إلغاء» first calls ETA's cancel with a reason chosen from ETA's wording («بيانات المشتري
    خاطئة» / «بيانات الفاتورة خاطئة»). The call needs no signature, so it happens there and then.
    The local cancellation commits only if ETA accepts.
  - `OperationPeriodOver` → «انتهت مهلة الإلغاء لدى المصلحة: اعمل مرتجع (إشعار دائن) بدل الإلغاء».
  - `ActiveReferencingDocuments` → «ألغِ إشعار الدائن المرتبط أولاً».
  - Before Mizan offers «إلغاء» at all, it reads the cancellation window from the workflow
    parameters.
- **Cancelling before it was sent** drops the queued row.
- **The buyer rejects:** the document becomes `rejected_by_buyer`. The owner is told, with the
  buyer's reason. The sale stays as it is, because accounting is the owner's call. The owner can
  then cancel and reissue, or (later) decline the rejection.
- **Debit notes** (Phase 6). Mizan has no "price went up" document yet. It will get one, «إشعار
  مدين» on a sale, when an owner needs it.

### D9. Onboarding (one guided page, Arabic first)
1. **«هل أنت ملزم؟»** Links to ETA's two inquiry pages, and the choice e-invoice / e-receipt /
   both.
2. **Taxpayer data.**
   - The RIN, taken from `tax_number` (already validated).
   - The registered name, exactly as ETA has it.
   - The activity codes, chosen from ETA's list [S7], bundled with Arabic names and searchable.
   - For each branch (showroom warehouse), the ETA branch ID with a picture of where the portal
     shows it [S16-branch], and its structured address.
3. **«سجّل النظام على بوابة المصلحة».** Steps with screenshots for registering an ERP in the
   taxpayer profile and copying the **client ID and both secrets**, which the portal shows once. The
   owner pastes them in, and Mizan logs in on the spot and says whether it worked.
4. **Signing.**
   - Download Mizan Signer, plug in the token, and pair it with the code.
   - «توقيع تجريبي» signs a dummy hash and checks that the certificate's RIN matches and has not
     expired.
5. **Item codes.** D4, with a counter: «٢٣ منتج بدون كود».
6. **Dry run.** Mizan builds, validates (R4's equations, rerun locally) and signs the last 10 sales
   **without sending them**, and lists what would fail.
7. **Go-live date.** From then on every confirmed sale is queued. Optionally, sales from the last
   days that ETA still accepts can be sent too.

### D10. Who receives what
- **The customer is `B` and has a tax number:** always an e-invoice.
- **Walk-in and `P` customers** follow `eta_profile.b2c_policy`:
  - `receipt` when the workspace is named in an e-receipt decision (Phase 5);
  - `invoice_p`: an e-invoice to a person, with the national ID required above the threshold;
  - `none`: nothing is sent.
- **The accountant chooses the policy.** It is a legal question, and Mizan must not guess.
- **`F` customers:** export invoices (Phase 6).

### D11. Deployment modes
| Mode | Signing | ETA calls | Jobs |
|---|---|---|---|
| Cloud | Mizan Signer on any PC of the shop | From the API server | `eta_sync` every 5 min, plus soon-after-commit |
| Desktop (one PC) | **Embedded** in mizan-server (PKCS#11 on the same PC; no agent) | From mizan-server; documents wait while offline | The runner loop |
| LAN | The agent on the PC with the token, pointing at the LAN server | From the LAN server | The runner loop |
| BYODB (ADR-009, not built) | As cloud | As cloud | As cloud, binding each external database |

An on-site install that is offline for days builds up a backlog. The ETA screen shows «لم ترسل منذ
3 أيام: اتصل بالإنترنت». The invoice age limit (R9) is what eventually forces the owner to act.

### D12. e-Receipts (Phase 5): what is different
- **One ETA POS device per Mizan workstation.** Each is registered on the portal, and the owner
  pastes its serial, pre-shared key and credentials. A LAN or cloud workspace with three cashier
  PCs therefore has three chains.
- **The chain is kept on the server.** When a sale is confirmed, the queue row takes the device's
  `last_uuid` under a row lock, computes the receipt UUID (R7) and moves the head of the chain. The
  printed receipt then carries the right QR straight away.
- **Sales made offline** get their UUIDs when they reach the server, in arrival order. Their paper
  receipt, printed offline, has no QR. Whether that is acceptable is **uncertain**. If ETA says no,
  the chain moves into the browser: the device computes it, and the server checks it.
- **Batches** go out every few minutes, at most 500 receipts. The 24-hour window means the
  5-minute job is required, not optional.
- **Fixing an invalid receipt** resends it with `referenceOldUUID` and keeps the chain (R7).
- **Late receipts** need a late-submission request on the portal. Mizan tells the owner when one
  is needed.
- **Returns** become return receipts with `referenceUUID`.
- **The receipt type** comes from the activity: retail and the general shop → Receipt `s` or Retail
  Receipt; restaurant and café → Coffee & Restaurant; salon and services → General Services; clinic
  → Professional. **(The mapping must be confirmed against the types ETA allows each taxpayer's
  activity code.)**
- **Buyers** default to `P` with no ID. The national ID becomes required at EGP 150,000 or more.
- **Payment methods:** cash → `C`, card → `V`, wallet/InstaPay → `O`
  **(check how ETA wants wallets coded)**.
- **The QR in the receipt template** replaces the TLV placeholder when ETA is active, and only
  then.

### D13. Testing
- **Offline, in CI (no network):**
  - the serializer against ETA's published JSON and XML samples, byte for byte;
  - the CMS structure against ETA's parsed sample, using a test key in **SoftHSM2** through
    PKCS#11, so the agent code runs in CI with no token;
  - golden builder tests for VAT included and excluded, invoice discounts, zero-rated and exempt
    lines, partial returns, and weighed quantities;
  - R4's equations, reimplemented as the local pre-check and tested;
  - receipt UUIDs and chains, including the resend case;
  - a **fake ETA server** (FastAPI) that replays recorded answers: 202 with partial rejections,
    422 and 429 with Retry-After, 503, a lost answer, invalid after a poll, a refused cancellation,
    ActiveReferencingDocuments;
  - RLS tests: the worker never reads another workspace's rows.
- **Pre-production, on this workstation only, never on the production server:**
  - a script submits an invoice, a credit note, a cancellation, a deliberately invalid document,
    a duplicate and a burst (to see the rate limit), each against Mizan's own pre-production
    taxpayer;
  - the same for receipts: a chain of 3, an invalid middle receipt resent, and a return;
  - the pre-production root CA is configured per environment and never turned off globally.
- **With a real token** on a Windows PC: pairing, the PIN, unplugging, a wrong PIN, and an
  expired certificate (from the provider's test certificates, if they have any).
- **The owner's acceptance in the browser:** AR and EN, phone and desktop. The onboarding page, the
  codes screen, a sale's ETA badge, a refusal explained in Arabic, a cancellation refused after the
  window.

## Phases and rough sizes
One engineer, in weeks. Each phase ships and is tested before the next.

| Phase | What | Size |
|---|---|---|
| **0. Spike and access** | An issue for ETA. Pre-production access for a Mizan test taxpayer. The serializer and a CAdES signature with a real token on Windows. One invoice valid in pre-production. Settle the rounding question, `references` without a reference, the B2C threshold, the windows (R9) and 0.9 vs 1.0 | 1–2 (most of it waiting for ETA) |
| **1. Data and onboarding** | `platform/secrets`; customer tax fields (contacts); `eta_profile`, branches, activity codes, units; item codes (import, GS1 from barcodes, EGS requests, Excel); the onboarding page up to the dry run | 2–3 |
| **2. B2B e-invoices** | Outbox listeners, builder, local pre-check, `Signer` interface, **Mizan Signer v1** (Windows), submitter, status sync, Arabic errors, the ETA screen and badges, `eta_sync` cron, the fake ETA server | 4 |
| **3. Corrections** | Credit notes from returns, cancellation through ETA, buyer rejections, nightly reconciliation, `publicUrl` QR on the invoice PDF, certificate expiry alerts | 2 |
| **4. On site** | The embedded signer in mizan-server (desktop), the agent against a LAN server, the runner loop, offline backlog warnings | 1–2 |
| **5. e-Receipts** | POS devices, receipt 1.2 and return receipt, the per-device chain, the QR on the thermal receipt, batches in the 24 h window, resends, late-submission guidance, the receipt type per activity | 3–4 |
| **6. Later (on request)** | Debit notes, export documents, the inbox of received documents and rejecting them, WHT T4 per customer, other tax types, ETA callbacks, the intermediary role (`onbehalfof`), remote signing providers | — |

B2B e-invoices live for a first owner: about **10–12 weeks** after Phase 0 has ETA access.

## Risks
1. **ETA access is slow.** Getting pre-production for a software vendor, test certificates and
   answers can take weeks. That is why Phase 0 starts first and the fake ETA server keeps the work
   moving.
2. **Rounding.** VAT included and rounded to the piastre may fail ETA's equations (D6 step 2).
   This is the main technical risk. Phase 0 settles it.
3. **Tokens and drivers.** Each provider uses a different token, PKCS#11 DLL and PIN policy. Windows
   updates break drivers, and the token gets unplugged. The agent must make each of these failures
   obvious, in Arabic. We start with the tokens of the providers our first owners use.
4. **The signer is offline**, so invoices pile up and then meet ETA's age limit. Banners, a daily
   digest, and a backlog count on the dashboard.
5. **Certificates expire every year and representatives change.** Expired means refused. Alerts at
   30 and 7 days. The certificate's RIN is checked on every pairing.
6. **Data quality.** Customers without tax numbers and products without codes leave invoices stuck
   in «تحتاج بيانات», and EGS approval takes days. Import existing codes first, and start code
   requests during onboarding, before go-live.
7. **Security.**
   - An attacker who pairs a rogue agent could sign for a shop. The defences: one-time pairing
     codes, device keys, an agent that refuses jobs for another RIN, a local log, and a
     notification for every new pairing.
   - Leaked ETA secrets: encrypted at rest (D3), never sent to the browser, rotatable.
8. **Multi-tenancy.** One workspace's bad credentials or burst must not slow the rest. Per-workspace
   tokens, backoff and pauses (D6). No `app.bypass` in the ETA worker.
9. **ETA changes or is down.** The SDK was last updated in 2022–23 but the platform still changes
   (receipt versions were retired). Read the document types and workflow parameters at run time.
   Keep the version in each row. Treat 503 as normal.
10. **e-Receipt timing.** The 24 h window and the chain per device. Offline POS and paper receipts
    without a QR (D12) are the open legal point.
11. **Liability.** The owner remains the taxpayer. Mizan must not suggest that a document was
    "sent" until ETA says `valid`, and the UI uses ETA's words for each state.
12. **Shared files.** The customer form (contacts), the invoice PDF template, the thermal receipt
    template and `mizan-cron.sh` are touched in Phases 1–5. Each of those PRs names them.

## What the owner must provide
- **ETA portal access:** the taxpayer administrator account for a test company (Phase 0), then
  for each pilot shop.
- **A pre-production request to ETA** for Mizan as a software vendor. The contacts page is
  `sdk.invoicing.eta.gov.eg/contacts/`. We need a test RIN and test eSeal certificates, if ETA or a
  provider issues them.
- **An eSeal USB token** with its PIN, from Egypt Trust, MCDR, Fixed Misr or El-Delta, for a pilot
  company, and a Windows PC to plug it into. Tell us the token model and provider.
- **For each pilot shop:** the RIN, the registered name exactly as at ETA, the activity code(s),
  the ETA branch ID and address of each branch, and the ERP **client ID and secret** (pre-production
  and production).
- **The item codes they already have** (GS1 codes, or the EGS Excel files they uploaded), or
  agreement for Mizan to request EGS codes, with the GPC brick for each product group.
- **For e-receipts:** confirmation that the shop is named in a decision, its POS device
  registrations (serial, pre-shared key, credentials for each cashier PC), and the receipt type
  ETA allows for its activity.
- **An Egyptian accountant to decide:**
  - the B2C policy (D10);
  - the subtypes for zero-rated and exempt goods;
  - whether one EGS code can cover a category;
  - WHT on sales;
  - how wallets are coded on receipts.
- **Decisions:** strict mode on or off, the go-live date, who pays for the token, and whether
  Phase 2 may change the invoice PDF and receipt templates.

## Open questions for the owner
1. Should Phase 0 start now, by asking ETA for pre-production access? It is the long pole.
2. Which pilot shop, and which token provider does it use?
3. One EGS code per product (safest) or per category (fewer approvals)? The accountant decides.
4. Zero-rated sales at home. Which T1 subtype does the accountant want: V010 at 0 %, or V001/V002
   only for exports?
5. Is strict mode on by default for B2B customers?

## Alternatives considered
- **The ETA toolkit or a third-party middleware (signing and submitting for us).** It would save
  writing the serializer and the CMS. But it is .NET or Docker per POS, holds one SQLite per
  device, adds a vendor and a fee per invoice, and still needs a token near the PC. We keep the
  serializer and CMS in our own code: they are small, and ETA's samples define them exactly. The
  toolkit stays a reference for the receipt rules.
- **Signing in the browser.** Browsers can't reach a PKCS#11 token without a native helper, which
  is the agent anyway.
- **Mizan as an ETA intermediary** (one Mizan registration with `onbehalfof`, plus Mizan's `S`
  signature). It spares owners the ERP registration step, but each document still needs the
  issuer's `I` signature, so the token problem stays. It needs Mizan to register as an intermediary
  with ETA. Phase 6.
- **Sending the invoices as XML.** JSON matches the API, the receipts (which are JSON only) and our
  code. There is no reason to carry two formats.

## Consequences
- ETA is a module the owner switches on. It reads what sales and VAT already store and changes
  neither. A refusal never undoes a sale; it shows up as a task for the owner.
- Mizan gains a secret store, structured tax identities on customers, and a cron every 5 minutes.
  Other integrations can use all three.
- A small native program (Mizan Signer) joins the installers and needs its own releases and
  support for Windows token drivers.

## Sources
All consulted on 2026-12-23. The SDK's front page says "Last Update Date: 08-12-2022". Its newest
release note is dated 22-08-2023.

- [S1] Getting started: integration approach, ERP registration, eSeal, Ministerial Decision 188/2020. https://sdk.invoicing.eta.gov.eg/start/
- [S2] Login as taxpayer system: OAuth2 client credentials, 1 h tokens, `onbehalfof`. https://sdk.invoicing.eta.gov.eg/api/01-login-as-taxpayer-system/
- [S3] Document types and versions (0.9 without signature validation; receipt 1.2). https://sdk.invoicing.eta.gov.eg/types/
- [S4] Submit, cancel, reject, get submission, document details, search; integration practices. https://sdk.invoicing.eta.gov.eg/einvoicingapi/ · https://sdk.invoicing.eta.gov.eg/einvoicingapi/01-submit-documents/ · https://sdk.invoicing.eta.gov.eg/einvoicingapi/02-cancel-document/ · https://sdk.invoicing.eta.gov.eg/einvoicingapi/03-reject-document/ · https://sdk.invoicing.eta.gov.eg/einvoicingapi/11-get-document-details/ · https://sdk.invoicing.eta.gov.eg/integrationpractices/
- [S5] Invoice v1.0 structure and signature validation rules. https://sdk.invoicing.eta.gov.eg/documents/invoice-v1-0/
- [S6] Credit note v1.0 (`references`). https://sdk.invoicing.eta.gov.eg/documents/credit-note-v1-0/
- [S7] Activity type codes. https://sdk.invoicing.eta.gov.eg/codes/activity-types/
- [S8] Tax types and subtypes; unit types; payment methods. https://sdk.invoicing.eta.gov.eg/codes/tax-types/ · https://sdk.invoicing.eta.gov.eg/codes/unit-types/ · https://sdk.invoicing.eta.gov.eg/codes/payment-methods/
- [S9] Receipt v1.2 structure; receipt issuance FAQ (UUID, chain, QR, limits, 24 h, 150,000 EGP, signing disabled). https://sdk.invoicing.eta.gov.eg/documents/receipt-v1-2/ · https://sdk.invoicing.eta.gov.eg/receiptissuancefaq/
- [S10] Document validation rules (validators, line and total equations). https://sdk.invoicing.eta.gov.eg/document-validation-rules/
- [S11] Create EGS code usage. https://sdk.invoicing.eta.gov.eg/api/09-create-egs-code-usage/
- [S12] Search published codes; get code details. https://sdk.invoicing.eta.gov.eg/api/12-search-published-codes/ · https://sdk.invoicing.eta.gov.eg/api/13-get-code-details-by-item-code/
- [S13] API governance and rate limiting. https://sdk.invoicing.eta.gov.eg/apigovernance/
- [S14] Signature creation, document serialization, the parsed CAdES-BES sample. https://sdk.invoicing.eta.gov.eg/signature-creation/ · https://sdk.invoicing.eta.gov.eg/document-serialization-approach/ · https://sdk.invoicing.eta.gov.eg/files/parsed-cades-bes.txt
- [S15] e-Receipt decisions (230/2022, 38/2024, phases 1–9 up to 361/2025) and the inquiry pages. https://eta.gov.eg/ar/content/qrarat-alalzam-baltaml-balaysal-alalktrwny · https://www.eta.gov.eg/ar/ereceipt-inquiry · https://eta.gov.eg/ar/einvoice-inquiry
- [S16] e-Invoice phase 8 (decision 323/2022), e-invoice decisions; environments FAQ; branch codes. https://eta.gov.eg/en/node/312 · https://eta.gov.eg/ar/content/qrarat-alalzam-bmnzwmt-alfatwrt-alalktrwnyt · https://sdk.invoicing.eta.gov.eg/faq/ · https://sdk.invoicing.eta.gov.eg/codes/branch/
- [S17] eReceipt API (authenticate POS, submit receipts) and the integration toolkit. https://sdk.invoicing.eta.gov.eg/ereceiptapi/01-authenticate-pos/ · https://sdk.invoicing.eta.gov.eg/ereceiptapi/02-submit-receipt/ · https://sdk.invoicing.eta.gov.eg/toolkit/home/
- [S18] ITIDA e-signature: the licensed providers. https://www.itida.gov.eg/English/Pages/E-Signature.aspx (list as summarised by a secondary source, 22 Nov 2026: https://sog.eg/en/blog/electronic-signature-egypt-decree-467-2024-e-seal-business-systems)
- [S19] Decree 467/2024, the amended e-signature regulations: remote control of the key, FIPS 140-2/140-3 Level 3 for devices. Secondary summary: https://sog.eg/en/blog/electronic-signature-egypt-decree-467-2024-e-seal-business-systems **(read the gazette text before relying on it)**
- [S20] Law 6/2025, the simplified regime, and its link to e-invoices and e-receipts. Secondary, **uncertain**: https://seg-audit.com/en/blog/egypt-simplified-tax-regime-law-6-2025 · https://eg.daraudit.com/en/countries/egypt/knowledge/eg-tax-simplified-regime-einvoice-condition
