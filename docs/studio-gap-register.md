# Studio Gap Register (feat/studio-render-parity)

> **Status 2026-12-05.** The branch in this file's title (`feat/studio-render-parity`) is merged, so
> the title is historical; the register itself is still the acceptance checklist. Its last full pass
> predates the store-commerce slices (#207-#211), maintenance tracking (#212-#218) and the 2026-12-05
> confirmation that image storage is built and live in production (see G3 in
> `studio-allwirya-recreation-gaps.md`). Read Done/Open markers with that gap in mind.

Durable register of every capability gap discovered while rebuilding a real
site (Wirya) through the Studio UI only. Each gap is a missing Studio
capability, not a site-specific shortcut. Items move to **Done** only when the
capability is editable through the Studio UI, verified live, and covered by
tests. This file is the acceptance checklist; nothing here may be silently
dropped or marked done by narration alone.

Conventions: "per-device" means the responsive authoring model (switch
desktop/tablet/mobile in the editor, edit each view manually, unset values
inherit from desktop).

## User architecture decisions (2026-11-25, controlling)

These are the user's own decisions (WhatsApp, EET), recorded verbatim in
English. They control scope and module boundaries; where an earlier note in
this file conflicts, these win. The coordinator's 17:37 proposal list of
extra Website-managed areas (SEO, domains, cookie policies, notification
rules, etc.) was NOT approved by the user and is not scope; the user's
17:38 boundary below supersedes any part of it that mixed UI settings into
the ERP module.

1. **Data ownership (17:30).** Categories must be implemented from the
   Inventory module; all images, descriptions, and content are managed
   THERE. Studio controls presentation only. No static category pages with
   copied data, no duplicated catalog.
2. **Dynamic product page (17:32).** Product pages must NOT be authored one
   by one. One template is designed once in Studio and applies to every
   product; each product has an ID that determines its URL.
3. **Module rename + ownership (17:33).** The frontstore module is renamed
   **Website**. When enabled, its tab manages orders, published products,
   and all website-related attributes, instead of those living in
   Inventory.
4. **Pages in Website (17:36).** Pages are managed from the Website module
   too.
5. **Studio launch UX (17:37).** Choosing to edit a page from Website opens
   a NEW FULL BROWSER TAB with standalone Studio and that page loaded — not
   Studio embedded inside the ERP interface/frame.
6. **UI vs non-UI boundary (17:38, controlling).** ALL website UI/design
   work belongs in Studio; everything non-UI belongs in the ERP module.
   The ERP manages page records/publication, data, and behavior config;
   appearance (layout, header/footer, menus, notification surfaces, any
   visual editing) is Studio-only. No website visual-editing panels in the
   ERP.
7. **Cross-module website integration (17:41).** The Website module manages
   the data going TO and FROM the website for ANY other module, not only
   the catalog: e.g. Help Desk services can be hosted on the website, and
   Website manages that bidirectional flow. Each module stays the source of
   truth for its own data; Website owns its exposure and flow on the site.
8. **Standing constraints carried forward.** Discovering missing Studio
   features while rebuilding Wirya IS the objective; every gap becomes a
   reusable UI-editable feature, never Wirya-specific code. Site authoring
   goes through the Studio UI only (original Wirya source assets; no
   hand-authored HTML/CSS/SVG, no DB/API page seeding). Responsive
   authoring is per-device with desktop inheritance.

## Done this branch (verified live, tests green)

| Area | Capability | Commits |
|---|---|---|
| Header composition | Row align (start/center/end/between/around/evenly) + precise gap slider 0-64px via `--row-gap` | e04f228 |
| Header per-device | Tablet/mobile overrides for density, hide search, hide bar, with desktop inheritance; visitor media classes `mz-t-*` (769-1024px) / `mz-m-*` (<=768px); mobile hide-bar also drops bar links from the menu sheet | 90be7e2, 6ecefe2 |
| Base CSS | Responsive columns media block kept last in `_BASE_CSS` (test pin) | 7f7cd91 |
| Search (data) | Public page `?q=` filters repeat items by case-insensitive substring on rendered display text; blank keeps all | 7e06431 |
| Search (wiring) | Header search form targets a UI-editable `search_target` header setting; the GET form submits `q` to that page. Verified by real typing + submit in the browser: header on wirya-home -> products-cd-e2e?q=... -> filtered items | pre-existing + 7e06431 |
| Search (empty state) | Zero-match query renders a localized (en/ar) "no results for q" text node instead of pruning the section; query-less pages keep the old prune behavior | 8083e86 |
| Search (native E2E) | Real mouse click focus + typed text (Input.insertText) + native Enter key AND a genuine mouse click on the submit button both submit the header form and land filtered on the target page (q=شاشة → 1 item; q=عرض → 2 items). Replaces the requestSubmit harness | live 2026-11-25 |

## Open gaps

### Header / theme composition
1. **Per-device alignment, reorder, and gap.** `header.tablet` / `header.mobile`
   currently expose only `density`, `hide_search`, `hide_bar`. Row align,
   element order, and precise gap must also be settable per device.
2. **Arbitrary header sizing and colors.** Height, padding, background, text
   and accent colors beyond the fixed presets are not editable in the UI.
3. **Search scope is display-field-only.** `?q=` matches only the repeated
   heading/display field. Full searchable data scope (descriptions, SKUs,
   other typed fields) is not yet searchable; widening needs a consent and
   exposure review before more provider data is matchable.

### Catalog / navigation (user architecture constraint, 2026-11-25)
The Inventory module owns categories and all product data (names, images,
descriptions). Studio binds to that data and controls presentation only;
no static category pages with copied data, no duplicated catalog.

4. **Category destinations.** Menu/bar items need link destinations that
   resolve to category-filtered collection pages. Product->category linkage
   (Product.subcategory_id) is a new public projection not named by consent
   wording v0-v3 (they cover name, plus price/image under display consent).
   Resolved 2026-11-25: this is implementation design within the user's
   explicit 17:30 category request — extend the explicit UI publication
   consent accurately (v4, same reversible pattern as v1/v2), scoped to
   published records only. Not a user-facing question.
5. **Dynamic product-detail pages.** One Studio-authored template applies
   to every product; the product id selects the record from the URL. Item
   bindings today pin a fixed `item_key` per element; the extension is a
   "current item" binding mode resolved from the route. The consent gate
   (`read_scoped_item`) already refuses unconsented records, so URL-selected
   reads stay inside the projection. Resolved 2026-11-25: extend the consent
   wording accurately to cover URL-selected current-record retrieval
   (scoped published records only); route shape is routine architecture —
   choose a consistent existing convention and document it here. Category
   pages should follow the same template model once (4) lands.

### Locale
Locale switch is DONE and PROVEN LIVE end-to-end (8094ec2, proof
2026-11-25): bilingual page `bilingual-proof-e2e` authored entirely
through the Studio UI (New page form, Arabic heading typed in the
inspector, Arabic title via the per-language title editor, saved,
published, made public). Visitor: default render ar/rtl with Arabic title
+ heading and an "English" switch link; `?lang=en` renders ltr English
title + heading with an "العربية" switch link to the bare canonical;
hreflang alternates [ar, en] on both. `?lang=` validated against the
page's languages; hidden lang input keeps language across searches.

SCOPE OF THIS PROOF (standing distinction): the bilingual milestone is
page content + direction only. The site chrome (header/footer) keeps its
authoring language on both renders — the English render still shows the
Arabic header/footer. Whole-site chrome translation is NOT accepted as
done and is a separate open capability (chrome copy is currently
single-language per site).
Open: the editor chrome preview does not render the new switcher; chrome
per-language copy is not yet authorable (see above).

### Assets
6. **Original source-asset workflow.** Site authoring must use the original
   Wirya source assets through the UI (upload/media library), never
   hand-authored HTML/CSS/SVG or DB/API seeding. The hosted test host also
   refuses uploads (no blob storage) — that limitation must stay visible.

### Website module (user decisions 3-6 above)
13. **Rename frontstore -> Website** with its tab managing orders, published
    products, website-related attributes, and pages (non-UI records and
    behavior config only). Source-ground existing IDs/contracts/migrations
    before semantic changes; keep Inventory as the product/stock source of
    truth; no duplicated catalog.
14. **Studio launch from Website** opens a new full browser tab with
    standalone Studio and the selected page loaded; workspace/page context
    and auth must cross the launch safely. Not embedded in the ERP frame.

### Module capabilities (unimplemented module surface)
7. **Cookies consent.** Module capability must be real consent behavior, not
   decorative UI.
8. **Notifications UI blocks.** Real notification surface per the module
   semantics.
9. **Mobile app bottom panel.** Per `app-shell.tsx` source semantics.

### Verification / environment
10. **Desktop/LAN verification** is parked by user decision (workspace-scoped
    branding only).
11. **Screenshot capture hang** recurs intermittently in the CDP harness;
    unresolved flake, worked around with fresh-target captures.
12. **Combined pytest runs** of the whole backend test directory show
    cross-file isolation failures (9) unrelated to individual files; run
    affected files individually for signal.
13. **Import-path correctness (resolved 2026-11-25).** The venv
    (/tmp/mizan-venv) carries an editable install whose meta-path finder
    always resolved `app` to /tmp/mizan, a stale non-git snapshot, silently
    shadowing the working branch in every plain import. Fixed durably: the
    finder MAPPING now points at /tmp/mizan-push/system/core/backend/app.
    Verified loaded paths: app.framework.manifest and the inventory
    storefront modules resolve to /tmp/mizan-push/... files. All backend
    suites were re-run after the fix and pass against the intended code;
    any passing evidence from before the fix is superseded by that
    revalidation. Live uvicorn servers (system 8000, website 8001) run
    with cwd inside /tmp/mizan-push and pick up current code on restart.
14. **Website-backend public_pages tests** — RESOLVED 2026-11-25. Root cause
    was Phase 3 signature drift, not a pre-existing defect: the request mock
    lacked query_params and three _render_public test doubles predated the
    ?q/?lang/route-item kwargs. Mocks updated; the file is green (23 tests).
    Also fixed the same day: the connected-data approval dry-run and the
    visitor render path called resolve_tree/resolve_composition without the
    item resolver, so pages with element item bindings always failed approval
    ("Element binding source is unavailable"); both paths now pass
    item_resolver(db), pinned by a regression test in
    test_connected_data_access.py.

15. **Card repeat row limit** — RESOLVED 2026-11-25. A columns block holds
    1..6 columns, but the card repeat wrote limit 8 and expansion produced a
    single over-full row, so any category/collection with >6 items 503'd at
    render ("Expanded page is not a valid bounded native tree"). Expansion
    now splits clones into sibling rows of at most 6, cloned from the
    template's row with fresh derived identities. Regression:
    test_collection_card_repeats.py::test_more_than_six_cards_split_into_valid_rows.
16. **Approval dry-run does not exercise route-parameterized reads** —
    RESOLVED 2026-11-25. set_connected_data_access now re-resolves the
    published tree once per real currently-exposable record the URL route
    segment could name (probe read), after the ordinary no-route dry-run:
    _route_references finds v2 route item bindings and v2 category
    card-repeat plans, registry.route_probe samples real record identities
    through inventory's probe_route_items (active, consented under the
    recorded v4 policy) and probe_route_categories (publication allowlist),
    and the same branch selection the visitor runtime uses runs against a
    route_item-carrying public SourceContext. A probe SourceUnavailable
    refuses the approval 422 with the record-load reason. A source with
    nothing currently exposable is skipped by design: the visitor render is
    empty/hidden there and there is nothing to probe. No consent gate was
    loosened; the probe only makes approval stricter.
    COVERAGE BOUNDS (standing): the probe samples at most 24 records per
    route source in deterministic identity order. It is NOT an exhaustive
    validation of every exposable record; a record past the sample bound,
    or one that becomes exposable after approval, is first read at visitor
    request time. The visitor runtime stays fail-closed
    (SourceUnavailable/ProjectionInvalid/ValueError -> unavailable page) as
    the final gate for anything the probe did not cover. Regression:
    test_connected_data_access.py RouteProbeDryRunTests (4: probe reruns
    with record identity, probe failure refuses with reason, skip when
    nothing exposable, category probe reruns card resolution) and
    test_scoped_item_consent.py RouteProbeSamplerTests (5: sampler consent
    gates, deterministic identities, empty cases).

17. **Publish/enable concurrency test against a real database** — RESOLVED
    2026-11-25. tests/test_public_access_concurrency.py (the real-DB
    IsolatedAsyncioTestCase gated on MIZAN_CONCURRENCY_DB) was run against a
    real local Postgres for the first time: both interleavings pass
    (enable-public-first then bound publish refused 409; bound publish
    first then enable-public refused 409). The run exposed a stale mirrored
    site_activation DDL in the test setup (missing approved_sources, added
    with the consent work); the mirror now carries the column. Offline
    suite still skips the file cleanly without the env var.
18. **Style panel minors** — RESOLVED 2026-11-25 (already fixed before the
    register entry). The lavender literal rgb(145,131,158) is #91839e, the
    old .motion-note color; 8959d6e (2026-11-24) retokenized it and removed
    the "Workspace details" debug block (the three persistence-bar spans)
    from the editor chrome. Re-verified 2026-11-25: no #91839e /
    rgb(145,131,158) / lavender anywhere in system/erp/frontend/src, and no
    Workspace-details block in the DOM. Cosmetic note, not a gate: the
    motion panel keeps other purple literal colors off the token scale.
19. **Legacy /studio/ route disposition** — RESOLVED 2026-11-25 in
    feat/studio-render-parity by grounding the production deploy layout
    (deploy/studio-test): package.py copies studio-preview.html to
    /static/index.html — the server-backed Studio (PreviewSession) IS the
    deployment root entry — while deploy.sh:53 builds the older Northline
    prototype (main.tsx, studio.html) into /studio/. The prototype marks
    backend pages read-only (no save/publish) unless an explicit ?page=
    link opens it, and even then keeps browser-copy-only editing. The ERP
    launcher therefore targets /studio-preview.html (same-origin, session
    cookie carries the sign-in); /studio/* stays served untouched for
    prior-route compatibility but nothing launches it. Verified live on
    the same-origin harness: ERP login -> /website -> launcher click ->
    /studio-preview.html loads the full Studio home with the workspace's
    real pages and no second login.

20. **Per-language repeat binding silent-empty** — RESOLVED 2026-11-25.
    Repeat plans are per content language (repeat.content[lang]); a page
    whose title keys derive only 'en' renders for visitors in 'en', so a
    repeat bound under 'ar' alone rendered NOTHING with no signal
    anywhere (live finding on services-hd-e2e). Both repeat inspectors
    (NativeRepeatControls, NativeCardRepeatControls) now show an explicit
    status hint in both directions: bound side says the collection is
    bound for this language only and the other language's render shows no
    repeated items; unbound side says the collection is bound for the
    other language only and to choose the same collection here. Chrome
    strings registered in uiStrings (en map, Arabic keys). Regression:
    nativeRepeatLangHint.render.test.tsx (5 tests, both components, both
    directions, quiet when both bound). Live-verified in the editor on
    the services-hd-e2e draft: removing the en plan raised the hint,
    rebinding cleared it; published tree untouched (no republish).

21. **A card repeat rendered one card per row** — RESOLVED 2026-12-10. The
    product-card template is a row holding a single column, so the row declared
    `columns: 1`. Expansion replaced that one template column with every item
    and the declaration was read literally: seven products published as seven
    full-width rows, each with a page-wide image, instead of a shop grid (live
    finding on the Arabic parts page of the allwirya test tenant). A row of
    product cards is now a grid: `manifest.page_card_grid_columns` (mirrored in
    `nativeCards.ts` `cardGridColumns`) returns the author's own 2..6 when one
    is declared, and otherwise three tracks - collapsing through the
    stylesheet's existing breakpoints - never the template's one-column shape.
    Both projections use it (`collection_projection.expand_card_collection`,
    `card_projection.project_cards`), split rows carry the grid count they were
    laid out on, and the client copy verification accepts exactly that one
    derived key and nothing else in the row's settings. A single item keeps its
    full-width row, and an author who wants one stacked column sets `stack`.
    Regression: test_collection_projection.py::CardGridLayoutTests (4),
    test_collection_card_repeats.py::test_more_than_six_cards_split_into_valid_rows,
    nativeCardRepeats.test.ts (split-row grid count).

22. **A product card read title, price, image** — RESOLVED 2026-12-10. The card
    template led with the heading and its price text and put the picture last, so
    a parts page sold with words first and a photograph underneath. The picture is
    what sells a part: the `product_card` preset now lays out image, then name,
    then price, and the previous order stays available as its own preset
    (`product_card_text`, "Product-card template (text first)"). Fills follow a
    child's kind, never its position, so an image-first template binds the same
    name/price/media slots; that is now pinned by
    test_collection_card_repeats.py::test_an_image_first_template_fills_each_slot_by_kind
    and nativePresets.test.ts. A page authored before this keeps its own order.
    Same closeout: the picture now sits in a square frame. A row of cards whose
    photos have different shapes read ragged - the name and price of each card
    started at a different height - so the image block gained one bounded setting,
    `frame` (`none` | `square`), which draws a square tile and contains the picture
    inside it (`object-fit:contain`). It is a preset default, not a per-page tweak:
    both product-card presets set it, so a new card arrives aligned, and any image
    on any page can use the same box. Pinned by test_site_image_frame.py and the
    frame cases in treerender.test.ts / nativePresets.test.ts.

23. **A click inside an expanded card selected nothing** — RESOLVED 2026-12-10. In the
    canvas, clicking a product's name, price or picture inside a repeated card did
    nothing: the breadcrumb stayed on «Page» and no item panel opened, while the same
    click on any node outside the repeat selected normally. The canvas resolves a
    click by mapping the rendered element's id back to an authored node
    (`nativeProjectionMap`), and that map covered the card repeat (schema v1) but not
    the category repeat (schema v2) the parts page uses: the copies themselves were
    mapped and their children were not, so the click landed on an id the tree never
    had and the handler returned before selecting anything. Both card schemas now map
    through the same branch, matching each copy child to the template child by kind,
    so a record without a price still maps its name and picture. Selecting the same
    node from the layers panel always worked; this was the canvas path only. Pinned
    by nativeCardRepeats.test.ts::maps a category repeat the same way.

24. **A click inside an expanded card still selected nothing when the row was split** —
    RESOLVED 2026-12-10. #23 shipped and the test tenant ran it; clicking a product name
    in the live canvas still left the breadcrumb on «Page» and opened no item panel. The
    map covered the category repeat by then, so the miss was elsewhere: the parts page's
    row holds more cards than fit on one line, and the server splits that row into
    sibling rows with ids of their own, one row per line, each holding copies of the same
    template column. `nativeProjectionMap` advanced the resolved cursor by one row per
    authored child, so the second and later split rows were never visited and
    `map[card.id]` came back undefined for every card after the first line - which is
    exactly the shape a click inside those cards lands on. A row whose child carries a
    card or category repeat now consumes resolved rows until the next authored sibling
    appears and maps each of them back to the authored row. Pinned by
    nativeCardRepeats.test.ts::maps a category repeat the server split into sibling rows.

25. **An untranslated block printed an empty element, not nothing** — RESOLVED 2026-12-10.
    The Arabic home of the allwirya-rebuild-test tenant rendered 9 of its 15 rows as blank
    bands: the copy was written in English only, `_content` correctly dropped the other
    language (8595bf1f), and the element still rendered with its padding, gap and
    background. Only `button` and `image`/`video_embed` returned nothing of their own
    accord; `heading`, `text` and `icon_list` printed empty markup, and every container
    (section, columns, card, the `.mz-node` wrapper) always rendered. Now a block whose
    author copy is not written in the page's language hides, and a container whose
    children all hid hides with them, so a partly translated page reads as a shorter page.
    Kinds that carry no author copy keep rendering: an icon, a spacer, a divider, an image
    with a `src` or a registered art token, and a card holding only children. A container
    with no children at all still renders, so an empty block the author just dropped in
    stays visible in the Studio. Pinned by tests/test_site_empty_block_hides.py (22 tests,
    both languages, containers, and the page-level render).

26. **The blocks' own labels printed English on an Arabic page** — PARTLY RESOLVED 2026-12-10.
    A form's field labels, a cart's Total and Quantity, an address book's Save and Default,
    the checkout's Place order and its confirmation are the site's furniture: they have no
    content variant in the tree, so the renderer printed its English default whatever the
    page language. On a bilingual storefront that is a customer reading "Save address" and
    "Remove" in English in the middle of an Arabic page. Each of the 46 labels now carries a
    default per language (`_DEFAULT_LABELS` in `render.py`), and the Arabic is the Arabic the
    product already ships elsewhere, named beside each entry: `service_request`'s copy,
    `maintenance_track`'s labels, `translations.ts`, the printing routes, and the older
    storefront page (`PublicStorefrontPage.tsx`). The author's own copy still wins in both
    languages, and the English render is byte-for-byte what it was.
    - 2026-12-22 (rebuild proof, defect 6): the services catalogue's `starting_price_label`
      now reads «يبدأ من» (the Help Desk services screen, `HelpdeskPage.tsx`) and its
      `empty_message` «لا توجد خدمات متاحة حاليًا.» (`service_request`'s empty message), and
      the starting price itself is written the page's way («50 ج.م», `money_display`). The
      form keeps the Arabic defaults it already shipped in #390/#392.
    - Still open, 14 labels with no Arabic source in the product. They stay English on
      purpose rather than being invented, and need copy from the owner: account
      `signed_in_message`, `error_text`, `send_label`; address book `label_label`,
      `signin_text`, `full_text`, `error_text`, `default_label`, `empty_text`; orders
      `signin_text`, `empty_text`; wishlist toggle `label`; wishlist `signin_text`,
      `empty_text`. These are mostly the empty states and the sign-in prompts, so an Arabic
      visitor still meets English there. `tests/test_site_block_labels.py` pins the list so
      it cannot drift silently.

27. **A category card's price is typed, not read** — OPEN, deferred 2026-12-10. The Arabic
    home page's category cards carry "From EGP 37,495" as a text node and "Browse category"
    as a button label, both authored per language. That is the authoring model working as
    designed - the renderer has no "From" or "Browse category" string at all - but it means
    the price on the card is a copy of a catalogue number, and it goes stale the moment the
    product's price changes. There is no block that binds a category card to catalogue data
    the way a product card binds to a product, so the fix is a new block (a category card
    that reads the category's own cheapest price and link label), not a string. Deferred by
    the coordinator; nothing started.

28. **An interactive block's own title vanished on the other language** — RESOLVED
    2026-12-22 (rebuild proof, defect 6). The services catalogue's "Our services", the request
    form's "Request a service", the cart's "Shopping cart" are the block's `title` (and the
    request form's `intro`): author copy, which the Studio presets seed in English only. The
    renderer read the page language strictly, so the Arabic page dropped the title and left a
    headless block whose labels read Arabic. The title now falls back to the language the block
    does have, the requested one first, the same rule a card section's plan follows since #395,
    and a fallback line carries its own `lang`. Nothing is translated or invented; a standalone
    heading or text block still hides per entry 25. Pinned by
    `tests/test_arabic_storefront_pages.py`.
    - At the source: the function presets (services, request, cart, checkout, repair tracking,
      account, addresses, orders, saved items, contact form) now write every line in both
      languages, so a newly inserted block is bilingual and the fallback only serves pages saved
      before. Pages already saved are not rewritten. The decorative presets (hero, story, FAQ,
      pricing, ...) still seed English placeholder copy only. Pinned by
      `nativePresetsBilingual.test.tsx`.
    - 2026-12-22, after the deploy: pages saved before that still showed the preset's own
      English title under an Arabic page heading ("Checkout" under «إتمام الطلب»). A fallback
      that is exactly the preset's untouched line now renders the preset's line in the page
      language (`_PRESET_COPY` in `render.py`, kept in sync with `nativePresets.ts` by
      `tests/test_preset_default_titles.py`). Text the owner wrote still falls back as before.

Reconciled from the same closeout (no gap item needed): the reviewer left
the Home "كل الصفحات ←" / library link click paths inconclusive. Verified
in source 2026-11-25: "كل الصفحات ←" is a search-reset button rendered only
while a query is active (PreviewSession.tsx, clears the filter — correct by
design); "المكتبة الكاملة" appears only in the concept mockups, not in the
implementation (the implemented entry is "اتفرّج على القوالب", an in-page
scroll to the templates section). Home search reset and Library minis
passed the reviewer's final boundary.

## Execution order for the remaining scope (2026-11-25)

Dependency-ordered. Each phase lists what is verified vs pending; nothing
moves to Done without the evidence named in this file.

**Phase 1 — verification hardening (no user-visible scope).** DONE
2026-11-25 (45a119b, 6490db9). Native Enter AND genuine mouse-click
search-submit E2E both proven live on the visitor site (fresh screenshots
reported); vite.preview.config.ts committed.

**Phase 2 — consent/publication foundation (blocks the catalog work).** DONE
2026-11-25 (a5ad2a0 + 46c0f9a). Consent schema v4 extends the explicit UI
publication consent (same reversible pattern as v1-v3) to cover
product->category linkage, URL-selected current-record retrieval and an
optional description display field, scoped to published records only.
Grounded in the user's 17:30/17:32 requests. Wording, gate tests,
revocation tests and docs/studio-consent-scope-v4.md shipped.
Verification boundaries (exact commands):
- Backend: pytest per test FILE (system/core/backend/tests): writer 5,
  scoped-item 14, revocation 5, consent-v4 12 green; runtime/bindings/
  repeats/card_repeats/typed_fields/projection/scalar_gate/core_site/
  card_provider/card_runtime/multi_card all green individually.
- Frontend: single `npx vitest run` in system/erp/frontend = 51 files,
  293 tests: 291 passed, 1 skipped, 1 failed. The one failure is
  treerender.test.ts "wraps the page in one mz-section", verified
  pre-existing at clean HEAD via git stash (not from v4 work). tsc
  --noEmit clean (separate command).
ACCEPTANCE DEBT (open, NOT exempted): the 9 whole-directory pytest
cross-file isolation failures and the treerender failure must be actually
diagnosed and resolved (or individually re-verified as fixed) before any
final overall acceptance claim; "pre-existing" is a temporary label, not
an exemption.

**Phase 3 — dynamic product template + category destinations.** IN
PROGRESS 2026-11-25. Route shapes (documented per plan):
- Product detail: `/site/{slug}/{page_path}/p/{product_uuid}` — the page
  at page_path is the single Studio-authored product template; the third
  segment pair selects the record. The existing (host, slug, page_path)
  activation row governs, so the template's per-page publish approval
  covers its detail URLs (the v4 consent wording names this behavior).
- Category: `/site/{slug}/{page_path}/c/{category_uuid}` — same model;
  the page is the category template with a route-filtered product list.
Binding/envelope design:
- `mizan.page-bindings.experimental.v2`: route mode ("current item").
  Same language-map envelope as v1 but the per-field reference is
  {mode:"route", module, source, field, on_missing} — no pinned item_key.
  Resolves against SourceContext.route_item; absent (previews, plain page
  URL) resolves None and the element follows on_missing. Route-selected
  reads require a recorded v4 consent for EVERY audience (v0-v3 wording
  never named URL-selected retrieval).
- `mizan.page-repeat.experimental.v2`: category card-repeat. Same column
  card template as v1 plus plan key category:"route"; expands through the
  new inventory collection source category_products backed by
  read_category_products (v4-recorded consent for every audience,
  category must be in the publication allowlist).
- text elements gain the description item-binding field (v4 consent
  field, 2000-char bound, fail-closed).
- Missing/invalid route record UX (2026-11-25, RESOLVED): a route URL
  whose selected record does not resolve (nonexistent, unconsented,
  revoked, unpublished — one generic answer, never which) on a page
  that actually reads that route segment returns a styled 404 visitor
  notice ("This item is not available" / "هذا العنصر غير متاح", page
  language, same security headers) instead of a page with silent holes.
  Gate: new RouteRecordUnavailable raised by _render_public after a
  route_availability check that goes through the same consent-checked
  readers as the render (cards.read_route_item /
  cards.route_category_available); an allowlisted-but-empty category is
  available (empty list is a legitimate render, not a missing record).
  Pages without matching route references are unaffected; signed-in
  previews keep the hide semantics while designing. Unknown pages/hosts
  keep the existing generic JSON 404.
Depends on Phase 2 (done).

CARD LAYOUT/TYPOGRAPHY PROOF 2026-11-25 (sandbox, UI-authored only): the
category template column was re-authored through the Studio inspector
(card background, padding m, rounded; heading size s + balance wrap +
level 3; row gap m, 4 tracks) — no code or SQL authoring. Visitor
screenshots at 1440/834/390 px show a readable card grid (4-up desktop,
2-up tablet, 1-up mobile via the renderer's narrow-viewport collapse).
Two Studio UX gaps this surfaced were fixed as capabilities, not worked
around: disabled managed connected-data activations had no re-enable
path in the publish dialog (fresh-approval button now renders), and a
chosen device setting could never be unset (inherit option now clears
the override). Renderer semantics note: the column shadow setting
targets the node's first child (mz-shadow-* > :first-child), which
double-frames a column that also sets background/padding — unsetting
the shadow is the current authoring answer; whether shadow should apply
to the column itself is an open renderer-semantics question, not
silently changed here.

LIVE VISITOR-PAIR EVIDENCE 2026-11-25 (sandbox, same-origin harness):
product detail template page `product-e2e` authored entirely through the
Studio UI (New page -> heading bound via "Product from the page link"
route mode -> saved -> published as version 2 -> connected-data approval
"I approve, make this data public" with approved_sources
[inventory.products]). The approval ran the new route probe (item 16)
against the real consented product set without false refusal. Visitor,
anonymous origin: /site/studio/product-e2e/p/<consented product uuid>
renders the product's real name as the page heading;
/p/00000000-0000-0000-0000-000000000000 and the plain /product-e2e URL
render the page with the element hidden (fail-closed). Screenshots:
visitor-route-product.png (name rendered), visitor-route-unknown.png
(hidden).

Category template, same harness 2026-11-25: page `category-e2e` authored
through the Studio UI (column card-repeat bound via "Category products
from the page link"), saved, published as version 2 (publishing first
refused while the page was public in synthetic scope; disabled, then
published), connected-data approval with approved_sources
[inventory.category_products] (approval ran the category probe live
against the allowlisted categories). Visitor, anonymous origin:
/site/studio/category-e2e/c/<allowlisted category uuid> renders 8
product-name cards from the URL-selected category (limit 8, exercising
the >6-row split from item 15 on a 9-product category);
/c/<zero uuid> and the plain URL render the page with no cards
(fail-closed). Screenshots: visitor-route-category.png,
visitor-route-category-unknown.png. Evidence boundary: the template
column holds a heading only, so cards render names only; price/image
slots are a template design choice, not exercised by this page. Both
route kinds (p/c) now have live visitor-pair evidence on the sandbox
harness; hosted-deployment evidence remains owed with the clean
production bundle.

**Phase 4 — Website module (ERP side, user decisions 3-7).** IN PROGRESS.
Rename frontstore -> Website; its tab manages orders, published products,
website attributes, and pages (non-UI records/behavior config only);
page edit opens standalone Studio in a NEW full browser tab with safe
auth/context handoff; cross-module bidirectional site data flow (e.g.
Help Desk) follows the same provider/consent pattern, each module keeping
its own data and logic.

DONE 2026-11-25 (first slice): ERP route /website (Guard site.manage) with
the pages list (status, slug, archived filtered) and the same reviewed
module/consent settings components the Studio Data panel mounts (no
duplicated catalog; Inventory stays source of truth); every design edit
opens the standalone Studio in a NEW full tab via
window.open('/studio-preview.html?page=<id>', '_blank', 'noopener,noreferrer')
(the deployment's root-entry bundle; /studio/ is the older read-only
prototype, see item 19) — the session cookie carries
the sign-in, the page id rides in the query string, never a token. App
launcher entry renamed storefront -> الموقع/Website (id "site", the
platform module that owns the site API), fixing the previously dead
/storefront link. vitest: WebsitePage 6/6; full frontend suite unchanged
(303 passed, 1 skipped, 1 pre-existing treerender fail).
PENDING: orders surface ownership disambiguation (which orders belong
here vs the legacy commerce storefront module is unresolved — its old
backend stays untouched, and its page, which nothing opened, is gone; the Website tab's orders
surface shipped with real status transitions on fixture data);
cross-module richer surfaces beyond Help Desk names-only (each needs its
own new consent wording).
DONE SINCE: cross-module Help Desk provider/consent surface (8465858,
names-only v0 schema, live visitor + revocation + archived-while-selected
proofs); live ERP E2E of the new tab on the same-origin harness (login ->
/website -> Studio launcher -> pages, orders, published products,
helpdesk card); legacy /studio/ route disposition (item 19).

**Phase 5 — remaining Studio surface gaps.**
Per-device alignment/reorder/gap; arbitrary header sizing/colors; module
capability surfaces (cookies consent, notifications UI blocks, mobile
bottom panel — appearance in Studio, behavior config in the owning ERP
module); original source-asset workflow through the UI media library.

**Phase 6 — Wirya rebuild acceptance.**
Rebuild the full allwirya.live through the Studio UI only, using the
above capabilities; the remaining gap discoveries feed back into this
register.

Blocking user decisions: none. The coordinator's 17:37 proposal list
(SEO, domains, cookie policy settings, notification rules) is NOT
approved scope and waits for the user's explicit yes.

## Standing debt (unnumbered, survives the numbered closeout)

All 20 numbered items above are RESOLVED. That closeout says nothing about
the following unnumbered debts, which stay open until each is individually
re-verified as fixed:

- Whole-directory pytest cross-file isolation failures and the
  treerender.test.ts failure (Phase 2 ACCEPTANCE DEBT above; "pre-existing"
  is a temporary label, not an exemption).
- Full `tsc --noEmit` and the full ERP production vite build OOM on the dev
  box. A clean ERP production bundle is owed before any hosted publish; the
  studio-only preview bundle builds fine and proves nothing about the ERP
  bundle.
- English-literal and invalid-UX residue in editor chrome (e.g. the motion
  panel's purple literals off the token scale, item 18 note): cosmetic,
  tracked here so it is not lost under the numbered closeout.
- SDK surface and the Wirya rebuild acceptance (Phases 5-6 below): the
  success criterion is a normal user cloning the full functional
  allwirya.live in Studio without code; nothing in the numbered closeout
  claims any part of that.

## Out of scope by user ruling
- Salon adapter: stays an honestly labeled placeholder. No salon adapter.
- Hosted test deploy (mizan-studio-feature-test.vercel.app): link sharing
  deferred by user until asked. Deploy is 2+ commits behind HEAD; re-verify
  before any share.

## 2026-11-25 (late) — SPLIT-ROW GAP PROOF + page layout settings capability

- GAP CLOSED: split card-collection rows touched across chunk boundaries. Cause: expansion chunked at a fixed 6 regardless of the authored column count, and stacked row blocks had no vertical gap token.
- Capability added (renderer): section gap setting now emits `mz-section mz-gap-<token>` with per-token vertical gap CSS (render.py + treerender.tsx parity).
- Capability added (Studio): root section (page) is selectable in the inspector so page layout settings (gap/padding/max-width/background) are UI-authorable. Guarded against root removal.
- Capability fixed (projection): expansion chunk size honors the row's declared desktop columns (1..6, fallback 6) — 4-up authored rows split 4+4, not 6+2.
- Proof: category-e2e restyled live (gap=m via Studio UI, republished with fresh approval), desktop/tablet/mobile screenshots show consistent gaps; served HTML carries `mz-section mz-gap-m` and two `mz-columns-4`.
- Debt preserved: bidi unit separation in mixed-script product titles (TB 1 / 16GB visual reorder) is a content/typography issue, not layout.

## 2026-11-25 (late) — HELP DESK v1 RICHER-FIELDS CONSENT (implemented)

- Capability added: Help Desk website services consent v1 (design docs/helpdesk-consent-scope-v1.md): explicit show_description and show_starting_price booleans, exact-key validation, StrictBool writer guard, consent_version anti-stale-client guard (409), v0 rows read names-only forever, revocation narrows fail-closed.
- Framework constraint found: collection contracts cap plain_text at 200 chars, so the description bound is 200 (not 2000 as first drafted); longer descriptions belong to a future detail surface with its own wording.
- Provider rows always carry the exact contract keys; unconsented fields read as None, richer columns are never SELECTed under older/unchecked consent.
- Proof: 24 helpdesk tests + v4/repeats/bindings/public-access regressions green; UI render test pins the bilingual v1 wording and payload; live sandbox save stamped v1 (both fields) and was restored to the exact prior v0 value afterward.
- Note: ERP backend for the sandbox preview lives on port 8000 (system/erp/backend); the website API on 8001 does not serve module-settings routes.

## 2026-11-25 (late) — HELP DESK v1 REAL-CLICK SAVE PROOF + copy fix

- Real user flow verified: fresh Studio session, Data panel, check both field boxes, real save-button click, v1 confirm dialog (text captured), success notice, PUT 200 in the API log, stored row stamped v1 with both flags; restored to the exact prior v0 value afterward.
- Earlier "component 422" root-caused: the sandbox ERP backend (port 8000) was running pre-v1 code whose PublicationIn forbids the new keys (422); after that failure the component cleared its edit token, disabling the save button, so later clicks were no-ops reading a stale alert. No product bug.
- Copy fix: the load notice under a stored richer-fields consent no longer claims names-only; it names the checked fields.
- UX: connect (module data) panel widened for settings forms.

## 2026-11-25 (late) — HELP DESK v1 VISITOR POSITIVE + REVOKE PROOF

- Positive: drag-proof-scratch authored entirely via Studio UI (inspector structure control added a heading to the scratch column; card-repeat bound to helpdesk/services; published through the guarded flow with fresh per-source approval for helpdesk.services). Under v1 consent with show_description, the visitor page rendered name + description; the inactive second offering stayed hidden.
- Revoke: show_description unchecked via the settings UI save (v1 wording re-acknowledged); the visitor page dropped the description and kept the name — fail-closed field narrowing without touching the page.
- Consent restored to the exact prior v0 value after proof.
- Capability debt registered: repeated cards map only heading + ONE text slot, so starting_price has no card surface yet; individual element binding (NativeItemControls) is inventory-products-only. Both needed before richer service fields have full surfaces; page publication consent unchanged and guarded throughout.
- Chrome note: a JS confirm dialog blocks the renderer; CDP sessions without Page.enable never see dialog events and hang the tab — recovery is tab close + fresh target.

## 2026-12-05 — SELF-HOSTED WEBSITE FONTS + OPTIONAL HEADING FAMILY

- Site settings `typography` now carries `family` (`sans-serif` | `serif` | `monospace` | `plex-arabic`) and an optional `display` (`cairo` | `plex-arabic`). Both are validated in `service.check_settings`, and the renderer emits `body{font-family:…}` plus, only when a heading family is set, `h1,h2,h3,h4{font-family:…}`.
- The families are self-hosted: the same woff2 subsets the Studio already ships (IBM Plex Sans Arabic 400/500/600/700 and Cairo 600/700/800, arabic + latin per weight) are copied into `app/platform/site/assets/fonts` and served by the website API at `/site/assets/fonts/<file>` (`fonts.py`). One `@font-face` per weight and subset with its `unicode-range`, `font-display:swap`, and a one-year immutable cache. No third-party font CDN sits in the visitor's path, and only the recorded file names are served.
- Studio: the design panel offers the new text family and the optional heading family, the native preview applies both (`--mz-font-display`), and the older canvas maps the new id to its CSS stack instead of dropping it on load.
- Not covered yet (debt unchanged): separate heading/text size scales, and uploading a customer's own font files. The families are fixed ids, not arbitrary family names.
- Proof: backend `tests/test_site_fonts.py` (face rules, allow-lists, route whitelist and traversal), frontend `treerender.test.ts` and `sharedChrome.test.ts` cases, plus a published-page screenshot in the PR.

## 2026-12-05 — PER-ELEMENT TEXT COLOR (tone) ON HEADINGS AND TEXT

- `heading` and `text` blocks accept a bounded `tone` setting: `primary` (the site's accent role), `muted` (the foreground at 62%), or `on_dark` (the dark-surface text role). It is a registry enum in `manifest.py`, so the generic class builder emits `mz-tone-*` on the node wrapper and no CSS ever comes from the tree.
- CSS colors the node only where the block is actually a heading or a text block (`.mz-node:has(>.mz-heading).mz-tone-primary`, same for `.mz-text`), so the existing icon-badge tones keep their own meaning.
- Studio: the per-node "التنسيق وإعدادات الجهاز" panel picks the tone up automatically from the mirrored settings map (`nativeTree.ts`), and the preview carries the same classes (`studio.css`).
- Remaining color depth (by design, not debt): colors are theme roles, never arbitrary per-element hex values; buttons and images have no per-element tone.
- Proof: `tests/test_site_text_tone.py` (three tones accepted per block, unknown and cross-block tones refused, class emitted, CSS present, no class when unset) and a `nativeTree.test.ts` case for the mirrored map.

## 2026-12-05 — BOUNDED INLINE MARKUP IN HEADINGS (rich text)

- A heading now accepts the accent span plus bold, italic and a line break: `<mark>`, `<strong>`, `<b>`, `<em>`, `<i>`, `<br>`. Every other tag escapes, and so does any tag carrying attributes, so a stored heading can never carry arbitrary HTML.
- The renderer keeps the output balanced: an unmatched closing tag is dropped and anything left open is closed, so a half-typed heading cannot swallow the rest of the page. Both renderers implement the same rule (`render._accented`, `treerender.accentHtml`).
- Studio: the heading toolbar is now تمييز / عريض / مائل on the selection (it was accent only), and the hint says that is the whole supported set. Text blocks keep their wider sanitized set (lists, links, code) unchanged.
- Not covered, by design: links and lists inside a heading; a heading stays a heading.
- Proof: `tests/test_site_heading_inline.py` (allowed set, escaped tags and attributes, balance, rendered inside the h-tag) and the `accentHtml` cases in `treerender.test.ts`.

**Correction, same day (PR after #223).** Running the backend suite for real
(not just the frontend suite) surfaced two errors in the #223 test file, both
in the tests, not the renderer: a tag carrying attributes escapes its quotes
as well (`html.escape(quote=True)`), and a crossing pair such as
`<mark>a<strong>b</mark>c</strong>` closes the inner tag first and prints the
leftover closer. Assertions corrected to the intended behaviour. The same run
showed the studio preview's escaper handled `&`, `<` and `>` only, so a
heading containing a quote previewed differently from the published page;
`escText` now escapes quotes and apostrophes exactly as the server does, and
`treerender.test.ts` pins it. Note for the acceptance claim: Backend CI does
not run pytest (it import-checks and lints), so a test file can merge without
ever executing; the whole-directory pytest run is the only thing that catches
that, which is the debt item below.

**2026-12-05 — whole-directory pytest debt: FIXED, and the CI hole closed.** The
42 failures a whole-directory run produced were all cross-file state, not
product defects: every affected file passed alone. Three mechanisms, all now
removed. (1) `test_collection_typed_fields.py` installed a fake
`app.framework.files` at import time and never removed it, so any later module
importing that name bound a stub model; it now installs it only for its own
tests and loads its provider/cards/projection as private copies against its
stubs, restoring `sys.modules` afterwards. (2) `test_storefront_runtime.py`
re-registered `app.framework.storefront_runtime` unconditionally, giving the
suite two different `SourceUnavailable` objects, so `assertRaises` on one copy
never matched the other; every loader for a shared module is now first-wins
under one canonical key. (3) `test_helpdesk_website_publication.py` set
`VERCEL=1` for the whole run, which sent the uploads readback path to the
database storage backend; it now restores the environment after its imports.
Result: `pytest tests/` in `system/core/backend` = 715 passed, 2 skipped, 0
failed in one process. Backend CI now runs that whole-directory invocation in
the unit job (pinned Python 3.13), so a backend test file cannot merge
unexecuted again; that hole is what let #223 ship a test file that never ran.

**2026-12-05 — editor chrome English residue, first slice.** The drag/drop chrome
in `NativeDragCanvas.tsx` had sixteen strings hardcoded in English with no `t()`
wrapper, so they stayed English in Arabic mode: the drag status line, "Move
cancelled", "Cancel move", the drop-options summary and insert buttons, the
resize reset buttons ("Auto height", "Full width", "Equal widths"), and the
accessibility labels for the palette, the breadcrumb, and the four resize
handles. All sixteen now go through the existing `t()` lookup with Arabic
source text and an English mapping, so both modes read correctly; verified by
rendering the real lookup in both languages. Remaining residue in the same
class (the four-draft kit copy in `DraftPageKit.tsx` and the legacy `<Studio />`
component in `main.tsx`, which the native editor replaced) is still open.

**2026-12-05 — legacy studio editor removed.** `studio.html` used to load `main.tsx`,
which rendered the old React inspector unless the URL carried `?editor=tree`; the
native editor is the one production serves (`studio-preview.html` → `preview-main.tsx`
→ `PreviewSession` → `NativeStudio`). Two entries meant two editors, and because
`studio.html` was a second build input in `vite.preview.config.ts`, the deployed site
also shipped the old one at `/static/studio.html`. Now: `main.tsx` is a 13-line entry
that renders `NativeStudio`, `studio.html` is no longer a preview build input (the
preview build emits only `studio-preview.html`), and the legacy inspector went with
its dead modules — `ChromeInspector.tsx`, `persistenceState.ts`, `pageIdentity.ts`,
`editSession.ts` and their three test files. `?editor=tree` is still accepted and now
needs no handling; the studio harness scripts that navigate to
`studio.html?editor=tree` keep working against the native editor. The `/studio/` app
built by `vite.studio.config.ts` and its deploy routes are untouched, so packaging is
unchanged.

## 2026-12-08 - PER-DEVICE PUBLISH + BLOCK PADDING, COLUMN BORDER, APOSTROPHE LINKS

- GAP CLOSED: the published page ignored per-device settings. The visitor render ran once from the desktop segment; only `visible` and width/min-height were per-device. `render_document` now emits id-scoped media rules for the tablet (769-1024px) and mobile (<=768px) segments the tree declares: section padding and gap, columns track count and stack, columns gap, column padding, card padding. A page with no per-device value gets no rule and no extra bytes. Follow-up still desktop-only: background, border, rounded, hover, align, min-height tokens, section max-width.
- GAP CLOSED: section padding was emitted on the wrapper div and the inner `<section>`, so a `padding-l` section served 64px top and bottom; card background/padding/border doubled the same way. Tokens owned by the inner box are now skipped on the wrapper.
- Capability changed (insert defaults): a block that needs a box arrives with 16px wrapper padding (`s`, was `m`); one-line blocks (heading, text, button, icon, divider, spacer, add_to_cart) arrive with a bare column; new cards and the `card_row`/`quote`/`contact` presets moved `m` to `s`. A seam rule makes the columns of a row that follows another row give up their top padding, so two padded rows sit one padding apart instead of two.
- Capability added: `column.settings.border` with the card's token list (none/hairline/strong/brand); the API no longer answers 422 "'border' isn't a column setting".
- Capability added: a raw apostrophe is accepted in `href` (it is a legal sub-delimiter; `%27` still works). Angle brackets and double quotes stay refused, and `url`/`embed` stay stricter because those values can land in a style.
- Proof: 21 python renderer/manifest tests + 34 SDK tests green; 48 vitest files / 307 tests green over `src/platform/site`. Details and per-item old-page behaviour: docs/builder/responsive-publish.md.

## 2026-12-09 - A PUBLIC PAGE THAT GAINS A BOUND BLOCK CANNOT BE REPUBLISHED, AND THE WAY OUT IS AN API CALL

Found while publishing Arabic labels on a live storefront (Wirya rebuild tenant, cart page).

- What happens: a page published before the cart and checkout blocks counted as data reads
  (`COMMERCE_BLOCKS` in `data_reads.py`, #350) is public under a **synthetic** activation. Add a
  cart or checkout block, save, publish: the server refuses with "This page is public in synthetic
  scope, which cannot serve connected data. Disable public access first, then publish again." The
  refusal is correct - synthetic scope cannot resolve the catalogue - but the instruction is not a
  way out. Disabling availability and publishing again works, and then the page cannot be made
  public again at all: `set_public_access` refuses a published tree that holds a bound block
  ("Pages that read business data cannot be made public in synthetic scope"). The only exit is
  connected-data approval for that page.
- The approval was not reachable from the UI. The publish card renders the consent
  ("اوافق، خلّي البيانات دي عامة") only when `publishedBound` is true, and the frontend mirror of
  the data-reads rule (`nativeBindings.ts`) knew about the Help Desk service blocks but not the
  commerce blocks. For a cart-only page the button therefore never appeared, and the only way to
  publish the page and keep it public was a direct `PUT /api/site/pages/{id}/connected-data-access`
  with `audience_version: mizan.site-audience.connected-data.v1`. That is what was done, with the
  owner's approval, on the test tenant.
- Fixed here: the frontend mirror now includes the commerce blocks (`COMMERCE_DATA_BLOCKS`),
  `hasDataReads` and the publish card's source list agree with the server again, and the consent
  button appears for a cart or checkout page.
- Still open (ideal behaviour): the publish card should warn **before** the first refused publish,
  not after it. A page whose draft carries a block that will need data approval should say so next
  to the publish button, naming the source and the one click that grants it, the way a missing
  translation is already counted before publishing. A normal owner reads today's refusal as "the
  editor is broken", and the two-step dance (stop availability, publish, approve) is invisible
  until it is hit. A second, smaller gap in the same family: the refusal names the synthetic-scope
  rule but not the approval that would satisfy it, so the message tells the owner what will not
  work and not what will.

## 2026-12-09 - A TRANSLATED LABEL HID A BLOCK'S LANGUAGE-NEUTRAL FIELDS

- What happens: give an `add_to_cart` block an Arabic label in the Studio and the button
  turns inert on the Arabic page. The block's product id lives in `content.en` (the Studio
  inspector offers only the label fields, so the id is set once, by hand). A node's content
  is resolved per language as a whole object: the moment `content.ar` exists, the renderer
  reads it alone, `product` is missing, and the block falls back to the disabled "no cart
  here" button. Nothing says why; the page simply stops selling.
- Cost: found on the live Wirya rebuild tenant after the Arabic labels went in, and it
  blocked the whole visitor flow until the product id was written into `content.ar` as well.
- Fixed here: the product id is read through the same per-field fallback the renderer already
  applies to an image source and a link (`_content_ref`), so a node translated field by field
  keeps its neutral references.
- Still open (ideal behaviour): the same whole-object rule applies to every block, so any
  future neutral field (a variant id, a category id, a form target) repeats this bug. Either
  every neutral field is declared and read through the fallback, or the inspector should
  never create a language object that drops the keys it does not translate. And the block
  should say on the canvas that it is inert and why, instead of quietly rendering a dead
  button.

## 2026-12-10 - THE SHOP SOLD PAST ZERO WITHOUT A WORD

Found on a live storefront while running a real order end to end (Wirya rebuild tenant): a product
with one unit on hand accepted the add, the checkout created the order, and confirming it in the
ERP wrote a sale movement that took the balance to -1. Nothing in the flow said no.

- GAP CLOSED: the cart accepted any quantity and the checkout created the order from it. A
  tracked product is now measured against the same movement balance the POS sells against, on the
  add, on the quantity set, and again on the checkout (stock can move between the two - a confirm,
  a sale at the counter). A refused action lands back on the page with `cart_error=stock`, and the
  cart, add-to-cart and checkout blocks render the reason as fixed copy in the page's language
  (`الكمية المطلوبة أكتر من المتاح في المخزن.`). Nothing is written: no cart row, no order, and the
  claim on the cart is rolled back so the cart stays open for the visitor to fix.
- Capability added: per-product backorders. A product whose `allow_backorder` is `true` may be
  sold past zero on purpose; anything else - absent, a string, a number - does not, so a client
  mistake cannot silently unlock overselling. It is a product column next to `stock_status`
  (migration `v144_products_allow_backorder`), not an `extra` key: `extra` only accepts keys a
  variant or the workspace declares as fields, and no variant declares this one, so the first cut
  of this (an `extra` key) could not be saved at all - the product form's save came back «حقل غير
  معروف: allow_backorder» and the switch never persisted on any shop. A product that is not
  stock-counted (`stock_status` other than `tracked`) is always sellable and never refused, and
  `qty` 0 (removing a line) is never a sale.
- GAP CLOSED (same PR): the ERP's product form carries the switches now - «يتتبع المخزون»
  (`stock_status`, the column the guard counts on) and «السماح بالبيع عند نفاد المخزون»
  (`allow_backorder`), both declared by the inventory manifest's product form, reading the
  stored value on open and sending a real boolean either way. Before this neither was reachable
  from the ERP at all: the flag only through the products API, and tracking not even there in the
  UI. On the test tenant every one of the 95 products was `untracked`, so the guard could not have
  fired for any of them until a merchant could mark one tracked.
- GAP CLOSED (same PR): the refusal keeps the shopper on the product and says it once. A refused
  add used to redirect to the bare `/site/<slug>/product` address, which has no record behind it -
  the visitor got an empty product card with the error under it, which reads as a broken shop. It
  now returns to the product's canonical `/product/<slug>` address. The notice used to render in
  the cart block, the add block and the checkout form at once; it now renders once, in the block
  that holds the button that was pressed (the add button for `cart_error=stock`, the checkout form
  for `cart_error=checkout_stock`, since then `checkout_items`).
- Still open: the refusal names no number. Telling the visitor what is actually available ("المتاح:
  2") needs the balance at render time, which the page does not read today; the copy is generic
  until then.
- Design note: docs/storefront-stock-guard.md.
