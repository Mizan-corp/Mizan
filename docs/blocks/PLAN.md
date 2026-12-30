# PLAN: milestones and PR-sized slices

Approved by the owner on 2026-12-25. Companion to [ADR-021](../decisions/ADR-021-section-types-themes-and-one-editor.md), [CATALOGUE.md](CATALOGUE.md),
[ERP-GAPS.md](ERP-GAPS.md) and [SYSTEM-REVIEW.md](SYSTEM-REVIEW.md). The order follows the owner's work
order ([DECISIONS.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/allwirya-blocks/DECISIONS.md) in the private design repository):

1. the foundation;
2. commerce, services and content as parallel tracks;
3. the allwirya.live acceptance run;
4. the «محل صيانة وإلكترونيات» template;
5. Dentop, ZAYMO and Jeanzy.

Paths use the abbreviations of the other documents: `site/` = `system/core/backend/app/platform/site/`,
`GEN/` = `system/core/backend/app/activities/general/modules/`, `INV/` = `GEN/inventory/`, `WAPI/` =
`website/backend/website_api/routers/`, `FE/` = `system/erp/frontend/src/`.

Ids from the other documents: **D1–D20** are ADR-021's decisions, **C1–C41** the capabilities in
[CATALOGUE.md](CATALOGUE.md) §9, **G1–G35** the gaps in [ERP-GAPS.md](ERP-GAPS.md), **R1–R26** the findings in [SYSTEM-REVIEW.md](SYSTEM-REVIEW.md).
**Q1–Q14** are the owner's answers (§11).

## 0. Conventions

- **A slice is one pull request.**
  - It has one subject and ships its migrations and tests with the code that needs them.
  - It is small enough to review in one sitting: aim for under about 800 changed lines, not counting
    fixtures and generated files.
  - Ids look like `M1-12`.
  - It names the shared files it touches (ADR-021, Consequences). Shared files change only in the shared
    lane (§1.3).
- **Browser check.** Each slice says what is checked in a real browser on the local stack:
  - in Arabic and English;
  - at phone size, 390 × 844 with touch emulation, and at desktop size, 1440 × 900;
  - with screenshots or a short recording attached to the PR.

  **(CI)** means the check also becomes a Playwright test in the same PR. **none** means the change is
  server-only and API tests cover it.
- **Bench workspaces** are example workspaces for tests, browser checks and the benchmark. M1-05 adds the
  command `python manage.py site seed-bench <name>`.
  - `bench-electronics` comes first. It holds example data shaped like allwirya.live and no Wirya data.
    It grows with each track: categories with photos, products with specs, services, tickets in every
    stage, articles and books.
  - `bench-clinic`, `bench-street` and `bench-denim` follow with M3 and M7–M9.
- **Variants.** In M1–M4, every section type ships allwirya.live's variants plus Mizan's current look.
  This follows DECISIONS, "Initial variants per type". Dentop, ZAYMO and Jeanzy add their variants in
  M7–M9. Variant names and sources are listed in [CATALOGUE.md](CATALOGUE.md).
- **Done, for every slice:**
  - the required CI checks pass;
  - it adds none of the problems [SYSTEM-REVIEW.md](SYSTEM-REVIEW.md) lists (float money, a route without a permission,
    a table without RLS, an inline script, an untested migration);
  - docs that describe the changed behaviour are updated in the same PR.

## 1. Overview

### 1.1 Milestones

| Milestone | Goal | Starts | Runs beside | Owner answers it relies on (§11) |
|---|---|---|---|---|
| **M0** Urgent fixes | Search engines follow a per-site switch; strict migrator; security hardening; honest health checks; off-site upload copies | now | everything | Q8 host, Q9 repository |
| **E1** ERP foundation | Exact website orders, permissions, country profile, typed fields, stages, English fields | now | M1 | Q13 activities at sign-up |
| **M1** Site foundation | Schema-2 documents, registry, renderer, themes, motion, runtime, chrome groups, one editor; advanced Studio deleted | now | E1, M0 | Q1 editing model, Q4 addresses, Q6 wipe date, Q7 theme names |
| **M2** Commerce | Shop, product, search, cart, checkout, payments, orders, saved products | after M1-01…04 and M1-13; E1-01, E1-03 | M3, M4 | Q3 per-record flag, Q5 payment proof, Q10 variant design |
| **M3** Services, booking, tracking | Services, requests, repair booking, tracking, quotes, the appointments engine | after M1-01…04 and M1-13; E1-04, E1-05 | M2, M4 | – |
| **M4** Content and accounts | Marketing types, articles, books, reviews, visitor accounts, forms inbox, PWA | after M1-01…04 and M1-13; E1-06 | M2, M3 | Q2 account method |
| **M5** Acceptance run | A fresh agent rebuilds allwirya.live through the UI; side-by-side check; the owner tries it | M1–M4 done | – | Q11 what the agent gets, Q14 stage 2 |
| **M6** Template | «محل صيانة وإلكترونيات» with example content | M5 passed | M7 ERP prep | Q12 example content |
| **M7** Dentop | Clinic theme, public booking with slots, dental chart, four languages | M6 | M8 ERP prep | – |
| **M8** ZAYMO | Streetwear theme, variant picker, size guide, returns | M7 | M9 ERP prep | – |
| **M9** Jeanzy | Editorial fashion theme, promotions, mega menu, large catalogue | M8 | – | – |

### 1.2 Order

```
M0  ops and security fixes ──────────── any time, before public traffic
E1  ERP foundation ──────────────────── beside M1; E1-01 and E1-03…06 gate M2–M4 slices
M1  core (M1-01…04, M1-13) ──┬── themes, runtime, chrome, editor ──> cut-over (M1-37…41)
                             ├─> M2 commerce ──┐
                             ├─> M3 services ──┼─> M5 acceptance ─> M6 template ─> M7 ─> M8 ─> M9
                             └─> M4 content  ──┘
```

M2–M4 do not wait for the cut-over. They need:
- the registry, documents and renderer (M1-01…04);
- the runtime's core (M1-13).

They build on schema-2 bench workspaces while trial owners keep today's editors until the cut-over.

### 1.3 Lanes and file ownership

| Lane | Owns | Notes |
|---|---|---|
| Shared (one PR at a time, reviewed first) | `site/sections/registry.py`, `site/assemble.py`, `site/documents.py`, `site/tokens.py`, `system/site-runtime/src/core/`, `WAPI/public_pages.py`, `framework/manifest.py`, `deploy/server/*` | Other lanes ask here for changes. |
| Foundation (M1) | `site/sections/` (base and group types), `system/site-runtime/src/{nav,motion,overlay,smooth-scroll,consent,analytics,forms,editor-bridge}/`, `FE/platform/site/simple/`, `system/core/backend/app/themes/site/` | The editor stays one lane so its panels agree. |
| Commerce (M2) | `INV/site/sections/`, `INV/storefront/`, `GEN/storefront/`, `site/orders.py`, `site/delivery.py`, `WAPI/public_cart.py`, runtime `cart`, `listing`, `search`, `gallery`, `carousel`, `saved`, `share` | ERP inventory and website-order screens |
| Services (M3) | `GEN/helpdesk/site/sections/`, `activities/maintenance/modules/repairs/`, `activities/electronics_repair/`, `GEN/appointments/`, `WAPI/public_requests.py`, `WAPI/public_track.py`, runtime `forms` stepped mode | ERP repairs, requests, services, hours |
| Content and accounts (M4) | `GEN/content/`, `GEN/reviews/`, marketing types in `site/sections/`, `WAPI/public_accounts.py`, `WAPI/public_forms.py`, runtime `pwa` | ERP content, reviews, customers |
| ERP (E1) | `framework/fields.py`, `framework/stages.py`, `platform/settings/countries/`, permissions, `FE/activities/general/modules/website/` routing | |

## 2. M0: urgent fixes

These are independent of the block system. Each one either makes shop sites unusable or risks losing
data, so they go first.

| Slice | What | Browser check |
|---|---|---|
| M0-01 | **Search engines per site (R3, ADR-021 D11).** API and ERP hosts always send `X-Robots-Tag: noindex` and the API's `robots.txt` (`deploy/server/asgi.py:110-154`). A shop host follows the site's «يظهر في جوجل» switch, **off by default**: off, `noindex` and `Disallow: /`; on, no header and `Allow: /` (M1-09 adds the `Sitemap:` line). The switch lives in today's site settings until M1-03 moves it into the site document. Tests in `deploy/server/tests` and the website API for both states. | On staging, `curl -I` on a `{slug}-c` host shows `noindex` with the switch off and no header with it on; `/robots.txt` follows. |
| M0-02 | **One strict migration executor (R2).** One transaction per migration that fails fast, used by every install and release; the paths it replaces are listed in the private review. Add a CI job that runs the production executor on an empty database and on the previous release's schema. | none |
| M0-03 | **Migrations are the only DDL (R4).** Add a test on an upgraded database that every `TenantScoped` table carries its policies. | none |
| M0-04 | **Public rate limits (R12).** One database-backed limiter on every public route, keyed on the real client address; details in the private review. | none |
| M0-05 | **`/health` answers 503 when not ready (R16):** when the database, the migration head or the app role is not ready. | none |
| M0-06 | **Off-site upload copies (R1).** Encrypted nightly copies of `uploads` and `private_uploads` to object storage with object lock, plus a restore drill written down in `docs/`. | none (restore one file on staging) |

- **M0-07, ops (R9):** turn off automatic failover promotion until the standby can serve the current
  release (owner, 25 Dec 2026). Production stays on homie; a rented VM comes before M5.
- **Repository visibility (R24):** stays public (owner, 25 Dec 2026).
- **Phase 2 storefront fixes (money, stock, orders) continue** (DECISIONS, "Work order"). Model fixes
  land once and serve both renderers (E1-01 for orders). Schema-1 blocks get fixes only for bugs that
  hurt trial owners, and no new features.
- **Done when:**
  - a shop page on a pattern host carries `noindex` only while its switch is off;
  - a failing migration stops a release in CI;
  - the M0-03 policy coverage test passes on an upgraded database;
  - the rate-limit tests of M0-04 pass;
  - one restore drill has passed;
  - automatic failover promotion is off.

## 3. E1: ERP foundation (beside M1)

| Slice | What | Browser check |
|---|---|---|
| E1-01 | **Website orders, exact and tenant-safe (ERP-GAPS G2, R8).** `numeric(14,2)` money; `TenantScoped` with RLS on orders and items; `UNIQUE (tenant_id, code)`; sequential codes from `platform/archive/numbering.py:47` with a format per activity (default `ORD-{YYMM}-{seq4}`); a 128-bit access token; `payment_status`. A test fails on `Float` in any money-named column. | Place two cash orders on today's checkout. The confirmations show consecutive codes, and the ERP list shows the same codes and exact totals. |
| E1-02 | **Website permissions (G6):** `site.design`, `site.orders`, `site.customers`, `site.messages`, `site.settings`. | A role with only `site.orders` can see and move orders. It has no «انشر» and cannot see sign-in codes. (CI) |
| E1-03 | **Country profile (G1, ADR-021 D14).** `platform/settings/countries/eg.json` and `country` on the workspace. One `phone.normalize()` and one `money.format()`; governorates as ids. Site, checkout, visitor accounts and Help Desk read the profile; the ERP-wide money call sites follow later. | Checkout and sign-up accept `010…`, `+2010…` and `002010…`, and refuse a non-Egyptian number with an error in Arabic or English. The delivery screen offers governorates. |
| E1-04 | **One typed field system (G4, R19, R20).** Adds the type list, `sensitive` and `public` flags, and the records `repair_ticket`, `appointment`, `service_request`, `website_order` and `site_customer`. Also: the owner's field editor back in settings, and expression indexes for searchable fields. | Add «رقم IMEI» to a record type in settings and see it in the form. A sensitive field shows «••••» in lists and exports for a role without the privacy permission. (CI for the export) |
| E1-05 | **Stage engine (G3).** `framework/stages.py`, the variant `stages` key, transitions and events, and a settings screen to rename or hide stages. Website orders move onto it. | Rename «مؤكد», hide a non-required stage. The orders screen and the public order page show the new name. Moving back two stages is refused. (CI) |
| E1-06 | **English fields (G5).** English for categories, subcategories, product descriptions (rich text) and services. One form control shows Arabic and English side by side. | Set a category's English name in the ERP and see it on the English shop page. |
| E1-07 | **Business profile (G33):** name, logo, phones, WhatsApp with greeting, address and map, social links, review link, register and tax numbers. | One settings screen. The footer and WhatsApp links on the bench site read it. |
| E1-08 | **Activities are data (R21, R7).** Delete the sector list in `FE/stores/modules.ts:125-147` and the `sector ===` branches. Add `"offered"` to `activity.json`; sign-up lists offered activities only. Add a lint against new sector checks. | Sign-up shows only offered activities. The ERP menu of a healthcare workspace and of a retail workspace lists only installed modules. |
| E1-09 | **Permission sweep (R7).** The route security sweep covers every mounted activity module; new activities get no exceptions. Details in the private review. | none |
| E1-10 | **Tenant isolation as a boundary (R5).** Details in the private review. | none (CI) |
| E1-11 | **Session isolation for scripted sites (R6 part, ADR-021 D10 "Origins").** ERP and API cookies are not scoped to `.allmizan.live`; CORS refuses site hosts with credentials. | Signed in to the ERP, open a shop site. Its cookies and storage hold no ERP session. (CI) |
| E1-12 | **Admin hardening (R6, rest).** Admin sessions in `__Host-` httpOnly cookies with CSRF, CSP on the four SPAs, a second factor for superadmins. Details in the private review. | Admin sign-in asks for a code. |
| E1-13 | **Keys per purpose (R17).** Details in the private review. | none |
| E1-14 | **Webhook egress (R18).** Details in the private review. | none |
| E1-15 | **Routed Website screens in the ERP (ERP-GAPS §4).** Separate screens for Site, Orders, Messages, Customers, Delivery and payments, and Analytics, each with its own address, on React Query. | Every sub-screen has its own address, and back and forward work. At phone width the sub-menu collapses. |

**Done when:**
- website orders are numeric, tenant-scoped and numbered in sequence;
- stages and typed fields are declared by variants, and the owner can rename stages;
- the country profile backs every site phone and price;
- every site permission is split;
- the sweep allow-list only shrinks from here;
- R5–R8 and R17–R21 are closed or narrowed to the allow-list.

## 4. M1: site foundation

### 4.1 Documents, registry, renderer

| Slice | What | Browser check |
|---|---|---|
| M1-01 | **Registry core (ADR-021 D3).** `site/sections/` with `SectionType`, `Variant`, the content and settings kinds, states and heading rules. JSON Schema export and `GET /site/sections`. A loader for module-owned types, offered only when the module is active. First types: `rich-text` and `faq`. Fixture tests, including "switching variant keeps `content` byte-identical". | none (M1-06 shows them) |
| M1-02 | **Schema-2 documents (D2, D6).** `kind` and `template` on `site_pages`. Validation runs at save and at publish, not on every request (R10). Section ids are unique per site, the size limits apply, and template cores are locked. Today's page routes accept the three kinds. | none |
| M1-03 | **The site document (D7).** Draft and published columns for theme, identity, languages, analytics ids, shell defaults and menus (C28). One transaction publishes every changed document. Each document keeps revisions and 30 snapshots, with a retention rule (R15). | none |
| M1-04 | **The page assembler (`site/assemble.py`).** It resolves data through providers (D19), upgrades old sections in memory, and renders sandboxed Jinja variant templates. It adds the partials (media, link, price, rating, status rail, product card) and the groups. Every page gets `<main>`, a skip link and one `h1` (R23). The public route picks the renderer by the document's `schema` key. | A hand-written schema-2 page on a dev workspace renders in Arabic and English, on phone and desktop. The skip link appears on the first Tab. |
| M1-05 | **Bench workspaces:** `site seed-bench` with `bench-electronics`. | Sign in to the bench workspace. The ERP shows its categories, products and services. |
| M1-06 | **Variant gallery.** A development-only page, `/_dev/sections`, renders every type × variant × state with fixture content under any theme, language and width. Reviewers and screenshot tests use it. | Open the gallery and switch theme, language and width. |
| M1-07 | **Versions (D5).** `manage.py site upgrade-documents` and `site census`. `deploy/server/deploy.sh` runs `upgrade-documents --dry-run` and `census` right after `db migrate`, where a failure stops the release, and writes the upgrade once the new release serves. CI checks every migration chain. | none |
| M1-08 | **Media pipeline (R14, C33).** Generates widths in WebP and AVIF at upload and stores the intrinsic size and a focal point. Video gets a poster and a phone source. A media reference table is written at save; it replaces the `LIKE` scan in `site/media.py:131-146`. | Upload a 4,000 px photo through the media field. The page's `<img>` has `srcset`, `width` and `height`, and the phone loads a small width (network panel). |
| M1-09 | **Addresses (D11, Q4).** The default language unprefixed and others under `/en/…`. 301 redirects from `/site/{slug}/…`, `?lang=en` and `/category/c/<id>`. A `robots.txt` per site with a `Sitemap:` line and a `sitemap.xml`; `hreflang` and canonical links. In three PRs: **a** clean addresses, their redirects, canonical and `hreflang`; **b** the sitemap; **c** `/category/{slug}`. Each template's route (D6) ships with its core section type, since no template can be published before it. | Old addresses redirect, and the language switch keeps the page. The page source shows canonical and alternate links. (CI) |

### 4.2 Themes

| Slice | What | Browser check |
|---|---|---|
| M1-10 | **Site theme format (D8).** `theme.json` with `"kind": "site_theme"`, the token categories, an extended `theme_problems()`, and `tokens.derive()` for the new roles and surfaces. Each theme gets one hashed CSS file. | The gallery under two themes, with each surface's contrast ratios printed in the gallery. |
| M1-11 | **First themes and fonts (D8).** «ميزان الأساسي» `classic` (today's look, subtle motion), «تقني داكن» `tech` (allwirya.live's measured tokens and motion, smooth scrolling on) and «يافطة» `sign` (black and yellow, no motion). A curated, self-hosted, subset font list (Cairo, Exo 2, IBM Plex Sans Arabic, and Alexandria, which the approved mockup of «يافطة» uses) with one file per weight (R14) and a preload for the first-view face. | The gallery under each theme; `tech` next to allwirya.live screenshots of the same blocks. DevTools shows each font file once. |
| M1-12 | **Owner overrides.** Four seed colours, faces, motion personality, smooth scroll, «قلّل الحركة لكل الزوار», and "use the workspace's colours" (today's `follow_workspace`). | Checked through the theme panel (M1-33). |

### 4.3 Public runtime

| Slice | What | Browser check |
|---|---|---|
| M1-13 | **Runtime package and delivery (D10).** `system/site-runtime/` in TypeScript, built in CI into hashed ES modules, with the `core` module loader. Served at `/_m/<hash>/` by nginx (`deploy/server/storefront-hosts.sh`) and by the API in development. Page CSS moves to hashed files, with critical CSS inline. Adds the new CSP; the two no-script tests become "no inline script". | Response headers carry the new CSP. No gallery page logs a CSP error. With JavaScript off, every link and form still works. (CI) |
| M1-14 | **Caching (R13, D16).** An ETag and a short shared cache keyed by the published version, purged on publish and on catalogue changes. The runtime fills visitor-specific badges. | A second load is served from cache. A publish changes the page within the cache window. |
| M1-15 | **`motion` (D9).** `data-mz-motion` in its own cascade layer; scroll-driven CSS with an IntersectionObserver fallback; the arming rule; reduced motion; pause controls; pointer effects. Motion slots are stored per section. | Scroll the gallery: entrances play once on phone and desktop. With reduced motion, nothing moves and nothing stays hidden. A full-page screenshot taken without scrolling shows every section. (CI) |
| M1-16 | **`overlay`.** One manager for the seven presets, with focus trap, Escape, scroll lock and `inert`. The phone's back button closes the top overlay. | Open and close a drawer, a bottom sheet, a full-screen panel and a toast by mouse, keyboard and the back button. Exits animate. (CI) |
| M1-17 | **`nav`.** Soft navigation with the D9 transitions (fade-rise, title-swap, shared-element, phone push, pop and tab); history and scroll restoration (Firefox forgets the position on Back for every right-to-left page, seen Dec 2026); prefetch on intent; the cross-document fallback. | On phone, record push, pop with the browser's back button, and a tab switch next to allwirya.live; the chrome stays still. On the owner's real phone, the tab transition is smooth. |
| M1-18 | **`smooth-scroll`.** A pinned, vendored module, only for fine pointers. Pages marked as forms and overlays opt out. Programmatic scrolls go through it. | A desktop wheel scroll is smoothed, while drawers scroll natively. Touch and reduced motion get native scrolling. |
| M1-19 | **Consent and analytics (D12, G8).** `consent` and `analytics` modules, the beacon at `/_m/a`, `TenantScoped` daily counters and server-side counts. GA4 and Meta Pixel ids are validated, and the CSP grows only when they are set. Types `consent-banner` and `consent-preferences`, and the ERP Analytics screen. | Without ids: no banner and no third-party request. With a GA4 id: nothing loads before «موافق», and `page_view` is sent after it. The ERP screen shows today's visits. (CI for the blocking) |

### 4.4 Chrome groups and base sections

Each group type and base type comes with allwirya.live's and Mizan's variants from [CATALOGUE.md](CATALOGUE.md).

| Slice | What | Browser check |
|---|---|---|
| M1-20 | **Header group:** `announcement-bar`, `header`, `category-bar`, menus from the site document, and the `glass-on-scroll` and `logo-settle` motions. | Check at 1440 and 768. Glass comes in over 0–120 px of scroll. The menu works by keyboard. |
| M1-21 | **Phone group:** `phone-app-bar` (`home`, `inner`), `tab-bar`, and the shell settings per template (D6), with allwirya's `shellFor()` rules as defaults. Includes the `hide-on-scroll` and `hide-on-input` motions. | At 390 px the app bar hides after 64 px and comes back on scroll up. The tab bar hides while typing. The active tab follows the route. |
| M1-22 | **Footer and base overlays:** `trust-strip`, `footer`, `nav-drawer`, `toasts`, `back-to-top`. | The footer at three widths. The menu drawer with `menu-stagger`. Back to top scrolls in 1.1 s. |
| M1-23a | **`hero`, `page-header`** | Every variant in the gallery: phone and desktop, Arabic and English, both themes. axe is clean. (CI) |
| M1-23b | **`rich-text`, `image-with-text`, `features`, `cta-band`, `faq`** | as M1-23a |
| M1-23c | **`contact`, `form`, `empty-state` (with the `not-found` template), and the `forms` runtime base:** validation, honeypot, phone rules from the country profile. | Submit the form with JavaScript on and off. Errors are tied to their fields and announced. (CI) |

### 4.5 The editor

The Simple Studio's entry, shell, wizard, shop and delivery steps, «النهارده في موقعك» and publish screen
stay. Its canvas and section editing are replaced. Workspaces with schema-2 documents open the new
editor; the others keep today's editors until the cut-over. The first two slices land on today's code
and stay afterwards.

| Slice | What | Browser check |
|---|---|---|
| M1-24 | **Sign-in in the editor.** The form moves from `FE/platform/site/studio/PreviewSession.tsx:73-94` into `FE/platform/site/simple/StudioEntry.tsx`, with the SSO workspace and the 429 message. A signed-out owner no longer falls into the advanced Studio. | Signed out, `/studio-preview.html` shows the form. A wrong password and the rate limit show their messages. Signing in opens the editor. |
| M1-25 | **Deep links into the editor.** `?page=<id>` opens the editor on that page: `SimpleStudio` reads it, and `?page=` leaves `advancedForced` (`FE/platform/site/simple/studioMode.ts`). | A page row in the ERP Website tab opens the editor on that page. |
| M1-26 | **The editor shell (D18).** Desktop-first, in three panes: pages and layers; the preview, with desktop and phone side by side; the form, with Arabic and English side by side. | Open `bench-electronics`. Every pane is reachable by keyboard, and the panes resize. |
| M1-27 | **Cross-origin preview (D10).** `/_preview/<token>/…` on the site host with a short-lived signed token, `frame-ancestors` set to the ERP origin, and `editor-bridge` messages. `srcdoc` and `FE/platform/site/simple/edit/frameDoc.ts` go. | Clicking a section in the preview opens its form, and an edited title shows in the preview within a second. A script in the preview cannot read the ERP's `localStorage`. (CI) |
| M1-28 | **Section form from the registry (structured slots, D4).** Fields come from the JSON Schema and its hints: Arabic and English side by side; item lists with reorder; media with a focal point; token text; «مش ظاهر في الشكل ده»; values from older versions. | Edit every field kind on `faq` and `hero`. Switch variant and back: the content is unchanged. (CI) |
| M1-29 | **Add section, variant picker and settings.** Presets as pictures; variants with live thumbnails in the site's theme; `variant_phone`, `show_on`, `languages`, motion slots and bounded settings; the performance meter's per-section costs. | Add a hero from a preset and step through its variants. Set a phone variant of the same type and hide the section on computers («الموبايل بس»). Set the entrance to `line-reveal` and watch it in the preview. |
| M1-30 | **Link picker.** Targets: pages, templates, records (with search), anchors, WhatsApp with text, phone, email, map and trusted outside links. | Link a button to a product, then change the product's address: the link follows. An untrusted outside link is refused, with the reason. |
| M1-31 | **Pages panel.** Create (blank or from a page preset), titles in Arabic and English, address, duplicate, delete, home, public or hidden. Templates are listed with their locked cores, and the groups are listed too. | Create, rename, duplicate and delete a page. The product template's core cannot be deleted or moved out. |
| M1-32 | **Groups.** Header, phone, footer and overlays with every detail: layout variant, sticky, menus, social links, payment chips, and the shell per template. | Change the header variant and add a menu link. Set the product template's bottom bar to `buy` and check it on phone. |
| M1-33 | **Theme panel.** Themes with previews, seeds, faces, motion personality, smooth scroll and reduced motion. The site button of `FE/platform/themes/components/OwnerThemePicker.tsx` opens this panel. | Switch between the three themes: colours, fonts and motion change; every section keeps its variant, content and place. |
| M1-34 | **History.** Revisions and snapshots for every document kind. The history panel is part of the editor and is open at any time: published versions and saved drafts can be browsed, previewed and restored with no publish needed (today's advanced Studio shows them only after «انشر الصفحة», see the removal map). A preview draws the version with the page assembler, read only, through a new route that returns a revision's or snapshot's document (the list routes return no tree today). Restore writes the draft only. «رجّع اللي كان منشور» for the whole site. | Without publishing, open the history of a page that has several published versions and saved drafts. Preview an older version and a saved draft, then restore one to the draft. The live site does not change until «انشر». Then publish, edit, and restore the previous revision. |
| M1-35 | **Publish and the checklist (D11).** One press publishes in one transaction. "Must" and "can wait" items each jump to their field. The checklist offers «يظهر في جوجل» while it is off. No item sends the owner to another editor (today's `_advanced` exits, `site/simple/publish.py:374-375`). | A page with an empty required field cannot publish. The jump opens the field, and fixing it enables «انشر». |
| M1-36 | **The kit on schema 2 (D18).** «ابني الموقع من بياناتي» and «حدّث من بياناتي» write schema-2 documents (`KIT_VERSION` 4) from records and the activity's `site_kit.json`. The kit file moves from `mizan.site-kit.experimental.v0` to `mizan.site-kit.v1`: page, template and group presets, section presets and the default theme. The four existing kits are converted (`activities/{general,healthcare,maintenance,retail}/site_kit.json`), with origin marks per section. The wizard preview is rendered by the server (`FE/platform/site/simple/Wizard.tsx:68` stops using `treerender.tsx`). | A new trial workspace runs the wizard and gets a site in Arabic and English. After editing one section, «حدّث من بياناتي» keeps that section and refreshes the others. |
| M1-44 | **Suggested translations (D11).** «اقترح ترجمة» next to an empty language of a text, rich-text, link-label or alt field: the server asks a machine-translation service for that one field and the editor shows the suggestion; nothing is saved until the owner accepts or edits it. The service is a server setting; without it the button is hidden. | Fill a hero title in Arabic, press «اقترح ترجمة» on the English side: the suggestion shows marked as a suggestion; reload without accepting and the English stays empty; accept and it is saved as the owner's copy. |

### 4.6 Cut-over and removal

| Slice | What | Browser check |
|---|---|---|
| M1-37 | **Census.** A read-only run on production, with the report attached. The owner confirms the wipe date (Q6). | none |
| M1-38 | **Reset (D5).** Export the site tables as JSON to the backup volume, then delete schema-1 pages, revisions, snapshots, activations and the Simple record. Every workspace opens the one editor and is offered the kit. Remove `site/simple_flag.py`, `site/simple_opt_in.py`, `SIMPLE_STUDIO_WORKSPACES`, `?mode=advanced`, `mizan.studio.mode` and `studioMode.ts`. Orders, carts, customers, form submissions and delivery zones are kept. | An older trial workspace opens the editor and is offered the kit. Its orders are still in the ERP. |
| M1-39 | **Delete the advanced Studio (frontend).** First move the four ERP Website-tab files and the pieces of `uiStrings.ts` and `sitePages.ts` that stay into `FE/platform/site/shared/`. Then delete the advanced-only files (§4.7), `studio.html`, `studio/main.tsx`, `vite.studio.config.ts` and `deploy/studio-test/`. Also delete `studio-harness/native-*.mjs` and `parity*.mjs`, and the `studio` entries in `scripts/check-static-manifest.mjs`. Update `FE/featuresMoved.test.ts`. | The ERP Website tab still works: settings panels, and page rows open the editor. Report the build-size change. |
| M1-40 | **Delete schema-1 code**, in a backend PR and a frontend PR (§4.7). | The bench site and the editor pass the M1 browser suite. |
| M1-41 | **Docs.** ADR-021 becomes accepted, and the parts of ADR-015, ADR-017 and ADR-020 that D20 lists are marked superseded. `docs/builder/*`, `docs/studio-*.md` and `docs/INDEX.md` are rewritten or deleted. A CI check fails when a backticked path in the docs does not exist (R25). | none |

**The try-out, before the cut-over (29 Dec 2026).** A shop still on schema 1 can see its own site built from sections: «جرّب
الشكل الجديد» on the ERP's website screen (`site.design`) hands out a link to the site's own address that works for ten
minutes, and only the browser that opened it is served the new look, for twelve hours. Nothing is written:
`platform/site/older_pages.py` turns the published schema-1 pages into sections on every view, and `tryout.py` adds the site
document, the groups and a bar that says who sees it, which pages still have today's look and what of the home page no section
shows. An order or message sent from it is real. The files go with schema 1 in M1-40, unless the reset of M1-38 keeps a shop's
pages by converting them with `older_pages.py`.

### 4.7 Advanced Studio removal map

What the advanced Studio alone does today, and what replaces it before it is deleted. Sources: the
import graph of `FE/platform/site/studio/` and the API calls of its files at `574b511d`.

| Only in the advanced Studio today | Evidence | Replaced by | Slice |
|---|---|---|---|
| Sign-in | `studio/PreviewSession.tsx:73-94`; signed-out owners are sent there (`simple/StudioEntry.tsx:22-34`) | the form in `StudioEntry` | M1-24 |
| Deep links from the ERP | `?page=` forces advanced (`simple/studioMode.ts:9-22`); `FE/activities/general/modules/website/WebsitePage.tsx:44-53,118` | the editor opens the page | M1-25 |
| Page management: new, rename, archive and reopen, home, discard draft, public access, connected-data access, page kits | `studio/NewPage.tsx:27`, `studio/PageActions.tsx:19-91`, `studio/NativeStudio.tsx:316,350`, `site/page_kits_router.py` | the pages panel; site-level approvals (D7) | M1-31 |
| Link editing, and the checklist fixes for `links`, `offsite` and `products/stored_invalid` | `simple/edit/editModel.ts:21` edits labels only; `site/simple/publish.py:374-375,386,492,514` | the link picker and the publish list | M1-30, M1-35 |
| History: revisions, rollback, draft snapshots. Both lists live only in the publish dialog. It loads them when it opens but shows them only after «انشر الصفحة», so an owner can't check or restore a version without publishing first, and nothing can be previewed. | `studio/NativeStudio.tsx:306,331,391,404,541-542` | the history panel, open at any time, with preview | M1-34 |
| Header and footer details | `studio/NativeChrome.tsx`; Simple keeps a `chrome_draft` (`site/simple/menu.py:1-10`) | groups and the drafted site document | M1-03, M1-32 |
| Fonts and design identities | `studio/library/design/*`; `OwnerThemePicker.tsx:21` | the theme panel | M1-33 |
| Free layout, 44 presets, motion packs, device overrides, data bindings, card design | `studio/nativePresets.ts`, `studio/library/motion/packs`, `studio/NativeDragCanvas.tsx` | section types, variants, motion slots, `show_on`, bindings | M1-01…04, M1-28, M1-29 |
| Media picker | `studio/MediaPicker.tsx` | the media field (`simple/edit/Gallery.tsx`, `mediaLibrary.ts`) | M1-28 |
| Settings panels in the ERP Website tab | `WebsiteModuleSettings`, `WebsiteCardSettings`, `WebsiteHelpdeskSettings`, `confirmDialog` under `studio/` | moved to `FE/platform/site/shared/` | M1-39 |

**Deleted in M1-39 and M1-40:**

- **Frontend, advanced-only (41 files, about 352 KB):**
  - `NativeStudio`, `PreviewSession`, `NativeChrome`, `sharedChrome`, `NativeLibrary`, `LibraryOverview`;
  - `library/{ar,catalog,MiniThumb}`, `library/design/*`, `library/motion/packs`;
  - `DraftPageKit`, `SitePagesPanel`, `PageActions`, `NewPage`, `newPage`, `nativeStructure`,
    `NativeDragCanvas`, the eight `Native*Controls`, `MediaPicker`, `PublishStatus`, `saveState`,
    `nativeDraftCache`, `nativeTap`, `nativeProjectionMap`, `pageTitles`, `duplicateTitle`, `deadLinks`,
    `contactPhone`, `connectedApproval`, `siteNavigation`, `settingLabels`, `studioNotice`,
    `previewFailure`, `main.tsx`;
  - already dead: `fromtree.ts`, `library/Thumb.tsx`, `uiStrings.catalog.txt`.
- **Schema-1 code:**
  - `studio/treerender.tsx` (911 lines), `studio/nativeTree.ts`, `studio/nativePresets.ts`;
  - `storefront.generated.css`, `shop.generated.css` and their generator `site/storefront_css.py`;
  - the parity tests `test_card_projection.py`, `test_simple_kit_preset_parity.py`,
    `test_kit_contact_phone.py`, `test_preset_default_titles.py`, `test_card_route_studio_plan.py` and
    `storefront_parity_cases.py`;
  - the tree validator in `framework/manifest.py` and its copy in `sdk/python/mizan_sdk/manifest.py`;
  - the tree paths of `site/render.py`, the `html` block (`framework/manifest.py:890`), the row builders
    in `site/simple/sections.py`, `simple/edit/editModel.ts`'s shape guessing, and `chrome_draft`.
- **Backend routes with no caller left:**
  - `/site/page-kits*`;
  - `GET /site/data`, `POST /site/data/preview`, `POST /site/data/resolve`;
  - `POST /site/storefront/block-preview`;
  - `GET` and `PUT …/public-access`, `PUT …/connected-data-access`;
  - `POST /site/pages/{id}/publish` (publishing goes through the one-transaction publish);
  - `PUT /site/settings` (replaced by the site document).

  The page routes for create, titles, archive, home, revisions and snapshots stay, extended to the three
  kinds, because the new panels use them.
- **Shared files.** Of the 25 shared files Simple uses today, only those with a caller left after M1-40
  move to `FE/platform/site/shared/`. They are renamed by subject (no `native*` prefix), and
  `uiStrings.ts` and `studio.css` are pruned.

### 4.8 Quality gates

| Slice | What | Browser check |
|---|---|---|
| M1-42 | **Benchmark harness (D16).** Playwright loads the nine pages on allwirya.live and on the bench site, on a throttled phone and on desktop. It records LCP, CLS, INP for scripted interactions, bytes and requests, as medians of five runs. The report is a PR artefact, and a CI job runs it for renderer, runtime and section-CSS changes. This slice lands first and measures allwirya.live alone until bench pages exist. | the report |
| M1-43 | **Accessibility and escaping as required checks (R22, D17).** axe on every gallery fixture; an injection corpus over every text, link and alt field of every type; the Playwright runtime suite on phone and desktop. | none |

### 4.9 Order inside M1

1. M1-42 (measure allwirya.live), M1-24 and M1-25 (today's code), M1-01…04, M1-13.
2. Media, bench, gallery and versions (M1-05…08), addresses (M1-09), theme format and fonts (M1-10, M1-11).
3. What the owner judges by, first (coordinator, 27 Dec 2026): M1-16 (`overlay`, which the header's and
   the phone's menus open in), M1-20, M1-21, M1-22, M1-23. Then **a page to judge**: the home page of
   `bench-electronics` from these sections in the `tech` theme, side by side with allwirya.live's at 390
   and 1440 in Arabic and English, with a ranked list of differences.
4. M1-15 (motion) straight after, since "one-to-one with allwirya" includes it. Sections declare their
   motion slots from the start, so it changes no stored content. Then `steps` and `link-cards`, which that
   home page needs, before the owner compares the two (coordinator, 28 Dec 2026).
5. M1-12, then **what sells on allwirya.live's home, before more polish** (coordinator, 28 Dec 2026), each
   compared beside allwirya.live:
   1. product rows and categories with photos: `product-rail` `compact`, `category-nav` `photo-strip`, the
      `carousel` runtime and adding to the cart in place (the first part of M2-06 and M2-08);
   2. services with their prices: the price rule and icon of a service (part of M3-01), then `bento` and
      `service-menu` (part of M3-02 and M4-03a);
   3. «اطلب أي جهاز»: the request box, whose posts land in the messages that exist today (part of M3);
   4. the workshop's guides: `article-list` (part of M4).
6. The rest of the runtime: M1-17, M1-18, M1-14, M1-19. Gates: M1-43.
7. Editor: M1-26…36, then M1-44.
8. Cut-over: M1-37…41, on the owner's date.

### 4.10 Done when

- An agent using only the UI builds a home page on `bench-electronics` from the base sections. It sets
  the header, phone and footer groups, picks the `tech` theme, sets motion, publishes and restores an
  earlier revision, in Arabic and English. It never meets the advanced Studio.
- Phone push, pop and tab transitions, overlays with exits, smooth scrolling and entrances run at phone
  and desktop widths. They are recorded next to allwirya.live's chrome and look the same.
- Every type and variant built so far passes axe, the escaping corpus and the switch-keeps-content test.
- The CSP allows no inline script, and with JavaScript off every action still works.
- The benchmark runs in CI and has recorded a baseline for the bench pages; M2–M4 meet the D16 target
  page by page.
- These are gone: the advanced Studio, schema-1 code, the opt-in flag and the mode switch.
- Production site tables were reset on the owner's date; orders and customers are intact.
- R10, R11, R13, R14, R15 and R23 are closed. ADR-021 is accepted and the parts it supersedes are marked.

## 5. M2: commerce

- **Section types**, with AW and Mizan variants:
  - `product-listing`, `product-main` (`split`, with the buy-box parts `cart` and `buy-bar`),
    `product-rail`, `category-nav`, `search-results`;
  - `cart`, `checkout`, `order-status`, `saved-products`, `comparison-table`;
  - `cart-drawer`, `search-overlay`, `action-bar`, `payment-chips`, `policy`.
- **Runtime:** `cart`, `listing`, `search`, `gallery`, `carousel`, `saved`, `share`.
- **ERP:** G21, G11, G10, G12, G35, G13, G14, G18, G7 (orders), G9 (model only) and G15 (settings).
- **ERP screens:** Website orders, the product page, categories, delivery and payments.

| Slice | What | Browser check |
|---|---|---|
| M2-01 | **What is on the site (G21, Q3).** A per-record flag on products and categories with an "everything" option; the 200 cap goes. | Untick a product and it leaves the listing and search. A bench with 500 products pages correctly. |
| M2-02 | **Categories, brands, tags, product type (G11, C29),** with the ERP categories screen: ~~image upload~~ (in, with `category-nav`), English name, slug, order, featured. **`kind` (stocked or service) is a field of its own (v177), not a `product_type`:** a product type is the cut (slim, oversized) that size charts and fit rules hang on, picked by the shop; `kind` decides what the system does with the item. A service has no stock moves, reorder point or warehouse, and sells at the till, on invoices and on the site. One item has both. | Upload a category photo in the ERP. The `category-nav` photo strip shows it. |
| M2-03 | **Typed attributes and facets (G10, C10).** The product page also lists a product's `public` fields (G4) after its attributes: electronics' condition, warranty and box contents; fashion's "for", fabric, care and model size. A sensitive or hidden field never shows (`fields.public_values`). | Set RAM to 16 on two laptops. The shop's «RAM 16» facet shows both, with a count of 2. Fill in a piece's fabric and care: its product page shows them, in Arabic and English. |
| M2-04 | **Stock states (G12, C39):** low-stock threshold and the warehouses that feed the site. Public pages never show a raw count. | A product with 2 left shows «باقي 2». |
| M2-19 | **Lead time for products sold to order (G35, C39).** `lead_days_min` and `lead_days_max` per product with a shop default for «متاح بالطلب», in the ERP product form. One delivery-window function for the product page, cart, checkout and order confirmation: the zone's days, plus the lead time for lines sold to order (the longest one for a cart); the order keeps the window it promised. | A product sold to order with 2–4 days, in a zone of 1–2 days: the product page and the checkout say 3–6 days, an in-stock product in the same zone says 1–2, and a cart holding both says 3–6. Changing the zone updates the window. The order page keeps 3–6 after the lead time is edited. Phone and desktop, Arabic and English. |
| M2-05 | **`product-listing` and the `listing` runtime.** Filters, sort, chips, count and pager modes, without reload, with state in the URL. Infinite scroll on phones with scroll restore. The no-JavaScript form path stays, and both write one address per state (fixes the `sort=new` defect below). Covers the shop, category and brand templates. | Filter, sort and page on phone and desktop; back restores the scroll position. With JavaScript off, the filters still work. (CI) |
| M2-06 | **Product card partial, `product-rail`, `category-nav` and the `carousel` runtime.** Also the address of a link to one record (`record` target): saved today, not drawn on a visitor's page until this slice, so a button can open a product or a category. | Rails swipe on phone and use arrows on desktop. Card hover zoom works. A card's photo morphs into the product page. |
| M2-07a | **`product-main` `split` and its parts.** Title, price, availability, spec chips, quantity, the wishlist / compare / share row, delivery estimate, payment methods, policy summary, trust badges, WhatsApp order, and related rows (C17). Covers the product template; a new shop starts with the `cart` buy box («أضف للسلة») and the `buy-bar` on phones. | The product page in Arabic and English. The buy bar on phone opens a sheet. |
| M2-07b | **The `gallery` runtime:** thumbnails, magnifier, lightbox with pinch and swipe. | The magnifier on desktop; pinch and swipe in the lightbox on phone. |
| M2-08 | **Cart.** The `cart` core, `cart-drawer`, the `cart` runtime, and JSON fragments from `WAPI/public_cart.py`: add without reload, badge, stepper, free-delivery progress, toasts. | Add from a card, a rail and the product page. The drawer opens and closes with animation, and the badge updates. With JavaScript off, adding works by form. (CI) |
| M2-09 | **Delivery by region (G13, C21):** governorates, extra days, free threshold, minimum order, cash on delivery per zone, with the ERP delivery screen. | Choosing a governorate at checkout updates the fee and the days. |
| M2-20 | **A completed website order is a sale ([ADR-022](../decisions/ADR-022-system-structure.md) D4, #590).** Completing an order creates its invoice through the sales service, marked with its source; reports, the books and the plan's invoice count read it like any other. One order, one invoice; orders completed before the release are not converted. It goes before M2-10, whose payments the invoice takes over. | Complete a 315 EGP website order: today's sales report shows 315 from the website, the books show it once, and stock doesn't move again. Take the order back: the sale is cancelled everywhere. |
| M2-10 | **Payment methods (G14, D13, Q5).** Manual methods with instructions and tokens, an optional proof and a per-method discount. Orders by these methods start as `awaiting_payment`. The owner confirms in the ERP, which posts to the method's ledger account. | Order with InstaPay: the confirmation shows the instructions with the code and total. The owner confirms in the ERP; the order shows as paid and the journal entry exists. |
| M2-11 | **Checkout and order pages.** `checkout`, `order-status`, `action-bar` (`submit`, `total`) and `payment-chips`. The order page opens by secret link and shows the stage rail and payment instructions. | Check out on phone with the bottom submit bar. The order page opens by its secret link; without the token, it answers not found. |
| M2-12 | **Order messages and alerts (G7, orders).** Templates per stage and language with tokens and the secret link. Ready `wa.me` links on the order screen, email to the customer when one was given, and an alert to the owner on each new order. | A new order alerts the owner. «ابعت على واتساب» opens a filled message. |
| M2-13 | **ERP website orders.** A list with filters and paging; an order page with lines, address, notes and payment; stage buttons with confirmation and history; print. | Find an order by phone, move it through its stages, print it. |
| M2-14 | **Search (C7).** A per-site index (products and categories; M3 and M4 add services and articles) with Arabic normalisation. Includes `search-overlay`, the header combobox, `search-results` and the `search` runtime. | Typing «لاب», «لابتوب» or «laptop» gives suggestions from 2 characters, and the keyboard moves through them. The results page has tabs. |
| M2-15 | **Saved products (G18, C16).** A guest wishlist merged at sign-in, compare (up to 3) with `comparison-table`, recently viewed, `saved-products`, the `saved` runtime, and notify-me lists. | Heart a product as a guest. Compare 3 laptops; the rows come from typed attributes. |
| M2-16 | **Policies from settings (G15 settings, C8, C9).** The `policy` type, `{tokens}` and `show_if` in trust rows and product callouts. | Change the return window to 7 days in settings. The policy page, the product callout and the FAQ answer all say 7. |
| M2-17 | **Product variants, model only (G9, Q10).** Child products, option sets, the matrix generator in the product form, and per-variant SKU, price, stock and photos. Cart and order lines carry the variant, and POS scans resolve to it. The site picker comes in M8. | Create a 2 × 3 product in the ERP and set stock per variant. Scanning a variant's barcode at the POS adds that variant. |
| M2-18 | **The ERP product page (ERP-GAPS §4).** One page in sections: identity, prices, stock, photos, variants, attributes, site. The description is rich text in Arabic and English. The editor links here instead of keeping its own product form (`FE/platform/site/simple/edit/Products.tsx`). | Edit a product's English description. The English product page shows it. |

**Known defects to fix in M2:**
- **The phone filter sheet adds `sort=new` to the address** (M2-05). Applying filters in the sheet on phones
  gives `/shop?sort=new&brand=logitech`; the desktop side panel gives `/shop?brand=logitech` for the same
  listing. The sheet's form carries the sort `<select>` (`site/shop_render.py:399-408`, `sort_select=True`),
  and its default option «الأحدث» (`new`) is selected and submitted with the form (`:443-447`). The desktop
  panel has no sort field, and the links the page builds drop the default (`:382`). One listing then has
  two addresses, which splits caching (D16), canonical links and analytics. The fix: the default sort is
  never written to the address, whichever form or runtime path sets it (an empty value for the default
  option, and the listing answers a request that spells out a default with a redirect to the address
  without it). A test that the phone sheet and the desktop panel give the same address for the same
  choices.

**Done when:**
- On `bench-electronics`, the shop, category, product, search, cart, checkout, order, wishlist and
  compare pages have allwirya.live's sections in its order ([CATALOGUE.md](CATALOGUE.md) §7) with its variants: phone
  and desktop, Arabic and English.
- A cash order and a manual-payment order go from the site through the ERP to the ledger, with
  sequential codes and exact money.
- With JavaScript off, browsing, filtering, adding to the cart and checking out still work.
- The same filters give the same address on phone and desktop; no default value appears in it.
- Every delivery promise for a product sold to order includes its lead time.
- The benchmark meets the D16 target on the home, shop, category, product, cart and checkout pages.
- The ERP screens listed above are fixed.

## 6. M3: services, booking, tracking

- **Section types:** `service-menu`, `service-main`, `facts-list`, `booking-form`, `status-lookup`,
  `status-tracker`, `request-form`, `guided-picker`, `section-nav`, `steps`, `notice`.
- **Runtime:** the `forms` stepped mode with a live summary; the finder.
- **ERP:** G22, G23, G27, G24, G26, G25 (engine), G20, G7 (tickets, requests, bookings), and the
  `electronics_repair` activity (ERP-GAPS §3.1) without its site preset, which comes in M6.
- **ERP screens:** repairs, which replaces `FE/activities/general/modules/website/WebsiteMaintenance.tsx`;
  requests; the services form; hours and branches.

| Slice | What | Browser check |
|---|---|---|
| M3-01 | **Services catalogue fields (G22) and presentation flags (C38),** with the ERP services form. In M1 already (§4.9): the price rule and the icon (migration `helpdesk/20261228_01_service_price_kind.sql`). | Set a service's price rule to «يبدأ من» and mark it flagship. The services page shows both. |
| M3-02 | **`service-menu`, `section-nav` and `guided-picker`,** with the services template. In M1 already (§4.9): `compact-priced` and `spot-tiles`. The search index gains services. | The sticky tabs follow the scroll. The finder narrows the services. The instant filter works in Arabic. |
| M3-03 | **`service-main` and `facts-list` (price rows).** FAQ and related services; `{price}` in the SEO title. | A service page in Arabic and English. It carries `FAQPage` JSON-LD. (CI) |
| M3-04 | **Service requests (G23) and `request-form`.** In M1 already (§4.9): `chat-prefill`, posting to the messages. Left: a `WQ-` code with a token, stages, an owner alert and the WhatsApp hand-off. | Send a request on phone. The code and the secret link appear, and the ERP shows the request with an alert. |
| M3-05 | **The `electronics_repair` activity.** `activity.json`; variants for inventory, repairs, helpdesk and website; stages, fields and terms; `"offered": true`. | Sign up with it. The ERP uses its terms («جهاز في الصيانة»). |
| M3-06 | **Repairs module, backend (G24).** The module is `repairs`, home activity `general`, usable without a website (owner, 2026-12-27); it absorbed the site's tickets, all kept, in v169. Then: tickets with stages from the variant, device fields, quotes with parts and labour lines, approvals and events. Parts come out of inventory through `apply_movement`, and delivery produces an invoice through sales. Includes repair warranty. Labour needs service items in inventory first (M2-02's `kind`, v177). The one total price and its approval are in (v178): an approval is for the exact price shown, and a changed price asks the customer again. Parts and labour lines come with the invoice. v179 drops the view that keeps the table's old name for the release before v169, with `step` and `site_maintenance_lookups`. | none |
| M3-07 | **Repairs, ERP screens.** A list by stage, and a ticket page with intake fields and photos, quote, parts, history, print and the customer message. Done so far: the list, the ticket page, the price and the customer's answer, the printed intake receipt and the message a person sends on WhatsApp. | Open a ticket at the counter, send a quote and print the intake receipt. |
| M3-08 | **Repair booking: `booking-form`** in stepped mode with a live summary, using the variant's device fields. | Book in 4 steps on phone with the bottom submit bar. Going back keeps the answers. With JavaScript off, the whole form posts. (CI) |
| M3-09 | **Tracking.** `status-lookup` (code + phone, or the secret link) and `status-tracker` (`ticket-rail`, `dated-log`). Approve or decline a quote on the page (in: today's tracking block shows a repair's price and takes the answer). Rate limits per code and no enumeration. | Look up a ticket by code and phone, then approve its quote; the ERP ticket moves to `approved`. A wrong phone gets the same message and timing. (CI) |
| M3-10 | **Messages for tickets and requests (G7).** Stage templates with `notify` (a repair ticket's texts are in the module's `messages.py`); sending through the WhatsApp gateway once the owner sets a channel; a send log with retries. | Move a ticket to «جاهز للاستلام». The message is sent or queued, and the log shows it. |
| M3-11 | **Hours and branches (G27, C27).** Weekly hours with exceptions, the week start, "open now" and `LocalBusiness` data. `contact` and the footer read them. | Mark Friday as closed: the contact section and the footer show it. "Open now" flips at closing time. (CI, fixed clock) |
| M3-12 | **Special-order requests (G20).** A request turns into a quote, and the quote into an order. | Ask for a device by brand and model. The owner quotes, the customer accepts, and an order appears. |
| M3-13 | **Appointments engine and staff profiles (G25 engine, G26).** Resources, schedules and exceptions, slot search, holds, a public booking with a light customer record, and the ERP agenda. Tested on `bench-clinic`. | Book a slot on the bench clinic site: a second visitor no longer sees it, and the agenda shows it. |
| M3-14 | **`notice`** (`steps` came forward to right after M1-15: allwirya.live's home page has it) | The gallery, as M1-23a. |

**Done when:**
- On `bench-electronics`, the services, service, repair, track and ticket pages match allwirya.live's
  sections and order.
- A ticket goes from booked through quote, approved and ready to delivered, with customer messages and
  an invoice in sales.
- Tracking works by code and phone, and by the secret link.
- `electronics_repair` passes the permission sweep with no allow-list entry.
- A bench clinic booking works end to end.

## 7. M4: content and accounts

- **Section types:** `link-cards`, `bento`, `reviews`, `article-list`, `article-main`, `account`,
  `install-card`, `newsletter` (Mizan variant), and the digital form of `product-main`.
- **Runtime:** `pwa`.
- **ERP:** G28, G29, G30 (Q2), G31, G32, G19.

| Slice | What | Browser check |
|---|---|---|
| M4-01 | **Content module (G28).** Articles with categories, tags, cover, author, rich body in Arabic and English, FAQ, links to records, SEO fields and scheduling, with ERP screens. Adds sitemap and RSS entries, and articles join the search index. | Write a guide with a linked product in the ERP. It appears in the sitemap. |
| M4-02 | **`article-list` and `article-main`** (contents list, aside, related, call to action, reading time) and the blog templates. | A guide's contents list follows the scroll. An English page without English copy shows the Arabic marked `lang="ar"` and has no English alternate. |
| M4-03a | **`bento`, and `link-cards`' `name-price-rows`** (the rest of `link-cards` came forward with `steps`), with the tilt, spotlight and magnetic pointer motions. In M1 already (§4.9): `bento` `feature-tiles` and the pointer motions. | The pointer effects run on desktop only and are off under reduced motion. |
| M4-03b | **`reviews` and review records (G29).** Owner-entered reviews, curated testimonials, and an aggregate rating from 3 reviews. The section came first (Dec 2026), with reviews typed in it as text, so a shop that has them keeps them at the cut-over; the records, stars and rating are left. | `AggregateRating` appears only with 3 or more reviews. (CI) |
| M4-04a | **Visitor accounts, backend (G30, C26, Q2).** Sign-in by a one-time code over WhatsApp; email optional; no passwords. The link to the ERP customer, linking guest records on a verified phone, and claims by code and token. | none |
| M4-04b | **The `account` core and its modes:** sign-in by code, profile (optional email), orders, tickets, requests, bookings, downloads, addresses, wishlist. | Sign in with a WhatsApp code and see a guest order placed earlier with the same phone. Claim a ticket by code and token. Sign out. |
| M4-05 | **Digital products and waitlists (G19, C22):** the `digital-product` template, with grants created on payment. | Buy an e-book by manual payment. Once the owner confirms, it downloads 5 times and then stops. «نبّهني» joins the waitlist. |
| M4-06 | **Forms inbox (G31).** Custom fields, status, search, paging, assignment and export. | Add a «الموديل» field to the contact form, submit it, and find the message by search. |
| M4-07 | **Newsletter (G32)** with the `newsletter` type. | Subscribe: the consent text and time are recorded, and the unsubscribe link works. |
| M4-08 | **PWA.** The `pwa` runtime (service worker, offline page) and `install-card`. | The install card shows in Android Chrome emulation. Offline, the offline page shows. |
| M4-09 | **Markdown import into sections (C34).** | Paste the about page's Markdown and get a `page-header` and `rich-text` sections. |

**Done when:**
- These pages match allwirya.live's sections and order: home, guides and guide, books and book, about,
  warranty, privacy, shipping, returns, contact and account.
- Visitor account flows work and link guest records safely, and downloads expire.

## 8. M5: the acceptance run

**Entry.**
- M1–M4 are done.
- Production runs on the rented VM (Q8).
- The track agents' own side-by-side runs list no open defect.
- The harness compare mode is ready.

**What the fresh agent gets** (Q11):
- a browser and a sign-up link for an empty trial workspace;
- the address allwirya.live, to look at;
- a content pack: allwirya.live's images and logo as files, and its catalogue as a spreadsheet the ERP's
  product import accepts (what an owner would export from an old system).

It gets no repository, API, database or shell. It chooses the `electronics_repair` activity, whose site
kit at this point is the generic one, so the run tests the editor and not a ready template.

**The run.**
1. The agent sets up the business profile, country, delivery zones and payment methods (cash on
   delivery, InstaPay, Vodafone Cash, card on delivery).
2. It builds the catalogue: import, category photos, attributes and brands. Then services, stage names,
   guides, books and reviews.
3. It picks the theme and builds the groups, then every page and template in [CATALOGUE.md](CATALOGUE.md) §7's order
   (the AW rows), in Arabic and English.
4. It publishes.
5. Throughout, it keeps a log: each step, the time it took, and every place where the UI could not do
   what allwirya.live does. Each such blocker is a defect.

**Side-by-side check.** The harness compare mode runs on allwirya.live's 31 routes
([allwirya-blocks/INVENTORY.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/allwirya-blocks/INVENTORY.md) §1.2, one sample record per record route), in Arabic and English, at
390 × 844 and 1440 × 900. It records:
- full-page screenshots;
- the list and order of sections;
- videos of scripted interactions: menu, search, add to cart, drawer, filter, booking steps, tracking,
  and page transitions including back;
- motion timings read through the Web Animations API;
- the D16 benchmark.

The output is `DIFFERENCES.md`. Each row gives the route, device, language, area, the difference, its
class (owner content, approved by name, or defect) and the evidence.

**Fix loop.**
- Each defect is a PR in the owning track, and the harness runs again.
- If a fix changes how something is built in the UI, a new fresh agent repeats that part.

**The owner tries it.**
- The owner builds or changes parts of the site himself on desktop.
- He checks tab transitions and gestures on a real phone.
- His findings join `DIFFERENCES.md`.

**Done (stage 1, DECISIONS "Fidelity").**
- Every row is owner content or approved by name.
- The benchmark target is met on all nine pages.
- axe is clean.
- The agent's log has no open blocker.

Stage 2, pixel-identical, is a separate pass with a per-section pixel-difference threshold, scheduled
after Dentop (M7), only on the pages the owner names (Q14).

## 9. M6: the «محل صيانة وإلكترونيات» template

| Slice | What | Browser check |
|---|---|---|
| M6-01 | **The kit from the acceptance site.** `manage.py site export-kit` writes a kit from a workspace, keeping structure, variants, settings and motion and dropping content. It becomes `activities/electronics_repair/site_kit.json`, with page, template and group presets and the `tech` theme. | Export, then build a new workspace from the kit. Its page structure matches the acceptance site's. |
| M6-02 | **Example content.** Products, services, guides, tickets and copy written for the template, with images made for Mizan; no Wirya names, numbers, addresses or photos. Records and sections carry «ده مثال». The editor and the ERP show the mark, and the publish list counts it. Example records stay off the live site until the owner edits or confirms each one (Q12). | Every example piece shows «ده مثال». After replacing three products and the hero and publishing, no example product is live. |
| M6-03 | **Sign-up offers the template.** Choosing the activity, then «ابدأ بالموقع الجاهز», gives a full draft site. | Sign up and get a draft site in Arabic and English within a minute. |

**Done when:**
- A fresh agent turns the template into a different electronics shop through the UI only.
- A test over the kit and the example data finds no Wirya data.
- The template site passes the benchmark and axe.

## 10. M7–M9: Dentop, ZAYMO, Jeanzy

Each milestone follows the same pattern:
- the site's theme;
- its variants for existing types, and any new types;
- its ERP gaps and its activity package ([ERP-GAPS.md](ERP-GAPS.md) §3);
- a bench workspace;
- an acceptance run with the M5 protocol against the reference site.

It does not copy the site's bugs ([CATALOGUE.md](CATALOGUE.md) §10).

| Milestone | Theme | New types and variants | ERP | Not copied |
|---|---|---|---|---|
| **M7 Dentop** | `clinic` (working id) | Dentop's variants across the 27 types that cite it; new types among them: `stats`, `marquee`, `before-after`, `team`, `gallery` (stories), `intro-splash`; `booking-form` with the slot picker; site languages beyond AR/EN (fr, it) in the editor's language switch | `dental_clinic` activity (§3.2); G25 complete (public slots, verification, reminders, cancel); the dental chart as a `structured` field with its editor; G26; G27 | English-only titles in every language; hour texts that contradict the slots; the doctor dashboard in the public bundle. The assistant (G34) stays out. |
| **M8 ZAYMO** | `street` | ZAYMO's variants across the 34 types that cite it, such as `phone-app-bar` `floating-pill`, `tab-bar` `glass-dock`, `product-main` `stacked-gallery` and `full-bleed-sheet`; new types `lookbook`, `size-guide`, `floating-actions`; a ZAYMO `newsletter` variant | `fashion_retail` activity (§3.3); G9 picker (sold-out combinations crossed out, `?variant=`, cart line swap, C15); G17; G15 return requests; G12 back-in-stock | English policies on Arabic pages |
| **M9 Jeanzy** | an editorial fashion theme | Jeanzy's variants across the 34 types that cite it; new types `mega-menu`, `quick-view` and the `order-now` buy box (C40), `floating-notice`, `ambient-effect` (optional); video promo tiles in listings | G16 promotions (the New Year offer as the test case); per-language slugs (C30); editable system strings (C41); prepaid discount (G14); a 77-product, 966-variant scale test of listing, facets and import | Arabic pages without right-to-left layout, public stock counts, pre-ticked marketing opt-in, forced popups, autoplay that ignores reduced motion |

Slices follow the M1–M4 pattern, in this order:
1. activity and ERP gaps;
2. theme;
3. group variants;
4. page-section variants;
5. new types;
6. core variants;
7. bench;
8. acceptance.

## 11. Owner answers (25 Dec 2026)

Q1–Q7 were ADR-021's open questions; Q8–Q14 came from [SYSTEM-REVIEW.md](SYSTEM-REVIEW.md),
[ERP-GAPS.md](ERP-GAPS.md) and this plan. All are answered
([DECISIONS.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/allwirya-blocks/DECISIONS.md), "Editor" and "Round 4").

| # | Question | Answer | Affects |
|---|---|---|---|
| Q1 | Editing model inside a section | Structured slots (A); no free grid. Per section: hide on phone or computer, optional phone variant of the same type | M1-28, M1-29 |
| Q2 | Visitor account method | A WhatsApp code; email optional; no passwords | M4-04 |
| Q3 | Per-record «يظهر في الموقع» flag instead of the lists and the 200 cap | Yes | M2-01 |
| Q4 | Clean addresses; custom domains | Clean addresses now; custom domains after M5 | M1-09 |
| Q5 | Proof for manual payments | An optional reference number; screenshots off by default | M2-10 |
| Q6 | When to wipe every site's pages | Only after the new kit (M1-36) builds sites from data | M1-38 |
| Q7 | Theme names | «ميزان الأساسي», «تقني داكن», «يافطة»; later themes named in M7–M9 | M1-11 |
| Q8 | Production host | Stay on homie; automatic failover promotion off; a rented VM before M5 | M0-07, M5 |
| Q9 | Repository visibility | Stays public | R24 |
| Q10 | Product variants | Child products under a parent | M2-17 |
| Q11 | What the acceptance agent gets | The browser UI, allwirya.live to look at, its images, a catalogue spreadsheet | M5 |
| Q12 | Template example content | Off the live site until the owner edits or confirms it | M6-02 |
| Q13 | Activities at sign-up | Only finished ("offered") ones | E1-08 |
| Q14 | Stage 2 (pixel-identical) | After Dentop (M7), only on pages the owner names | after M7 |

Also decided with the mockup: a theme switch changes colours, fonts and motion only; a new shop's
product page starts with «أضف للسلة» and a sticky buy bar on phones (M2-07a); new shops take their
theme's motion; «اقترح ترجمة» suggestions are applied only when the owner accepts them (M1-44); search
engines are off until the owner turns them on (M0-01, M1-35).
