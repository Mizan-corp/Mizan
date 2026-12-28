# ADR-020: Storefront blocks and theme tokens for public sites

## Status
**Partly superseded on 2026-12-25 by [ADR-021](ADR-021-section-types-themes-and-one-editor.md)** (its D20 lists each part). Kept: D2 (derived tokens with
contrast guarantees, extended), P2-D1, P2-D2 until the per-record flag replaces the lists, P2-D4, P2-D5,
P2-D7's principle, and the Phase 2 fixes from the owner trial except the hash-pinned share script.
Superseded parts are marked below.

Accepted 2026-12-23. The owner compared the site Mizan builds with allwirya.live and judged the
blocks and the design «سيئين جدا جدا جدا». He approved the storefront block system from the
clickable mockup (`mizan-redesign/storefront-blocks/`: GAP, REQUIREMENTS, SYSTEM, BLOCKS, MODULES,
IMPLEMENTATION, and the Wirya and pharmacy pages with their side-by-side screenshots) and asked to
start with Phase 1: the site chrome, the page title band, empty and not-found states, and the theme
tokens. This ADR is the contract for the whole system and the build plan for Phase 1. Later phases
get their own addenda here before code.

## Context
Facts from master `f83f561a`.

- **A public page is a stack of layout primitives.** The kit
  (`platform/site/simple/kit.py`) and the advanced Studio arrange `section`, `columns`, `column`,
  `heading`, `text` and `image`, and attach card plans whose targets are exactly
  `{name, price, image}` (`storefront/card_projection.py`). Anything that is not one of those three
  fields cannot be shown, whatever the stylesheet does: a brand, availability, a delivery promise,
  a breadcrumb, a filter.
- **Every page opens with a white card that holds its name.** The advanced Studio starts each new
  page with a card containing the page title as the level-1 heading (`studio/newPage.ts`; see
  `simple/titles.py`). On the proof tenant (`wirya-rebuild-run-22-dec`) every page opens with a
  60 px «الرئيسية» / «المتجر» / «الخدمات» card on a padded, shadowed white column.
- **The header already has the parts, but not the shape.** `render._theme_chrome` draws a brand or
  logo, a GET search form, icons with a cart badge, a language switch, a second "bar" row with
  category links and one CTA (`layout: "band"`), a dark surface, and a `<details>` menu on phones.
  The footer has lines, links, up to four groups, socials and a dark surface. Nothing on phones
  stands in for app-style navigation: there is no bottom tab bar (`docs/studio-gap-register.md`,
  module capabilities item 9).
- **The theme is eight hex tokens plus a radius and two font choices**
  (`service.check_settings`, `render._theme_style`). The renderer and the Studio mix ad-hoc greys
  from them, and nothing guarantees that the link colour or the text on the brand colour is
  readable: allwirya.live's own cyan carries white text at 2.7:1.
- **The theme is snapshotted.** Published pages render with the theme copied into their
  `site_activation` row at approval time (`public_pages._serve_public`). Saving site settings
  re-snapshots every row (`service.refresh_activation_themes`). The Simple Studio keeps header and
  footer edits on a live site in a draft (`chrome_draft`) that «انشر» applies (ADR-017 D5,
  Phase 3).
- **Missing pages and records answer 404 inside the site's chrome.** They use a heading, a text and
  buttons (`public_pages._route_notice_document`). The listing's no-results line is a bare
  paragraph (`collection_projection._empty_results_node`).
- **The advanced Studio canvas is a second implementation.** The canvas draws pages and chrome in
  TypeScript (`studio/treerender.tsx` `TreePreview`, `ThemeHeader`, `ThemeFooter`) with its own
  copy of the stylesheet, scoped to `.preview-frame` and using container queries
  (`studio/studio.css`). The Simple Studio's previews are server-rendered (`simple/preview.py`)
  and therefore already exact.

## Decision

### The system (all phases)
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D10 and D2–D4 (25 Dec 2026)** for two rules: "nothing needs JavaScript" becomes "every action works
without JavaScript; a first-party runtime enhances it", and owners compose sections instead of layout
primitives. The phase table is replaced by [PLAN.md](../blocks/PLAN.md).

Storefront blocks are **composite, data-bound blocks**:

- The block owns its markup and receives typed records from module providers.
- Studio controls only bounded presentation choices (variant, which optional fields show, copy).
- Modules own the data and the rules (owner decisions 2026-11-25, `studio-gap-register.md`).
- Every visitor action is a form or a link with a 303 redirect, so nothing needs JavaScript.
- The layout primitives stay for free-form pages.

The block catalogue, provider fields, actions and their module effects, and the module gaps are
described in the mockup's BLOCKS.md, SYSTEM.md and MODULES.md. They are built in phases, each
shipping working blocks end to end:

| Phase | Blocks | Modules |
|---|---|---|
| **1 (this ADR)** | site header (storefront shape), phone tab bar, footer columns + trust strip, `page_band`, `empty_state` (404, missing record, no results, empty cart), theme tokens | none |
| 2 | product card v2, listing with filters/sort/pages, category tiles, product page (gallery, specs, delivery box), cart and checkout v2 (zones, fees), order status | Inventory brand, attributes, compare-at, lead days; Website delivery zones and payments; order notifications; accounting entries for website orders |
| 3 | service list v2, repair booking and tracking with quotes, contact panel, policy page, hero, need picker, how-it-works, FAQ, ask-on-WhatsApp, cookie consent, sitemap and JSON-LD | Help Desk offering fields; Maintenance quotes and history; business hours |
| 4 | search suggestions, reviews, guides, books, compare, presets for pharmacy, restaurant and clinic | search index, reviews, content, digital products, appointments |

### Phase 1

#### D1. One opt-in key: `storefront`
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D6 (25 Dec 2026):** themes and groups replace the opt-in; there is no legacy mode.

Site settings gain one key, validated by `check_settings`:

```json
"storefront": {
  "version": 1,
  "tabs":  [{"icon": "home|grid|wrench|cart|user|whatsapp|phone|search", "label": "…", "labels": {"ar": "…", "en": "…"}, "href": "/shop"}],
  "trust": [{"icon": "<PAGE_ICONS name>", "title": "…", "title_labels": {…}, "text": "…", "text_labels": {…}}]
}
```

- `version: 1` switches the site to the storefront chrome and the derived tokens.
- Without the key nothing changes, byte for byte: published pages keep rendering from their
  activation snapshot exactly as today.
- `tabs` holds at most 5 rows. Hrefs follow the chrome link rules (`_check_link`) and labels follow
  the 40-character label rules. Without `tabs`, the renderer derives the tab bar from the header
  (D4).
- `trust` holds at most 4 rows: title ≤ 40 characters, text ≤ 80.

#### D2. Theme tokens derived from the shop's colours, with contrast guarantees
When `storefront.version` is set, `_theme_style` adds tokens computed on the server from the eight
owner colours. `kit.py` already has `contrast()`, `on_colour()` and `_raised()`; they move to a
shared `platform/site/tokens.py`.

| Token | Rule |
|---|---|
| `--sf-on-primary` | white or near-black, whichever is ≥ 4.5:1 on `primary` (allwirya.live's cyan gets dark text) |
| `--sf-link` | `primary` darkened in steps until it is ≥ 4.5:1 on `card` and on `background` |
| `--sf-primary-soft` | `primary` at 12% over `card` |
| `--sf-on-dark-muted` | `dark-foreground` mixed toward `dark` while it stays ≥ 4.5:1 |
| `--sf-primary-on-dark` | `primary` lightened until it is ≥ 4.5:1 on `dark` (accent words and icons in dark bands) |
| `--sf-muted` | `foreground` mixed toward `card` while it stays ≥ 4.5:1 on `card` and `background` |
| `--sf-line`, `--sf-line-strong` | `foreground` at 14% / 28% over `card` (dividers, field borders ≥ 3:1) |
| `--sf-primary-hover` | `primary` 8% toward `on-primary`'s opposite, keeping `--sf-on-primary` ≥ 4.5:1 |
| `--sf-radius`, `--sf-radius-s` | `shape.radius` (default 12) and `round(radius × 0.7)` |

`tokens.derive()` is a pure function. A property test runs it over a grid of palettes and asserts
every pair above meets its ratio. Owner colours are never refused; the derived tokens adapt.

#### D3. Header, storefront shape
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D6 (25 Dec 2026):** the header becomes the `header` group section with variants.

The storefront chrome reuses the header settings that exist and changes the shape:

- **Desktop**, row 1: logo or name, the search (wide), icons (WhatsApp, account, cart with count),
  and the language switch. Row 2: `bar_links`, then the header `links` and `actions` after a
  divider, and the CTA (`bar_cta_*`) at the end.
- **Phones**, one sticky row: logo, search field, WhatsApp, and the menu. Cart and account move to
  the tab bar. The language switch and every link move into the `<details>` menu, so nothing becomes
  unreachable.
- **Search** shows when `search_enabled`. The kit turns it on with target `/shop`.
- **Surface** is `dark` or `default` (light) (`header.surface`, which exists). Tokens decide every colour.

The markup is the same `_theme_chrome` output with one extra class (`mz-sf`) and the phone layout
in CSS, so an owner's existing header settings keep their meaning.

**Amended after the owner trial (sf1, 2026-12-23).** The header now looks the same whatever chrome
the owner had:

- **Icons.** Row 1 always carries WhatsApp, the account and the cart when the site has them. The
  renderer adds what the owner's icons lack:
  - WhatsApp from any WhatsApp link in the chrome, such as a footer social;
  - the account from a link to `/account`;
  - the cart from a link to `/cart`.
- **Row 2.** Row 2 is the shop's categories only. These are the header's own `bar_links`;
  otherwise the visitor route passes the published categories that hold a product the site shows,
  linked to the category page. Without categories, row 2 holds only the CTA.
- **Pages.** The site's pages live behind ☰ on every width, and in the footer.
- **Language.** The language switch stays in the phone's main row, in its short form (`EN` / `ع`).
  It is no longer only inside ☰.
- **Canvas.** The canvas reads the same categories from `GET /site/data/shop-categories`.

#### D4. Tab bar on phones
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D6 (25 Dec 2026):** the tab bar becomes the `tab-bar` group section; the derived bar is its default preset.

The tab bar is `<nav class="mz-tabbar">`, fixed to the bottom under 900 px (58 px plus the safe
area, about 7% of a 390 × 844 screen). It holds 3–5 tabs with an icon and a label; the current page
is marked `aria-current="page"` and the cart shows its count.

Without `storefront.tabs` it is derived from the header, in this order:

1. Home `/`.
2. The first header or bar link to `/shop` or `/category/…` (icon `grid`).
3. A link to `/services` (icon `wrench`).
4. The header cart icon (icon `cart`, with count).
5. The header user icon (icon `user`).

With fewer than 3 tabs there is no bar. Pages that carry the tab bar reserve its height at the
bottom, so content is never covered.

#### D5. Footer columns and the trust strip
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D6 (25 Dec 2026):** they become the `footer` and `trust-strip` group sections.

In storefront mode the footer draws, in this order:

1. The trust strip: `storefront.trust`, 2×2 on phones and 4 across on desktop.
2. The lines as facts (address, hours, phone).
3. The groups as up to 4 link columns.
4. The plain links.
5. The socials.

The surface follows `footer.surface`, and the kit writes `dark`.

**Amended after the owner trial (sf1).** The storefront footer is real columns with headings, on
the dark band:

- **Brand column.** The shop's name and its first line.
- **«الأقسام» (shop).** The shop's categories, plus «كل المنتجات». The owner's own `groups` take this
  place when there are any.
- **«الصفحات» (pages).** The header's and the footer's links, each page once.
- **«تواصل معنا» (contact).** The other lines and the WhatsApp link.
- **Socials.**

The trust strip stays above the footer.

#### D6. `page_band` block (replaces the white title card)
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D3 (25 Dec 2026):** it becomes the `page-header` section type.

`PAGE_BLOCKS["page_band"]`, category `basic`, in both manifest copies:

- **settings:** `visible`, `size` (`compact` | `normal`), `surface` (`dark` | `primary` | `card`),
  `crumbs` (bool, default true).
- **content:** `title` (text ≤ 120; empty means the page's own title in that language), `lead`
  (text ≤ 300), `image` (url, drawn on the far side on wide screens), `image_alt` (text ≤ 120).

It renders as:

```
<section class="mz-band">
  <nav aria-label="…"><ol class="mz-crumbs"> Home › <current/> </ol></nav>
  <h1> … </h1>
  <p class="mz-band-lead"> … </p>
</section>
```

The crumbs say Home → the page title. Deeper trails (shop › category) come with Phase 2's route
records. It is the page's level-1 heading.

- The **kit** writes it at the top of every page except home and product.
- The advanced Studio's **new page** starts with it instead of the title card.
- `simple/titles.py` gains «حوّل كروت العناوين لشريط العنوان» for existing pages (D9).

#### D7. `empty_state` block, 404 and empty states
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D3 and D6 (25 Dec 2026):** it becomes the `empty-state` section type and the `not-found` template.

`PAGE_BLOCKS["empty_state"]`, category `basic`:

- **settings:** `visible`, `icon` (`PAGE_ICONS`), `search` (bool: draw the site search form when
  the header has one).
- **content:** `title` (≤ 120), `text` (≤ 300), `primary_label` / `primary_href`,
  `secondary_label` / `secondary_href`.

It renders an icon, the title, the text, an optional search form and up to two links.

- `public_pages._route_notice_document` (unknown page, missing product, missing record) builds an
  `empty_state` tree, so every 404 gets the site's chrome, a search field and the ways back. The
  status stays 404 and `noindex`.
- The listing's no-results node becomes an `empty_state` with the site search. This is the one state
  that changes on existing sites: a bare paragraph becomes the boxed empty state. Owner content
  is untouched.
- The cart block's empty message gets the empty-state markup.

#### D8. One source for the stylesheet, one contract for the markup
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D3 and D18 (25 Dec 2026):** every preview is server-rendered; the generated Studio copy and the TypeScript chrome go.

**CSS.**

- The storefront rules live in one file, `platform/site/assets/storefront.css`. It is written
  against `@media` and uses only logical properties.
- `render_document` inlines it, minified, only when `storefront.version` is set. That is about
  14 KB raw and 4 KB gzipped.
- The Studio's copy, `studio/storefront.generated.css`, is produced from it by
  `scripts/gen_storefront_css.py`. The script prefixes every selector with `.preview-frame`, turns
  `@media (max/min-width)` into `@container`, and turns `position: fixed` into `sticky` (the canvas
  frame scrolls). A backend test fails when the generated file differs from the transform of the
  source, the way the manifest mirror test works.

**Markup.**

- `tests/fixtures/storefront_chrome/*.json` holds inputs (settings, page tree, language, path) and
  the HTML `render.py` produces for them. A Python test keeps the expected HTML current.
- A Vitest test renders the same inputs with `TreePreview` and compares the normalised markup.
  This covers header, tab bar, footer, trust strip, `page_band` and `empty_state`, in Arabic and
  English, dark and light.

#### D9. Adoption and migration
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D5 (25 Dec 2026):** schema-1 pages are reset, not rendered byte for byte.

There is no database migration. Every change is opt-in through `storefront.version` or through new
blocks in a page.

| Site | What happens after deploy | How it adopts |
|---|---|---|
| Any published site (owner or kit) | Nothing changes, except search: the header search now narrows a card listing (the kit's `/shop`) to the products whose Arabic or English name holds the words (it used to return the whole catalogue), the pager keeps the search, and a search with no results shows the new empty state. The activation snapshot has no `storefront` key, and pages contain no new blocks. | See the next rows |
| New Simple Studio site (wizard) | The kit (`KIT_VERSION` 2) writes `storefront`, a search-enabled band header, a dark footer with groups and trust, and `page_band` on every page except home and product. | Automatic, as drafts; public after «انشر» |
| Existing kit-made site, untouched (hashes match) | Unchanged until the owner presses «حدّث من بياناتي». The kit then rewrites untouched pages and the untouched chrome; on a live site the chrome goes into `chrome_draft`. | Automatic on refresh plus «انشر» |
| Existing site with owner chrome (Wirya) | Unchanged. The «المحل» card offers a switch, «شكل المتجر الجديد». It writes `storefront: {version: 1}` (plus a trust strip holding only promises the site keeps: cash on delivery with a checkout, its WhatsApp number, repair tracking) and, when the site has a shop and the header no search, the header search on `/shop`, into the chrome draft on a live site, or into the settings on a site that is not live. «انشر» applies it. The advanced Studio's design panel gets the same switch. | Opt-in, one switch plus «انشر» |
| Owner pages that open with a title card | Unchanged. The publish checklist lists them (item `title_bands`, button «حطّ شريط العنوان»), and `POST /site/simple/title-bands` replaces each detected title card (the page's first heading is level 1, says the page title, and is the only content of its column: `titles.band_card`) with a `page_band` that prints the page title, in the drafts (snapshotted). The home page is left to the existing «احذف العنوان المكرر» item. The tab bar follows the header (D3), so the switch writes no `tabs`. | Opt-in, one button plus «انشر» |

Rollback: switch `storefront` off (one switch) or restore a page draft. Both are ordinary edits.

#### D10. Budgets and rules
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D10 and D16 (25 Dec 2026)** for the performance rules (JavaScript allowed, no CSS or HTML caps,
performance measured against allwirya.live). The accessibility and Arabic typography rules are kept
and extended (ADR-021 D11, D17).

- **Performance:**
  - no JavaScript on the public page;
  - the storefront CSS is ≤ 16 KB raw;
  - the icons are inline SVG paths already used by `_header_icon`;
  - no new web fonts (the self-hosted Plex, Cairo and Exo files);
  - the HTML of a kit page stays ≤ 60 KB.
- **Accessibility:**
  - tap targets ≥ 44 px;
  - focus ring 3 px;
  - a skip link;
  - `aria-current` on the tab and the crumb;
  - labelled search;
  - the tab bar is a `<nav>` with a label;
  - contrast guaranteed by D2;
  - `prefers-reduced-motion` removes transitions.
- **Arabic typography:**
  - no letter-spacing under `:lang(ar)`;
  - line-height 1.35 for headings and 1.7 for body;
  - display fonts only on h1 and h2;
  - Western digits;
  - Latin runs in chrome labels isolated with `dir="auto"`.

#### D11. What Phase 1 does not change
- Page blocks other than the two new ones.
- Card and listing data.
- Checkout, consent and SEO.
- The editor UI beyond the design-panel switch and the new blocks in the library and inspector.

### Phase 2: the shop (addendum, 2026-12-23)
Phase 2 ships the shop end to end: the product card, the listing with filters, the product page,
cart and checkout with delivery zones, the order confirmation, and the module effects behind them
(Inventory fields, delivery zones, the ledger). It follows the Phase 1 rules: opt-in for published
sites, no JavaScript on the public page, and one tested path per action.

#### P2-D1. Inventory data for selling online
New, all additive and tenant-scoped with row-level security:

| Table / column | Shape | Notes |
|---|---|---|
| `brands` | `id, name (≤128), name_en?, created_at`, unique per workspace on `lower(name)` | Managed from the product form (pick or add) and the Excel import |
| `products.brand_id` | FK `brands`, `ON DELETE SET NULL` | `products.company` is left as it is (no data move) |
| `products.compare_at_price` | `numeric(12,2)` null | The shop's **own** previous price. It shows struck through only when it is above the current price |
| `attribute_defs` | `id, key (slug ≤40), name, name_en?, unit?, on_card bool, position`, unique `(tenant, key)` | «المواصفات»: what the shop describes products by (RAM, screen…). `on_card`: the first three go on the card's specs line |
| `product_attributes` | `(product_id, attribute_id)` PK, `value (≤120)`, `value_en?` | One value per spec per product |
| `product_images` (exists) | rows now used | The product's extra photos, after its main `image_url`. Up to 11 extra. Each is a `product_image` workspace file whose owner is `"<product id>/<image id>"`, so replacing the main photo never deletes them and the storefront's media rule (`/t/<tenant>/product_image/…`) applies unchanged |

ERP: the product form gets a «الموقع والمواصفات» part (brand, previous price, specs, extra photos).
Inventory gets a «الماركات والمواصفات» screen. The Excel import (ADR-019) gets the columns
«الماركة» (a missing brand is created and removed again by «تراجع عن الاستيراد»), «السعر قبل
الخصم», and one column per defined spec (`attr:<key>`).

#### P2-D2. Consent v5
`mizan.inventory-website-cards.experimental.v5` keeps the v4 payload (prices, photos,
description, availability, currency) and widens the wording: the name **with its brand and
specs**, **all** its photos when photos are on, and its **previous price** when prices are on. A
v3 or v4 row still renders exactly as before: brand, specs, extra photos and the previous price
are read only under v5. The Simple Studio and the ERP's website switches record v5 from now on.

#### P2-D3. Blocks
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D3 and D6 (25 Dec 2026):** these blocks become section types and template cores
(`product-listing`, `product-main`, `product-rail`, `category-nav`, `hero`); the card is the shared `product-card` partial.

Four new blocks (manifest category `basic`, like `cart` and `checkout`). Every one is data-bound and resolved on the server
before rendering, the way `cart` and `checkout` are: `render_document(..., shop=...)` gets the
records, and the block draws them. A block without data renders its inert sample (Studio) or
nothing (public).

| Block | Settings | Data | Visitor actions |
|---|---|---|---|
| `product_listing` | `per_page` (`"12"`/`"24"`), `filters` (bool), `sort` default, `scope` (`all`, `route`) | The catalogue; with `scope: route`, the category its address names (`/category/c/<id>`), which makes the page a category template | One GET form: `q`, `cat`, `brand` (repeatable), `min`, `max`, `stock=1`, `sort` (`new`, `price_asc`, `price_desc`, `name`), `p` |
| `product_detail` | `related` (bool), `whatsapp` (bool) | The route product (`/product/<slug>`) | `cart.add` (qty), `wishlist`, WhatsApp order link |
| `product_rail` | `source` (`new`, `category`), `category?`, `limit` ≤ 12 | The catalogue | `cart.add` |
| `category_tiles` | `limit` ≤ 12 | Published categories with the count of products a visitor can reach | links |

**The card (B8)** is not a block. It is one renderer used by the listing, the rail and the
related row: a square photo plate, the heart, the brand, a two-line name, the specs line, the
price with the previous price, availability (`in_stock`, `on_order`: tracked at 0 with backorder,
`out_of_stock`), and a 44 px add button. Out of stock shows «اسأل على واتساب» instead of add.

**The listing (B9).** Two columns on phones, three on tablets, four on desktop. Filters: a
`<details>` sheet on phones and a sidebar on desktop, with price from/to, brand and category
checkboxes with counts, and «المتوفر بس». The sort select, the search in the results, removable
chips, «N منتج», and a numbered pager. Facets are counted **after consent and before paging**, so a
count is what the visitor can reach. Canonical is the unfiltered address; any URL with a filter,
a search or a sort gets `noindex,follow`. No results renders `empty_state` (Phase 1 D7).

**The product page (B10).**
- A gallery: a scroll-snap track and thumbnail anchors, no JavaScript; one photo means no
  thumbnails.
- Breadcrumbs (shop › category › product) with `BreadcrumbList` JSON-LD.
- Brand (a link to the listing filtered by it), the H1, and spec chips.
- Price and previous price, availability, quantity, add to cart, and «اطلب على واتساب»
  (prefilled with the name, the price and the address).
- A delivery box from the zones (P2-D4): «التوصيل لـ N مناطق من X» and pickup.
- The specs table, the description and a related rail.
- On phones, a sticky buy bar (price, WhatsApp, add) replaces the tab bar on this route.
- JSON-LD `Product` with the brand, the images and an `Offer` (price, currency, availability).
- `<title>` is the product name. An unknown slug is a 404 (Phase 1).

The cart and checkout blocks keep their ids and gain the Phase 2 layout when the site has
`storefront.version`:
- **Cart:** lines with a thumbnail, a summary with «التوصيل: بيتحدد في الخطوة الجاية (من X)».
- **Checkout:** three numbered steps (your details, delivery or pickup with the fee of each zone,
  payment), and a summary aside.
- **Order confirmation (B17):** the confirmation after checkout shows the number, the lines, the
  zone, the fee and the total, what happens next, and «اسأل عن طلبك على واتساب». It is shown only
  to the browser holding the cart cookie that placed the order (the cart row keeps
  `order_number`), or to whoever holds the order's secret token: since E1-01 the checkout
  redirects to `?ordered=<code>&t=<token>`, a 128-bit token per order (ADR-021 D15). An order
  number in a URL alone reveals nothing.
- **Order codes and money (E1-01, amended 25 Dec 2026).** Each workspace numbers its website
  orders in sequence (`platform/archive/numbering.py`), in its activity's format
  (`"site.order_code"` in `activity.json`, default `ORD-{YYMM}-{seq4}`, the month in the
  workspace's clock); `(tenant_id, order_number)` is unique. Money is `numeric(14,2)`, lines carry
  their order's `tenant_id` under RLS, and `payment_status` is `unpaid`, `awaiting_payment`, `paid`
  or `refunded`. Orders placed before keep their random `ORD-YYYYMM-NNNN`; a code that had repeated
  in a workspace got a `-2`, `-3` suffix (v156).

**The home hero (amended 23 Dec 2026, owner decision).** `shop_hero` moves into Phase 2: a dark
(or brand) band with a line above the heading, the heading (the home page's H1), a lead, a primary
and a secondary call to action, and up to four feature cards (`f1..f4`: an icon setting, a title,
a line and an optional link each). It holds no data. Its link fields (`*_href`) may be a trusted
outside link (WhatsApp), the same rule as `href` (`outside_links.py`), in publish and in the
visitor route alike.

**The card, as built.** The heart is a 36 px icon button on the photo (signed in: it adds or removes;
not signed in: a link to the account page); the card has no «احفظ للاحقاً» button. The grid is two
columns on phones, three on tablets and four on desktop.

**Styles.** The shop's CSS is its own file (`assets/shop.css`) and is inlined only on a page that
draws a shop block, or a storefront cart or checkout, so Phase 1's 16 KB storefront budget holds
and other pages are unchanged. The canvas copy is generated with it (`shop.generated.css`).

#### P2-D4. Delivery zones (Website)
- `site_delivery_zones(id, name, name_en?, fee numeric(12,2) ≥ 0, free_above numeric?, active, position)`.
- Store setting `site_pickup`: `{enabled, address?, address_en?, show_ready?}`. `show_ready` (absent:
  on) is «اعرض مدة التجهيز للاستلام»; off, pickup reads «هنبلغك لما طلبك يجهز» instead of a time.
- Store setting `site_delivery_calendar`: `{closed_days: ["fri", ...]}`, the weekdays the shop doesn't
  deliver (at most six). A zone's days print as dates counted from today in the time zone of the
  workspace's country profile (Egypt: Africa/Cairo), skipping those days: «يصلك بين الأحد، 27 ديسمبر
  والأربعاء، 30 ديسمبر». The cart line keeps the day count with the dates in brief.
- `storefront_orders` gains `zone_id` (no FK; the zone may be deleted later) and `zone_name` (the
  name at the time of the order).

**Checkout.** When the workspace has an active zone or pickup is on, the visitor must choose one.
The server computes the fee:
- the zone's fee, or 0 when the subtotal reaches `free_above`;
- pickup costs 0.

It stores `delivery_type`, `zone_id`, `zone_name` and `delivery_fee`, and
`total_amount = subtotal + fee`. A posted zone that is inactive or unknown sends the visitor back
with `cart_error=zone`. A workspace with no zone and no pickup keeps the Phase 1 behaviour: delivery
with no fee.

**A refused checkout comes back filled.** Every refusal (`name`, `phone`, `address`, `zone`,
`checkout_items`, `empty`, `busy`) keeps the five fields as sent (name, phone, address, notes, the delivery
choice) in the visitor's own browser and nowhere on the server
(`website_api/checkout_cookie.py`, 28 Dec 2026; before that, on the open cart). It is a cookie no
script can read, sent with the checkout page only. The checkout page fills its form from it and puts
the reason beside its field (`aria-invalid`, `aria-describedby`, focus) with a short linked summary
on top. The draft is personal data, so it lives briefly: the answer that places the order wipes it,
and it ends after 30 minutes. Until then the visitor may go to the cart and back
(docs/storefront-stock-guard.md). A shop that closed meanwhile, and too many tries in a row, keep it
the same way. The page is drawn by the visitor route from the GET request rather than in the POST's
response, so a reload never sends the order again.

**A cart is not kept forever (#521).** An open cart is removed 30 days after its last change, or 90
days when a signed-in customer last changed it (`site_carts.customer_id`, set from the session
cookie on each add or change; signing out never clears it, and a removed customer leaves a guest's
cart). The nightly `idempotency_cleanup` removes them in every workspace
(`platform/site/cart_retention.py`); the items live on the row and go with it. A cart that became an
order is never touched: its cookie opens that order's confirmation. The store kit's privacy text
says so on a site with a cart (the 90 days only where visitors can sign in).

**Owner screens:**
- ERP Website tab «التوصيل»: zones table (name AR/EN, fee, free above, on/off, order) and pickup.
- Simple Studio card «التوصيل» on the ready screen: the same list, in plain words.

The orders list, the order detail and «اللي وصلك» show the zone and the fee.

#### P2-D5. Website orders reach the books
> **Superseded by [ADR-022](ADR-022-system-structure.md) D4 (M2-20, 28 Dec 2026):** a completed order is a sale, whose
> own entry replaces the one described here (source `sale`, the same accounts and figures). Entries posted before stay.

A status change emits `site_order.completed` when an order reaches `completed`, and
`site_order.reopened` when it leaves `completed` (a step back, or a cancel after delivery), in the
status change's own transaction. Accounting listens (ADR-014 D3); nothing is
posted where accounting is not active.

On completed (source `site_order`, event `complete`, idempotent per order), dated the day it
completes:

| Line | Account (role) | Amount |
|---|---|---|
| Dr | `cod_receivable` (new, 128 «تحصيل عند الاستلام») for COD | `total_amount` |
| Cr | `sales` | lines' net (after VAT, as sales posting does) |
| Cr | `delivery_income` (new, 433 «إيرادات التوصيل») | the fee's net |
| Cr | `vat_output` | VAT of the lines and of the fee, when the workspace is VAT-registered |
| Dr / Cr | `cogs` / `inventory` | Σ `unit_cost × qty`, the cost the lines left stock at on confirm |

- VAT is computed with `vat.document_taxes`: the lines by each product's tax code, and the fee
  as `standard`. A website price is what the visitor pays, so VAT is always inside it
  (`inclusive=True`), whatever `prices_include_vat` says for the till.
- Reopening a completed order posts the reversal; completing it again posts a fresh entry (each
  round has its own source id, so completing twice in a row posts once). A cancel after completion
  is a reopen, and its stock comes back as today.
- No `Sale` document is created. A sale belongs to a cashier, a drawer and a shift; a website
  order is its own document with its own number. The ledger uses the same accounts and VAT rules
  as `posting/sales.py`, so revenue, VAT and cost of sales read the same in the reports.
- Moving COD money from `cod_receivable` into a safe is an ordinary journal or safe deposit; a
  collection screen comes later.

#### P2-D6. The kit and adoption
> **Superseded by [ADR-021](ADR-021-section-types-themes-and-one-editor.md) D5 and D18 (25 Dec 2026):** the kit writes schema-2 documents (`KIT_VERSION` 4).

- `KIT_VERSION` 3.
  - **Shop:** `page_band` + `product_listing`.
  - **Category:** `page_band` (the category name) + `product_listing` scoped by the route.
  - **Product:** `product_detail`.
  - **Home:** `shop_hero` (the shop's name, its line, «تسوّق دلوقتي», WhatsApp, and the
    first four "why" items as feature cards), then `category_tiles`, then a `product_rail` of the
    newest products.
- Published pages that contain no new blocks render byte for byte as before, as in Phase 1. Kit
  sites get the new pages through «حدّث من بياناتي», as drafts. A kit page the owner edited is
  kept, unless the owner lists it in `replace`; then the kit's page takes its place (the edit
  stays in the page's history).
- The products consent is recorded at v5 the next time the owner saves the products step, or on
  a rebuild.
- Delivery zones are off until the owner adds one, so no published checkout changes on deploy.

#### P2-D7. The canvas
The new blocks are drawn on the canvas from the server: `POST /site/storefront/block-preview`
renders the block with `render.py` for the signed-in preview audience, and the canvas inserts that
HTML, inert. There is no TypeScript copy of this markup, so it cannot drift. Phase 1's mirrored
chrome keeps its fixture contract.

#### P2-D8. Not in Phase 2
Moved to Phase 3:
- order messages (M10);
- delivery dates from lead days;
- attribute facets;
- InstaPay and wallet payments;
- the need picker and how-it-works blocks (the hero moved into Phase 2, see P2-D3).

Phase 2 offers cash on delivery, and cash at the shop for pickup.

### Phase 2 fixes from the owner trial (addendum, 2026-12-24)
The owner-style trial on the live Phase 2 shop (sf2) changed these contracts. Each item names the
pull request of the stack that carries it.

- **One availability rule** (`inventory/storefront/stock.py`, `availability`; availability PR). A
  product with stock above zero is «متوفر» / InStock. A product whose stock is not counted, or at
  zero or below with «السماح بالبيع عند نفاد المخزون» on, is «متاح بالطلب» / "Available to order"
  / BackOrder and can be ordered. Anything else is «غير متوفر حاليًا» / OutOfStock with a WhatsApp
  question, and the cart and checkout refuse it. The label, the JSON-LD, the add button, the cart
  and the checkout all read this one function. The switch stays per product; no shop-level switch
  was added. Completing an order that takes stock below zero is still allowed, and «اللي وصلك»
  says which products went below zero.
- **Delivery days and English zone names (v151; delivery PR).**
  `site_delivery_zones.days_min/days_max` (0–60, both empty when the shop doesn't say) are shown
  on the product page, the cart and the checkout. `storefront_orders.zone_name_en` keeps the
  zone's English name with the order, for the English confirmation and «اللي وصلك».
- **The checkout summary** (delivery PR) lists the items, the delivery line and the total for each
  delivery choice, all priced on the server. The chosen one shows through CSS `:has()` on the
  radio. The order is still priced again on the server when it is placed.
- **One money format** (delivery PR). `storefront_values.money_display` groups thousands and drops
  a whole amount's ".00" in both languages ("43,200 EGP", «43,200 ج.م»).
- **Listing addresses** (filter PR). A brand or category is written as a word from its name
  (`catalog.facet_slug`, `?brand=logitech`) and read back by name, so nothing is stored. Old id
  links keep working, and a word two records share is never written. A request carrying the empty
  fields a GET form sends is redirected (302) to the same address without them. Filtered pages
  stay noindex.
- **Warranty and returns (v152; product page PR).** The shop's lines live in the store setting
  `site_promises` (`/site/delivery/promises`, `site.manage`). A product's own `products.warranty`
  / `warranty_en` (v5 consent, like the specs) wins over the shop's warranty line. Each line shows
  in the product page's delivery box only when written, with a link to `/policies` when that page
  is live.
- **«اشترِ الآن»** (product page PR) posts the same add with `go=checkout`. The cart route then
  answers with the site's checkout page, else its cart page, else the usual add redirect. `go`
  takes no other value.
- **The first script** (product page PR). The product page's share button uses the Web Share API,
  or copies the link where the API is missing. This is the only script a public page carries, and
  the Content-Security-Policy pins it by its SHA-256 (`script-src 'sha256-…'`). Without it, the
  button opens a plain menu of share links and the address itself.
- **Cloudflare's analytics beacon** is the one console error on a live page. It is blocked by
  this policy on purpose, and the analytics' automatic setup should be turned off in the
  Cloudflare dashboard. `Cache-Control: no-transform` would stop the injection, but it would also
  stop Cloudflare's compression, so it is not used.

## Consequences
- Sites get a header, a phone tab bar, a title band and a footer that read like a shop, with no
  per-business code and no new data.
- The canvas and the public page share one stylesheet source and one markup contract, so the
  editor cannot drift from the site without a failing test.
- Two blocks are added to the manifest (`page_band`, `empty_state`); the mirror rule applies.
- **Shared files** with parallel work, to be named in each pull request: `render.py` (link
  building), `studio/treerender.tsx` and `NativeChrome.tsx` / `sharedChrome.ts` (Studio chrome),
  `kit.py`; in Phase 2 also the product form and `inventory/storefront/cards.py`, the checkout
  route `public_cart.py`, and `posting/` in accounting.

## Alternatives considered
- **Restyle the existing chrome with no opt-in.** Rejected. Published sites would change on deploy
  without their owner, and the activation snapshots exist precisely so they don't.
- **Server-render the chrome into the canvas.** This would be exact parity, but the canvas is
  synchronous and edits the chrome live as the owner types. The golden-fixture contract gives the
  same guarantee without a round trip per keystroke.
- **An external cached stylesheet file.** It is smaller per page, but the Studio previews and the
  data preview render documents outside the public origin. Inlining is kept for Phase 1 and
  revisited with Phase 2's budget.
