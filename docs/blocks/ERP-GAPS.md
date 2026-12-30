# ERP gaps: what the ERP must add for the four reference sites

Accepted with [ADR-021](../decisions/ADR-021-section-types-themes-and-one-editor.md) on 2026-12-25. Companion to [CATALOGUE.md](CATALOGUE.md). Nothing here is built.
The reference inventories and the owner's decisions are in the design repository [Mizan-corp/mizan-design](https://github.com/Mizan-corp/mizan-design/tree/0348b7a) (private; links pinned to commit `0348b7a`).

The public sites are only as good as the records behind them. This document lists what Mizan's ERP is
missing to run allwirya.live (electronics shop + repair, **AW**), Dentop (dental clinic, **DT**), ZAYMO
(streetwear, **ZY**) and Jeanzy (denim with promotions, **JZ**): missing modules, the three activity
packages with their variants (ADR-010), missing features with what exists today, and the ERP screens
these flows pass through.

- **Code:** master `574b511d`, line references re-checked at `d4422aeb` (25 Dec 2026). Backend paths are relative to `system/core/backend/app/` unless they start
  with `website/` or `system/`. `GEN/` = `activities/general/modules/`, `INV/` = `GEN/inventory/`,
  `site/` = `platform/site/`, `WAPI/` = `website/backend/website_api/routers/`, `FE/` =
  `system/erp/frontend/src/`.
- **Effort:** S ≤ 2 days, M ≤ 1 week, L ≤ 3 weeks, XL more. Estimates assume today's patterns
  (TenantScoped models, numbered migrations, consent-gated storefront readers, server-rendered pages).
- **Milestones** ([PLAN.md](PLAN.md)): **M0** urgent fixes, **M1** site foundation, **E1** ERP foundation (runs
  beside M1), **M2** commerce, **M3** services, booking and tracking, **M4** content and accounts, **M5**
  acceptance run, **M6** the electronics template, **M7–M9** Dentop, ZAYMO, Jeanzy.

## 1. Summary, in build order

| Id | Gap | Needed by | Exists today | Effort | Depends on | Milestone |
|---|---|---|---|---|---|---|
| G1 | Country profile per workspace | all | none; Egypt hard-coded | M (site and commerce), L (whole ERP) | – | E1 |
| G2 | Website orders: exact money, tenant safety, numbering, payment state | AW ZY JZ | float money, random numbers | M | – | E1 |
| G3 | Stages per record type, shipped by activity variants | AW DT ZY JZ | fixed tuples | M | G4 | E1 |
| G4 | One typed field system for records (with sensitive fields) | AW DT JZ | three parallel systems; owner API removed | M | – | E1 |
| G5 | English fields on the records sites show | all | a few `name_en` columns | M | – | E1 |
| G6 | Website permissions split by area | all | one `site.manage` | S | – | E1 |
| G7 | Customer messages and owner alerts | all | none to customers | L | G1 | M2 (orders), M3 |
| G8 | Visitor analytics per workspace | all | Mizan's own site only | M | – | M1 |
| G9 | Product variants (options × values) | ZY JZ (AW formats) | none | L | G2 | M2 (model), M8 |
| G10 | Typed attributes per category, facets | AW JZ | untyped specs | M | G4 | M2 |
| G11 | Categories, brands, tags, product type | AW ZY JZ | two levels, no English, no image UI | S–M | G5 | M2 |
| G12 | Stock states: low stock, notify-me, the warehouses that feed the site | AW JZ ZY | in / on order / out | S–M | G7 | M2 |
| G35 | Lead time for products sold to order («متاح بالطلب») in the delivery window | AW | zone days only | S–M | G12, G13 | M2 |
| G13 | Delivery by region with days and limits | AW ZY JZ | zones with fee, free-above and days | S | G1 | M2 |
| G14 | Payment methods: manual methods, confirmation, per-method discount | AW JZ | cash on delivery hard-coded | M | G2 | M2 |
| G15 | Returns, exchange and warranty settings; return requests | AW ZY JZ | static policy copy | S (settings), M (requests) | G3 | M2, M8 |
| G16 | Promotions and coupons | JZ | suspended coupon model | M (site), L (with POS) | G2, G9 | M9 |
| G17 | Size charts and fit rules per product type | ZY JZ | none | M | G9, G11 | M8 |
| G18 | Saved products: guest wishlist, compare, recently viewed | AW ZY JZ | signed-in wishlist | S–M | G10 | M2 |
| G19 | Digital products and waitlists | AW | none (private files exist) | L | G14, G30 | M4 |
| G20 | Special-order requests with a quote | AW | Help Desk enquiry | M | G3, G23 | M3 |
| G21 | What is on the site: per-record flag, no 200 cap | AW ZY JZ | lists P and C, cap 200 | S–M | owner decision | M2 |
| G22 | Services catalogue fields | AW DT | Help Desk offerings | M | G5 | M3 |
| G23 | Service requests with code and secret link | AW | enquiries without code | S–M | G3 | M3 |
| G24 | Repairs module: tickets, quotes, approvals, history | AW | fixed 6-step site tracker | L | G3, G4, G7 | M3 |
| G25 | Appointments: public booking with slots | DT | staff-only clinic scheduling | L | G4, G26, G27, G30 | M3 (engine), M7 |
| G26 | Staff public profiles | DT | doctors are users | S | G5 | M3 |
| G27 | Structured hours, exceptions, branches | AW DT | free text | M | G1 | M3 |
| G28 | Content: articles (guides, blog) | AW DT | none | L (M minimal) | G5 | M4 |
| G29 | Reviews and testimonials | AW DT JZ | typed quotes | S–M (L with Google sync) | – | M4 |
| G30 | Visitor accounts and verification | all | phone code, owner reads it | M | G1, G7 | M4 |
| G31 | Forms inbox with custom fields | all | fixed four fields, 200 cap | M | G7 | M4 |
| G32 | Newsletter subscribers with consent | ZY JZ | none | S | – | M4 |
| G33 | Business profile settings | all | scattered | S | G1 | E1 |
| G34 | Assistant (chat with booking actions) | DT | none | XL | G25 | later |

## 2. Gaps in detail

### G1. Country profile per workspace
- **Needed for:** phone validation and `wa.me` numbers, money formatting, governorates for delivery,
  business days and the time zone for booking windows (DT computes "tomorrow" in UTC today), VAT
  defaults, the site's default languages (ADR-021 D14).
- **Today:** the workspace record has no country, currency or time zone (`platform/tenancy/models.py:14-44`).
  Time zone is `TZ_NAME = "Africa/Cairo"` (`platform/tenancy/clock.py:16`); VAT is Egypt's
  (`platform/settings/vat.py:28`); visitor accounts accept only `+20` (`WAPI/public_accounts.py:91-112`);
  phone matching uses the last 10 digits (`site/phone_match.py:19`); Help Desk enforces a 10-digit tail
  (`GEN/helpdesk/models.py:77`); checkout phones are not normalised (`WAPI/public_cart.py:478-485`); the
  ERP prints «ج.م» through `moneyEGP` (`system/core/frontend/src/lib/format.ts:14-15`, about 191 call
  sites) and in literals (`FE/activities/general/modules/website/WebsiteDelivery.tsx:94`, `WebsiteOrders.tsx:64`).
  Public pages already share one formatter, `money_display` (`framework/storefront_values.py:47`), with a
  fixed table of Arabic currency names. No governorate list exists in the backend.
- **Add:** `platform/settings/countries/eg.json` (currency and format, phone code, national format,
  mobile prefixes, validation, 27 governorates AR/EN with ids, time zone, weekend, week start, VAT
  default, default languages); a `country` on the workspace (default `eg`); one `phone.normalize()` and
  one `money.format()` (today's `money_display`, reading the profile) used by every site path. The ERP-wide currency and time-zone rewrite (191 UI call
  sites, ledger day boundaries) is the L part and can follow; only Egypt ships.
- **Effort:** M for the profile and the site and commerce readers; L for the whole ERP.

### G2. Website orders: exact money, tenant safety, numbering, payment state
- **Today:** `StorefrontOrder` and its items store money as `Float` (`GEN/storefront/models.py:75-79`,
  `:107-113`); the checkout computes in `Decimal` and writes `float(...)` (`WAPI/public_cart.py:622-633`);
  order numbers are `ORD-YYYYMM-<random 1000–9999>` with no unique constraint (`public_cart.py:607`,
  `models.py:52`), a 50 % chance of a collision at about 112 orders in a month; the storefront tables
  subclass `Base`, not `TenantScoped`, and `storefront_order_items` has no `tenant_id`
  (`models.py:14,45,96-119`); `payment_method="cod"` and `payment_status="unpaid"` are fixed
  (`public_cart.py:627-628`); status can jump anywhere (`GEN/storefront/service.py:13-29`).
- **Add:** `numeric(14,2)` columns; `TenantScoped` models with `tenant_id` and RLS on items; per-workspace
  sequential codes through `platform/archive/numbering.py:47` `next_number` with a format per record type (AW: `WO-YYMM-0001`,
  `WR-`, `WQ-`) and `UNIQUE (tenant_id, code)`; a 128-bit `access_token` per order (ADR-021 D15);
  `payment_status` (`unpaid`, `awaiting_payment`, `paid`, `refunded`) apart from the fulfilment stage;
  stage history (G3); lines that can carry a variant id (G9).
- **Effort:** M. Do it before manual payments (G14) and before any shop goes live.

### G3. Stages per record type, shipped by activity variants
- **Owner decision:** pipelines come with the activity variant; the owner renames or hides stages.
- **Today:** every lifecycle is a hard-coded tuple: `MAINTENANCE_STEPS` (`site/models.py:166`),
  `ORDER_STATUSES` (`GEN/storefront/service.py:13`), Help Desk `TRANSITIONS`
  (`GEN/helpdesk/enquiries.py:164`), clinic and salon statuses in model comments. `variant.json` has no
  stage concept; the `workflow` module is planned.
- **Add:** a small stage engine in `framework/stages.py`:
  - a record type declares its **stage set** in its module's standard variant; an activity variant can
    replace it (`variant.json` key `stages`, below);
  - repair tickets have **one list** (`ONE_LIST`, the module's standard variant): an activity chooses the words, the order
    and which stages it shows, never an id of its own, and says neither open nor closed otherwise than the list. A ticket at a
    stage its activity doesn't show (the shop changed activity) is still named, found and counted;
  - each stage: `id`, `name` / `name_en`, `kind` (`open`, `active`, `waiting`, `done`, `cancelled`),
    `public` (the step of the visitor's status rail it maps to, or `null` to hide it from visitors;
    customers always see a closed stage, `done` or `cancelled`),
    `notify` (send the customer message for this stage, G7), `required` (cannot be hidden);
  - transitions: forward to any later visible stage, back one stage with a note, cancel from any open
    stage; anything else is refused; every move writes an event (who, when, public note, internal note);
  - the owner can rename (AR/EN) and hide non-required stages in the module's settings screen; ids never
    change, so reports and the public rail stay stable.
- **Used by:** website orders (G2), service requests (G23), repair tickets (G24), appointments (G25),
  return requests (G15).
- **Effort:** M.

### G4. One typed field system for records
- **Today:** three parallel systems: activity-variant fields stored in `extra` JSON
  (`framework/fields.py:28-33`, records `product, sale, sale_line, customer, supplier, purchase_line`,
  types `text|number|date|boolean|select`, numbers coerced to float), workspace fields whose owner API was
  removed (`platform/settings/designer.py:1-6`), and product specs `attribute_defs` / `product_attributes`
  with `value varchar(120)` (`INV/models/product.py:133-158`). `extra` is queried with `->>` and `ILIKE`,
  which its GIN index cannot serve (pharmacy router, retail POS hook). Sensitive fields need masking in
  exports (SYSTEM-REVIEW R19).
- **Add:** one field declaration with types `text`, `long_text`, `number` (decimal), `money`, `date`,
  `bool`, `choice`, `multi_choice`, `reference` (another record), `structured` (a JSON shape validated by a
  schema the variant ships, e.g. the dental chart); `sensitive: true` (masked in lists and exports without
  a privacy permission); `public: true` (may be shown on the site, e.g. a ticket's device model); records
  extended to `repair_ticket`, `appointment`, `service_request`, `website_order`, `site_customer`; owner
  fields restored (add, rename, hide) on top of variant fields; expression indexes for `searchable` ones.
  Product specs stay their own table (G10) but use the same type list.
- **Effort:** M.

### G5. English fields on the records sites show
- **Today:** English exists for products' names, brands, specs, Help Desk offering names and delivery
  zones only. No English for categories, subcategories, product descriptions, service descriptions,
  clinic departments or services. Product `description` is a one-line input
  (`FE/activities/general/modules/inventory/screens/ProductsPage.tsx:413`). In the ERP's own UI only
  the sign-in screen uses the i18n hook; other screens keep their strings inline or in per-feature files.
- **Add:** `*_en` columns (the pattern already used) on categories, subcategories, product description
  (rich text), services (summary, body, FAQ), staff profiles, articles; one form control that shows
  Arabic and English side by side; the site's fallback rule (ADR-021 D11) and a "missing English" count
  in the editor's publish list.
- **Effort:** M.

### G6. Website permissions split by area
- **Today:** one permission `site.manage` gates publishing, orders, delivery, customers and their sign-in
  codes, repair tickets and messages (`site/manifest.json:14-19`). A counter clerk who moves repair stages
  can also publish the site and read sign-in codes.
- **Add:** `site.design` (edit and publish), `site.orders`, `site.customers`, `site.messages`,
  `site.settings` (payments, delivery, analytics ids); module permissions for repairs, requests and
  appointments.
- **Effort:** S.

### G7. Customer messages and owner alerts
- **Today:** email goes to owners and staff only (`platform/notifications/service.py:72`); WhatsApp sends
  only sign-in codes through a self-hosted gateway (`site/code_sender.py`); the WhatsApp gateway only queues
  rows that nothing sends (`integrations/whatsapp_gateway/router.py:57-89`); no SMS; no owner alert on a new
  order, request or message (`WAPI/public_cart.py`, `public_forms.py`, `public_requests.py`).
- **Add:** per-workspace channels (email sender, WhatsApp number through the gateway, SMS later); message
  templates per event and language (order placed, confirmed, shipped, delivered; ticket received, quote
  sent, ready; appointment confirmed, reminder; request received; return approved), each with `{tokens}`
  and the secret link; a send log with retries; owner alerts for new orders, bookings, requests and
  messages. Until a sending channel is set up, every template is also a prepared `wa.me` link the staff
  clicks (AW works that way today, [allwirya-blocks/INVENTORY.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/allwirya-blocks/INVENTORY.md) §6.2).
- **Effort:** L.

### G8. Visitor analytics per workspace
- **Today:** `platform/site_analytics` counts Mizan's own marketing site in a platform table with no
  tenant (`models.py:15-24`); shop sites count nothing; the Simple Studio's «النهارده في موقعك» lists
  records only (`site/simple/today.py`).
- **Add:** ADR-021 D12: a `TenantScoped` daily counter table, the beacon at `/_m/a`, server-side counts
  for orders, bookings and tickets, the owner's GA4 and Meta Pixel ids, and a report in the ERP's Website
  screen.
- **Effort:** M.

### G9. Product variants
- **Needed:** ZY (size × colour, sold-out sizes, `?variant=`), JZ (77 products, 966 variants, up to
  6 × 7, one SKU per colour shared by its sizes, 787 variants with their own photo), AW book formats.
- **Today:** none. `Product` is one flat SKU (`INV/models/product.py:42-119`); stock, sales, purchases,
  cart and order lines key on `product_id` (18 columns); cart rows are `{"p": id, "q": qty}`
  (`site/models.py:121-141`). The only stock-below-product pattern is pharmacy batches through the
  `inventory.after_movement` hook.
- **Add (owner, 25 Dec 2026: child products; a `variant_id` on every line table would be XL):** variants as
  child `products` rows (`parent_id`,
  `option_values`), so every table keeps working; option sets with translated, unique value names and a
  swatch (colour or photo crop) per value; a matrix generator in the product form; per-variant SKU or
  barcode (a shared SKU allowed per colour), price, compare-at, stock, photos; the site groups children
  under the parent, the picker crosses out unavailable combinations, the cart and order lines store the
  variant; POS scans resolve to the variant; Excel import of variants; the publication cap counts parents.
- **Effort:** L.

### G10. Typed attributes per category and facets
- **Today:** workspace-wide, untyped specs shown on cards and the product page
  (`INV/storefront/catalog.py:428-439`); listing filters are only the query, categories, brands, price range,
  in stock, sort and page (`INV/storefront/catalog.py:61-76`).
- **Add:** a type per spec (`number` with unit, `choice` with allowed values, `bool`, `text`), an
  attribute set per category ("laptops: CPU, RAM GB, storage GB, screen inch"), facets with counts from
  attributes, variant options, brand, price, sale and availability, URL state, compare rows (G18).
- **Effort:** M.

### G11. Categories, brands, tags and product type
- **Today:** two fixed levels; `Category.image_url` exists but the ERP screen edits name and code only
  (`FE/activities/general/modules/inventory/screens/CategoriesPage.tsx:14-37`); tiles return
  `{id, slug, name, count}` (`INV/storefront/catalog.py:486-491`). Brands have names only. No tags.
- **Add:** category English name, slug per language (JZ), description, image and photo upload, order,
  "featured"; an optional third level or parent links (JZ Men › Jeans › Slim); brand logo, slug,
  description, page; product tags that drive badges and rules (JZ: New Arrivals, Best Seller, Last Pieces,
  Not-on-Sale); a `product_type` (cut) that size charts and fit rules hang on (G17).
- **Effort:** S (M with deeper trees).

### G12. Stock states
- **Today:** one rule (`INV/storefront/stock.py:25-41`): in stock, available to order (stock not counted, or
  backorder allowed per product) and out of stock; stock is the
  sum of all warehouses (`INV/storefront/stock.py:59-77`); `reorder_level` is internal.
- **Add:** a low-stock threshold (site shows «باقي N» at ≤ 3 by default, JZ), which warehouses feed the site, notify-me lists per product
  or variant (ZY back-in-stock; AW books «نبّهني»), never raw stock counts in public pages (JZ exposes them).
  The lead time of products sold to order is G35.
- **Effort:** S, and M for notify-me (needs G7).

### G13. Delivery by region
- **Today:** `SiteDeliveryZone` with name AR/EN, fee, `free_above`, active, order and delivery days
  (`days_min`, `days_max`, v151), ≤ 50 zones (`site/models.py:144-160`, `site/delivery.py`); pickup is one
  address.
- **Add:** zones made of governorates from the country profile (JZ: 6 groups from 45 to 75 EGP; ZY 80 EGP,
  3–5 days; AW a home zone of 50 EGP and 120 elsewhere), a shop-wide free-delivery
  threshold (ZY 1,999, JZ 1,500), a minimum order, cash on delivery allowed per zone and up to a maximum
  total; a product's lead time is added to the zone's days (G35).
- **Effort:** S.

### G14. Payment methods
- **Today:** checkout is cash on delivery only (`WAPI/public_cart.py:627-628`); Paymob is owner billing
  only (`integrations/paymob/service.py`); InstaPay and Fawry are planned shells; completed website orders
  are sales whose money is still to collect, in `cod_receivable` (`GEN/sales/services/orders.py`).
- **Add (ADR-021 D13):** a commerce setting listing `cod`, `pickup_cash` and owner-defined manual methods
  (InstaPay, wallet, bank transfer, card on delivery): name AR/EN, icon, account detail, instructions with
  tokens, an optional reference number (screenshots off by default), zones, active, an optional discount (JZ prepaid −5 %); orders by a manual method
  start `awaiting_payment`; the owner confirms or rejects; the payment posts to the ledger account mapped to
  the method (a `PaymentWallet`, `GEN/finance/models/payment_wallet.py:14-25`). Paymob (#65) later as a
  `gateway` method.
- **Effort:** M.

### G15. Returns, exchange and warranty
- **Today:** site kit policies are static AR/EN copy (`activities/retail/site_kit.json`). The shop's
  warranty and returns lines are free text in the store setting `site_promises` (`site/delivery.py:28-31`),
  and a product's own warranty text (`products.warranty`, `warranty_en`, v152) wins over the shop's line.
- **Add:** settings: return days, exchange days, conditions, who pays return delivery, refund time,
  maximum exchanges, warranty default months and terms. They feed the policy section, product-page
  callouts and FAQ (ADR-021, [CATALOGUE.md](CATALOGUE.md) C8, C9). Return and exchange **requests** from the account
  (JZ) with stages (G3) and a link to the sales return (`RET-` numbering exists).
- **Effort:** S for settings, M for requests.

### G16. Promotions and coupons
- **Today:** compare-at price only (`INV/models/product.py:88-90`); coupons exist only in the suspended
  storefront module (`GEN/storefront/models.py:120-136`, not mounted); checkout writes
  `discount_amount=0.0`; `pricing` and `loyalty` are planned.
- **Add:** a promotion record `{name AR/EN, type (percent, amount, tiered by quantity, buy X get Y, free
  delivery), tiers, eligibility (categories, tags, products, excluded tags), starts, ends (in the
  workspace time zone), combinable, channels (site, POS)}` and coupons; every display derives from it
  (offer bar, product note, price after discount, cart line tag, "add N more", savings) and stops at the
  end date. JZ's New Year offer is the test case.
- **Effort:** M for the site; L if shared with POS.

### G17. Size charts and fit rules
- **Add:** per product type (or per product or colour): rows = sizes, columns = measurements in cm with
  "approximate" flags, a how-to-measure image; fit rules (size ladder, weight and height ranges); a
  reference-brand conversion (JZ: Zara EU). The `size-guide` section and the size facet read them.
- **Effort:** M.

### G18. Saved products
- **Today:** wishlist for signed-in visitors only (`site/models.py:265-285`, `site/wishlist.py`).
- **Add:** a guest list (cookie-keyed like carts) merged into the account at sign-in (ZY, JZ); compare
  (≤ 3, AW); recently viewed (12 stored, 8 shown, AW and ZY) as a cookie list, refreshed against current
  prices.
- **Effort:** S (guest wishlist), M (compare and recently viewed).

### G19. Digital products and waitlists
- **Needed:** AW books: formats (print, e-book, free) each with price, availability and files; a free
  download; «نبّهني» for coming soon; grants of 30 days / 5 downloads (paid) and 7 days / 3 downloads
  (free).
- **Today:** none; private file storage exists (`framework/files.py:306-344`).
- **Add:** `is_digital` products (as variants, G9), private files, entitlements created when the order is
  paid (G14), expiring signed links with a counter, the account's downloads tab (G30), waitlists with
  export.
- **Effort:** L.

### G20. Special-order requests
- **Needed:** AW «اطلب أي جهاز أو قطعة» (today a WhatsApp prefill), and an orderable version: brand,
  model, budget, note → request → quote → order.
- **Today:** Help Desk enquiries carry name, phone, service and note only (`GEN/helpdesk/models.py:48-77`).
- **Add:** a request type with typed fields (G4), stages (G3) and a quote that turns into a website order.
- **Effort:** M.

### G21. What is on the site
- **Today:** the owner picks published products and categories as lists P and C, capped at 200 each
  (`INV/storefront/provider.py:27`, `INV/storefront/router.py:19-20`). JZ alone has 77 products and 46
  collections; with variants as child rows the cap must count parents.
- **Add (owner, 25 Dec 2026):** a per-record «يظهر في الموقع» flag on products, categories and services
  with an "everything" option, replacing the lists and the cap.
- **Effort:** S–M.

### G22. Services catalogue fields
- **Needed:** AW services (category with icon and order; summary and body; price rule `fixed | from |
  quote` with a text for "free diagnosis"; options with price deltas; starting prices; warranty days;
  duration; primary action `request | repair | recovery`; headline; SEO title and description with
  `{price}`; FAQ); DT services (home tagline, home order, show on home, booking mode `online | call`,
  steps, duration, photo).
- **Today:** Help Desk offerings with a name and description in both languages, an icon of their own,
  publication consent, and a price shown when consented (`GEN/helpdesk/storefront/prices.py`). `price_kind`
  (`20261228_01_service_price_kind.sql`) is the price rule: `starting_at`, `fixed` (0 is «مجانًا») or `quote`. No categories, no flags.
- **Add:** the fields above, presentation flags (`featured`, `popular`, `flagship`, `spotlight`), a
  photo, price lines, linked articles, duration and staff for bookable services (G25).
- **Effort:** M.

### G23. Service requests with code and secret link
- **Today:** a site request lands as a Help Desk enquiry (`new | contacted | closed`, no code, no token).
- **Add:** a `WQ-YYMM-0001` code, an access token, the chosen service and option, stages (`new`,
  `contacted`, `quoted`, `done`, `closed`), listing in the visitor's account, an owner alert.
- **Effort:** S–M.

### G24. Repairs module (bench repair tickets)
- **Needed (AW):** a public booking in 4 steps creates the ticket; code `WR-YYMM-0001` and a 24-byte token;
  device fields; quote (price, ETA text, note) that the customer approves or declines on the tracking page;
  events with public notes; staff status changes with an optional customer message; print view; tracking
  by code + phone or by the secret link, with no enumeration and per-code rate limits.
- **Today:** `SiteMaintenanceRequest` in the site platform (`site/models.py:163-217`): staff create the
  ticket, 6 fixed steps, code + phone lookup returning a one-time token, no quote, no history, no link to
  stock or sales (`site/maintenance.py`, `WAPI/public_track.py:137`). The `maintenance` activity's
  `field_service` is on-site dispatch, not a bench (`activities/maintenance/modules/field_service/models.py`).
- **Add:** a `repairs` module in `activities/maintenance/modules/repairs/` that absorbs the site tracker;
  stages from the activity variant (G3); device and intake fields from the variant (G4); quotes with parts
  and labour lines; parts taken from inventory (`apply_movement`); an invoice through sales on delivery;
  repair warranty; durable token links; customer messages (G7); the account's tickets tab (G30). Its
  site sections (`booking-form`, `status-lookup`, `status-tracker`) ship with the module (ADR-021 D3).
- **Effort:** L.

### G25. Appointments: public booking with slots
- **Needed (DT):** 6 bookable and 2 call-only services; one doctor as the bookable resource; a weekly
  schedule with a slot length per day and date overrides (custom times, day off); a public slots endpoint
  (`date → [{time, available}]`, telling "no slots" from "all taken"); lead time (tomorrow) and horizon
  (+60 days) in the clinic's time zone; guest or account; contact verification; statuses; the doctor's
  agenda; patient cancel; reminders.
- **Today:** `clinic` has doctor rosters (`ClinicDoctorSchedule`, weekday, start, end,
  `slot_minutes`), overlap checks and `GET /schedule/slots`, but booking is staff-only and needs a full
  `ClinicPatient` (`activities/healthcare/modules/clinic/models.py:62-104`,
  `routes/scheduling.py:62-286`, `router.py:969-1054`); dates and times are strings and the fee is a float
  (`models.py:92-96`); no holidays; doctors are workspace users. The salon has durations but no engine.
- **Add:** an `appointments` engine in `GEN/` (the planned `scheduling` module, ADR-006) that clinics and
  salons share: bookable services (duration, buffer, price, staff), resources (staff, chairs), weekly
  schedules and exceptions per resource and per branch (G27), slot search, holds with expiry, public
  booking with a light customer record (name, phone, verified or not), stages (G3), reminders (G7), visitor
  cancel and reschedule within a window, typed columns. `clinic` keeps clinical records and
  links appointments to patients when they arrive.
- **Effort:** L (XL if salon and gym move onto it in the same step).

### G26. Staff public profiles
- **Add:** a public profile per staff member (photo, name, title, bio, links; AR/EN; bookable or not;
  order), separate from the workspace user, used by `team` and the booking picker.
- **Effort:** S.

### G27. Structured hours, exceptions and branches
- **Today:** the Simple Studio's hours section is free text with a maps link
  (`site/simple/sections.py:62-63`); warehouses have no address or hours (`INV/models/warehouse.py:17-29`).
  DT publishes two hour texts that contradict each other and its own slots.
- **Add:** weekly hours with exceptions per workspace and per branch, the week start (AW starts on
  Saturday), "open now", `LocalBusiness` data; branches with address AR/EN, phone, WhatsApp, map and hours,
  linked to a warehouse and a pickup point. Booking (G25) and the `contact` section read the same hours.
- **Effort:** M.

### G28. Content: articles
- **Needed:** AW guides (category, body in Markdown with headings, FAQ, related guides, linked products and
  services, a CTA target, reading time, English optional per article); DT posts (title, excerpt, body,
  category, cover, author, published).
- **Today:** no articles, blog or content module exists in the code.
- **Add:** a `content` module: articles with categories and tags, cover, author, rich body AR/EN, FAQ,
  links to records, SEO fields, draft / published / scheduled, sitemap and RSS entries.
- **Effort:** L (M without links and scheduling).

### G29. Reviews and testimonials
- **Today:** the Simple Studio's reviews section is typed text (`site/simple/sections.py:36-38`).
- **Add:** review records (name, rating, text, date, source link, language, published, order); curated
  testimonials (tag, quote, screenshot, channel; JZ); product reviews with moderation and verified buyer
  later; aggregate rating with `AggregateRating` data from 3 reviews (AW rule); optional Google Business
  Profile sync (L).
- **Effort:** S (owner-entered and curated), M (product reviews), L (Google sync).

### G30. Visitor accounts and verification
- **Today:** phone-code accounts only, Egyptian numbers only; by default the owner reads the code in the
  ERP and tells the visitor (`site/code_sender.py`); accounts show orders, addresses and the wishlist;
  `SiteCustomer` is not linked to ERP customers (`GEN/contacts/models/party.py:13-30`).
- **Add (ADR-021 D15; owner, 25 Dec 2026):** sign-in by a one-time code over WhatsApp, an optional email and
  no passwords; verified contacts, profile edit, the link to the ERP customer, record linking on a
  verified contact and claim by code + token, tabs for orders (with detail), bookings, tickets, requests,
  downloads, returns and saved products.
- **Effort:** M (the tabs ride on G19, G23–G25).

### G31. Forms inbox
- **Today:** fixed fields (name, email, phone, message, `site/render.py:817-873`); inbox of the newest 200
  without paging (`site/forms.py:38-54`); no owner alert.
- **Add:** custom fields per form (G4 types), subject, status (`new`, `read`, `archived`), search and
  paging, assignment, owner alert (G7), export.
- **Effort:** M.

### G32. Newsletter
- **Add:** subscribers (email or phone, language, consent text and time, source page), unsubscribe link,
  export.
- **Effort:** S.

### G33. Business profile settings
- **Add, in one place:** name, logo, phones, WhatsApp number with greeting and preset questions (ZY),
  email, address with map link and coordinates, socials, Google review link (AW «قيّمنا»), commercial
  register and tax number for the footer. Today these are spread over site settings, site kits and free
  text.
- **Effort:** S.

### G35. Lead time for products sold to order («متاح بالطلب»)
- **Today:** a product without counted stock, or one allowed to backorder, is «متاح بالطلب» (BackOrder) by
  the one availability rule (`INV/storefront/stock.py:25-41`), but products carry no lead time. The only
  days Mizan knows are the delivery zone's (`days_min`, `days_max`, v151, #475; `site/models.py:158-159`).
  The product page's delivery line (`site/shop_render.py:1122`) and the checkout's options (`:1181`) print
  those zone days through `days_text` (`:684`), so a product that must first be ordered from a supplier
  promises the same 1–2 days as one on the shelf.
- **allwirya.live:** each product sold to order has its own lead time (`leadTimeDaysMin/Max`, shown as
  2–4 or 2–5 days), used instead of the shop's in-stock days; out of stock shows no promise
  ([allwirya-blocks/INVENTORY.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/allwirya-blocks/INVENTORY.md) §6.1, "Lead time", and the product page's delivery date range).
- **Add:**
  - `lead_days_min` and `lead_days_max` on products (0–60, nullable, one may stand for the other), with
    a shop default for products sold to order; a child product (G9) may set its own. The ERP product
    form labels it as the time to get the item ready to ship («مدة تجهيز المنتج لو مش موجود»).
  - One function, beside `availability()`, that every public path calls: an in-stock line promises the
    zone's days; a line sold to order promises the zone's days plus its lead time (minimum plus
    minimum, maximum plus maximum); out of stock promises nothing. A cart ships as one order, so the
    cart and checkout promise the zone's days plus the longest lead time among the lines sold to order.
  - The product page shows the window for the zone the visitor chose, or "from N days" until one is
    chosen; the checkout recomputes it when the zone changes; the order stores the promised window, so
    editing a lead time later never changes what a customer was told.
  - When copying allwirya.live (M5), its figures are the whole wait inside Suez; the lead time entered
    is that wait minus the home zone's days, or the promise grows by the zone's days.
- **Effort:** S–M.

### G34. Assistant (later)
- DT's chatbot answers from services, hours and FAQ and books inside the chat. It needs G25 and a
  retrieval and actions layer; it is not part of the milestones in [PLAN.md](PLAN.md).

## 3. Activity packages and their variants (ADR-010)

ADR-010 puts each activity in `activities/<id>/` with `activity.json` and, per module it adapts,
`variants/<module>/variant.json` (fields, settings, terms). Two keys are added by this work:

- **`stages`** (G3): stage sets per record type, which the owner can rename and hide.
- **`option_sets`** (G9): the product options an activity starts with (fashion: size ladders and colours).

Each activity also gets a `site_kit.json` in the new `mizan.site-kit.v1` format (page, template and group
presets, section presets, the default theme; [PLAN.md](PLAN.md) M1-36) and a site theme in `themes/` (ADR-021 D8). Today no activity is close to these three: the
nearest are `retail` (no own modules), `maintenance` (field service), `healthcare` (clinic, dentistry is a
default department) and `ecommerce`. Only 3 of 161 `variant.json` files declare fields,
and only 3 of 161 hook files hold code ([SYSTEM-REVIEW.md](SYSTEM-REVIEW.md) R20).

New activities must not repeat today's prototype problems: every route checks a permission
([SYSTEM-REVIEW.md](SYSTEM-REVIEW.md) R7), money is
`Numeric`, dates are dates, foreign keys are real, and sales post to the ledger.

### 3.1 «محل صيانة وإلكترونيات» (electronics shop + repair), id `electronics_repair`

```json
{"id": "electronics_repair", "family": "commerce", "name": "محل صيانة وإلكترونيات",
 "name_en": "Electronics shop and repair",
 "modules": ["pos", "inventory", "sales", "purchases", "finance", "hr", "helpdesk", "repairs", "website"],
 "optional": ["content", "reviews", "digital_products"],
 "variants": {"inventory": "electronics_repair", "repairs": "electronics_repair",
              "helpdesk": "electronics_repair", "website": "electronics_repair"},
 "terms": {"item": "منتج", "items": "منتجات", "ticket": "جهاز في الصيانة", "tickets": "أجهزة في الصيانة",
           "service": "خدمة", "request": "طلب خدمة"},
 "settings": {"ticket_code": "WR-{YYMM}-{seq4}", "request_code": "WQ-{YYMM}-{seq4}",
              "order_code": "WO-{YYMM}-{seq4}", "quote_valid_days": 7, "diagnosis_free": true,
              "warranty_days_default": 90},
 "branding": {"site_theme": "tech"}}
```

| Variant | Fields (G4) | Settings | Stages (G3) |
|---|---|---|---|
| `inventory` | product: `condition` choice (`new`, `used`, `refurbished`), `warranty_months` number, `box_contents` long_text AR/EN. Attribute sets seeded per category (G10): laptops (CPU, RAM GB, storage GB, screen inch, GPU), components (type, capacity, speed), phones (storage, RAM, colour), accessories (kind, compatible with) | low stock 3; lead days 0 | – |
| `repairs` | ticket: `device_type` choice (laptop, desktop, phone, tablet, printer, other), `brand`, `model`, `serial` (IMEI), `accessories` multi_choice (charger, bag, battery, cable, box), `problem` long_text, `media_type` and `important_data` (data recovery), `handover` choice (`dropoff`, `pickup` + address), `device_password` **sensitive**, intake photos | quote validity, diagnosis fee or free | `received` (public 1) → `diagnosis` (2) → `quote_sent` (3, waiting, notify) → `approved` / `declined` (3) → `waiting_parts` (4, waiting) → `repairing` (4) → `ready` (5, notify) → `delivered` (6, done); `cancelled` (cancelled); `returned_unrepaired` (done) |
| `helpdesk` | request: `service`, `option`, `company`, `budget` money | – | `new` → `contacted` → `quoted` → `done`; `closed` |
| `website` | order: none | order code format; free delivery threshold | `new` → `confirmed` (notify) → `ready` (notify) → `delivered`; `cancelled` |

Site kit: the allwirya.live structure as presets (home, shop, category, product, cart, checkout, order,
services, service, repair booking, track, ticket, guides, guide, about, warranty, privacy, shipping,
returns, contact, account), built from the workspace's own records, with the `tech` theme «تقني داكن»
(navy and signal blue, ADR-021 D8).

Missing before it is real: G2, G3, G4, G9 (book formats only), G10, G12–G14, G22–G24, G28, G29, G30.

### 3.2 Dental clinic, id `dental_clinic`

```json
{"id": "dental_clinic", "family": "health", "name": "عيادة أسنان", "name_en": "Dental clinic",
 "modules": ["clinic", "appointments", "helpdesk", "finance", "hr", "website"],
 "optional": ["content", "reviews", "pos", "inventory"],
 "variants": {"appointments": "dental_clinic", "clinic": "dental_clinic", "website": "dental_clinic"},
 "terms": {"customer": "مريض", "customers": "مرضى", "booking": "موعد", "bookings": "مواعيد",
           "staff": "طبيب", "service": "علاج", "services": "علاجات"},
 "settings": {"slot_minutes": 30, "lead_days": 1, "horizon_days": 60, "guest_booking": true,
              "verify_contact": "whatsapp", "reminder_hours": [24, 2]},
 "branding": {"site_theme": "clinic"}}
```

| Variant | Fields (G4) | Settings | Stages (G3) |
|---|---|---|---|
| `appointments` | appointment: `teeth` structured (per tooth: `state` `healthy` / `needs_work` / `in_progress` / `completed`, `condition`, `remaining_visits`, history), `chief_complaint` long_text, `urgent` bool, `first_visit` bool | slot length per weekday, lead time, horizon, cancel window, call-only services | `requested` (public 1) → `confirmed` (2, notify) → `arrived` (3) → `in_chair` (3) → `completed` (4, done); `cancelled`; `no_show` |
| `clinic` | patient: `date_of_birth`, `medical_alerts` **sensitive**, `insurance_note` | dentistry department on by default | clinic statuses stay as built |
| `website` | – | booking form fields, whether an account is required | – |

The dental chart is a `structured` field with a visual editor shipped by the variant (an ERP screen in
`FE/activities/dental_clinic/variants/appointments/`); the patient sees it read-only in the account. Site
kit: the Dentop structure (home, about, services, service, booking, contact, blog, post, account,
privacy, terms) with the `clinic` theme; four languages are allowed by the site document (ADR-021 D11).

Missing before it is real: G3, G4, G5, G7, G25, G26, G27, G28, G29, G30.

### 3.3 Fashion retail, id `fashion_retail`

```json
{"id": "fashion_retail", "family": "commerce", "name": "محل ملابس", "name_en": "Fashion retail",
 "modules": ["pos", "inventory", "sales", "purchases", "finance", "hr", "website"],
 "optional": ["promotions", "reviews", "content"],
 "variants": {"inventory": "fashion_retail", "website": "fashion_retail", "sales": "fashion_retail"},
 "terms": {"item": "قطعة", "items": "قطع", "collection": "تشكيلة"},
 "settings": {"low_stock": 3, "exchange_days": 14, "return_days": 14, "max_exchanges": 2},
 "branding": {"site_theme": "street"}}
```

| Variant | Fields (G4) and options (G9) | Settings | Stages (G3) |
|---|---|---|---|
| `inventory` | option sets: `size` with ladders (XS–4XL, 24–44 waist) and `colour` with translated, unique names and swatches; product: `product_type` (cut) reference, `gender` choice, `fabric`, `care` long_text AR/EN, `model_info` (height, weight, size worn) | one SKU per colour allowed; size chart per product type (G17) | – |
| `website` | order: none | free delivery threshold; COD; prepaid discount | `new` → `confirmed` (notify) → `shipped` (notify, carrier link) → `delivered`; `cancelled`; `returned` |
| `sales` | return request: `reason` choice (size, colour, defect, other), `wanted_variant` reference | return rules (G15) | `requested` → `approved` (notify) → `received` → `exchanged` / `refunded` (done); `rejected` |

Site kit: ZAYMO-like and Jeanzy-like presets (home with hero, category circles, rails, lookbook, size
finder; collection with chips and the filter sheet; product with the size guide; cart with progress
lines), with the `street` theme and a second editorial theme.

Missing before it is real: G2, G3, G4, G9, G11, G12, G13, G14, G15, G16 (JZ), G17, G18, G21.

## 4. ERP screens on these paths: problems seen in the code

| Area | Problem | Evidence | Fix |
|---|---|---|---|
| Website tab | Seven unrelated sections on one scrolling page, no sub-routes or deep links | `FE/activities/general/modules/website/WebsitePage.tsx:137-152` | Routed screens: Site, Orders, Bookings, Repairs, Requests, Messages, Customers, Delivery and payments, Analytics |
| Website orders | Only the newest 50 orders are reachable; no search, filter, pager or order detail (lines, address, notes never shown); status is a raw `<select>` allowing any jump with no confirmation or history | `WebsiteOrders.tsx:77`, `:206-279`, `:262-274`; `siteOrders.ts:70`; the API already supports `status_filter`, `search`, `page` (`site/orders.py:143-168`) | List with filters and paging, an order page, stage buttons (G3) with confirmation and history, print and WhatsApp message |
| Permissions | `site.manage` covers publishing, orders, sign-in codes, repairs and messages | `site/manifest.json:14-19` | G6 |
| Products | One long modal for every field; description is a one-line input with no English; two product editors with different fields (ERP and Simple Studio); legacy `size/material/company` accepted but invisible | `ProductsPage.tsx:390-476`, `:413`; `FE/platform/site/simple/edit/Products.tsx`; `INV/schemas/product.py:65-68` | One product page with sections (identity, prices, stock, photos, variants, attributes, site), rich description AR/EN; the editor links to it instead of a second form |
| Categories | Name and code only; no image, no English name, though the API accepts `image_url` | `CategoriesPage.tsx:14-37` | G11 |
| Money | «ج.م» hard-coded and `moneyEGP` everywhere | `format.ts:14-15`, `WebsiteDelivery.tsx:94`, `WebsiteOrders.tsx:64` | G1 |
| Repairs | Step labels duplicated from the backend; no ticket edit; no quote | `WebsiteMaintenance.tsx:39-72` | G24 screens read stages from the server |
| Messages | Inbox capped at 200 with no paging | `site/forms.py:48` | G31 |
| Layout | Three Website screens have no layout for narrow widths | `WebsiteCustomers.tsx`, `WebsiteSubmissions.tsx`, `WebsitePublishedProducts.tsx` use no `sm:`/`md:`/`lg:` classes; `WebsiteOrders.tsx` uses 10 | Use the shared list layout |
| Data fetching | Hand-written fetch clients with `useEffect` in the Website tab beside React Query in inventory | `siteOrders.ts`, `siteMaintenance.ts` | React Query everywhere |
| Clinic, salon, field service | 1,100+ line single-file screens with no error states; string ids, string dates, float money | `FE/activities/salon/modules/salon/SalonSpaPage.tsx` (1,123), `FE/activities/maintenance/modules/field_service/FieldServicePage.tsx` (1,179); `activities/salon/modules/salon/models.py:14-45` | Split by screen with `ListState` and error boxes when each activity is productised |
| Sector checks | A hard-coded per-sector module list makes the menu show modules that do not exist (36 of 59 ids) | `system/erp/frontend/src/stores/modules.ts:125-147` | Delete it; read `activity.json` (needed before new activities ship) |
| i18n | Only the sign-in screen uses the i18n hook (`useTranslation` from `@/i18n`); other screens keep strings inline or in per-feature files; Simple Studio strings are split by work round (`round5Strings.ts`, `phase3Strings.ts`) | `FE/platform/core/screens/LoginPage.tsx`; `FE/platform/site/simple/` | Strings by subject; Arabic-first with English keys for the screens touched by this work |

## 5. Order

Slice by slice in [PLAN.md](PLAN.md) (E1-01…07, M2-01…19, M3-01…14, M4-01…09).

1. **E1, beside the site foundation:** G2, G6, G1 (profile and site readers), G4, G3, G5, G33.
2. **M2 commerce:** G21, G11, G10, G12, G35, G13, G14, G7 (orders), G18, G15 settings,
   G9 (the model; the picker ships with ZAYMO).
3. **M3 services:** G22, G23, G24, G7 (tickets and requests), G27, G20, G25 (engine) with G26.
4. **M4 content and accounts:** G28, G29, G30, G19, G31, G32.
5. **With the reference sites:** G25 complete and the dental chart (Dentop, M7); G9 picker, G17, G15
   requests (ZAYMO, M8); G16 promotions (Jeanzy, M9).
6. **Later:** G34, Paymob (#65), Google review sync, the ERP-wide currency and time zone (G1, L part).
