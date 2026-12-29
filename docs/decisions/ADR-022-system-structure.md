# ADR-022: System structure: endpoints, module boundaries and dependencies

## Status
Accepted 2026-12-28. It writes down the owner's structure decisions of 27 Dec 2026 ("Round 5" in the
design repository's `DECISIONS.md`). The four questions it left open are answered at the end. Built so far:
repairs, step 1 (D4, #574), and platform staff (D5b, #577). In review: the CI guard (D8, #582) and a completed
order as a sale (M2-20, #601).

Extended the same day by the owner's decision that a module carries everything of its own: D9 to D13.

It changes two rules: the `/modules/<module_id>` prefix in [MODULE_STANDARD.md](../MODULE_STANDARD.md) and
[API_STANDARDS.md](../API_STANDARDS.md) §5. Folders (ADR-010), activation (ADR-006) and `/ext/v1`
(ADR-007) stay as they are. [PLAN.md](../blocks/PLAN.md) says when each slice is built.

## Context
Measured on master `dfec4c19` from the running route table, the manifests and the imports:

| What | Today |
|---|---|
| ERP API routes | 1,015, under 83 top-level segments |
| Paths that start with their module's id | 449, and 32 more under `/modules/<id>` |
| `/site` | 97 routes from 4 owners: site 81, inventory 11, helpdesk 3, core 2 |
| Finance and inventory | spread over 10 and 9 segments |
| Routes with a response model | 79, of which 32 are a bare `dict`: 47 name their fields |
| Same method and path registered twice | `GET` and `POST /hospitality/housekeeping`, by `hospitality` and `housekeeping`; the second never runs |
| Platform files that import an activity's module | 27, of which 19 are in `platform/site` (one hides it in a string) |
| Module imports missing from the manifest | 21 pairs of modules |
| Signed-in module routes (889) | 145 check their own module; 355 check that any module of the activity is on; 389 check no module |

Four things are business problems, not only untidy code:

- **A website order never becomes a sale.** Completing it posts to the books
  (`accounting/posting/site_orders.py`), but no `sales` row is made, and the sales reports read only `sales`.
- **One person is two records.** `site_customers` (website accounts) and `customers` (the ERP) are not
  linked. `storefront_orders.customer_id` holds a website account's id, not a customer's.
- **Repairs live in the website.** Tickets are `site_maintenance_requests`, in `platform/site`.
- **The platform's admin was a user of a customer's workspace.** Deleting that workspace deleted him (D5b).

## Decision

### D1. A path is module, model, record, action
```
/<module>/<model>                        GET list · POST create
/<module>/<model>/{id}                   GET · PATCH · DELETE (only what may really be deleted)
/<module>/<model>/{id}/<action>          POST, a verb: archive, confirm, return
/<module>/<model>/{id}/<lines>           a record's own lines or history
/<module>/<model>/summary                a read over the whole list
```
`POST /inventory/products/{id}/archive` · `GET /finance/safes/{id}/transactions` · `POST /sales/invoices/{id}/return`

- **Module** is the manifest's `id`, with `-` for `_` (`field_service` → `/field-service`).
- **Model** is the plural name of a record the module owns. A module never serves another module's records.
- **No `/modules/` prefix.** Ids are already unique. `/modules` stays the module centre's own address.
- **The platform's engines** aren't modules and keep a short reserved list: `auth`, `account`, `users`,
  `authz`, `settings`, `print`, `archive`, `notifications`, `billing`, `uploads`, `updater`, `tenants`,
  `platform`, `ext`. No module may take one of these as its id (none does today).
- **The import engine** answers under the record's own path: `/inventory/products/import/…`.

The core ERP's new addresses:

| Module | Today | Target |
|---|---|---|
| `inventory` | `/products` `/stock` `/categories` `/subcategories` `/brands` `/collections` `/barcodes` `/product-specs` `/site/module-settings/inventory` | `/inventory/products`, `/inventory/stock`, `/inventory/categories`, …, `/inventory/site-settings` |
| `contacts` | `/customers` `/suppliers` | `/contacts/customers`, `/contacts/suppliers` |
| `sales` | `/sales` `/invoices` `/site/orders` `/site/delivery` | `/sales/invoices`, `/sales/orders`, `/sales/delivery-zones` |
| `pos` | `/shifts` `/pos/scan` | `/pos/shifts`, `/pos/scan` |
| `purchases` | `/purchases` | `/purchases/orders` |
| `finance` | `/safes` `/wallets` `/expenses` `/expense-vendors` `/financial-categories` `/financial-ledger` `/periods` `/reports/ledger` | `/finance/safes`, `/finance/wallets`, …, `/finance/categories`, `/finance/ledger`, `/finance/periods` |
| `reporting` | `/reports` `/export` `/admin/overview` | `/reporting/…` |
| platform | `/permissions/{user_id}` and `/audit-log`, both served by finance today | `/users/{id}/permissions`, `/settings/audit-log` |

### D2. What we take from Odoo
Sources (Odoo 19): [manifests](https://www.odoo.com/documentation/19.0/developer/reference/backend/module.html),
[controllers](https://www.odoo.com/documentation/19.0/developer/reference/backend/http.html),
[JSON-2 API](https://www.odoo.com/documentation/19.0/developer/reference/external_api.html),
[module layout](https://www.odoo.com/documentation/19.0/contributing/development/coding_guidelines.html).

| Odoo | Mizan | Why |
|---|---|---|
| A module is one folder: models, controllers, views, security, data, tests | **Adopt** (we have it, ADR-010) | One owner for each record |
| `depends`: what a module uses or changes must be named, and loads first | **Adopt, and enforce in CI** | Ours is checked for existence, not against the code |
| Link modules (`auto_install`): `sale_crm` joins `sale` and `crm`, and neither knows the other | **Adopt the idea, not the extra modules** (D5) | Hooks and events already do this |
| Paths name the model, then the method: `/json/2/res.partner/search_read` | **Adopt the order**, with the module in front | The address tells you the owner |
| One generic route that calls any public method of any model | **No** | It rests on Odoo's access rules at model, record and field level. Ours are per route: a permission, a typed request and a tenant filter, each reviewed and swept in CI |
| Controllers choose any URL, and a module may override another's | **No** | That is how we got 83 segments. Variants and hooks adapt a module |
| One shared `res.partner` for customers, suppliers and website users | **Adopt "one person"**; customers and suppliers stay two tables | The same person as customer and supplier is rare, and merging them touches every balance |

### D3. A module that isn't installed has no endpoints
- The loader adds the check when it mounts a module, so no route can forget it. It asks for **that** module.
  "Any module of the activity" ends: a screen that needs a second module declares it in `dependencies`.
- The answer is **404** with `code: "module_not_installed"`, not today's 403: for that workspace the address
  doesn't exist. The app shows the same "turn it on in the module centre" message from the code.
- Always-on modules pass by definition. Of the modules with no check today, a workspace can really be without
  three. Every route below still checks its permission and sees only its own workspace, so nothing leaks between
  workspaces; the gap is that switching the module off doesn't switch it off. **Step 2 fixes all three:**

  | Routes | What answers with the module off |
  |---|---|
  | `hr`, 22 routes with the `payroll` permission | Employees with their pay, shifts, attendance and its CSV import, advances, payroll calculation, settings and the HR log: read and write |
  | `hr`, 3 with `payroll:approve` or `payroll:pay` | Approve, pay or reopen a month's payroll. Paying takes money out of a safe |
  | `hr`, 3 printed reports (a 60-second print token) | Monthly payroll, one employee's payroll, attendance |
  | `hr`, `GET /hr/employees` | Also answers roles with an accounting permission, for journal lines |
  | `pos_hardware`, 3 · `automation_worker`, 2 | The till's printer settings · job names and the workspace's own runs |

### D4. Boundaries and target homes
**Tables keep their names.** What moves is the model class, the service and the routes. Renaming tables would
cost a migration and gain nothing.

**1. Site building: `site` (platform)**

| | |
|---|---|
| Owns | Pages, sections, themes on the site, menus, media, forms, domains and publishing: `site_pages`, `site_page_revisions`, `site_page_draft_snapshots`, `site_media`, `site_media_refs`, `site_form_submissions`, `site_settings` |
| Leaves | Orders, carts, delivery, customers and repairs (below). Module settings for the site go to their module |
| Gets from modules | Section types and data providers, registered by each module (ADR-021 D3, D19) |
| Slices | M1-04 (assembler and providers), M1-38 (the old studio's routes go) |

**2. Sales: `sales`**, one place for website, till and phone orders

| | |
|---|---|
| Owns | `sales`, `sale_items`, `sale_payments`; plus `storefront_orders`, `storefront_order_items`, `storefront_coupons`, `site_carts`, `site_delivery_zones`, `site_customer_wishlist_items` |
| Order | What the customer asked for, with stages. `source`: `website`, `phone` or `till`. Staff enter phone orders on the same screen |
| Invoice | What was sold (`sales`), with the same `source`. A till sale is an invoice directly |
| The link | Completing an order creates its invoice through the sales service, so reports, the customer's account and the books take one path. Stock left when the order was accepted, so the invoice must not take it again. Taking a completed order back cancels its invoice. `site_orders` posting stops for new orders; past entries stay as they are. Until accounts are linked (M4-04a), the invoice carries the customer staff pick, or none |
| No double counting | Below: what stops it, for orders and for the books |
| Goes away | `general/storefront`: planned, its routes aren't mounted, only its tables are used |
| Slices | M2-08 (cart), M2-09 (delivery), M2-11 (checkout), M2-13 (ERP screens). **The plan has no slice for the link between order and invoice: this ADR adds M2-20.** It goes before M2-10, which posts order payments to the books; the other way round, that posting is built twice |

What stops an order counting twice (all in M2-20, each with a test):

- **One order, one invoice.** An order has one live invoice at most: a unique index on `sales.order_id` that leaves out
  cancelled ones. A status change locks the order's row, so two people completing it make one invoice and take its
  stock once.
- **Orders completed before the release** have a `site_order` entry in the books and no invoice, and none is made for
  them. Taking such an order back reverses that entry, as before, and completing it again makes an invoice. If the entry
  still stands then (the order was taken back while accounting was off), the invoice's posting reverses it first.
- **Sales turned off** (29 Dec 2026). Completing an order, or taking a completed one back, is refused while the module
  that makes and cancels its invoice is off (`@needed`, `app/framework/events.py`). Orders completed without an invoice
  before that are listed on the Sales page, where each invoice is made when someone asks for it.
- **The books.** Nothing posts a `site_order` entry any more: a completed order posts once, through `sale.confirmed`.
  `on_site_order_reopened` stays, for the old entries only.
- **Stock and cost.** The goods left stock when the order was accepted, at the cost kept on each line
  (`unit_cost`). The invoice takes those costs and moves no stock.
- **Taking it back or returning it.** Taking the order back cancels its invoice, and cancelling the order brings the
  goods back. A return on the invoice brings them back too, so an order whose invoice has a return can't be taken back,
  and the invoice can't be cancelled apart from its order.
- **Delivery** is on the sale, not a line of it (`delivery_fee`, and its VAT): in the total, and apart from the goods in
  reports. It is other income, so it doesn't change the goods' margin.
- **Money.** M2-10 records a payment on the order; the invoice takes it over. It is never a second receipt.
- **Reports** read `sales` only. The website tab's order counts stay counts of orders and are never added to sales.

**3. Customers: `contacts`**, one record per person

| | |
|---|---|
| Owns | `customers`, `suppliers`; plus `site_customers`, `site_customer_codes`, `site_customer_sessions`, `site_customer_addresses` |
| One person | `customers` is the person. A website account is that person's way to sign in and gets a `customer_id`. Orders get a real `customer_id` too; today's column is renamed to what it is, the account's id |
| Linking | Only after the visitor proves the phone with a code, and only inside the workspace. One active customer with that phone: link. None: create one at their first order after the code (answer 3). Several: don't guess, staff choose (answer 2). A phone typed at checkout never links by itself |
| What a link shows | The visitor's orders, repairs and bookings. Never the balance, credit limit or staff notes |
| Leaves | `customer_payments` and `customer_adjustments` go to `sales`: they settle invoices, and they are why `contacts` imports `sales`, `pos` and `finance` |
| Slices | M4-04a (accounts and linking), M4-04b (the account page) |

**4. Repairs: `repairs`** (approved with E1-B; step 1 is #574, v169)

| | |
|---|---|
| Home | `activities/general/modules/repairs/`: any shop can switch it on. Electronics and maintenance start with it |
| Owns | `repair_tickets`: the table `site_maintenance_requests`, **renamed with every ticket kept**. A view with the old name serves the previous release, for one release. Later, its quotes and lines |
| Needs | Step 1: `core` only. Step 4 adds `contacts`, `inventory` (parts) and `sales` (the invoice). **Never `site`** |
| Permissions | `repairs:view`, `repairs:manage`, `repairs:price` |
| On a site | The site keeps the page, its limits and tokens, and asks a registry (`tracking.py` in the module) which ticket a code and phone open. Shown only when a site exists |
| Replaces | `/site/maintenance`, answered by the module for one release |
| Slices | E1-B step 1 (tickets), then M3-06 to M3-09; parts, labour and the invoice are step 4 |

### D5. Dependencies point one way
1. **Platform code never imports an activity's module** (`app/platform`, `app/framework`, `app/onprem`).
   The module registers with the platform through known files in its folder, which the loader collects (D10).

   Three more simply move: the shift and stock print routes to `pos` and `inventory`, and the
   user–warehouse table to `inventory`. The public website's API still calls modules by
   name; that ends with `site/public.py` (D10).
2. **A module imports only what its `dependencies`, or a feature's `needs` (ADR-024), name.** An activity's variant may also import what its `uses` names.
3. **No cycles.** Declaring today's 23 missing pairs as they are would create some: `contacts` with `sales`
   and `finance`, and `finance` with `purchases` and `accounting`. The order is:
   `contacts`, `finance`, `inventory` → `pos` → `sales` → `repairs`; `purchases` beside `pos`;
   `accounting` listens to events.
4. **A module that is always on never imports one that may be off.** The optional one registers with it.
   `accounting` gives `reporting` its profit figures. This is Odoo's link module without the extra module.

### D5b. Three identities, never one row
| Who | Table | Belongs to | Signs in at |
|---|---|---|---|
| Platform staff | `platform_staff` (v174) | Mizan, no workspace | `/admin` |
| An owner | `owner_accounts` | The workspaces they own | `/owner` |
| A workspace's user | `users` | One workspace | That workspace's address |

- One person may hold all three. They are separate rows with separate passwords and sessions, and nothing links a
  staff account to the others.
- **No flag or role on a `users` row gives platform access.** `users.is_superadmin` and the role `superadmin` stop
  being read in v174 and are dropped one release later, so a rollback locks nobody out.
- v174 copies each platform admin under the same id: password, two-step sign-in, sessions and audit log carry
  over. The old login becomes an ordinary one, and its workspace can be deleted.
- Routes that act on every workspace live on the admin API only.

**Why:** until 27 Dec 2026 the only platform admin was a user of a customer's trial workspace. Its owner could
delete the workspace and him with it, and its people could reset his password (#567 closed both).

### D6. Response contracts
- Every route declares a **response model** with named fields (`dict` and `Any` don't count), or a
  non-JSON response (`HTMLResponse`, a file) or 204.
- **The frontend's types are generated** from the API's OpenAPI description with `openapi-typescript` (types only) into one
  checked-in file. CI regenerates it and fails when it differs. Handwritten copies go as each module moves.
- Order: **sales, inventory, finance**, then the rest with their move. This changes no path, so it can go
  ahead of a module's move.
- **Adding a model can change an answer.** Checked on our FastAPI version: `{"total": 12.5, "extra": 1}` becomes
  `{"total": "12.50"}`, because undeclared fields are dropped and a `Decimal` goes out as text. So each PR compares the JSON
  before and after on the same data. Money keeps the form its screens read today until they move.

### D7. Moving, one module at a time
Each move is one PR: new paths, response models, the module's screens on the new paths, the old
paths as aliases, and the e2e, CSRF, security-sweep and docs entries that name a path.

**Old paths stay as aliases:** the same handler at the old address, hidden from OpenAPI and logged when used.
They are not redirects: a client may not repeat a `POST` after one. New paths mount before
aliases, or `/sales/{sale_id}` would catch `/sales/orders`.

**An alias goes when all three are true:** 90 days since the cloud release, at least one on-site release
has carried both paths, and the cloud log shows no use for 30 days.

| Who may be older than the API | What it calls | How it keeps working |
|---|---|---|
| An open tab or till in the cloud | Every ERP path: it runs the old app until it is reloaded | Aliases. `POST /sales` goes last: an old till sends its offline sales there, and a 404 would mark each one as a conflict to settle by hand |
| Single-device and LAN installs | Their own server. The app and the API update together, in one payload | Aliases cover tabs left open during an update. The desktop window only opens the local server |
| Those installs, calling the cloud | `POST /installations/check-in` (owner API) | **Frozen.** An install may stay on its version for years |
| Older desktop apps' updater | `/updater/{target}/{version}`, `/updates` | **Frozen** |
| Developers' servers | `/ext/v1/*` and the webhooks | **Frozen contract** (ADR-007). Its handlers may read moved models, but paths, fields and event names don't change. A new shape is `/ext/v2` |
| Scheduler | `/modules/automation/cron/{job}` (server timers and `jobs.yml`) | **Frozen** |
| Saved links and probes | `/uploads`, `/themes/assets`, `/clinic/media`, `/health`, `/version` | **Frozen** |

The first move PR adds the frozen paths to the CI guard, and a test that pins the fields `/ext/v1` answers.

**Order** (blocks come first, so a module moves when its slice reaches it):

| Step | What | Carried by |
|---|---|---|
| 1 | The CI guard (D8) | Next PR, no production code |
| 2 | The loader's module check (D3), which closes `hr`'s gap; the alias helper; the frozen list | Its own small PR, once the till's receipt settings have left `pos_hardware` (D13) |
| 3 | Response models for sales, inventory and finance (no path changes) | One PR each |
| 4 | Inventory | M2-02 |
| 5 | Sales, with orders and the invoice link | M2-20 first, then M2-08 to M2-11 and M2-13 |
| 6 | Repairs | Step 1 in #574 (v169); then M3-06 to M3-09 |
| 7 | Contacts, with accounts | M4-04a, M4-04b |
| 8 | Finance, purchases, POS, reporting | No slice carries them. One PR each, finance first |

M5 is the acceptance run and moves nothing. Prototype modules don't move: they are deleted in their own
lane, `field_service` and `real_estate` with them, or take the new paths when they are finished (`restaurant`, `kitchen_display`).

### D8. CI holds the line
A test in the required "Unit tests" check fails on:
1. the same method and path registered twice;
2. a new top-level segment that isn't the module's id (or the reserved list);
3. a new route without a response model;
4. a new import from platform code to an activity's module;
5. a new import between modules that neither `dependencies` nor a feature's `needs` names.

Today's violations are in a checked-in baseline that **only shrinks**: a new one fails, and so does a fixed
one left in the list. It can't see one module reading another's tables in raw SQL; reviews still check that.

### D9. A module carries everything of its own
The owner's decision of 28 Dec 2026: **making or changing a module never needs an edit in the core.** The core offers
contribution points (D10); a module fills them from files in its own folder, and the core finds them by the folder,
never by a name. "The core" is everything outside `activities/` and `integrations/`: platform, framework, the ERP's
frame, the site builder, and the website, owner and admin apps.

```
app/activities/<activity>/modules/<id>/
  manifest.json      names, dependencies, permissions with the roles that get them, screens, widgets, records
  models.py  schemas.py  router.py  service.py        (or models/ schemas/ routes/ services/)
  migrations/        20261228_01_cards.sql (D11)
  seed.py            sample data            jobs.py       scheduled jobs
  listeners.py       other modules' events  notices.py    notifications and what waits for an answer
  usage.py           counts for plan limits ext_records.py  its records in /ext/v1
  settings.json      settings pages and sections; settings.py only when values live elsewhere
  print/             documents: routes and templates
  site/              sections/<type>/, data.py (what blocks may read), tracking.py, public.py (public routes)
  variants/standard/ stages, extra fields and defaults an activity can change
  tests/
  ui/                index.ts, api.ts, screens/, components/, settings/, tests beside the code
    i18n/en.json     "<Arabic text>": "<English text>": Arabic is the key, so there is no ar.json
```
Only `manifest.json` is required. Platform parts (`platform/<part>/`) use the same files. `templates/`, `storefront/provider.py`
and a root `tracking.py` are today's names for `print/`, `site/data.py` and `site/tracking.py`; both are read until the module moves.

**One folder or two trees.** Today the screens are in a second tree, `system/erp/frontend/src/activities/<activity>/modules/<id>/`.

| Part | What one folder needs |
|---|---|
| vitest | Works, tried on the scratch module: one more path in `framework/registry.ts` and one in `vitest.config.ts` |
| Vite and tsc | Works, tried on the scratch module: the same path in `registry.ts`, and one in `tsconfig.json`. A planted type error is found; the build gives each of its screens and widgets its own chunk |
| Tailwind | Doesn't see the module's folder: a class used only there was missing from the built CSS. It needs a `@source` line for the modules' `ui/` folders, and the PR that moves them checks one such class in the build |
| The code itself | 100 imports that climb out with `../../` become `@app/…` |
| Python packaging, API image, on-site server | They copy every file of `app/`, so `ui/` must be left out of three places: `pyproject.toml`, `.dockerignore` for the API images, `mizan-server.spec`. Otherwise customers get our screens' source |
| Web image | Copies the modules' folders too. A change to a module's Python then also rebuilds the web image |
| SDK and community modules | Nothing. A community module is declarations in a signed package (ADR-007), with no Python or React of ours |

**Decided: one folder, in one mechanical PR, later.** The move is about 380 files and every open branch that adds a screen
would conflict, so the coordinator picks a quiet moment. That PR brings a test that no image or installer holds a file from a `ui/` folder. Until then the two trees are one module: `ui/` above is the second tree,
`manage.py module new` makes both, and `test_module_registry.py` fails when one side is missing.

### D10. Contribution points
What the core offers, and the central list each one ends. **Works** means the scratch module of D12 already does it from its own folder.

| Point | File in the module | Today | The central list that goes |
|---|---|---|---|
| Found, routes | `manifest.json`, `router.py` | Works | |
| Menu | manifest `screens` | Works | Names left in `lib/tenant.tsx`, `stores/modules.ts` |
| App pages | `ui/index.ts` `routes` | Works | Pages still written in `App.tsx`. `routeTable.baseline.json` fails for any new page today; it keeps only `App.tsx`'s own |
| Dashboard widgets | manifest `widgets`, `ui/index.ts` | Works | |
| Stage lists | `variants/*/variant.json` | Works | |
| Site sections | `site/sections/<type>/` | Works | |
| Printed documents | A route in the module with a print token; templates in `print/` | Works | Sale, purchase, stock, shift and dispatch pages in `printing/routes/` move to their modules |
| Customer tracking | `site/tracking.py` | Works | |
| Events, variants | `listeners.py`, `variants/*/hooks.py` | Works | |
| **Models** | `models.py` or `models/` | Works | |
| **Migrations** | `migrations/` (D11) | Core | `db/migrations.py`, frozen as history |
| **Settings** | `settings.json`, `settings.py`, `ui/settings/*.tsx` | Core | `SettingsPage.tsx`, `WorkspaceSettings.tsx`, `settingsStrings.ts`; `settings_schema` only shrinks |
| **Translations** | `ui/i18n/en.json` | Core | `stageStrings.ts`, `settingsStrings.ts`, `erpStrings.ts`; the catalogue leaves the Studio (`uiStrings.ts`) for `framework/` |
| Roles' first grants | manifest `permissions[].roles` | Core | `ROLE_DEFAULT_PERMISSIONS` in `permissions/roles.py` |
| Permissions that need a branch | manifest `permissions[].needs_branch` | Core | `BRANCH_PERMISSIONS`, written twice: `branches.py` and `UserBranches.tsx` |
| Records: name, extra fields, stage history, number series | manifest `records` | Core | `RECORDS`, `RECORD_LABELS` in `fields.py`; `RECORD_LABELS`, `HISTORY_FROM` in `stages.py`; `archive/numbering.py` |
| Jobs | `jobs.py`: name, when, handler | Core | `JOB_REGISTRY` in `automation_worker/runner.py`; the job names in `mizan-cron.sh` and `jobs.yml`, which ask for "what is due" instead |
| Notifications, "waiting for you" | `notices.py`: type, who by permission, link, count | Core | The checks in `notifications/router.py`, `site/arrivals.py`, `simple/today.py`, `todayModel.ts`, `lib/waiting.ts` |
| Search and commands | `ui/index.ts` `search`, `actions` | Core | `components/shell-parts.tsx` |
| Site data | `site/data.py` | Core | `site/data_reads.py`, `storefront/registry.py`, `simple/sections.py`, `simple/publish.py`, `simple/kit.py` |
| Public pages | `site/public.py` | Core | `website_api/routers/public_cart.py`, `public_requests.py`, `public_pages.py` |
| Plan limits | `usage.py` | Core | The imports in `billing/services/plan_gating.py` |
| Sample data | `seed.py`, run in dependency order | Core | The four calls in `framework/demo.py` |
| New workspace, first steps | `listeners.py` on `workspace.created`; `first_steps.py` | Core | `tenancy/service.py`, `onprem/setup.py`, `first_steps.py`, `FirstSteps.tsx` |
| `/ext/v1` records | `ext_records.py` | Core | `community/ext_api.py` |
| Tests | `tests/`, and beside the screens in `ui/` | Works | Older Python tests in `system/erp/backend/tests/` move with their module |
| Texts on plans and sign-up | manifest `name`, `description`, `sells`, written to `catalog/modules.json` by `manage.py module catalog` | Core | The module lists in `lib/plans.ts` |

- **Settings** follow the Settings design approved on 28 Dec 2026: its `settings.json` is the contribution point as it stands. The
  frame lists what it is given and names no module, page or key.
- **Two modules never share a file.** Where they meet on one screen (a page, a menu group), the page's owner declares it and
  the other adds to it by id.
- **A contribution to something absent is skipped, not an error:** a section for a page whose module is off does not show.

### D11. Each module owns its migrations
Today every migration is in one file. It has 179 entries and 6,474 lines, changed in 46 commits in the last 21 days, and five of the
eight open PRs add to its end now. The `vNNN` counter doesn't give the order either: entries ran out of number order 12 times.

- **Files:** `migrations/<yyyymmdd>_<nn>_<what>.sql`, and only `.sql`. Platform parts have the same folder.
  Recorded in `schema_migrations` as `<owner>/<file name>`, which can't meet an old `vNNN_…` id.
- **One that needs Python** is a `.sql` file holding a single line, `python:<module>:<function>`, the form the old list uses,
  with the function in the owner's own folder. The on-site server ships compiled code and no `.py` files, so a `.py` migration
  would never be found there: on-site 1.0.2 lost every module's routes to such a lookup (#632).
- **Order:** the frozen `vNNN` list first, then every file by date and number; on a tie, a dependency's before its dependants'.
- **History stays.** `db/migrations.py` keeps its entries and ids and takes no new one. A database that has them runs nothing again.
  `MIGRATIONS` stays the whole ordered list, so releases, on-site updates, readiness and the tests read it as today.
- **Refused, by a test and before the runner starts:** two files of one owner with the same date and number; a name that doesn't
  follow the form; any other kind of file, but for a README; one that creates or alters another owner's table; a `python:` line that names code
  outside the owner's folder.
- **Refused in CI, against master:** a migration already on master that was edited, renamed or deleted; a new one dated before its
  owner's newest; one dated in the future, which would force every later file of that owner to carry a false date.
- **Removing a module's folder** removes its code, never its tables: its ids become "unknown", which the runner already reports.
  Dropping tables is a migration of its own, in `platform/core/migrations/`.

**Why the date and not only the dependencies.** With "dependencies, then number", a new install runs all of `inventory` before any of
`sales`. A shop's database ran them as they were written. So when `inventory` later drops a column that an old `sales` file reads, every shop
updates well and **every new install fails**. By date, both run in the order they were
written. A file that waited in a branch can still differ by a few days; CI builds an empty database on every PR and shows it.

### D12. The test that keeps it true
Both run in the required "Unit tests", beside D8.

**(a) A scratch module.** The scaffold makes a module with one of everything in D10. The test adds it, builds its tables, uses it (opens its
list through the API, moves a stage, prints, draws its section, runs its job), then removes the folder and boots again. **It may change nothing
outside its folder.** Points marked "Core" are its list of expected failures. When one starts to work it must leave the list, and none may join.

**(b) Core files name no module.** No string, permission or import of a business module or a connector in a core file. Measured on master
`98f5c2ef` with #569 applied:

| Where | Files that name one | Import its code |
|---|---|---|
| Site builder (`platform/site`) | 37 | 18 |
| Platform and framework | 27 | 11 |
| The ERP's frame | 15 | 2 |
| The site's public API | 5 | 5 |
| Admin and owner | 4 | 3 |
| Shared frontend (`lib/plans.ts`) | 1 | 0 |
| **All** | **89** | **39** |

The list only shrinks, file by file and name by name. Marketing pages and developer docs are left out: they are content. It can't see a
table named in raw SQL; reviews still check that.

### D13. Order of moving
A contribution point is built in the first PR that needs it, and that PR moves one existing module onto it as the proof.

| Step | What | Who |
|---|---|---|
| 1 | D12's test and both lists, with #582 | This lane |
| 2 | Migrations per module (D11) | This lane, own PR |
| 3 | Models found by the loader; `models/registry.py` names only the core's own, which an on-site build can't find by looking | This lane, own PR |
| 4 | Settings: the frame and `settings.json`; Till and Stock first | Settings lane |
| 5 | Translations, then permissions and records in the manifest | This lane; the next lane that adds a role or a stage uses them |
| 6 | Jobs, notices, search, usage, sample data, `workspace.created` | With the first slice that touches each |
| 7 | Site data and public pages, the largest: 37 files | Site lane, with M1 and M2's site slices |
| 8 | One folder (D9) | One PR, at a quiet moment |

Existing modules move as other work touches them, `repairs` first: it is the newest and gets nearly everything right. D3's 404 for a
module that is off waits until the till's receipt settings leave `pos_hardware` (Settings lane, slice 3), or shops would lose them.

## Consequences
- The path names the module that owns the record. A new module needs no routing decision.
- For a while each moved module answers at two addresses. The aliases are extra routes to test and remove.
- The app changes with every move: it has about 790 lines that call the API, in 176 files.
- Sales reports will include website sales from the day M2-20 ships. Past orders are not converted, so
  reports for earlier dates don't change.

## Answers
The owner settled the first on 28 Dec 2026. The other three are this ADR's proposals, accepted for him by the
coordinator the same day.

1. **Website orders count toward the plan's monthly invoices**, once a completed order is an invoice (M2-20).
   **Nothing ever stops a sale:** past the limit every channel sells on, and the owner and managers are told
   (#594). So completing an order never asks about the limit.
2. **Several customers with the same phone:** staff choose which one the account belongs to. Nothing links until then.
3. **Nobody matches:** the customer record is created at the first order after the code, not at sign-in, so
   visitors who never buy don't fill the customer list.
4. **Old addresses stay 90 days**, with the two other conditions in D7.
