# System review: mistakes, risks and improvements

Written 2026-12-24 at master `574b511d`; line references re-checked against `d4422aeb` on 2026-12-25.
Companion to [ADR-021](../decisions/ADR-021-section-types-themes-and-one-editor.md). It covers all of Mizan, with the public
site platform in more depth because ADR-021 rebuilds it.

- **Security findings** (R2, R4–R7, R12, R17–R19) are listed here by id and area only. Their evidence
  and fixes stay in the [private copy](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/blocks-design/SYSTEM-REVIEW.md) until each fix ships, because this repository is public.
- **Method:** reading code, `grep`, counts and small scripts over a read-only snapshot; the site renderer
  was also run locally on kit-built pages (no database). No test suite, build, browser or live host was
  used. Findings that depend on server state outside the repo are marked **(verify)**.
- **Paths:** relative to the repo root; `app/` = `system/core/backend/app/`, `site/` =
  `app/platform/site/`, `WAPI/` = `website/backend/website_api/routers/`, `FE/` =
  `system/erp/frontend/src/`.
- **Earlier report:** [allwirya-blocks/MIZAN-STUDIO.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/allwirya-blocks/MIZAN-STUDIO.md) (written at `36dc47b5`) still holds except for six
  items fixed since: the font CSP rule (#468), the check-list tick (#468), embeds failing publish (#469),
  the on-host `<img>` loophole (#469), missing meta descriptions (#470, #472), and the storefront nginx
  headers (#471). One line reference there is off by one (at `574b511d`, `Editor.tsx:89`, not 88).

## 1. Ranking

| # | Severity | Finding | Fix lands in |
|---|---|---|---|
| R1 | Critical | Uploaded files (including clinical images and consent signatures) have no off-machine copy | M0 |
| R2 | Critical | Security: migration runner (details held, see §2) | M0 |
| R3 | Critical (sites) | Every shop site tells search engines not to index it, and the owner cannot change that | M0 |
| R4 | High | Security: database bootstrap (details held, see §2) | M0 |
| R5 | High | Security: tenant isolation in the database (details held, see §2) | E1 |
| R6 | High | Security: admin sessions (details held, see §2) | E1 |
| R7 | High | Security: module permissions (details held, see §2) | E1 |
| R8 | High | Website orders store money as floats and get random 4-digit numbers that collide | E1 |
| R9 | High | Production runs on a 2 GB home server; automatic failover promotes into a cluster that serves nothing | M0 (promotion off), VM before M5 |
| R10 | High (sites) | Pages have no section identity, no schema version and no upgrade path; validation and rendering exist in Python and TypeScript | M1 |
| R11 | High (sites) | Two editors; the simple one falls back to the advanced one for sign-in, deep links, link fixes and every older workspace | M1 |
| R12 | Medium | Security: public rate limits (details held, see §2) | M0 |
| R13 | Medium (sites) | No caching, about 50–71 KB of inline CSS on every page, every kit page over ADR-020's own budget | M1 |
| R14 | Medium (sites) | Images are stored as uploaded and drawn without sizes or `srcset`; three font files are the same bytes | M1 |
| R15 | Medium (sites) | Site settings are live, not drafted; a second draft system works around it; revision history grows without bound | M1 |
| R16 | Medium | The health check passes with the database down | M0 |
| R17 | Medium | Security: keys and an operations endpoint (details held, see §2) | E1 |
| R18 | Medium | Security: webhook egress (details held, see §2) | E1 |
| R19 | Medium | Security: sensitive fields in exports (details held, see §2) | E1 |
| R20 | Medium | The activity-variant machinery cannot express pipelines or typed fields; three attribute systems | E1 |
| R21 | Medium | Sector checks and a hard-coded module list contradict "activities are data" | E1 |
| R22 | Medium | Tests that matter do not gate merges: browser flows, accessibility, escaping, the production migrator, budgets | M0, M1 |
| R23 | Medium (sites) | Accessibility gaps: skip link and `<main>` only in storefront mode; contrast checked only in the kit | M1 |
| R24 | Medium | The repository is public and carries operational topology | accepted by the owner |
| R25 | Medium | Documentation drift that agents follow as truth | M1, ongoing |
| R26 | Low | Dead code, stray files, process names in file names, oversized files | with the work that touches them |

## 2. Findings

### R1. Uploads have no off-machine copy (Critical)
- **Evidence:** uploads live in `/srv/data/mizan/uploads` and `/srv/data/mizan/private_uploads`
  (`deploy/server/compose.yaml:39-41`); `deploy/server/backup.sh:9` dumps only the database (`pg_dump`);
  `deploy/failover/README.md:49` says "Still on homie only: uploads (NFS) and mail";
  `docs/homie-maintenance.md:9-13` lists the Wirya uploads but not Mizan's.
- **Why it matters:** one disk failure loses every product photo, logo and private clinical file for good.
  ADR-021 makes photos more central (responsive variants, video).
- **Fix:** an encrypted nightly copy of both upload folders to object storage with object lock (as the
  database backups already do), and a restore drill. Store generated image widths (R14) so they can be
  rebuilt from originals.

### R2. Migration runner (Critical, security)
- **Held back.** The evidence and the fix stay in the private copy of this review
  ([mizan-design `blocks-design/SYSTEM-REVIEW.md`](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/blocks-design/SYSTEM-REVIEW.md), R2) until the fix ships
  (PLAN M0-02). Ask the team for access.

### R3. Every shop site says "do not index" (Critical for the site product)
- **Evidence:** `deploy/server/asgi.py:110-116` adds `X-Robots-Tag: noindex, nofollow` to every HTTP
  response and `:143-149` answers `/robots.txt` with the API's `Disallow: /`, both **before** routing by
  host (`:150-154`), and pattern hosts such as `{slug}-c.allmizan.live` are routed to the website app
  through the same function. The storefront nginx (`deploy/server/storefront-hosts.sh`, `location /`) does
  not hide the header. The page-level robots meta is correct; the header overrides it. No test covers
  robots per host. **(verify on a live shop host.)**
- **Why it matters:** no shop built on Mizan can appear in search, whatever the editor produces.
- **Owner decision (25 Dec 2026):** each site gets a «يظهر في جوجل» switch, off by default, offered in the
  publish checklist; trial sites stay hidden (ADR-021 D11).
- **Fix:** apply the header and the API robots unconditionally only to API and ERP hosts; on a shop host,
  follow the site's switch: off, `noindex` and `Disallow: /`; on, no header, a per-site `robots.txt` with
  `Allow` and a `Sitemap:` line, and a sitemap per site (none exists). Tests in `deploy/server/tests` and
  the website API for both states.

### R4. Database bootstrap (High, security)
- **Held back.** The evidence and the fix stay in the private copy of this review
  ([mizan-design `blocks-design/SYSTEM-REVIEW.md`](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/blocks-design/SYSTEM-REVIEW.md), R4) until the fix ships
  (PLAN M0-03). Ask the team for access.

### R5. Tenant isolation in the database (High, security)
- **Held back.** The evidence and the fix stay in the private copy of this review
  ([mizan-design `blocks-design/SYSTEM-REVIEW.md`](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/blocks-design/SYSTEM-REVIEW.md), R5) until the fix ships
  (PLAN E1-10). Ask the team for access.

### R6. Admin sessions (High, security)
- **Held back.** The evidence and the fix stay in the private copy of this review
  ([mizan-design `blocks-design/SYSTEM-REVIEW.md`](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/blocks-design/SYSTEM-REVIEW.md), R6) until the fix ships
  (PLAN E1-11, E1-12). Ask the team for access.

### R7. Module permissions (High, security)
- **Held back.** The evidence and the fix stay in the private copy of this review
  ([mizan-design `blocks-design/SYSTEM-REVIEW.md`](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/blocks-design/SYSTEM-REVIEW.md), R7) until the fix ships
  (PLAN E1-08, E1-09). Ask the team for access.

### R8. Website orders: float money and colliding numbers (High)
- **Evidence:** float columns (`app/activities/general/modules/storefront/models.py:75-79,108-114`); the
  checkout writes `float(...)` (`WAPI/public_cart.py:622-625`); `ORD-YYYYMM-<random 1000–9999>` with no
  unique constraint (`public_cart.py:607`, `models.py:52`), so about 112 orders in a month give an even
  chance of a duplicate. Platform billing also uses `Float` (`app/platform/billing/models.py:26`), against
  `docs/MODULE_STANDARD.md:40`.
- **Fix:** ERP-GAPS G2 (numeric, tenant-scoped, sequential per-workspace codes, a unique index, payment
  state); a test that fails on `Float` in any money-named column.

### R9. Fragile production host (High)
- **Evidence:** a 2 GB Core 2 Duo home server already swapping (`docs/homie-maintenance.md:28-35`) that
  also runs another product; container limits add up to about 1.8 GB while both release slots run
  (`deploy/server/compose.yaml:48,54,81,130,145`); the failover promotes a standby into a k3s cluster whose
  API and tunnel were at 0 replicas with stale images (`deploy/k3s/README.md:22-34`). **(verify** whether
  the watchdog is enabled.)
- **Why it matters for ADR-021:** shop sites add public traffic, image processing at upload and a
  benchmark that compares against allwirya.live on a CDN.
- **Owner decision (25 Dec 2026):** production stays on homie for now; automatic failover promotion is
  turned off; a rented VM comes before the M5 acceptance run.
- **Fix:** turn automatic promotion off now (PLAN M0-07); a VM with at least 4 GB before M5; add the
  cluster to releases or delete it.

### R10. The page data cannot evolve (High, sites)
- **Evidence:** a page is one tree of anonymous rows (`app/framework/manifest.py:657-893`); 35 block types
  declare `"version": 1` and nothing reads it (the only `get("version")` reads are for the storefront
  opt-in, `site/render.py:2532`, `site/service.py:477`); the manifest refuses extra node keys
  (`manifest.py:1297`), so a section id or kind cannot be stored; the Simple Studio guesses sections from
  their shape (`FE/platform/site/simple/edit/editModel.ts:38,48`); the validator exists three times
  (`manifest.py`, its byte copy `sdk/python/mizan_sdk/manifest.py`, `FE/platform/site/studio/nativeTree.ts`)
  and the renderer twice (`site/render.py` and `FE/platform/site/studio/treerender.tsx`, 911 lines, still
  used by Simple's wizard at `simple/Wizard.tsx:68`); the tree is re-validated on every public request
  (`WAPI/public_pages.py:941`); eight Python/TypeScript pairs are kept in step by hand or by parity tests.
- **Fix:** ADR-021 D2–D5: schema-2 documents with section ids, types, type versions and variants; one
  registry with JSON Schema; chained migrations run at release; validation at save and publish only; the
  TypeScript renderer and validator deleted.

### R11. Two editors (High, sites)
- **Evidence:** the advanced Studio is forced by `?mode=advanced`, any `?page=` link (the ERP Website tab
  sends every page row there, `FE/activities/general/modules/website/WebsitePage.tsx:48-53,118`), a
  signed-out owner (the only sign-in form is `FE/platform/site/studio/PreviewSession.tsx:73-94`), and every
  workspace created before 23 Dec 2026 without the opt-in (`FE/platform/site/simple/studioMode.ts:9-22`,
  `site/simple_flag.py`). The Simple Studio's publish checklist sends dead links, off-site addresses (a
  "must" item) and invalid stored products to the advanced Studio (`site/simple/publish.py:374-375`,
  `:386`, `:492`, `:514`), so a site with an off-site link cannot be published from the simple editor.
- **Fix:** ADR-021 D18 and [PLAN.md](PLAN.md) M1: move sign-in, page management, the link picker, history, theme
  and the groups into the one editor, then delete the advanced Studio (41 files, 352 KB). Of the 25
  `studio/` files the Simple Studio also imports, those still needed after schema 1 goes move to a
  shared folder; the TypeScript renderer and validator are deleted. The full map is [PLAN.md](PLAN.md) §4.7.

### R12. Public rate limits (Medium, security)
- **Held back.** The evidence and the fix stay in the private copy of this review
  ([mizan-design `blocks-design/SYSTEM-REVIEW.md`](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/blocks-design/SYSTEM-REVIEW.md), R12) until the fix ships
  (PLAN M0-04). Ask the team for access.

### R13. No caching and inline CSS (Medium, sites)
- **Evidence:** every public response is `Cache-Control: private, no-store` (`WAPI/public_pages.py:57`)
  with no ETag; measured locally, kit pages are 60.7–84.2 KB of HTML (home 84,237 B, 16.4 KB gzipped) of
  which about 50–71 KB is inline CSS (`_BASE_CSS` alone 30,946 B, `site/render.py:1764`), so every page
  is over ADR-020's 60,000 B budget while the budget test measures one band page
  (`system/core/backend/tests/test_storefront_chrome.py:255-259`). Rendering itself takes 1.7–3.2 ms.
- **Fix:** ADR-021 D10 and D16: hashed external CSS and JS with a one-year cache; HTML with an ETag and a
  short shared cache keyed by the published version (visitor-specific badges filled by the runtime); the
  benchmark harness instead of byte caps.

### R14. Images and fonts (Medium, sites)
- **Evidence:** no `srcset` anywhere; `site/render.py:769`, `:788`, `:1545-1546` emit images without
  `width`/`height` (layout shift); uploads stored as sent, up to 5 MB (`site/media.py:30-31`); media "in
  use" found with a `LIKE` scan over JSON (`site/media.py:131-146`); Cairo 600, 700 and 800 are
  byte-identical files under three URLs (`site/assets/fonts/`); no preload for the main face.
- **Fix:** widths in WebP and AVIF at upload with the intrinsic size stored; `srcset`, `sizes`, `width`,
  `height`, `fetchpriority` on the first large image; a media reference table written at save; one
  `@font-face` per file.

### R15. Live settings and unbounded history (Medium, sites)
- **Evidence:** `PUT /site/settings` writes theme, header and footer live (`site/service.py:1354-1386`)
  and the theme is copied into each activation (`:1213-1267`); the Simple Studio keeps its own
  `chrome_draft` with a base token and conflict detection (`site/simple/menu.py:1-10`,
  `site/simple/publish.py:501`); `MAX_REVISIONS = 50` is declared and never read
  (`site/service.py:36`).
- **Fix:** ADR-021 D7: one drafted site document published with the pages in one transaction; history
  restore of pages, templates, groups and the site document; a retention rule for revisions.

### R16. Health checks that never fail (Medium)
- **Evidence:** `/health` answers 200 with `{"status": "degraded"}` when the database is down
  (`app/factory.py:249-258`); the release gate curls it (`deploy/server/deploy.sh:121`); the container check
  uses a static `/healthz` (`deploy/server/asgi.py:140-142`).
- **Fix:** 503 when the database, the migration head or the app role is not ready.

### R17. Keys and an operations endpoint (Medium, security)
- **Held back.** The evidence and the fix stay in the private copy of this review
  ([mizan-design `blocks-design/SYSTEM-REVIEW.md`](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/blocks-design/SYSTEM-REVIEW.md), R17) until the fix ships
  (PLAN E1-13). Ask the team for access.

### R18. Webhook egress (Medium, security)
- **Held back.** The evidence and the fix stay in the private copy of this review
  ([mizan-design `blocks-design/SYSTEM-REVIEW.md`](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/blocks-design/SYSTEM-REVIEW.md), R18) until the fix ships
  (PLAN E1-14). Ask the team for access.

### R19. Sensitive fields in exports (Medium, security)
- **Held back.** The evidence and the fix stay in the private copy of this review
  ([mizan-design `blocks-design/SYSTEM-REVIEW.md`](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/blocks-design/SYSTEM-REVIEW.md), R19) until the fix ships
  (PLAN E1-04). Ask the team for access.

### R20. Activity variants cannot carry what the new activities need (Medium)
- **Evidence:** 161 `variant.json` files, 3 declare fields (13 fields); 161 `hooks.py`, 3 hold code; 4
  extension points are emitted, two of them by `sales` for `pos`; exactly one variant per module runs
  (`app/framework/hooks.py:43-58`); field types are `text|number|date|boolean|select` with numbers stored
  as float (`app/framework/fields.py:29,76-80`); no stage concept; product specs are a third attribute
  system (`v149`).
- **Fix:** ERP-GAPS G3 (stages declared by variants), G4 (one typed field system); delete the empty hook
  files the scaffold creates.

### R21. Sector checks (Medium)
- **Evidence:** a hard-coded per-sector list makes `hasModule()` true for modules not installed; 36 of its
  59 ids match no module (`system/erp/frontend/src/stores/modules.ts:125-147`); `tenant?.sector === "healthcare"` decides the
  command palette (`system/erp/frontend/src/components/shell-parts.tsx:170`); the site wizard branches on
  sector (`FE/platform/site/simple/wizardModel.ts:110-114`); retired presets with old ids remain in
  `app/framework/activation.py:33-321`.
- **Fix:** delete the list and presets, read `activity.json`; a lint against `sector ===` outside an
  allow-list. Needed before the three new activities ship.

### R22. Tests that do not gate (Medium)
- **Evidence:** end-to-end and browser flows run after merge and weekly, not as required checks
  (`.github/workflows/ci-full.yml`); the studio browser harness (`system/core/backend/tests/studio-harness/`)
  is not in CI; no accessibility automation; no escaping fuzz test over the 4,000 lines of f-string HTML;
  the production migrator is untested; CI lint runs 8 rules instead of the groups in `ruff.toml`
  (`.github/workflows/ci.yml:114`); Postgres 16 in CI, 18 in production.
- **Fix:** the ADR-021 test plan (registry fixtures, axe on every variant, runtime Playwright on phone and
  desktop, CSP checks, the benchmark) as required checks for site changes; an injection corpus over every
  text, link and alt field; the migrator job from R2; Postgres 18 in CI.

### R23. Accessibility (Medium, sites)
- **Evidence:** a skip link and `<main>` only in storefront mode (`site/render.py:2981-2987`); contrast is
  computed only in the Simple kit (`site/simple/kit.py:531-550`), not for owner theme colours; no automated
  checks; English pages fall back to Arabic copy while listed as `hreflang="en"` (`site/render.py:629-637`).
- **Fix:** ADR-021 D11 and D17 (one page skeleton, platform headings, contrast from token derivation, axe
  in CI, `lang` on fallback copy and no English alternate for a page without English).

### R24. Public repository with operational detail (Medium)
- **Evidence:** the repository is public and carries operational detail about the hosts and their
  maintenance (the list is in the private copy of this review); the README says both "public" (`:349`)
  and "Private" (`:449`).
- **Owner decision (25 Dec 2026):** the repository stays public as it is.
- **What remains:** keep secrets and new operational detail out of it, and make the README say one thing
  about visibility.

### R25. Documentation drift (Medium)
- **Evidence:** 47 references to `shared/backend|frontend` paths that no longer exist across 10 docs
  (the code is in `system/core/backend/`); `docs/SYSTEM_ARCHITECTURE.md` duplicates `SYSTEM.md` and has
  diverged; `SYSTEM.md:39,46` claims an automatic, immutable audit log that does not exist; ADR-020 D8
  names `scripts/gen_storefront_css.py`, which does not exist (the tool is
`app/platform/site/storefront_css.py`);
  `site/render.py:10` says the CSP "belongs to the future site service" although it is set in
  `WAPI/public_pages.py:69-75`; `TASKS.md` and the roadmap are six weeks stale.
- **Fix:** delete the duplicate, correct the audit claims, a CI check that backticked paths exist, and
  mark ADR-015, ADR-017 and ADR-020 parts superseded when ADR-021 is accepted (ADR-021 D20).

### R26. Code health (Low)
- About 6,000 lines of planned-module code still compile and ship; the suspended storefront router
  (822 lines) with float money and fake Fawry references.
- Stray root files: `addcart-ar.html`, `addcart-en.html`, `gen_addcart.py`, a Hugging Face `Dockerfile`.
- Process names in file names: `FE/platform/site/simple/round5Strings.ts`, `round6Strings.ts`,
  `phase3Strings.ts`, `round5Model.test.ts` (there is no `round5Model.ts`), `test_simple_round5.py`. Name
  files by subject.
- `site/render.py` is 2,994 lines / 210 KB, mostly minified CSS in strings; `FE/platform/site/studio/NativeChrome.tsx`
  has a 14,900-character line. Both go or split with ADR-021.
- The `html` block (`app/framework/manifest.py:890`) lets an owner store sanitised markup; the owner decided
  "no custom code blocks", so it goes with the schema-1 reset.
- Phone and tablet motion overrides are stored but dropped on live pages (`site/render.py:1668-1721`);
  replaced by ADR-021 D9.

## 3. What is good and must be kept

- **One stock choke point:** `apply_movement` with `Decimal` cost averaging and ordered row locks
  (`app/activities/general/modules/inventory/services/stock.py:166-217`).
- **The route security sweep** for the ERP API (`system/erp/backend/tests/test_route_security_sweep.py`).
- **Public site hygiene:** four layers of escaping (save-time URL checks, render-time `_safe_href`, `nh3`
  for rich text, a strict CSP), honeypots, body caps and an atomic cart claim (`WAPI/public_cart.py:520-531`).
  ADR-021 keeps every no-JavaScript path and its tests.
- **Release mechanics:** blue/green slots, a backup before every migration, SHA-tagged images, a required
  reviewer.
- **Draft, publish and snapshot machinery** for pages (`site/service.py:131-331`) and the Simple Studio's
  one-transaction publish; ADR-021 extends both to templates, groups and the site document.
- **Derived theme tokens with contrast guarantees** (`site/tokens.py`, ADR-020 D2), extended by ADR-021 D8.
