# ADR-021: Section types with variants, themes and motion for public sites; one editor

## Status
Accepted 2026-12-25. The owner approved the design on 24–25 Dec 2026 and answered its open
questions after trying the clickable editor mockup; the answers are recorded in the design
repository's [DECISIONS.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/allwirya-blocks/DECISIONS.md) and summarised in "Owner answers"
below. Nothing here is built yet; [PLAN.md](../blocks/PLAN.md) is the build order.

It supersedes parts of ADR-017 and ADR-020 (and parts of ADR-015), listed in D20. Read with:

- [CATALOGUE.md](../blocks/CATALOGUE.md): every section type and variant, merged from the four reference sites.
- [ERP-GAPS.md](../blocks/ERP-GAPS.md): what the ERP must add for those sites.
- [SYSTEM-REVIEW.md](../blocks/SYSTEM-REVIEW.md): the review of the current design this ADR answers in part.
- [PLAN.md](../blocks/PLAN.md): milestones and PR-sized slices.

The reference inventories, mockups and recordings live in the design repository
[Mizan-corp/mizan-design](https://github.com/Mizan-corp/mizan-design/tree/0348b7a) (private; text at commit `0348b7a`, screenshots and
videos kept locally by the team). Links to it below are pinned to that commit.

## Context
Facts from master `d4422aeb` (25 Dec 2026). Paths are relative to the repo root; `site/` means
`system/core/backend/app/platform/site/`.

1. **A section has no identity in the stored page.** A page is one `section` root holding
   anonymous `columns` rows, `column`s and blocks (`system/core/backend/app/framework/manifest.py`,
   `PAGE_BLOCKS` from line 657; node keys `id type settings content children bindings repeat
   card` only). Nothing records which section type, variant or preset made a row, so "switch the
   design, keep the content" cannot work on today's data. The Simple Studio guesses a row's kind
   from its contents (`system/erp/frontend/src/platform/site/simple/edit/editModel.ts`).
2. **Blocks have no design variants.** The closest are small settings (`gallery.mode`,
   `text.variant`, `page_band.surface`, `header.layout`, `footer.layout`). The kit's composite
   blocks (`shop_hero`, `product_rail`, `category_tiles`, `product_listing`, `product_detail`,
   `page_band`; `site/simple/kit.py`, `KIT_VERSION = 3`) cannot be edited in the Simple Studio at
   all.
3. **Versions are declared and never read.** 35 block declarations carry `"version": 1`; there is
   no page schema version and no migration of stored trees. The tree validator exists three times
   (`framework/manifest.py`, its SDK copy `sdk/python/mizan_sdk/manifest.py`, and the Studio's
   `studio/nativeTree.ts`), and the advanced Studio draws pages with a TypeScript copy of the
   renderer (`studio/treerender.tsx`) kept honest by fixture tests (ADR-020 D8).
4. **Two editors.** The advanced Studio (`system/erp/frontend/src/platform/site/studio/`, 147
   files, about 1.3 MB) is the only editor that can sign an owner in (`studio/PreviewSession.tsx:73-94`),
   edit a link, create, rename or archive a page, restore history, and set most header and footer
   details; fonts are set there or in the ERP theme picker (`platform/themes/components/OwnerThemePicker.tsx`).
   The Simple Studio (`.../site/simple/`) is on for workspaces created from 23 Dec 2026, the
   opt-in row or an environment list (`site/simple_flag.py`, ADR-017 D6). It falls back to the
   advanced Studio for `?mode=advanced`, any `?page=` deep link, a signed-out owner and every
   older workspace (`simple/studioMode.ts:9-22`), and its own publish checklist sends dead links
   and off-site addresses to the advanced Studio (`site/simple/publish.py:374-375`). Simple's wizard
   still draws its preview with the TypeScript renderer (`simple/Wizard.tsx:68`).
5. **Site settings are live, not drafted.** `site_settings` is one JSON document per workspace
   (theme, header, footer), written immediately by `PUT /site/settings` and copied into every
   `site_activation` row as a theme snapshot. The Simple Studio works around it with a
   `chrome_draft` inside its own `StoreSetting` record (`site/simple/menu.py`).
6. **The theme is eight colours, a radius and two font choices** (`site/service.py`
   `check_settings`), plus derived storefront tokens with contrast guarantees (`site/tokens.py`,
   ADR-020 D2). No spacing, type scale, texture or motion tokens.
7. **Public pages ship no JavaScript but one pinned script, by policy and by CSP.** ADR-020 D10,
   two tests (`website/backend/tests/test_public_pages.py`, `system/core/backend/tests/test_storefront_chrome.py`)
   and the header in `website/backend/website_api/routers/public_pages.py:69-75`:
   `default-src 'none'; script-src 'sha256-…'; style-src 'unsafe-inline'; img-src 'self' https:;
   frame-src <YouTube, Maps>; font-src 'self'; form-action 'self'; base-uri 'none';
   frame-ancestors 'none'`. The one script is the product page's share button, pinned by its hash
   (ADR-020, "Phase 2 fixes from the owner trial"). Every visitor action is a form post answering 303.
8. **Motion is four entrance keyframes that play on page load** (`fade rise slide zoom`,
   `site/render.py` base CSS), not on scroll; no page transitions, no overlays with exits, no
   smooth scrolling. Mobile motion overrides are stored but dropped on the live page.
9. **Public addresses carry the workspace twice.** Sites are served on
   `{slug}-c.allmizan.live` (`deploy/server/storefront-hosts.sh`,
   `docs/public-site-per-workspace-host.md`) under `/site/{slug}/{page}`
   (`public_pages.py:1235-1280`); categories are `/category/c/<id>`; English is `?lang=en`.
10. **The four reference sites** ([allwirya.live](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/allwirya-blocks/INVENTORY.md),
    [Dentop](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/reference-sites/dentop/INVENTORY.md),
    [ZAYMO](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/reference-sites/zaymo/INVENTORY.md),
    [Jeanzy](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/reference-sites/jeanzy/INVENTORY.md) inventories) need far more than the
    registry offers: allwirya.live alone classifies into 49 content section types with 116
    variants and 13 chrome parts; it runs Lenis smooth scrolling, view-transition page swaps,
    animated drawers and sheets, live search, add to cart without reload and a consent-gated GA4.
    Its first-party JavaScript is 169–186 KB compressed on every page.
11. **The research** (the owner's report «Block variants in site builders», 24 Dec 2026, kept outside
    the repositories) finds that only a layout
    choice over one shared content schema survives a change of mind; that structured slots beat
    free placement for non-technical owners; that themes should swap token bundles, never markup;
    and that stored content must be migrated ahead of time by chained functions.
12. **There are no real customers yet.** Every workspace is a trial (owner, 24 Dec 2026), so stored
    pages can be dropped instead of converted.

## Decision

### D1. Words
| Word | Meaning |
|---|---|
| **Site** | A workspace's public website: its settings, theme, groups, templates and pages. One per workspace. |
| **Page** | An owner page (home, about, landing…): an ordered list of sections. |
| **Template** | The page for one kind of system route (product, category, cart, checkout, booking…). It holds one locked **core** section plus free sections above and below. One per kind, per site. |
| **Group** | A site-wide list of sections drawn on every page: `header`, `phone` (app bar, tab bar, bottom bars), `footer`, `overlays` (cart drawer, search, consent, toasts…). |
| **Section type** | A kind of section with one content schema, for example `hero`, `faq`, `product-rail`. Declared in code (D3). |
| **Variant** | One designed layout of a section type. Every variant of a type reads the same content. |
| **Section** | One instance of a section type on a page, template or group, with its own id, variant, content, items, data binding and settings. |
| **Item** | One entry of a repeatable list inside a section (a FAQ question, a slide, a footer column). |
| **Part** | A named piece of a core section (gallery, price, variant picker, add to cart…). Required parts cannot be hidden; optional parts can be hidden and reordered. |
| **Preset** | Named starting content for a section type (variant + sample content + settings), shown as a picture when adding a section. A preset is forgotten once added; the variant is not. |
| **Theme** | A package of tokens (colour, type, space, radius, texture, motion). Never markup, never variants. |
| **Motion preset** | A named motion (rise, line reveal, push…) with timings taken from theme tokens. |

### D2. The page document (schema 2)
Pages, templates and groups are stored in the same shape, in `site_pages`, with the existing
draft, published, revision and snapshot machinery. `draft_tree` and `published_tree` hold:

```json
{
  "schema": 2,
  "kind": "page",
  "template": null,
  "sections": [
    {
      "id": "s_7f3a9c2e1b",
      "type": "hero",
      "type_version": 1,
      "variant": "split-two-paths",
      "variant_phone": null,
      "content": {
        "eyebrow": {"ar": "صيانة وتجارة", "en": "Repairs and retail"},
        "title":   {"ar": "جهازك في أيد أمينة", "en": "Your device in safe hands"},
        "media":   {"file": "/uploads/t/…/hero.webp", "focal": [0.42, 0.35],
                    "alt": {"ar": "…", "en": "…"}},
        "actions": [{"id": "i_k2m9", "label": {"ar": "احجز صيانة", "en": "Book a repair"},
                     "to": {"kind": "template", "template": "booking"}, "style": "primary"}],
        "paths":   [{"id": "i_p1q8", "style": "dark-photo", "title": {"ar": "…", "en": "…"}, "…": "…"}]
      },
      "data": {"paths.i_p1q8.thumbs": {"source": "inventory.products",
                                      "mode": "query", "query": {"category": "c_laptops", "sort": "newest"},
                                      "limit": 3}},
      "settings": {"surface": "ink", "align": "start", "spacing": "l"},
      "show_on": ["phone", "computer"],
      "languages": ["ar", "en"],
      "motion": {"entrance": "theme", "stagger": "off", "signature": "theme"},
      "origin": {"kit": "store-from-data", "role": "home.hero", "hash": "9c1e…"},
      "retired": {}
    }
  ]
}
```

| Key | Rule |
|---|---|
| `schema` | `2`. Schema 1 trees (today's) are not read by the new renderer (D5). |
| `kind` | `page`, `template` or `group`. |
| `template` | For `kind: template`: the system route kind (`product`, `category`, …, D6). For `kind: group`: the group name. |
| `sections[].id` | `s_` + 8–16 lowercase letters or digits, unique in the site (not only the page), never reused. Analytics, the editor, anchors and kit marks key on it. |
| `type`, `type_version` | A registered section type and the version of its schema this section was saved with (D5). |
| `variant` | Always a registered variant of the type: the preset's, or the owner's pick. Never null, and a theme never changes it (D8). |
| `variant_phone` | Optional: a different variant **of the same type** below 768 px (a carousel on phones, a grid on computers). Both are rendered and switched by CSS; the editor shows the cost. Only variants that declare `phone_alternative: true` may be chosen. There are no hand-made phone layouts. |
| `content` | The owner's copy and media, validated against the **type's** content schema, not the variant's (below). |
| `data` | Bindings from content slots to ERP records (D19). Keys are slot paths. |
| `settings` | Bounded choices the type declares (surface, spacing, columns, autoplay…). Never raw CSS, never hex colours. |
| `show_on` | `phone` (< 768 px), `computer` (≥ 768 px), or both (the default). The editor offers «يظهر على: الاتنين / الموبايل بس / الكمبيوتر بس». Rendered on the server for every device and hidden by CSS, so one cached HTML serves all (D16). A section hidden everywhere is refused; the editor offers "delete" instead. |
| `languages` | The site languages the section appears in. Default: all of them. For the rare section that only makes sense in one language. |
| `motion` | One value per motion slot the variant declares: `"theme"`, `"off"` or a preset id from that slot's list (D9). Missing slot = `"theme"`. |
| `origin` | Optional kit mark: which kit and role made the section, and the hash of its content as written. The kit refreshes a section only while the hash still matches (per section, not per page as today). |
| `retired` | Values of fields a later type version removed (D5). Never rendered; shown in the editor as "from an older version" with copy and discard. |

**Content kinds.** A type's content schema is built from these kinds only:

| Kind | Stored as | Notes |
|---|---|---|
| `text` | `{ar?, en?}` | One line, a declared maximum length. |
| `rich_text` | `{ar?, en?}` holding sanitized HTML | Marks: bold, italic, link, line break; `long` adds lists, h3/h4 and quotes. Sanitized on save (`nh3`, as today). |
| `media` | `{file, kind: image\|video, focal: [x, y], alt: {ar?, en?}, by_lang?: {en: {file}}}` | Uploaded files only. `focal` crops one photo correctly in every variant. `by_lang` for photos with text in them. |
| `link` | `{label?: {ar?, en?}, to: {kind, …}, style?}` | `to.kind`: `page` (by page **id**), `template`, `record` (`{source, id}`), `anchor` (`{section}`), `whatsapp` (`{text: {ar, en}}`, the number from settings), `phone`, `email`, `map`, `outside` (the trusted list in `site/outside_links.py`). Resolved at render, so renaming a page never breaks a link. |
| `icon` | an icon id | From the platform icon set (lucide-style, mirrored where directional). |
| `number`, `money`, `duration` | numbers with units | `money` in the shop's currency (D14). |
| `choice`, `bool` | value | Declared options only. |
| `date`, `time` | ISO strings | |
| `record` | `{source, id}` | One ERP record the owner picked (a flagship service, a featured product). |
| `list` | `[{id, …fields}]` | Repeatable items with `min`, `max` and an item schema. An item may hold one more `list` of plain kinds (a footer column's links), never deeper. |
| `token text` | `text` with `{tokens}` | Only tokens the type declares, such as `{catalog.min_price}`, `{shop.phone}`, `{order.code}`. |

**"Not shown in this layout."** A variant declares which content fields and how many items it
renders. Switching variant never deletes anything: fields the new variant does not draw stay in
`content`, and the editor lists them under «مش ظاهر في الشكل ده» (not shown in this layout), so
switching back restores them. Items beyond a variant's capacity stay in the list, marked "not
shown", with a count on the variant picker.

**Limits.** At most 40 sections per page (the editor warns from 20), 200 KB per document,
2 levels of lists. Ids are unique per site.

### D3. Section types are declared once, in code
Each section type is a folder:

```
system/core/backend/app/platform/site/sections/<type>/
  section.py          declaration: schema, variants, parts, migrations, presets
  <variant>.html      one Jinja2 template per variant (sandboxed, autoescaped, StrictUndefined)
  <variant>.css       the variant's styles, written against theme tokens only
  presets/*.json      starting content, AR and EN
  tests/              fixtures per variant × language × state, one per schema version
```

Types that read a module's records live with that module, in the same shape:
`activities/<activity>/modules/<module>/site/sections/<type>/` (the appointment picker ships
with appointments, the repair tracker with the `repairs` module, ERP-GAPS G24). The registry offers a type only when its
module is active in the workspace, the way the loader mounts routers (ADR-006, ADR-010).

```python
SECTION = SectionType(
    id="faq", version=1, name={"ar": "أسئلة شائعة", "en": "FAQ"}, group="content",
    content={
        "title": Text(max=80), "lead": RichText(max=400),
        "items": List(min=1, max=40, item={"q": Text(max=160), "a": RichText(max=2000)}),
        "cta": Link(optional=True),
    },
    settings={"surface": Surface(), "columns": Choice(1, 2, default=1), "faq_schema": Bool(default=True)},
    variants=[
        Variant("exclusive-accordion", renders=("title", "lead", "items", "cta"),
                motion=Slots(entrance=("rise", "fade"), stagger=("items",)), runtime=("disclosure",)),
        Variant("two-column-list", renders=("title", "items"), items_max=20),
        Variant("side-title", renders=("title", "lead", "items", "cta")),
    ],
    states=("ready",),                      # the renderer must draw every declared state
    seo=("FAQPage",),                       # JSON-LD it may emit
    allowed_in=("page", "template:*"),      # not in groups
    headings={"title": "h2"},               # the platform assigns heading levels
    migrations={},                          # {1: up_1_to_2, …} (D5)
)
```

- **One source of truth.** `GET /site/sections` returns the registry as JSON Schema plus editor
  hints (labels AR/EN, field order, which variant renders what, item limits, motion slots, preset
  thumbnails). The editor builds its forms from it. There is no TypeScript mirror of the schema
  or of the renderer; `treerender.tsx`, `nativeTree.ts` and the generated canvas stylesheets go
  (D18). The SDK keeps a copy of the validator only if developer section types are ever allowed;
  this ADR does not allow them.
- **The renderer** (`site/render.py` today) becomes a thin page assembler: resolve data
  (providers, D19), upgrade old sections in memory if needed (D5), render each section with its
  variant template, wrap in the groups and the document. Jinja2's `SandboxedEnvironment` is
  already a dependency and already wraps the document (`render.py:21-22`); variant templates use
  it with autoescape on. Shared partials (product card, price, media with `srcset`, link, rating,
  status rail) are partials, not section types.
- **Headings are the platform's.** Each page has exactly one `h1`: the core section's title on a
  template, the first section's title on a page (the editor shows which). Section titles are
  `h2`, item titles `h3`. Owners never pick heading levels.
- **States are part of the contract.** A type that lists `empty`, `unavailable` or `loading`
  must render each; the publish check refuses a missing state copy in a site language.
- **Costs are declared.** Each variant names the runtime modules it needs (D10) and whether it is
  usually above the fold; the editor sums them per page for the performance meter (D16).

### D4. Editing model inside a section: structured slots
Decided by the owner on 25 Dec 2026, after trying both options in the clickable mockup
([editor-blocks](https://github.com/Mizan-corp/mizan-design/tree/0348b7a/editor-blocks)): **structured slots (Shopify-like)**. There is no
free-grid editing.

- A section is a form: typed fields and item lists. The canvas highlights the section and the field
  under the pointer; clicking opens that field in the side form.
- Layout belongs to the variant. The owner changes it only by picking another variant or a bounded
  setting (columns, alignment, surface).
- Content is keyed by field (D2), so every variant reads the same fields and a switch keeps
  everything.
- Phones: derived by the variant's CSS. Per section, the owner can hide it on phones or on
  computers, and pick a phone variant of the same type (`show_on`, `variant_phone`, D2).
- Migrations run field by field, as pure functions (D5).
- Reading order = DOM order = field order; logical CSS mirrors Arabic.

Free placement on a grid (Squarespace Fluid Engine-like) was rejected; see "Alternatives considered".

### D5. Versions and ahead-of-time migrations
- **Two version numbers.** `schema` on the document (2 now) and `type_version` on each section.
  A type's version goes up when its content or settings schema changes shape (a field renamed,
  split, removed, retyped). Adding an optional field or a variant does not change the version.
- **Migrations are chained pure functions** declared by the type:
  `migrations = {1: up_1_to_2, 2: up_2_to_3}`. Each takes one section dict and returns one; no
  I/O, no randomness. A field that disappears moves into `retired`. A removed variant declares
  its replacement (`Variant("old", replaced_by="new")`). A retired type leaves the picker and keeps
  rendering (or renders a frozen fallback) until a census shows no use.
- **They run ahead of time, in two steps of the release** (`deploy/server/deploy.sh`; amended
  with PLAN M1-07, 25 Dec 2026):
  1. Right after `db migrate`, `python manage.py site upgrade-documents --dry-run` runs every
     stored section's chain (drafts, published documents, revisions and draft snapshots) against
     the new release's types and checks the result like a save does, and `site census` prints
     what is in use. A failure stops the release there, like a failed schema migration, before the
     new release serves anything. Nothing is written.
  2. Once the new release serves, `site upgrade-documents [--tenant]` writes the upgrade per
     workspace, in one transaction per workspace: snapshot each changed draft
     (`site_page_draft_snapshots`, as today), upgrade drafts and published documents, audit. A
     failure here leaves the new release serving; the command is safe to run again.

  The write waits because the release still serving until the switch, and for good if the
  release is abandoned, must never meet a section version it does not know: its renderer would
  drop the section and its editor would refuse to save it. The site document holds no sections
  yet; when its own shape changes, its step joins the same command.
- **The renderer still reads the previous version** during the rollout window between the two
  steps, and for anything the previous release saves meanwhile: if a stored section is older than
  its type, it is upgraded in memory before rendering and never written back on read. Revisions
  stay immutable and are upgraded when restored. Nothing downgrades a section: a rollback to a
  release older than a type's version bump cannot read the newer sections, and its dry run lists
  them.
- **Tests:** every type keeps one fixture per historical version; CI asserts that each chain
  reaches the current schema and validates. `python manage.py site census` (read-only) counts
  types, versions and variants across workspaces before anything is removed.
- **Schema 1 is not converted.** All workspaces are trials (Context 12), and pages made by the
  advanced Studio are deleted outright (owner decision). The one-time migration that introduces
  schema 2: exports every workspace's site tables to the backup volume as JSON, deletes
  `site_pages`, revisions, snapshots, activations and the Simple record, and leaves the site
  "not built". The kit (D18) builds a fresh schema-2 site from the workspace's data on the
  owner's next visit. Orders, carts, customers, form submissions and delivery zones are kept.
  Until that migration runs, schema-2 documents exist only in development and bench workspaces,
  and the public route picks the renderer by the document's `schema` key ([PLAN.md](../blocks/PLAN.md) M1-04, M1-38).

### D6. Templates for system pages, the locked core, and groups
**Templates.** Each system route kind has one template per site. A template is a document of kind
`template` whose sections include exactly one **core** section, which cannot be deleted, moved
out or duplicated. Free sections above and below accept any type allowed on that template.

| Template | Route (default language unprefixed, D11) | Core section type | Required parts | Optional parts |
|---|---|---|---|---|
| `home` | `/` | none (a home page is a page with `is_home`) | | |
| `shop` | `/shop` | `product-listing` | grid, empty state | filters, sort, search-in-results, chips, count, pager mode |
| `category` | `/category/{slug}` | `product-listing` (scoped by route) | grid, empty state | as shop, plus category header |
| `brand` | `/brand/{slug}` | `product-listing` (scoped) | | |
| `product` | `/product/{slug}` | `product-main` | gallery, title, price, availability, variant picker (when the product has variants), primary action | brand, condition, spec chips, quantity, wishlist / compare / share row, delivery estimate, payment methods, policy summary, trust badges, size guide link, short description, WhatsApp order, notify-me |
| `search` | `/search` | `search-results` | results, empty state | type tabs |
| `cart` | `/cart` | `cart` | lines, totals, checkout action | notes, free-delivery progress, WhatsApp order |
| `checkout` | `/checkout` | `checkout` | contact, fulfilment, payment, summary, submit | notes, account hint, terms |
| `order` | `/order/{code}` | `order-status` | status, lines, totals, payment instructions | rate-us, WhatsApp |
| `service-list` | `/services` | `service-menu` | items | finder, tabs, search |
| `service` | `/services/{slug}` | `service-main` | title, price rule, primary action | price list, FAQ, related |
| `booking` | `/book` | `booking-form` | steps, summary, submit | slot picker (clinic), device fields (repair) |
| `track` | `/track` | `status-lookup` | code + secret form | help card |
| `ticket` | `/track/{code}` | `status-tracker` | status rail, record facts | quote approval, timeline, rate-us |
| `article-list` | `/blog` | `article-list` | items | category filter |
| `article` | `/blog/{slug}` | `article-main` | title, body | TOC, aside, author, related |
| `digital-product` | `/books/{slug}` | `product-main` (digital) | formats, primary action | notify-me, chapters |
| `account` | `/account/*` | `account` (modes: sign-in by code, dashboard, profile, orders, bookings, tickets, requests, downloads, addresses, wishlist) | the mode's form or list | |
| `wishlist`, `compare` | `/wishlist`, `/compare` | `saved-products`, `comparison-table` | | |
| `not-found` | any unknown path | `empty-state` (404) | title, ways back | search |

- A template exists only while its module does (no `booking` without appointments or Help Desk;
  no `product` without Inventory's website switch).
- **Core variants**, not separate templates: `product-main` has `split` (allwirya),
  `stacked-gallery` (fashion: the gallery as a vertical list beside a sticky buy box) and
  `full-bleed`; the buy box is a part with its own variants `cart` (add, then check out),
  `order-now` (the Egyptian inline cash-on-delivery form with governorate and a live fee) and
  `buy-bar` (phones: a sticky bar that opens a sheet). All read the same product and settings.
  A new shop's product template starts with `cart` («أضف للسلة») and `buy-bar` on phones;
  `order-now` («اطلب الآن») stays a variant the owner can pick (owner, 25 Dec 2026).
- Per-record templates are not offered. A per-category override of the product template may come
  later; nothing else.

**Groups.** Stored once per site as documents of kind `group`, edited in the same editor:

| Group | Section types it accepts |
|---|---|
| `header` | `announcement-bar`, `header`, `category-bar`, `mega-menu` |
| `phone` | `phone-app-bar` (variants `home`, `inner`), `tab-bar`, `action-bar` (buy, total, submit) |
| `footer` | `trust-strip`, `newsletter`, `footer`, `payment-chips` |
| `overlays` | `cart-drawer`, `search-overlay`, `nav-drawer`, `consent-banner`, `toasts`, `back-to-top`, `install-card`, `floating-actions` |

**The phone shell is data.** Each template and page carries `shell` settings with defaults per
template kind: app bar mode (`home` or `inner`), title source, contextual actions (`search`,
`share`, `filter`), back target (history, else the parent route), bottom bar (`tabs`, `buy`,
`total`, `submit`, `none`), active tab, and whether WhatsApp sits in the app bar (allwirya's
`shellFor()` rules become these defaults, `site/shell.py`). The shell picks the app bar's variant on each
page, so the group holds one app bar.

### D7. One draft for the whole site
- The site document (theme choice and overrides, identity, languages, analytics ids, shell
  defaults) moves from the live `site_settings` value into a drafted record with `draft` and
  `published` columns, the same as pages. `chrome_draft`, `chrome_base_token` and the activation
  theme snapshots go.
- «انشر» publishes every changed page, template, group and the site document in **one
  transaction** (the Simple Studio's publish already runs that way, ADR-017 D5 as built), with one
  revision per changed document and one audit row.
- **Public access is per site and per page.** The site is live or not; a page is public or not.
  Data approvals move from per-page activation rows to the site: the publish press records the
  audience policy version and the sources the published documents read, and the public route
  refuses any section whose source is not approved. (Today's per-row `approved_sources`, the
  `synthetic` approval and per-row theme snapshots are retired with the schema-1 data.)
- **History:** restore any revision of a page, template, group or the site document; draft
  snapshots stay (30 per document). Restoring writes a draft, never the live site.

### D8. Themes are token packages
A theme sets **tokens and a motion personality**; it never ships markup, CSS selectors or
variants. Switching theme changes colours, fonts, the shape and texture tokens that go with them,
and motion; it never changes a section's variant, content or order (owner, 25 Dec 2026).

| Category | Tokens (examples from allwirya.live's measured values in parentheses) |
|---|---|
| Colour | roles `bg surface surface-2 fg heading muted border border-strong input primary primary-hover primary-fg primary-soft primary-strong link accent ring success warning danger (+soft) whatsapp on-ink on-ink-muted`, for light and dark schemes (`#00a8e8` primary carrying dark text, links `#00668a`) |
| Surfaces | named section tones that re-map the roles inside a section: `default`, `paper`, `soft`, `ink`, `brand`; a section picks a surface, never a colour (allwirya's `.ink` bands) |
| Type | an Arabic face and a Latin face from a curated, self-hosted list (Cairo, IBM Plex Sans Arabic, Alexandria; Exo 2 for Latin only); fluid root size (`clamp(100%, min(0.536vw + 0.518rem, 1.6svh), 137.5%)`); scale `mega display h1 h2 h3 lead body small eyebrow label price` with size, weight and line height per script; Latin tracking (Arabic is always 0); `tabular-nums` for prices and codes |
| Space | gutter (`clamp(1rem, 4.2vw, 2.5rem)`), container width (1320 px), section padding (`clamp(3rem, min(1.5rem + 8vw, 15svh), 8.5rem)`), band padding, a gap scale `xs s m l xl`, density |
| Radius and shape | tile, card (14 px), field, button (pill or not), sheet (20 px top), toast, chip |
| Depth and texture | shadows `paper raised header-scrolled bar drawer toast`; glass blur on bars (on/off, amount); a pattern asset (allwirya's W-mark pattern becomes "a pattern made from the shop's logo mark or a theme pattern"), grid texture, photo fade gradient, image shimmer |
| Motion | durations `instant 120 fast 150–200 base 250–260 sheet 360 page 320–420 entrance 600–1000`; easings `standard cubic-bezier(.16,1,.3,1)` and `push cubic-bezier(.32,.72,0,1)`; stagger steps (rise 80, line 90, menu 45 ms); reveal distance (32 px); default entrance, hover, page transition and overlay presets; smooth scroll on/off with its lerp (`.11`) |
| Icons | icon set, stroke widths (2; tabs 1.75 / 2.25 active) |
| Buttons | button style (pill or not, weight), applied by every variant's buttons |

- **Owner overrides** sit on top of the theme: four seed colours (primary, ink, background,
  accent) from which `tokens.derive()` computes every role with its contrast guarantee (ADR-020 D2,
  kept and extended to the new roles); faces from the curated list; motion personality; smooth
  scroll. A theme update applies under the overrides. Owners never type hex for a section.
  They are `theme.overrides` in the site document, each absent until chosen; `workspace_colors` takes
  the first three from the workspace's own theme, under any the owner picked for the site. A theme as
  it ships is one hashed file every shop shares; with overrides the page carries that site's own
  stylesheet inline (about 4 KB before compression).
- **Breakpoints are the platform's** (640, 768, 1024, 1280, 1536), not themable, so every variant
  is tested at the same widths.
- **Format and place.** `theme.json` with `"kind": "site_theme"` (the ADR-010 package format and
  validator `theme_problems()`, extended with the categories above), in
  `system/core/backend/app/themes/site/<id>/` for Mizan's and
  `activities/<activity>/themes/<id>/` for an activity's. Fonts are woff2 files inside the
  theme or the platform font library, subset for Arabic and Latin. Developer site themes through
  the SDK are out of scope here.
- **First themes** (names from the editor mockup, owner 25 Dec 2026):

  | Id | Name | Look | Motion |
  |---|---|---|---|
  | `classic` | «ميزان الأساسي» (Mizan basic) | today's storefront look | subtle («هادي») |
  | `tech` | «تقني داكن» (Tech dark) | allwirya.live's navy and signal blue, measured | allwirya.live's (`زي allwirya`), smooth scrolling on |
  | `sign` | «يافطة» (Signboard) | black and yellow, bold type | none |

  Each later reference site adds one theme in its milestone (clinic, streetwear, editorial
  fashion), named generically. No theme is named after a customer.

### D9. Motion
**Slots and presets.** A variant declares the motion slots it supports and which presets each
slot allows; the section stores one value per slot (`theme`, `off` or a preset). The theme's
motion personality fills `theme`: `tech` = allwirya.live's motion with smooth scrolling, `classic`
= subtle entrances and hovers, `sign` = none. A new shop takes its theme's motion; the owner can
override it per section («زي الثيم / بدون / بديل») and per site (D8 overrides).

| Slot | Presets (timings from theme tokens) |
|---|---|
| `entrance` | `none`, `fade`, `rise` (32 px, opacity 800 ms, transform 1000 ms), `scale`, `clip-reveal`, `line-reveal` (words in lines, 118 %, 1000 ms, 90 ms per line) |
| `stagger` | `off`, `items` (step 80 ms), `menu` (45 ms + 40 ms) |
| `hover` | `none`, `lift`, `zoom` (photo 1.04–1.05, 700–900 ms), `arrow-nudge`, `underline-grow` |
| `scroll` | `none`, `photo-settle` (1.12 → 1), `parallax-soft`, `progress` |
| `pointer` (fine pointers only) | `none`, `tilt` (4° / 5°), `spotlight` (24 rem), `magnetic` (.18 / .3) |
| `signature` (at most one per page; the editor warns) | `marquee`, `autoplay` (carousel), `sticky-stack`, `book-3d`, `counter` |
| `press` (platform, not per section) | `tap` (scale .96, 120 ms), `button` (.97, 250 ms) |

**Chrome motion** (slot `chrome`: theme presets, per group section): header `glass-on-scroll` (0–120 px scroll
timeline) and `logo-settle`; phone app bar `hide-on-scroll` (after 64 px, 260 ms); tab bar
`hide-on-input`; `reading-progress` on long pages.

**Page transitions** (a theme choice, with per-link kinds):

| Preset | When | Values (allwirya.live, measured) |
|---|---|---|
| `fade-rise` | default, desktop and phones | old 150 ms `ease-in` fade; new 320 ms rise 12 px, +60 ms |
| `title-swap` | page header to page header | shared `page-title` group 380 ms |
| `shared-element` | an item card to its page | the **clicked** card's photo and title only, 420 ms, `blur(3px)` mid-way |
| `phone-push` / `phone-pop` | phones, in-site links / back (including the browser's back) | old `translateX(dir × −28%)` + opacity .5, 260 ms; new from `translateX(dir × 100%)`, 300 ms, `push` easing; `dir` follows RTL |
| `phone-tab` | tab-bar links | 120 ms out, 180 ms in |
| `none` | | |

Chrome (header, app bar, tab bar) stays still during transitions. The back gesture and the
browser's back button play `phone-pop` (allwirya.live never animates history back; Mizan must).

**How pages swap.** The runtime (D10) does **soft navigation**: a click on an in-site link fetches
the next page's server HTML, swaps `<main>` and the page's group overrides inside
`document.startViewTransition()` with the transition types above, updates history, title, focus
and scroll, and keeps the chrome, cart drawer and smooth-scroll instance alive. Anything it cannot
do (another host, a download, a form post, a modified click) is a normal navigation, which uses
cross-document view transitions (`@view-transition { navigation: auto }`) where the browser has
them. With JavaScript off, links are plain links.

**Overlays** (one overlay manager for drawers, sheets, full-screen search, menus, lightbox,
dialogs, toasts): every overlay has an enter **and an exit** animation (the runtime's `data-open`
state drives both; `allow-discrete` on `display`/`overlay` keeps a closing one on screen, and where a
browser lacks it, Safari and Firefox today, the runtime closes it once it has left), a backdrop, focus
trap, Escape, scroll lock, `inert` background (a modal `<dialog>`), and on phones the back button closes
it (a history entry). Presets: `side-drawer` (from the inline end, 360 ms), `bottom-sheet` (360 ms, 20 px
radius), `full-screen` (220 ms `screen-in`), `dropdown`, `menu-stagger`, `lightbox` (pinch and
swipe), `toast` (in 250/400 ms, out animated, at most 3, 3.2 s / 5 s with an action, above the
bottom bar).

**Reduced motion is the platform's, not the theme's.** Under `prefers-reduced-motion: reduce`:
entrances become a 150 ms fade or nothing; scroll-linked effects show their end state; loops,
marquees and autoplay stop; pointer effects are off; page transitions become a plain swap; overlays
fade instead of sliding; smooth scrolling is never constructed. Anything that moves on its own for
more than five seconds has a visible pause control regardless (WCAG 2.2.2). The site document
also has «قلّل الحركة لكل الزوار» (reduce motion for every visitor): `theme.reduce_motion`, beside the
overrides so it outlives a change of theme, and stronger than a section's own choice.

Words over a photo (`hero/banner`, `page-header/band-photo`) read whatever the photo is. On a dark surface at
least 78% of its colour lies behind the words, fading out past them, and the contrast rule picks every colour
against a white and a black photo (`tokens.over_photo`). A light layer over a photo looks like a mist, so on a
light surface the photo goes beside the words, or above them on a phone (`tokens.beside_photo`).

**Smooth scrolling** is a theme switch, off by default, on in the `tech` theme. A pinned,
vendored Lenis-class module (served first-party) is loaded only for fine-pointer visitors without
reduced motion, on pages not marked as forms (checkout, booking, sign-in), never together with CSS
`scroll-behavior: smooth`, and drawers and sheets opt out of it (`data-lenis-prevent`).
Programmatic scrolls (back to top 1.1 s, anchors 0.9 s, offset by the sticky header) go through it.

**Rendering rules.**
- Scroll effects are CSS first: scroll-driven animations (`animation-timeline: view()` / `scroll()`) inside
  `@supports` and `@media (prefers-reduced-motion: no-preference)`; the runtime gives browsers without
  them the same numbers. Entrances are timed and play once, which a scroll-driven animation can't do (it
  runs back when the visitor scrolls up), so an `IntersectionObserver` in the runtime starts them in every
  browser, as on allwirya.live (M1-15).
- **Content is never hidden unless the motion will run:** the runtime adds the armed state to
  sections below the fold on the first scroll (allwirya's rule), so screenshots, print, crawlers
  and no-JS visitors see everything.
- Motion is applied through `data-mz-motion` attributes in a CSS cascade layer of its own, so no
  utility style can cancel it (allwirya.live's home tiles lose their entrance that way). The server writes
  what each slot plays there, the theme's motion already worked out, so a page without motion loads none.
- Directions are logical (inline start / end), so Arabic mirrors.
- Only `transform`, `opacity` and filters animate, except the header's background.

### D10. The public runtime and CSP (reverses ADR-020 D10)
JavaScript on public pages is allowed, with no size cap (owner decision). It is **Mizan's own**
code; the only third-party scripts are the owner's GA4 and Meta Pixel after consent (D12). Owners
cannot add code (no HTML, CSS or JS blocks).

**Progressive enhancement stays a hard rule.** Every visitor action still works as a link or a
form post answering 303 (today's paths in `website/backend/website_api/routers/public_*.py` stay).
The runtime upgrades them: add to cart without reload, live search, filters without reload. The
two no-script tests become: "no inline script; every `<script>` is a runtime file from the site's
own origin or a JSON data block". Today's hash-pinned share script becomes the runtime's `share`
module, and its hash leaves the policy.

**The runtime** (`system/site-runtime/`, TypeScript, no framework, built in CI into hashed ES
modules):

| Module | Does |
|---|---|
| `core` | boot, module loader (a section names the modules it needs; only those load), events, haptics, `data-*` state attributes (`data-scrolled`, `data-far`, `data-long`, `data-nav`) |
| `nav` | soft navigation, view-transition types, history and scroll restoration, prefetch on intent (Speculation Rules where supported) |
| `motion` | arming, IntersectionObserver fallback, pointer effects |
| `smooth-scroll` | D9 |
| `overlay` | D9 overlays |
| `carousel` | arrows, dots, autoplay with pause, swipe, keyboard |
| `gallery` | thumbnails, magnifier (1.9×), lightbox with pinch and swipe, shared-element hand-off |
| `cart` | add without reload, drawer contents, badge, stepper, free-delivery progress |
| `search` | live suggestions over a per-site index (products, categories, services, articles), Arabic normalisation, from 2 characters, keyboard (APG combobox) |
| `listing` | filters, sort and paging without reload, URL state, infinite scroll on phones with restore |
| `saved` | wishlist, compare, recently viewed (local, synced to the account when signed in) |
| `forms` | validation, stepped forms with a live summary, slot pickers, honeypot, phone rules from the country profile (D14) |
| `consent`, `analytics` | D12 |
| `pwa` | service worker, install card, offline page |
| `share` | Web Share, copy link |
| `editor-bridge` | loaded only in the editor's preview (below) |

- **Served** from the site's own host at `/_m/<hash>/…` (the path ADR-015 D1 reserved), immutable,
  one-year cache; by nginx in production, by the API in development.
- **Styles** move from per-page inline `<style>` to cacheable files: one base file, one per theme
  (tokens), and one per variant set, all hashed. Critical CSS for the first screen may stay inline.
- **The editor preview runs the runtime**, so it must not run in the ERP's origin. The preview is
  loaded from the site's host with a short-lived signed preview token
  (`https://<site host>/_preview/<token>/…`), cross-origin to the ERP, and talks to the editor by
  `postMessage` through `editor-bridge` (select a section or field, highlight, scroll to). Today's
  `<iframe srcdoc sandbox="allow-same-origin">` and the same-origin DOM taps (`frameDoc.ts`) go.

**CSP for public pages** (replaces `public_pages.py:69-75`):

| Directive | Value | Why |
|---|---|---|
| `default-src` | `'none'` | |
| `script-src` | `'self'` (+ `https://www.googletagmanager.com` and `https://connect.facebook.net` only when the owner set those ids) | runtime files; no inline script, no `eval` |
| `style-src` | `'self' 'unsafe-inline'` | hashed files; inline only for critical CSS and focal-point custom properties |
| `img-src` | `'self' data: blob:` (+ the analytics hosts when set) | uploads are on the site's host; `data:` for masks |
| `font-src` | `'self'` | |
| `media-src` | `'self'` | uploaded video for backgrounds and galleries |
| `connect-src` | `'self'` (+ GA4 / Meta collection hosts when set) | cart, search, listing, beacon |
| `frame-src` | YouTube, Maps (as today) | embeds |
| `worker-src`, `manifest-src` | `'self'` | PWA |
| `form-action` | `'self'` | |
| `base-uri` | `'none'` | |
| `frame-ancestors` | `'none'`; preview responses: the ERP's origin only | |
| `require-trusted-types-for` | `'script'` once the runtime uses a Trusted Types policy for the soft-navigation swap | hardening |

**Origins.** Public sites stay on their own hosts (`{slug}-c.allmizan.live` today, custom domains
later), never the ERP's origin, so a third-party analytics script can never reach an ERP session.
ERP and API session cookies must not be scoped to `.allmizan.live`, and the API's CORS must not
allow site hosts with credentials. Visitor endpoints are served on the site's own host.

### D11. Languages: per-field Arabic and English, addresses, publish checks
- **Per field.** Every `text`, `rich_text`, link label and alt text is `{ar?, en?}`, keyed by
  language code so more languages can follow. One section order serves every language;
  `languages` on a section covers the rare one-language section; `media.by_lang` covers photos
  with text in them.
- **Site languages** are in the site document: `{"list": ["ar", "en"], "default": "ar"}`. Arabic
  and English are what ships; the data model, the validator and the routes take any language
  code, because Dentop runs four (Arabic, English, French, Italian). Today's validator accepts
  only `ar` and `en` (`site/service.py`); that limit moves to the site document's list. The
  editor shows Arabic and English side by side and any other language through a switch.
- **Addresses** (now, in the foundation; custom domains after the acceptance run, PLAN M5).
  The default language is unprefixed, others are prefixed: `/shop`, `/en/shop`.
  Templates have clean routes (D6). The old shapes 301 to the new ones on the same host:
  `/site/{slug}/{page}` → `/{page}`, `?lang=en` → `/en/…`, `/category/c/<id>` → `/category/{slug}`.
  The language switch keeps the page; `hreflang` and canonical follow.
- **Direction** comes from the language on the server (`lang`, `dir` on `<html>`); all CSS is
  logical; directional icons mirror.
- **Suggested translations.** «اقترح ترجمة» fills an empty English (or Arabic) field with a machine
  translation shown as a suggestion; nothing is stored until the owner accepts or edits it
  (owner, 25 Dec 2026). The translation service is called from the server, for one field at a
  time, and never for published copy on its own.
- **Search engines.** A site setting «يظهر في جوجل» in the site document, **off by default**. While
  it is off, the site's pages answer `X-Robots-Tag: noindex` and its `robots.txt` disallows
  crawling, and there is no sitemap; trial sites stay hidden, so a proof site never competes with
  the shop it copies. The publish checklist offers to turn it on. While it is on, `robots.txt`
  allows crawling and names the sitemap. API and ERP hosts are never indexed.
- **Missing copy.** As decided for ADR-017: on an English page, missing English shows the Arabic
  marked `lang="ar"`; an Arabic page hides English-only copy. ERP records (product, category,
  service, article names) follow the same rule with their English fields ([ERP-GAPS.md](../blocks/ERP-GAPS.md)).
- **Publish checks** (must = refuses «انشر»; can wait = listed):
  - must: a required field of a visible section is empty in a site language; a link points to an
    unpublished or deleted page or record; an outside link is not on the trusted list; a declared
    state has no copy; a manual payment method has no instructions in a site language; an
    analytics id is set but the site has no privacy page; a template's core section is missing.
  - can wait: missing alt text; a record shown in English without an English name (count, with a
    link to fix it in the ERP); more than 20 sections; more than one signature motion on a page;
    the performance meter over the allwirya reference (D16).
- **Arabic typography rules are enforced by the base CSS:** no letter-spacing under `:lang(ar)`,
  heading line height ≥ 1.3, body 1.7, display faces on h1/h2 only, Western digits by default,
  Latin runs isolated with `dir="auto"` / `<bdi>`.

### D12. Analytics
- **Mizan's own, always on, cookie-less.** The runtime sends `navigator.sendBeacon` to `/_m/a` on
  the site's host: page view (path, template, record id, language, device class, referring host,
  UTM) and events (`add_to_cart`, `begin_checkout`, `search`, `whatsapp_click`, `phone_click`,
  `form_submit`, `booking_created`, `ticket_created`, `order_placed`). Orders, bookings and
  tickets are also counted on the server when created, so the numbers do not depend on the
  browser. Stored per workspace (`TenantScoped`, RLS) as daily counters like today's
  `site_analytics_daily` (which counts Mizan's own website, not workspaces). Unique visitors per
  day come from a hash of address, browser and a daily rotating salt that is never stored beyond
  the day; no cookie, no IP, no user agent kept. Bots dropped; rate-limited per hashed address.
  Shown in the ERP's website screen and in «اللي وصلك».
- **The owner's GA4 and Meta Pixel.** Two settings, ids only, validated (`^G-[A-Z0-9]{4,15}$`,
  digits for the Pixel). Without an id nothing loads and no consent banner shows. With one, the
  `consent-banner` (an overlay section with variants) asks first; nothing third-party loads until
  «موافق». The choice is a first-party cookie (395 days), changeable from the privacy page and the
  footer. GA4 runs with Consent Mode defaults denied, Google signals and ad personalisation off;
  the runtime forwards the same events (`page_view`, `view_item`, `add_to_cart`, `begin_checkout`,
  `purchase` once per order code; Pixel `PageView`, `ViewContent`, `AddToCart`,
  `InitiateCheckout`, `Purchase`, `Lead`). Events before consent wait in a queue of 50, then are
  sent or dropped.

### D13. Payments: cash on delivery and manual methods
- Payment methods are a website setting owned by the commerce module, not page content: built-in
  `cod` (cash on delivery, optionally limited to zones and to a maximum order total), `pickup_cash`
  and **owner-defined manual methods** (InstaPay, wallet, bank transfer, other): name AR/EN, icon,
  the account detail shown to the visitor (handle, number, IBAN), instructions AR/EN with tokens
  (`{order_code}`, `{total}`), an optional reference number the visitor types (screenshots are
  off by default and may be allowed per method), active, zones.
- An order paid by a manual method is created `awaiting_payment`; the confirmation page, the order
  page and the order message show the instructions; the owner confirms («اتأكدت من الدفع») in the
  ERP, which records the payment against the ledger account mapped to that method (ADR-014). The
  payment state is separate from the fulfilment status.
- Paymob (#65) arrives later as a `gateway` method through the same list.

### D14. Country settings per shop
A workspace has a **country profile** (an ERP setting, not a site setting), Egypt only for now,
read everywhere a phone, a price or an address is handled:

- currency and money formatting; phone rules (country code, national format, mobile prefixes,
  validation, the `wa.me` form); regions (Egypt's governorates, AR/EN, as ids that delivery zones
  reference); time zone (`Africa/Cairo`) and weekend; default VAT; default site languages.
- Data files `system/core/backend/app/platform/settings/countries/<cc>.json`; adding Saudi Arabia
  or the UAE is a new file, not a code change. Hard-coded Egypt rules found in code ([ERP-GAPS.md](../blocks/ERP-GAPS.md)) move
  behind it.

### D15. Visitors: guest records, accounts and linking
- Orders, bookings, repair tickets and service requests can be made **as a guest** (name and
  phone; a verified code is the shop's choice). Each gets a readable code and a secret link with
  a ≥ 128-bit token; tracking pages need both (as allwirya.live and ADR-015 D2 require).
- **Accounts** are optional for visitors and have no passwords: a one-time code sent over
  WhatsApp signs the visitor in, and an email address is optional (owner, 25 Dec 2026). Guest
  booking (repairs, appointments) needs no account. When a visitor's phone is **verified** by the
  code, every guest record with the same phone links to the account; a record can also be claimed
  with its code and token. Records never link on an unverified contact.
- A visitor account links to the workspace's customer record (one customer across the till and
  the site). Visitor sessions are their own cookie on the site's host and never open the ERP
  (ADR-015 D2).

### D16. Performance: measured against allwirya.live
There is no byte cap (owner decision); there is a measurement, and regressions are bugs.

- **Benchmark.** A Playwright harness loads the same nine pages on allwirya.live and on the
  rebuilt site (home, shop, category, product, cart, checkout, services, track, guide) at
  390 × 844 with mid-range phone CPU and network throttling, and at 1440 × 900; it records LCP,
  CLS, INP for scripted interactions (open menu, add to cart, open drawer, filter, search),
  transfer bytes by type and request counts, five runs each, medians.
- **Target:** Mizan is equal to or better than allwirya.live on LCP, CLS and INP on every page,
  and within +10 % of its transfer bytes. The editor shows a meter per page from the declared
  costs (D3); CI runs the harness on benchmark workspaces for changes to the renderer, runtime or
  section CSS and fails on a regression past a threshold.
- **Means:** server-rendered HTML with an ETag and a short shared cache keyed by the published
  version, purged on publish and on catalogue changes (today every response is `no-store`);
  hashed external CSS and JS with one-year caching; responsive images (`srcset`, WebP/AVIF made on
  upload, intrinsic sizes, `fetchpriority` on the LCP image, lazy below the fold); only the fonts
  a theme uses, subset and preloaded for the first view; runtime modules only for the sections
  on the page.

### D17. Accessibility
Target WCAG 2.2 AA on every variant and overlay:
- contrast guaranteed by token derivation (D8); a 3 px focus ring; skip link; landmarks; one `h1`;
  platform heading levels; tap targets ≥ 44 px (48 on phone cards and tabs);
- every interactive pattern follows the APG pattern it is (disclosure, tabs, combobox, dialog,
  carousel with pause); live regions for cart, toasts and form errors; labelled fields with
  errors tied to them;
- reduced motion (D9); the pause rule for anything moving over five seconds;
- `lang` on fallback copy, `dir` from the server, mirrored directional icons;
- alt text asked for every content image (publish check);
- axe-core runs on every variant fixture and in the benchmark harness; a failure blocks the merge.

### D18. The editor, and removing the advanced Studio
- **The Simple Studio becomes the only editor**, desktop-first (phone editing may come later as
  a separate app). The address stays `/studio-preview.html`. It gains, in this order, before the
  advanced Studio is deleted: the sign-in form; page management (create, rename, address, delete,
  home, duplicate); the link picker (pages, records, WhatsApp, phone, email, map, trusted outside
  links), which also clears the publish checklist's `offsite` item; history (draft snapshots and
  revisions); theme (faces, colours, motion, smooth scroll); and the header, phone and footer
  groups with all their details.
- **Layout:** pages and layers on one side, the preview in the middle (desktop with a phone beside
  it), the section form on the other side with Arabic and English side by side; a variant picker
  with live thumbnails in the site's theme; motion slots; visibility; "not shown in this layout";
  the publish checklist and the performance meter.
- **The kit** («ابني الموقع من بياناتي», ADR-017 D2) stays as the way to start: it writes schema-2
  documents (`KIT_VERSION` 4) from the workspace's records and the activity's `site_kit.json`,
  which gains section presets per activity. Its marks are per section (D2 `origin`).
- **Removal.** Once those flows exist in the Simple Studio: delete the advanced-only files of
  `system/erp/frontend/src/platform/site/studio/`, `studio.html`, `vite.studio.config.ts`,
  `deploy/studio-test/`, the backend routes only it calls (`/site/page-kits*`, `/site/data*`,
  `POST /site/storefront/block-preview`, the per-page activation endpoints), its tests and docs;
  remove the mode switch, the `site.simple_studio` opt-in and the `SIMPLE_STUDIO_WORKSPACES` flag
  (everyone uses the one editor). The ERP Website tab opens the editor on a page by `?page=<id>`.
  The detailed map is [PLAN.md](../blocks/PLAN.md) §4.7; the reasons are
  [SYSTEM-REVIEW.md](../blocks/SYSTEM-REVIEW.md) R10 and R11.

### D19. Data sources
Section data comes through module **providers** (today's `framework/storefront*.py`,
`ProviderRegistry`), each exposing public collections with declared public fields, query
parameters, facets and record routes: `inventory.products` (with variants, attributes, brands,
availability, lead days), `inventory.categories`, `inventory.brands`, `helpdesk.services`,
`repairs.tickets` (tracking), `appointments.slots`, `staff.public` (doctors), `content.articles`,
`content.digital_products`, `reviews.items`, `branches`. A binding is `{source, mode, query,
limit}` with `mode` `query` (a saved query), `pick` (chosen ids), `route` (the template's record)
or `context` (related to the route record: same category, ±40 % price, linked guides). What a
visitor may see stays the module's decision. A per-record «يظهر في الموقع» flag (with an "everything"
option) replaces today's published product and category lists and their 200 cap (owner, 25 Dec
2026; ERP-GAPS G21).

### D20. What this supersedes
**ADR-020:**
- "Every visitor action is a form or a link with a 303 redirect, so nothing needs JavaScript":
  amended to "every action works without JavaScript; the runtime enhances it" (D10).
- "The layout primitives stay for free-form pages": superseded; owners compose sections (D2, D4).
- The phase table: replaced by [PLAN.md](../blocks/PLAN.md).
- D1 (`storefront` opt-in key): superseded by themes and groups; there is no legacy mode.
- D3, D4, D5 (header shape, derived tab bar, footer columns and trust strip): become variants and
  presets of the `header`, `tab-bar`, `footer` and `trust-strip` group sections (D6). The derived
  tab bar becomes the tab bar's default preset.
- D6, D7 (`page_band`, `empty_state`): become the `page-header` and `empty-state` section types.
- D8 (one CSS source with a generated Studio copy, the TypeScript chrome and Vitest parity): gone;
  every preview is server-rendered.
- D9 (byte-for-byte legacy rendering, opt-in adoption): superseded by the reset (D5).
- **D10: the performance rules are reversed** (JavaScript allowed, no CSS or HTML caps, new
  self-hosted fonts allowed from a curated list); the accessibility and Arabic typography rules are
  kept and extended (D11, D17).
- Kept: D2 (derived tokens with contrast, extended), P2-D1 (brands, compare-at price,
  attributes, product photos), P2-D2 (consent v5) until the per-record flag (D19) replaces the lists,
  P2-D4 (delivery zones with days, extended with governorates, ERP-GAPS G13), P2-D5 (website
  orders reach the books, extended to manual payments), P2-D7's principle (server-rendered
  previews). P2-D3's blocks become section types and template cores (`product-listing`,
  `product-main`, `product-rail`, `category-tiles` as `category-nav` variants, `shop_hero` as a
  `hero` variant; the card is the shared `product-card` partial).
- "Phase 2 fixes from the owner trial": kept (availability rule, delivery days, one money format,
  readable filter addresses, warranty and returns lines, «اشترِ الآن»), except the hash-pinned
  share script, which becomes the runtime's `share` module (D10).

**ADR-017:**
- D1 (two modes, «وضع متقدّم», `?mode=advanced`, the stored mode, `?page` into the advanced
  Studio, reusing its sign-in, `TreePreview` and `ThemeHeader`): superseded by one editor (D18).
- D2.4 (one hash per page decides refresh): superseded by per-section marks.
- D5 Phase 3 (`chrome_draft`, `chrome_base_token`, `menu_parked`) and the live-settings
  workaround: superseded by the drafted site document and groups (D7).
- D5 Phase 4 (taps resolved per node, `POST /site/simple/sections/{kind}` building primitive
  rows): superseded by section types and their forms (D3, D4).
- D6 (flag, opt-in, environment list, rollout order): superseded; everyone.
- Kept: D2 (the kit, as schema-2 documents), D3 (product switches), Phase 2's one-transaction
  publish and checklist (items revised in D11), trusted outside links, A1 («اللي وصلك», extended
  with bookings and tickets).

**ADR-015:** D4 (sections → columns → blocks with a free canvas) is superseded by D2–D4 here; D5
(themes as full template kits with markup) is narrowed to token packages (D8); D2's sanitized
custom CSS is dropped (owner: no custom code); D6's "small site runtime" is realised by D10; D1's
plan to share one origin between the site and the ERP is not followed (D10, Origins); Q3 (guest
checkout) is answered yes (D15).

## Consequences
- Switching a design, a theme or a motion choice never loses content; that is guaranteed by the
  data, not by each block's author.
- One renderer and one schema: the TypeScript renderer, the generated canvas stylesheets and the
  three validators collapse into one Python registry and its JSON Schema.
- Public pages gain a first-party runtime and cacheable assets; the CSP grows from one hash-pinned
  script to `'self'` plus two optional analytics hosts. The no-JS paths remain and keep their tests.
- The editor preview moves to the site's origin and talks to the editor by messages; this is a
  security change as much as a feature.
- Every existing site page is deleted once (trials only); orders and customers stay.
- The advanced Studio (about 1.3 MB of frontend and its backend routes) is deleted after its last
  owner-facing flows move.
- New ERP work is large (ERP-GAPS.md): product variants, typed attributes, country profile,
  manual payments, appointments, repair pipelines, content, accounts, per-workspace analytics.
- Shared files with parallel work: `site/render.py`, `site/service.py`, `site/simple/*`,
  `public_pages.py` and the `public_*.py` routers, `inventory/storefront/*`, `tokens.py`,
  `framework/manifest.py`, `deploy/server/storefront-hosts.sh`. Each PR names the ones it touches.

## Alternatives considered
- **Free placement on a grid inside a section (option B of the mockup).** The owner drops text,
  images, buttons and data cards on a 24-column grid with a separate phone arrangement. Rejected by
  the owner on 25 Dec 2026: a second phone layout drifts silently (the most common complaint about
  Fluid Engine and Wix), Arabic and English multiply the hand work, visual order can differ from
  reading order, a variant switch can no longer map field to field, and data-bound sections could
  not be free-placed anyway.
- **Keep the primitive tree and add a `kind` tag to rows.** Cheaper now, but content stays spread
  over primitives whose shape differs per design, so a switch still cannot map fields.
- **Variants as separate section types (Salla's "Style 1/2/3").** Switching would mean re-entering
  content, the exact failure the research names.
- **A JavaScript storefront (Next.js like allwirya.live) reading Mizan's API.** It would match the
  feel quickly, but brings a second renderer, a Node service per site or a shared multi-tenant one,
  SEO and caching work, and loses "the preview is the page". Server HTML plus a small runtime gets
  the same motion and interactions.
- **Device-specific HTML by User-Agent** (allwirya.live's home page). Splits the cache, guesses
  tablets wrong and makes the preview differ from the page; CSS visibility costs some bytes
  instead.
- **Only cross-document view transitions, no soft navigation.** Simpler, but the chrome repaints
  on every page (the tab bar flashes), drawers and smooth scrolling restart, and the back
  animation depends on browser support. Kept as the fallback.
- **Convert schema-1 pages.** Not worth it with no customers (Context 12).

## Risks
- **Scope.** The catalogue has 71 section types and 190 variants across four sites. Mitigation:
  the plan builds types in the order allwirya.live needs them and shares variants where the
  catalogue merged them.
- **Runtime quality.** Soft navigation, overlays and smooth scrolling are where hand-built shops
  have bugs (allwirya.live's blank frames, missing back animation, instant closes). Each module
  has browser tests on phone and desktop widths and the benchmark's interaction timings.
- **Security of a scripted public origin.** Mitigated by first-party code only, no owner code, the
  strict CSP, separate origins and the cross-origin preview.
- **Theme × variant matrix.** Every variant is tested under every Mizan theme in fixtures
  (contrast, overflow at 360 px, RTL).

## Owner answers (25 Dec 2026)
The open questions of the draft, and the ones the plan added, as the owner answered them
([DECISIONS.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/allwirya-blocks/DECISIONS.md), "Editor" and "Round 4"):

| # | Question | Answer | Where |
|---|---|---|---|
| Q1 | Editing model | Structured slots (A); no free grid. Per section: hide on phone or computer, optional phone variant of the same type | D2, D4 |
| Q2 | Visitor accounts | A WhatsApp code; email optional; no passwords | D15 |
| Q3 | What is on the site | A per-record «يظهر في الموقع» flag replaces the lists and the 200 cap | D19 |
| Q4 | Clean addresses, custom domains | Clean addresses now; custom domains after the acceptance run | D11 |
| Q5 | Proof for manual payments | An optional reference number; screenshots off by default | D13 |
| Q6 | Wiping every site's pages | Only after the new "build from my data" kit works | D5, PLAN M1-38 |
| Q7 | Theme names | «ميزان الأساسي», «تقني داكن», «يافطة»; later themes named in their milestones | D8 |
| Q8 | Production host | Stay on homie; turn off automatic failover promotion; rent a VM before the acceptance run | PLAN M0, M5 |
| Q9 | Repository visibility | Stays public | SYSTEM-REVIEW R24 |
| Q10 | Product variants | Child products under a parent (own stock, price, barcode) | ERP-GAPS G9 |
| Q11 | What the acceptance agent gets | The browser UI, allwirya.live to look at, its images and a catalogue spreadsheet | PLAN M5 |
| Q12 | Example content in templates | Stays off the live site until the owner edits or confirms it | PLAN M6 |
| Q13 | Activities at sign-up | Only finished ("offered") activities | PLAN E1-08 |
| Q14 | Stage 2 (pixel-identical) | After Dentop (M7), only on pages the owner names | PLAN M5 |

Also decided with the mockup: a theme switch changes colours, fonts and motion only (D8); a new
shop's product page starts with «أضف للسلة» and a sticky buy bar on phones (D6); new shops take
their theme's motion (D9); suggested translations are applied only when the owner accepts them
(D11); search engines are off until the owner turns them on (D11).

## Test plan
- Registry: every type's schema, every variant × language × state renders, validates and passes
  axe, under each theme; every migration chain from each historical fixture; switching each variant to every other
  keeps `content` byte-identical.
- Documents: draft, publish (one transaction), revisions, snapshots, restore for pages, templates,
  groups and the site document; ids unique per site; locked cores cannot be removed.
- Runtime: Playwright on phone (390 × 844, touch) and desktop (1440 × 900, wheel): soft navigation
  with push, pop (including browser back) and tab transitions with the chrome still; every
  overlay's enter and exit; cart without reload; live search; filters; reduced motion; JavaScript
  off (every action still works).
- Security: CSP per response (with and without analytics ids); no inline scripts; preview isolation
  (the preview cannot read the ERP's storage); visitor session cannot call the ERP API.
- Benchmark harness against allwirya.live (D16).
- The acceptance run ([PLAN.md](../blocks/PLAN.md)): a fresh agent builds allwirya.live from an empty workspace through
  the UI only, AR and EN, phone and desktop.
