# ADR-017: The Simple Studio for shop owners

## Status
**Partly superseded on 2026-12-25 by [ADR-021](ADR-021-section-types-themes-and-one-editor.md)** (its D20 lists each part): the Simple Studio becomes the only
editor and the advanced Studio is deleted. Kept: D2 (the kit, writing schema-2 documents), D3, Phase 2's
one-transaction publish and checklist, trusted outside links, and A1. Superseded parts are marked below.

Proposed 2026-12-22. The owner approved building it from the clickable mockup
(`mizan-redesign/studio-simple/`: BRIEF, MAPPING, RESEARCH, USER_TEST and the six screens). This ADR
is the build contract. Nothing here is built yet. Consent v5 is still waiting for the owner's decision
and nothing here depends on it. The number 013 was never used; this ADR takes the next number after 016.

## Context
The owner's verdict on the current Studio (22 Dec 2026): "it can't be used by a non-technical
person at all". In the Wirya proof run (`docs/allwirya-rebuild-proof-22dec.md`), three of the four
hours went into binding cards, the display consent, the product route and the "synthetic scope"
approval. The visitor side already works: listings, cart, cash on delivery, orders in Website ›
orders, contact form, Help Desk requests, Arabic default and `?lang=en`. The redesign only changes
the owner's side. It is built on the existing engine in four phases:
(1) a start wizard plus a kit that builds a "store from data", together with the product switches;
(2) one-button publish; (3) the menu and footer screen; (4) the on-page editor.

Facts from the code that shape the decision (master `f6741b1b`):
- A page is a strict tree. Node keys are limited to `id type settings content children bindings
  repeat card` (`framework/manifest.py:1249`). `SitePage` has no field that says where a page came
  from (`platform/site/models.py:22-44`), so a "made by the kit" marker cannot live in the tree or
  on the row as they are today.
- Today's page kits never bind data. They require a slug prefix and refuse any slug that already
  exists (`platform/site/page_kits.py:20-23, 49-50`).
- Products reach the site through **two** Inventory records, both `StoreSetting` rows:
  - **P**, the catalogue selection (`inventory_website_publication_v0`: `products`, `categories`,
    each capped at 200, `inventory/storefront/provider.py:15-33`). P is "the one product gate"
    for cards, listings, category pages and the product page's own reads (`cards.py:131-141`,
    `cards.py:346-355`, `cards.py:498`).
  - **C**, the display policy (`inventory_website_cards_v0`, schemas v0–v4: `products`,
    `show_price`, `show_image`, `show_description`, `show_availability` and `currency`,
    `cards.py:12-82`). Public reads need C at v3 or v4 (`cards.py:247-256`). Category pages and the
    product page need C at v4 (`cards.py:338`, `cards.py:495`). **The product address
    `/product/<slug>`, the links from cards to it and the approval probe all match against
    `C.products`, not P** (`cards.py:583-616, 619-662, 680-724, 727-756`). So a product that is in
    P but not in C appears in listings but has no working address.
- Card plans have three shapes: fixed (`limit` 1–6, optional `products` ≤6), list (`per_page` 6, 12
  or 24, optional `empty` text) and route (`card_projection.py:43-80`,
  `manifest.py:1185-1222`). A page can have 1–4 card sections, at most 12 fixed cards and at most
  500 nodes once expanded (`card_runtime.py:47-60`). Cards cannot share a page with a repeat
  (`card_runtime.py:31-32`). A repeat page holds exactly one repeat and no scalar bindings
  (`storefront/repeats.py:30-31`). Category pages use the v2 category repeat with
  `category: "route"` (`manifest.py:1146-1172`). Cards link to `/product/<slug>` only when a
  published page with slug `product` exists (`card_runtime.py:74-87`). The visitor route that
  serves products is fixed to that slug (`website_api/routers/public_pages.py:691-695`).
- Site settings (theme plus header and footer) are **live** configuration, not a draft. They are
  re-snapshotted into the activation rows on save (`service.py:1254-1286`).
- Publish refuses any absolute `https://`, `mailto:` or `tel:` value in a page tree that points
  off the site's host (`service.py:196-201`, `service.py:803-828`). Header and footer links may use
  `https://` (`service.py:436`). *Changed 23 Dec 2026, see Phase 4: trusted outside links.*

## Decision

### D1. Where it lives
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D18 (25 Dec 2026):** one editor; no «وضع متقدّم», `?mode=advanced`, stored mode or `?page=`
hand-off to the advanced Studio.

- **App and route.** The Simple Studio ships in the existing standalone Studio bundle, at the same
  address the Website tab already opens: `/studio-preview.html` on the ERP host
  (`WebsitePage.tsx:47-53`, `deploy/server/Dockerfile.web:28-33, 60-61`). Code goes in a new
  folder, `system/erp/frontend/src/platform/site/simple/`. A small `StudioEntry.tsx` in
  `preview-main.tsx` picks the mode:
  - The Simple Studio opens when the server says it is enabled (`GET /site/simple/state`
    returns `enabled: true`, see D6), unless the URL has `?mode=advanced` or the browser has
    `localStorage['mizan.studio.mode'] === 'advanced'`.
  - Anything else renders today's `PreviewSession` unchanged (`PreviewSession.tsx:37-122`).
  - **«وضع متقدّم»** sits in the Simple Studio's «المزيد» menu. It sets the stored mode and reloads
    with `?mode=advanced`. The advanced Studio gets one link back, «الوضع البسيط». Both modes edit
    the same pages and settings. There is no separate data.
  - Deep links `?page=<id>` (from the Website tab's page list) open the advanced editor until
    Phase 4 ships. After that they open the on-page editor.
- **Who sees it.** Anyone with `site.manage` (the only Site permission, `platform/site/manifest.json`)
  in a workspace where the flag is on. The steps for products and services also need `inventory`
  and `helpdesk:manage` respectively, checked with `can()` (`platform/permissions/access.py:112`).
  A step the user may not take is shown as "ask the owner", never as an error.
- **Frontend pieces it reuses:**
  - sign-in, SSO and CSRF headers: `PreviewSession` sign-in, `siteRequestHeaders` and
    `createSitePagesClient` (`studio/sitePages.ts:90, 218`);
  - strings: `t()` from `uiStrings.ts:840`, Arabic key → English;
  - rendering a tree and the header and footer: `TreePreview`, `ThemeHeader` and `ThemeFooter`
    (`treerender.tsx:690, 774, 802`);
  - logo upload: the media client (`mediaLibrary.ts:19`) on `/site/media`, which accepts PNG,
    JPEG, GIF and WebP up to 5 MB (`site/media.py:28-31`);
  - wizard preview cards: the product list in `/site/module-settings/inventory/choices`, which
    already returns names, prices and pictures (`inventory/storefront/router.py:67-95`);
  - in Phases 2 and 4: `connectedApproval.ts`, `CardLanguageGaps.tsx`,
    `contentLang.missingCopyCounts` (`contentLang.ts:67`), `nativeDraftCache.ts` and `saveState.ts`.

  Nothing from `NativeStudio.tsx`, `NativeChrome.tsx`, `nativeCards.ts` or `sharedChrome.ts` is
  modified, because parallel work is under way in those files.

### D2. The "store from data" kit (Phase 1)
The kit is server-side Python in `app/platform/site/simple/kit.py`. It follows the precedent of
`page_kits.py` and `tech_kit.py`: fixed first-party trees, no plugin code, validated before any
write (`page_kits.py:44-48`). The build is **deterministic**: a node id is
`n_` + the first 16 hex characters of `sha256("simple-v1|<role>|<path>")`, which matches
`PAGE_NODE_ID` (`manifest.py:609`). The same answers and the same data therefore produce
byte-identical trees.

**D2.1 Pages.** Every page is built from the shapes the backend already validates. The bilingual
copy for interactive blocks mirrors `nativePresets.ts:60-69` (the `both(...)` presets). A parity
test parses the TS file, the way `tests/test_preset_default_titles.py` already does, so the two
copies cannot drift.

| Role | Slug | When | Content, top to bottom | Data shape |
| --- | --- | --- | --- | --- |
| home | `home` | always | banner (shop name, activity line, button → `/shop`, or `/services` if there are no products); up to 6 category tiles (heading + button → `/category/c/<id>`, static); «من منتجاتنا»; services catalogue + button (Help Desk); «ليه تشتري مننا» icon list; contact band → `/contact` | card **fixed** `{module:"inventory",source:"website_cards",limit:4,targets}`, no `products`, so it follows P (`cards.py:191-212`); `services_catalog` block |
| shop | `shop` | products | page heading; one card column | card **list** `{…,mode:"list",per_page:12,empty:"<per language>",targets}` |
| product | `product` (required) | products | route card: square image, name (h1), price; text with a route binding to `description`; text with a route binding to `availability`; button → `/shop`. The projection adds «أضف إلى السلة» itself (`card_projection.py:200-221`) | card **route** `{…,mode:"route",targets}` + `mizan.page-bindings.experimental.v2` with `{mode:"route",module:"inventory",source:"products",field,on_missing:"hide"}` |
| category | `category` | products and ≥1 category | heading «تسوّق بالفئة»; one card-template column | repeat v2 `{schema:"mizan.page-repeat.experimental.v2",slots:{heading:"name",text:"price",image:"image"},content:{<lang>:{module:"inventory",source:"category_products",category:"route",limit:24,on_missing:"hide"}}}` |
| cart, checkout | `cart`, `checkout` | products | `cart`, `checkout` presets | commerce blocks (`data_reads.py:27`) |
| contact | `contact` | always | heading; text with the phone and WhatsApp as plain text (no `tel:`, see Context); `contact_form` preset | none |
| services | `services` | Help Desk active and "services" chosen | `services_catalog` + `service_request` presets | `helpdesk.services` (`data_reads.py:20`) |
| track | `track` | "repair tracking" chosen | `maintenance_track` preset | none |
| account | `account` | "customer accounts" chosen | `account`, `account_orders`, `account_addresses`, `account_wishlist` presets | visitor session |
| policies | `policies` | always | returns, shipping, warranty, privacy: each a heading + text | none |

The activity-specific copy lives where ADR-010 D1/D2 puts activity data: in a declarative file,
`app/activities/<activity>/site_kit.json`. It holds the banner line, three "why us" items with
icons from `PAGE_ICONS` (`manifest.py:619`), the four policy texts in AR and EN, what the activity
sells by default (for example healthcare: no products, services named «الخدمات وطلب ميعاد») and
labels. Activities without the file fall back to `general`. Phase 1 ships `general`, `retail`,
`maintenance` and `healthcare`. A schema test bounds every text to the validator limits. Policy
texts are templates that the wizard labels «راجعها»; they are not legal advice. The activity comes
from `workspace_activity()` (`framework/hooks.py:24`). The wizard may pick a different activity
for the copy, but it never changes the workspace's activity.

**D2.2 Header, footer and colours.** These are validated by `check_settings`
(`service.py:455-694`) and are bounded by it.
- `colors.light`: all 8 tokens (`service.py:401`) from the chosen palette (the 7 palettes in the
  mockup's `data.js`, or colours sampled from the logo in the browser). The server computes
  `primary-foreground` and `dark-foreground` as white or near-black, whichever has the better
  contrast.
- `typography.family`: `plex-arabic` when the site has Arabic, `sans-serif` otherwise.
  `display` is the "logo from my name" style: `cairo`, `plex-arabic` or `exo`
  (`service.py:404-405`). That makes the name logo pure text: no image, no new backend.
- `header`:
  - `brand`: the shop name in the default language. Brand is one string
    (`service.py:490-492`), so the English page shows the same brand; per-language brand labels
    are a follow-up.
  - `logo`: an uploaded `/uploads/...` URL, and `logo_alt`.
  - `links` (at most 8): Home `/`, Shop `/shop`, Services `/services`, Contact `/contact`, each
    with `labels {ar,en}`.
  - `icons`: cart `/cart` with a badge; user `/account` if accounts are on; `whatsapp`
    `https://wa.me/<digits>` if a number was given.
  - `bar_links` (at most 12): the categories as `/category/c/<id>`, with the label set to the
    category's name. Categories have one name only, with no English column (Inventory
    `Category.name`).
  - `layout: "inline"`, `sticky: true`.
- `footer`:
  - `lines` (at most 4, `{ar,en}`): shop name plus the activity line, and the phone as text.
  - `links` (at most 8): policies, contact and track.
  - `socials`: WhatsApp.
  - `layout: "split"`.
- `follow_workspace: false`. The site keeps the colours the owner chose, even if the ERP theme
  changes.

**D2.3 Languages.** The answer `languages` is `["ar"]`, `["en"]` or `["ar","en"]`. Titles,
`content`, card plans and repeat plans are written for exactly those languages. Arabic is the
default whenever it is present (`public_pages.py:491-499`). Every string the kit writes exists in
every site language, so a fresh site has no translation gaps. Product names come from `name_en` on
English pages, falling back to the name (`product_name_for_language`).

> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D2 (25 Dec 2026):** kit marks are per section (`origin`), not one hash per page.

**D2.4 Marking pages as kit-made, and idempotency.** There is no migration. A new
`StoreSetting` row, key `site_simple_studio_v0`, holds:

```json
{"schema":"mizan.simple-studio.experimental.v0","kit":"mizan.store-from-data","kit_version":1,
 "answers":{"name":{"ar":"…","en":"…"},"whatsapp":"+20…","logo":{"kind":"upload|name|none","url":"…","style":"cairo"},
            "colors":{…},"languages":["ar","en"],"activity":"retail",
            "sells":{"products":true,"services":true,"track":false,"accounts":false}},
 "pages":{"<page uuid>":{"role":"shop","hash":"<sha256>"}},
 "chrome_hash":"<sha256>","built_at":"…","built_by":"<user uuid>"}
```

`hash` is the sha256 of the page's `{tree: draft_tree, titles}` exactly as the kit wrote it,
using the same canonical JSON as `page_token` (`service.py:90-96`). Each time the kit runs, it
decides per role:

| Found | Action |
| --- | --- |
| No page with that slug | **create** a draft |
| Marked page and current hash = recorded hash ("untouched") | **refresh**: snapshot the old draft (`_snapshot_draft`, `service.py:247-272`), then write the new one. If nothing changed: **unchanged** |
| Marked page that the owner edited (hash differs) | **keep**; report it as `owner_edited` |
| Page with that slug that the kit did not make (for example Wirya's) | **keep**; report it as `owner_page`. The exception is a slug the request lists in `replace`: then snapshot the old draft and write the kit draft. The published tree is untouched until the owner publishes. |
| Archived kit page | **keep**: the owner archived it on purpose |
| Role no longer wanted (for example services turned off) | **keep** the page; leave it out of the menu if the menu is untouched |

Header, footer and colours follow the same rule through `chrome_hash`. On top of that:
**the kit never writes site settings while any `site_activation` row is enabled**, because they
are live. It reports `chrome: "kept_live_site"` instead; Phase 3 adds a draft for header and
footer. Data changes need no rebuild, because pages read products through their plans (a product
switched on appears in the shop, its category and its own page). Only the category tiles and the
category bar links are snapshots; «حدّث من بياناتي» re-runs the kit to update them on untouched
pages.

**D2.5 A workspace that already has a site.** This applies to the proof tenant, which serves
`/home /shop /product /category /policies /contact /services /cart /checkout` today. The default
`existing: "keep"` creates only missing slugs; on Wirya that means none. Owner pages are listed in
the Simple Studio as «صفحة عملتها بنفسك». The wizard offers «استبدلها بالجديدة» per page, which
fills the `replace` list: the old draft is snapshotted and nothing changes on the live site.
The marks decide everything; slugs alone never make a page "kit-made".

**D2.6 Publish state after the build.** Everything the kit writes is a draft (`status: "draft"`).
It writes no `site_activation` row and does not mark a home page; `set_home_page` needs a
published page anyway (`service.py:323-338`). Nothing is public until the owner publishes
(Phase 2, D5). The product and services records (D3) only take effect once pages are public.

**D2.7 Backend changes the kit needs (Phase 1, size S each).**
1. **Category pages are dead ends.** Repeat cards get neither the `/product/<slug>` link nor
   «أضف إلى السلة» (`collection_projection.py:200-240`, unlike `card_projection.py:163-221`).
   Give them both, with the same rules. Shared file with the product and category page work:
   coordinate.
2. **A category page cannot print its own name.** A repeat page allows no scalar bindings
   (`repeats.py:30-31`). The kit uses a generic heading for now; a reviewed route-title token is
   a follow-up.

### D3. The product switches (Phase 1)
**D3.1 What each switch writes.** These are all existing records. There is no new consent schema
and no reader changes.

| Owner sees | Stored as |
| --- | --- |
| «يظهر في الموقع» on product X | X ∈ `P.products` **and** X ∈ `C.products`, always both or neither (lockstep). Switching on also adds X's `category_id` and `subcategory_id` to `P.categories`. A product already on the site that is filed elsewhere later brings its new category too, and so does a category given a photo or one a published page leads to (`simple.bring_categories`); only where the Simple Studio is on. Switching off never removes categories: an empty category page shows its empty text. |
| «اعرض الأسعار» | `C.show_price`. `C.currency` is set when prices are on (default `EGP`, from `CURRENCIES`) and `null` when off (`cards.py:71-76`). |
| «اعرض الصور» | `C.show_image`. A picture only shows if it is a workspace `product_image` file (`cards.py:234-237`). The products screen counts products whose picture fails this check as "no photo", which is proof defect 5. |
| (not a switch) | `C.show_description = true` and `C.show_availability = true`. The wording below names both. |

C is always recorded as **v4** (`SCHEMA_V4`), with the same 409 guard as today on
`consent_version` (`inventory/storefront/router.py:190`). The request also names the
plain-language wording, `wording: "mizan.simple-studio.products.v1"`, which goes into the audit
log. The wording must cover what v4 covers: lists, category pages and the product's own page
(`docs/studio-consent-scope-v4.md`). Proposed text, to be approved (Q1):

> **يظهر في الموقع.** المنتج بيظهر في صفحات موقعك: في قوايم المنتجات، وفي صفحة فئته، وفي صفحته على
> عنوانه، باسمه ووصفه ولو متوفر ولا لأ. السعر والصورة بيظهروا لو «اعرض الأسعار» و«اعرض الصور»
> شغالين. اقفله والمنتج يختفي من الموقع ويفضل يتباع عادي في الكاشير.
>
> **Shows on the site.** This product appears on your site: in product lists, on its category's
> page and on its own page at its address, with its name, description and whether it is in stock.
> Its price and photo show when "Show prices" and "Show photos" are on. Turn it off and it leaves
> the site; it is still sold at the till.

**D3.2 Writer rules.**
- Each change is an atomic add or remove under the workspace row lock, the same lock today's
  writers take (`router.py:36, 191`). No edit token is needed: toggling one product commutes with
  toggling another.
- Ids of inactive products are dropped and reported, never refused. That is today's behaviour for
  P (`router.py:42-60`); the C writer currently refuses them (`router.py:197-199`).
- A switch-on that would take P past 200 is refused with a plain message
  («الموقع بيعرض لحد 200 منتج دلوقتي»).
- If C does not exist yet, the first switch creates it with prices and photos off, so the default
  stays off.

**D3.3 Existing data (Wirya), with no automatic migration.**
- A product counts as on the site if it is in P.
- The products screen reports `needs_align`: ids in P but not in C (no working address) and ids in
  C but not in P.
- The first Simple write, or the build, aligns C to P ∩ active. This does not widen anything:
  `read_route_item` already serves every P member under v4 (`cards.py:495-500`). C only lacked the
  address.
- A C older than v4 keeps working exactly as recorded until the owner's first Simple write
  re-records it as v4. Prices and photos keep their values; description and availability become
  `true` as the wording says; the previous schema is audited. Until then the screen says plainly
  that products are not public yet (`cards.py:184-185`).

**D3.4 What the ERP shows.**
- Product form (`inventory/screens/ProductsPage.tsx:213-250`): one switch, «يظهر في الموقع»,
  next to the picture field, shown only with `site.manage` and the flag on. It is written after
  the product saves, through D4's endpoint. If that write fails, a plain line says the product was
  saved but not put on the site. A new product's switch starts **off** (v4: "No product chosen by
  default", `router.py:1`) until v5 is granted. Shared file with the product-form work: coordinate.
- Products list: a «في الموقع» badge per row from the ids in `GET …/simple`.
- The Simple Studio's products screen (`products.html`): the two shop-wide switches, the counts,
  the filters «الكل / من غير صورة / مش في الموقع», per-row switches, and «غيّر أسعار كتير». Prices
  and photos are written through the existing `PUT /products/{id}` and
  `POST /products/{id}/image` endpoints (`inventory/routes/products.py:129, 163`), which need
  `inventory` permission. The old consent panels stay in the advanced Studio
  and under «متقدّم» in the Website tab.

**D3.5 What "include future products" (v5) would need.** The written v5
(`docs/studio-consent-scope-v5-all-products.md`) changes C only. Since then, P has become the
gate. v5 therefore also needs:
- a P schema v1 with `scope: "all" | "selected"` and an **`except` list**, so the per-product
  switch keeps working under "all";
- the 200-product cap lifted for "all";
- every reader that resolves a set doing so at read time. That is P's (`_catalogue_products`,
  `read_category_products`) plus the five in the v5 doc and `probe_route_items`.
The switch in the products screen is built hidden behind the decision.

### D4. API
All endpoints are hosted by the system API. The site endpoints are a new router,
`app/platform/site/simple/router.py`, included from `platform/site/router.py` like
`page_kits_router` (`router.py:241`). The product endpoints sit in Inventory's website router,
which owns P and C (`inventory/storefront/router.py:15`). The rules from
`docs/API_STANDARDS.md` apply: Pydantic schemas with `extra='forbid'`, errors as
`{"detail": "<Arabic>"}`, CSRF on cookie sessions. While the flag is off for the workspace, every
endpoint except `GET /site/simple/state` answers 404.

| Method and path | Permissions | Purpose |
| --- | --- | --- |
| `GET /site/simple/state` | `site.manage` | `{enabled, built, kit_version, answers, prefill:{name, phone (store_settings `store_name`/`store_phone`), logo, activity, has_inventory, has_helpdesk, product_count, category_count, service_count}, pages:[{id, slug, role\|null, kit_state:"untouched"\|"edited"\|"owner"\|"archived", status, is_home, has_draft}], live:bool, state_token}` |
| `POST /site/simple/build/preview` | `site.manage` | Same body as build. Writes nothing. Returns `{plan:[{role, slug, action, reason?}], pages:[{role, slug, titles, tree}], settings\|null, products:{on_site, categories}, services:{offerings}, warnings:[…]}` |
| `POST /site/simple/build` | `site.manage` (+`inventory` for `products`, +`helpdesk:manage` for `services`; a missing permission turns that step into `skipped: "no_permission"`) | Applies the plan in **one transaction**, returns 200 `{plan:[…with page ids], state_token, settings:{value, edit_token}\|null, products, services}` |
| `GET /site/module-settings/inventory/simple` | `site.manage` + `inventory` | `{consent_version, wording, recorded_schema, show_prices, show_images, currency, on_site:[ids], counts:{active, on_site, no_photo}, limit:200, needs_align:[ids], public_ready}` |
| `GET /site/module-settings/inventory/simple/products?filter=all\|on\|off\|no_photo&q=&page=&per_page≤100` | same | `{items:[{id, name, name_en, price, image_url, has_image_record, on_site, category_id, subcategory_id}], total, page, pages}` |
| `PUT /site/module-settings/inventory/simple/products` | same | `{consent_version, wording, changes:[{product_id, on_site}] (1–200, unique)}` → `{on_site_count, changed, unchanged, dropped_inactive, categories_added}` |
| `PUT /site/module-settings/inventory/simple/display` | same | `{consent_version, wording, show_prices, show_images, currency?}` → the `GET …/simple` shape |

**Build body:**

```json
{"state_token":"<64 hex>",
 "name":{"ar":"…","en":"…"},
 "whatsapp":"+20…",
 "logo":{"kind":"upload","url":"/uploads/…"},
 "colors":{"primary":"#…","dark":"#…","background":"#…","card":"#…","foreground":"#…"},
 "languages":["ar","en"],
 "activity":"retail",
 "sells":{"products":true,"services":true,"track":false,"accounts":false},
 "products":{"selection":"all_active"|"none","show_prices":true,"show_images":true,"currency":"EGP",
             "consent_version":"mizan.inventory-website-cards.experimental.v4","wording":"mizan.simple-studio.products.v1"},
 "services":{"selection":"all_active","show_description":true,"show_starting_price":true,
             "consent_version":"mizan.helpdesk-website-services.experimental.v1"},
 "existing":"keep","replace":["home"]}
```

- `whatsapp` may be `null`.
- `logo.kind` is `upload` (with `url`), `name` (with `style`) or `none`.
- `all_active` is the explicit list of the products active **now** (a v4 snapshot), not future
  ones. More than 200 active products is a 422, and the wizard then says to choose them on the
  products screen.

**Build order inside the transaction:**
1. Lock the workspace row and compare `state_token`. The token is a hash of the Simple state
   record, the settings token and every page's `page_token`. A mismatch is a 409:
   «الموقع اتغيّر من مكان تاني. افتح تاني».
2. Check both `consent_version` values. A stale one is a 409, as today.
3. Build every tree and validate it with `check_slug`, `check_titles` and `check_bound_tree`
   (`service.py:49-87`), using the workspace's active modules.
4. Build header, footer and colours, and validate them with `check_settings`.
5. Build P, C and the Help Desk record, and validate them with `publication_ids`, `card_policy`
   (v4) and `service_policy`.
6. Write everything, using `_snapshot_draft` before any overwrite.
7. Write `audit_log` through `platform/audit/service.log` (`audit/service.py:11-40`). Entity types:
   `site_simple_build`, `site_product_visibility` and `site_product_display`. The details record
   the plan, the ids, `wording`, `consent_version` and the previous schema.
8. One commit.

A failure at any step writes nothing. A kit tree that fails validation is a bug: it returns a
generic 422 and the full problem goes to the log. Repeated submits are safe: the second run is all
`unchanged`.

### D5. Phases 2–4, outlined so they fit
- **Phase 2: publish and checklist.**
  - `GET /site/simple/checklist` returns items `{id, level:"must"|"can_wait", ok, count, fix}`.
    "Must" items: C is v4, at least one product on the site, the `product` and `category` pages
    exist, Help Desk offerings exist when there is a services page (including the Help Desk
    catalogue feature being on, as in the proof). "Can wait" items: prices, missing photos,
    untranslated texts (`missingCopyCounts`, `page_card_language_gaps`), WhatsApp, policies
    reviewed, a test order.
  - `POST /site/simple/publish {audience_version}` does a dry run of **every** changed page first,
    with the same resolve and probe as `set_connected_data_access` (`service.py:966-1044`). Only
    then does it act, per page:
    - a page whose draft reads data and that has an enabled synthetic activation is approved
      first (approval accepts the draft's sources, `service.py:976-979`), then published;
    - any other page is published, then approved (if it reads data, `set_connected_data_access`)
      or made public (if it is static, `set_public_access`);
    - the kit home is marked as home if the workspace has none.
  - The button text is the connected-data audience wording (`AUDIENCE_POLICY_CONNECTED`,
    `service.py:884`), so publishing is the approval. That removes proof defect 2.
  - ~~Each page commits on its own (the services commit). The response lists a result per page and
    stops at the first failure. Pages already published stay published.~~ **As built (Phase 2):**
    the whole press is **one transaction**. The per-page services run with `commit=False`, so their
    validation, dry runs and route probes are unchanged, and the first refusal rolls back every page
    already done in the same press: the visitor never sees half a site. The refusal names the page
    (`{detail, page:{id, slug}, reason}`) and is audited on its own (`site_simple_publish` /
    `publish_refused`); a successful press writes one `site_simple_publish` / `publish` row.
  - **As built:** archived pages and pages whose activation the owner switched off are never made
    public (a switched-off page's content is still published, privately). A kit page for a role the
    answers no longer want is skipped until it was published once. Order: `product`, `category`,
    then pages other pages link to, the home page last. A second press is `nothing_to_publish`.
  - A header and footer draft from Phase 3 is applied here, followed by a re-snapshot of all
    activation rows. Today's refresh only touches sites that follow the workspace
    (`service.py:1161`).
- **Phase 3: menu and footer.** *(Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D7: the drafted site document and groups replace `chrome_draft`,
  `chrome_base_token` and `menu_parked`.)* The menu screen edits `header.links`, `bar_links` and the footer
  within `check_settings`' bounds. On a site that is not live it writes `PUT /site/settings` with
  the edit token. On a live site it writes `chrome_draft` plus `chrome_base_token` into the Simple
  state record. Publish applies the draft and refuses with a 409 if the live settings changed since
  the draft started (an advanced-Studio edit). Links can be a page, a category
  (`/category/c/<id>`), WhatsApp (`https://wa.me/…`) or another `https://` address. A phone number
  stays text, because chrome refuses `tel:` (`service.py:436`).
  - **As built (Phase 3):** `GET/PUT /site/simple/menu` and `POST /site/simple/menu/discard`
    (`simple/menu.py`). The draft is the whole settings value (`chrome_draft`) plus the live token it
    started from (`chrome_base_token`); rows the owner unticks that the screen cannot rebuild from
    the pages or categories are kept in `menu_parked`. «انشر» applies the draft first, then the
    pages, and re-snapshots every activation row's theme in the same transaction; the checklist's
    `menu` item counts the draft as a change and is red on a conflict (the screen offers «كمّل
    بتعديلاتي» or «ارجع للي منشور»). The Simple preview draws with the draft.
  - **As built:** on a live site the kit's own header and footer (untouched, `chrome_hash`) also
    go into the draft instead of being kept. Pages a visitor must reach (services, track, account,
    policies) that nothing links to join the end of the menu (or the footer when the menu is full),
    never moving or removing owner links; each role is offered once (`menu_offered`), so a page the
    owner takes out stays out. On a site that is not live, additions to owner settings are written
    directly and the kit does not claim them (`chrome_hash` unchanged).
  - **As built:** texts written in one language are fixed in place: `GET/PUT
    /site/simple/translations` (`simple/translate.py`) list every element, page title and menu
    label the checklist counts (same rule as `contentLang.missingCopyCounts`) and write the other
    language into the page draft (snapshotted, validated), the titles or the menu draft.
  - **As built (owner trial, round 5):**
    - «المحل»: `PUT /site/simple/shop` writes the header's name per language (`brand` is the
      default language's, `brand_labels` the others), the logo and `show_brand_with_logo`, into
      the same draft as the menu; the wizard's answers take the name and logo too. The menu view
      carries `shop` ({name, logo, show_name}) and both screens draw it by render.py's rule (the
      logo alone unless the name is asked for). Neither the card nor the kit writes `logo_alt` any
      more, so the logo reads as the name in the page's language.
    - «زي القائمة»: `footer_follows` in the record. While on, the page bottom's links are the
      menu's, in its order, then its own (`menu.follow`); the screen sends only its own links with
      `follows`. The kit turns it on for the header and footer it writes and never for an owner's
      (offered as the switch); a page that joins the menu joins the page bottom with it. An edit in
      the advanced Studio that breaks the order shows the switch off.
    - One main heading on the home page: the kit's pages have at most one level-1 heading. A
      home page whose first main heading is only its title above another (an advanced-Studio
      title card, Wirya) gets the checklist item `home_title`; `POST /site/simple/home-title`
      takes the card out of the draft (snapshotted) and it leaves the site with «انشر».
- **Phase 4: the on-page editor.** *(Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D3 and D4: section types and their forms replace per-node taps
  and `POST /site/simple/sections/{kind}` primitive rows.)*
  - The canvas is the signed-in data preview (`POST /site/data/preview`,
    `storefront/router.py:81`).
  - Text and photo sheets edit `content[lang]` of one node. The product sheet uses Inventory's
    endpoints.
  - Autosave goes through `PUT /site/pages/{id}/draft` with `expected_token`, which already
    snapshots every save (`service.py:130-149`).
  - «+ أضف قسم» calls `POST /site/simple/sections/{kind}`. The server builds the section with the
    same builders as the kit and returns a validated subtree with fresh ids, so section shapes have
    a single source.
  - The gallery must respect the engine's limits: at most 4 card sections and 12 fixed cards per
    page; no category-repeat section on a page that has cards, because a category section is a
    fixed card with ≤6 chosen ids; one repeat per page.
  - The map and the WhatsApp band are refused in page trees today (Context). They need either the
    header and footer, or an allow-list for `wa.me` and map embeds added to both
    `service._off_host_urls` and `public_pages._urls_stay_on_host`. That is a decision for that
    phase.
  - **Trusted outside links (owner decision, 23 Dec 2026).** A page may link (an `href`) to WhatsApp (`wa.me`, `api.whatsapp.com`), Google Maps (`maps.google.com`,
    `maps.app.goo.gl`, `google.com/maps…` and `www.google.com/maps…`, `goo.gl/maps…`), Facebook
    (`facebook.com`, `www.facebook.com`, `m.facebook.com`, `fb.com`) and Instagram
    (`instagram.com`, `www.instagram.com`), over `https` on the default port with no credentials,
    and to `tel:` and `mailto:`. Every other address off the site is still refused, and pictures,
    backgrounds and embeds still have to be on the site. The list lives in one place,
    `app/platform/site/outside_links.py`, read by publish and make-public
    (`service._off_host_urls`), by the public site at request time
    (`public_pages._urls_stay_on_host`) and by the Simple Studio's publish checklist (`offsite`,
    which calls the publish check). The Studio's copy is `studio/outsideLinks.ts`. On the public
    site and in the Studio preview, the https ones (in a button, card, heading or picture link, or
    a link inside rich text) open in a new tab with `target="_blank" rel="noopener noreferrer"`;
    `tel:`, `mailto:` and the site's own links do not. (Links inside rich text are not walked by
    the scope check at all, before or after this change: the check reads values that start with
    an address, and rich text starts with markup.)
    In the «أضف قسم» gallery, the WhatsApp section now has a «كلّمنا على واتساب» button
    (`https://wa.me/<digits>?text=<a ready message in the page's language>`), and the address &
    hours section takes an optional Google Maps link and then shows «افتح الخريطة».
  - Editing a kit page in the editor makes it "owner_edited", and the kit never overwrites it.

### D6. Rollout
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D18 (25 Dec 2026):** every workspace uses the one editor; the flag, the opt-in and the environment
list go.

- **Flag.** A new core setting, `SIMPLE_STUDIO_WORKSPACES: str = ""`. It is a comma list of
  workspace slugs, or `*` for all, read like `PAYMOB_TEST_OWNERS` (`core/config.py:56`).
  `GET /site/simple/state.enabled` reports it, and the frontend falls back to the advanced Studio
  when it is off.
- **Per-workspace opt-in.** Production's environment cannot be edited, so a workspace can also
  turn the Simple Studio on for itself. `simple_flag.simple_studio_enabled()` is true when the
  environment list names the workspace (unchanged) **or** the workspace's `StoreSetting`
  `site.simple_studio` is exactly `{"enabled": true}`. `PUT /site/simple/opt-in {"enabled": bool}`
  (`site.manage`, audited as `site_simple_studio_opt_in`) records it and answers
  `{opted_in, env, enabled}`. Today's Studio shows a small card «جرّب الاستوديو البسيط (تجريبي)»
  with a switch, only when the address has `?simple=1` (that address opens today's Studio home): on records the opt-in and opens the Simple
  Studio; off records it and the workspace is back on today's Studio (unless the environment list
  names it). «وضع متقدّم» and «الوضع البسيط» keep switching both ways.
- **On by default for new workspaces (23 Dec 2026, owner decision).** `create_workspace`
  (`tenancy/service.py`, the one path for website signup, the admin panel and the owner panel)
  writes the opt-in row `site.simple_studio = {"enabled": true}` with the workspace
  (`simple_flag.opt_in_new_workspace`); the on-premise setup writes it when it creates the
  workspace's first admin. There is no migration and no backfill: a workspace created before has
  no row and stays exactly as it was (on only if the environment list names it or its owner
  opted in). A new workspace can still turn it off with `PUT /site/simple/opt-in
  {"enabled": false}`, and «وضع متقدّم» still opens the advanced Studio.
- **Rollback.** There is no migration, so rollback means turning the flag (or the opt-in) off. Everything written
  stays valid for the advanced Studio. Undoing the new-workspace default is removing the one call
  in `create_workspace`; rows already written are ordinary opt-ins.
- **Order.**
  1. A local fresh tenant.
  2. The Wirya proof tenant (`existing: "keep"`): product switches, alignment, then Phases 2 and 3.
  3. New workspaces (done 23 Dec 2026: on at creation, above).
  4. Everyone.

  Phase 1 alone goes no further than step 2: publishing nine pages one by one in the advanced
  Studio is the pain this removes, so Phases 1 and 2 reach general users together.

### A1. Addendum: «النهارده في موقعك», what the site brought in (after Phase 4)
The most-asked thing after publishing is "did anyone order?". The Simple Studio gets one screen
for it, built only on records and endpoints the ERP already has.
- **Read.** `GET /site/simple/today` (`simple/today.py`; `?items=false` gives the counts only)
  returns, newest first, at most 40 per kind: the items of the last seven days plus anything still
  waiting on the owner, however old (an order not yet delivered, a request nobody called back, an
  unread message). Each item has its time, its status and the step the owner takes next, the
  customer's name and phone, and `wa` (the phone as `wa.me` digits, or `null`). An order also
  has its amount, payment and lines. Each kind follows the permission of the ERP screen that
  already shows it:

  | Kind | Record | Seen with | One tap (existing endpoint) |
  | --- | --- | --- | --- |
  | order | `StorefrontOrder` | `site.manage` (Website › orders: website orders have no other permission) | next status through `POST /site/orders/{id}/status`: confirmed → preparing → out for delivery (deliveries only) → completed; stock moves exactly as in the Website tab |
  | request | `HelpdeskEnquiry` | `helpdesk:view`, Help Desk active | «اتكلمت معاه»: `PATCH /helpdesk/enquiries/{id}/status` (needs `helpdesk:manage`) |
  | message | `SiteFormSubmission` | `site.manage` | «علّمها اتقرت»: `POST /site/forms/submissions/{id}/read` |
  | tracking | `SiteMaintenanceLookup` + its request (one row per device, with how many lookups) | `site.manage` | none |

  The endpoint needs `site.manage` or `helpdesk:view` and the Simple Studio flag. A kind the
  account may not see comes back as `allowed: false`, with no rows and no counts. The screen
  says who to ask; it is never an error.
- **"New since the last visit."** This is the only write. `POST /site/simple/today/seen {"at"}`
  is sent when the list opens, with the `now` of that list. It moves the user's own marker forward
  (never back, never past the server clock). The marker is one `StoreSetting` row per user, key
  `site.simple_today_seen.<user id hex>`. There is no new table, no migration and no audit row (it
  records a visit, not a change). Before the first visit, "new" means the last seven days.
- **Where it shows.** A card on the ready screen (live sites, or whenever something is new) with
  the counts since the last visit. A button on «موقعك اتنشر». «النهارده», with a count badge, in
  the on-page editor's bar (it saves first, and its «ارجع للتعديل» goes back to the editor).
  `?view=today` opens the screen directly.
- **WhatsApp.** «كلّم العميل على واتساب» opens `https://wa.me/<wa>?text=…` with a message
  that names the order, request or device and its code. It is in Arabic unless the site is
  English only. Contact forms built by the kit have no phone field, so a message without a
  number says so instead.
- **Out of scope:** push notifications, sound, and changing anything the ERP screens do not
  already allow.
- **As changed after owner trial round 6:**
  - **Name.** The screen is called «اللي وصلك من موقعك», with «آخر 7 أيام، واللي لسه
    مستنيك» under it, because it is not just today. The editor's bar button is «اللي وصلك».
  - **Counts.** The counts at the top are worked out from the list as it stands: what is new,
    then what still waits on the owner (orders to confirm, requests to call back, messages to
    read). An item the owner acts on stops counting as new and drops out of the waiting
    counts, with no reload. «جديد» agrees with its noun («رسالة تواصل جديدة»).
  - **WhatsApp.** The button opens ready replies before WhatsApp: for an order, «اتأكد
    الطلب», «خرج للتوصيل» and «جاهز للاستلام»; for a request, «وصلنا الطلب» and «هنكلمك»;
    plus a general message for every kind. The fitting reply is picked first. The message is
    in the customer's language, and the owner can switch it.
    - Orders, requests and messages record no page language, so the customer's own words
      decide: whichever of Arabic or English letters there are more of (`today.customer_lang`,
      returned as `lang`). With no letters at all, it falls back to the site's first language.
    - No table or column was added.
  - **The contact form's phone field.** Contact forms made before the kits asked for a phone
    are named «فورم التواصل مفيهوش خانة موبايل: ضيفها؟» in three places: the Simple checklist
    (`contact_phone`, can wait), «اللي وصلك» (`suggestions`), and the advanced Studio's publish
    dialog.
    - `POST /site/simple/contact-phone` (`simple/contact_phone.py`, `site.manage`) turns the
      optional field on in each page's draft. Each draft is snapshotted first, and the change is
      audited as `site_simple_contact_phone`. The field goes public with «انشر».
    - A one-line request band (`layout: "inline"`) is not a contact form and is left alone.

## Test plan
- **Backend unit tests** (`system/core/backend/tests/`, plain pytest with mocked sessions like
  `test_draft_page_kit.py` and `test_consent_scope_v4.py`):
  - `test_simple_kit_pages.py`:
    - each role × each language set passes `check_tree`, and `check_bound_tree` with inventory and
      Help Desk active;
    - plans have exactly the keys `page_card_problems` and `page_repeat_problems` accept;
    - `product` and `category` slugs are present, and `category:"route"` is set;
    - `synthetic_scope_violations(tree, host, include_bound=False) == []`;
    - card bounds and the node count after expansion hold;
    - two builds are byte-identical.
  - `test_simple_kit_idempotency.py`: covers every row of the D2.4 table, including the snapshot
    written on refresh and replace, and the live-site rule for header and footer.
  - `test_simple_product_switches.py`:
    - P and C stay in lockstep, and categories are added;
    - inactive ids are dropped, and the 200 cap holds;
    - a stale `consent_version` gets a 409, and a pre-v4 C is re-recorded with an audit row;
    - the currency rules hold;
    - missing permissions get a 403;
    - `needs_align` and alignment work.
  - `test_simple_kit_preset_parity.py`: the Python copy matches the TS presets.
  - `test_site_kit_json.py`: every `site_kit.json` stays within bounds.
  - In `website/backend/tests`: category-page cards link to `/product/<slug>` and carry add to
    cart (D2.7.1).
- **Frontend (vitest):**
  - mode selection (flag, `?mode=advanced`, the stored mode, `?page=`);
  - the wizard's steps and build body;
  - the product switch calls and the error line;
  - every string in AR and EN through `t()`.
- **End to end** (local stack only: `docker compose -p mz-simple-e2e`, torn down by project name;
  Playwright at 390×844 and 1440×900, AR and EN):
  1. Make a fresh tenant with demo data off: 6 products in 2 categories with uploaded pictures,
     and 1 Help Desk service with the catalogue on.
  2. Studio → wizard → build. The state shows 9 draft pages (track and account off) and nothing public.
  3. Publish (Phase 1 through the page API; Phase 2 through one button).
  4. As a visitor, all of these answer 200 in AR and with `?lang=en` (English names):
     `/site/<slug>/` (6 products with prices and pictures), `/shop`, `/product/<slug>`,
     `/category/c/<id>` (that category's 3 products, each linking to its page).
  5. Add to cart → checkout → order number; the order appears in Website › orders.
  6. Send the contact form; it appears in the Website tab. Send a service request; it appears in
     Help Desk.
  7. Switch one product off in the ERP form: it leaves the shop, and its address gives the visitor
     notice, with no republish. Turn «اعرض الأسعار» off: prices disappear.
  8. Run the build again: every page `unchanged`.
  9. Edit one page in advanced mode, then build again: that page is `owner_edited` and untouched.
  10. Screenshots for each step.

## Risks
- **Consent semantics.** The Simple wording replaces the v4 panel text. It must be approved as
  covering v4's scope (Q1). The audit records which wording was shown.
- **200 products.** P and C cap at 200 (`provider.py:27`, `cards.py:62`), so a larger shop cannot
  put everything on its site until v5 or a cap change. The wizard says so honestly.
- **Two lists, two gates** (Context). Lockstep avoids the hole, but a write from the advanced
  panel can split P and C again. `needs_align` shows it. Unifying the slug readers on P is a
  follow-up.
- **Header and footer are live** (`service.py:1254-1286`). The kit therefore refuses to touch them
  on a live site, and Phase 3 adds a draft for them.
- **Copy drift** between the Python kit and the TS presets. The parity test covers it.
- **Shared files with parallel work:** `collection_projection.py` (D2.7.1), `ProductsPage.tsx`
  (D3.4), `uiStrings.ts`, and `inventory/storefront/router.py`. Rebase before each PR and say so
  in the PR.
- **Policy templates** are read as legal advice. Mitigation: they are labelled «راجعها», and the
  checklist keeps them until the owner confirms them.

## Open questions for the owner
1. **Wording.** Approve the D3.1 text, in Arabic and English, as the site consent the switches
   record. It includes that description and in-stock status always show for a product on the site,
   and that the wizard's «المنتجات» step starts on for the products that exist now.
2. **v5** (still pending). If granted, it also needs P with "all except", and the cap lifted
   (D3.5).
3. **English page, untranslated text.** Today it hides (`render.py:139-149`). The mockup says it
   "shows in Arabic". Which one? This is needed for Phase 2. **Decided (owner, Phase 1 notes):** it
   shows in Arabic, marked `lang="ar"`; the Arabic page still hides English-only copy. Built in
   Phase 2 (`render._render_node_inner`, `_in_language`).

## Alternatives considered
- **Build the kit in the browser from the TS presets.** The validation is server-side anyway.
  Re-runs need a server-side decision about which pages are untouched, and the trees would drift
  between clients.
- **A `kit` column on `site_pages`.** Cleaner to query, but it needs a migration and adds a column
  the advanced Studio would ignore. The `StoreSetting` record matches how every other site and
  module record is stored.
- **Products on the site follow `is_active`.** Rejected: that is v5's question, not a UI change
  (`studio-consent-scope-v5-all-products.md`).
- **A separate app or route for the Simple Studio.** It would duplicate sign-in, SSO, CSRF and
  deployment (`Dockerfile.web:28-61`) for no gain.

## Consequences
- The Studio gets a second front door, and both edit the same records.
- The kit becomes the single source of section shapes for Phase 4.
- Inventory's website records gain a per-product writer and audit rows. The existing panels keep
  working unchanged.
- The "made by the kit" mark is advisory: it never blocks an owner edit, it only decides what a
  re-run may refresh.
