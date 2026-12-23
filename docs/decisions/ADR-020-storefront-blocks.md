# ADR-020: Storefront blocks and theme tokens for public sites

## Status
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

## Consequences
- Sites get a header, a phone tab bar, a title band and a footer that read like a shop, with no
  per-business code and no new data.
- The canvas and the public page share one stylesheet source and one markup contract, so the
  editor cannot drift from the site without a failing test.
- Two blocks are added to the manifest (`page_band`, `empty_state`); the mirror rule applies.
- **Shared files** with parallel work, to be named in each pull request: `render.py` (link
  building), `studio/treerender.tsx` and `NativeChrome.tsx` / `sharedChrome.ts` (Studio chrome),
  `kit.py`.

## Alternatives considered
- **Restyle the existing chrome with no opt-in.** Rejected. Published sites would change on deploy
  without their owner, and the activation snapshots exist precisely so they don't.
- **Server-render the chrome into the canvas.** This would be exact parity, but the canvas is
  synchronous and edits the chrome live as the owner types. The golden-fixture contract gives the
  same guarantee without a round trip per keystroke.
- **An external cached stylesheet file.** It is smaller per page, but the Studio previews and the
  data preview render documents outside the public origin. Inlining is kept for Phase 1 and
  revisited with Phase 2's budget.
