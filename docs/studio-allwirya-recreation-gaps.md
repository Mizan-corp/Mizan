# allwirya.live UI-only recreation: capability map and verified gaps

> **Status 2026-12-05.** The last content in this file is the 2026-12-01 G11 rule. Since then the
> store-commerce slices (#207-#209, #211) and maintenance tracking (#212, #214-#218) shipped, and G3
> closed - see the G3 entry below. Treat any G item without a later date as unverified rather than
> open; verify against the code before acting on it.

Date: 2026-11-25. Host: mizan-studio-feature-test.vercel.app (workspace studio-test).
Success criterion (user, 2025-11-23): "Make a clone of allwirya.live without typing a
single line of code as a normal user." This document records what the native builder
can already do, what it verifiably cannot, and the next unblocked implementation.

## Reference inventory (allwirya.live home, captured 2026-11-25 ~04:41 EET)

Top to bottom (RTL, Arabic):

1. Sticky store header: logo image, search box, cart/wishlist/account icons, language
   switch, category nav (كل المنتجات، لابتوبات، قطع ومكونات، وحدات تخزين، شاشات،
   إكسسوارات، شبكات، الخدمات، تتبع جهازك، الكتب), primary CTA "احجز صيانة".
2. Hero: badge pill, large heading with a blue-highlighted span, subtext.
3. Two-offer row: white card (أجهزة وقطع + product thumbnails + price note + 2 buttons),
   dark-blue card (صيانة واستعادة بيانات + checkmark list + 2 buttons), center photo.
4. Services section: oversized section heading + service cards with icons and prices
   (من 80 ج.م / 100 ج.م / 50 ج.م) + note row.
5. Store section (light background): heading + "تسوّق حسب القسم" category image cards
   + product grid + "كل المتجر" links.
6. CTA band (dark): "اطلب أي جهاز أو قطعة ونوفرها لك" + free-text input + WhatsApp
   button (green) + reassurance line.
7. Installation band (dark card): "اشترِ القطعة، ونركّبها لك" + 2 buttons.
8. Books section, repair-tracking section (mid page, not re-captured this run).
9. Footer: 5 link columns (المتجر، السياسات، وریا، النشر، طرق الدفع), payment note,
   delivery areas, logo + social icons, copyright line.

Reference screenshots: cloud-browser-20261125-024139 (hero), -024124 (services),
-024129 (CTA band), -024133 (footer) — saved under /downloads on the proof agent.

## What the builder already covers (verified in code + live)

- Page templates and 19 block presets, insert without code; 4-page Tech store set
  (created as drafts: wirya-recreate-home/-products/-services/-contact).
- Element set: section / columns (1-6, gap, stack, reverse) / column / heading
  (levels, align) / text (body, eyebrow, note) / image / button (3 styles).
- Per-section and per-column background from theme roles (background/card/primary),
  max-width, padding, visibility, entrance motion.
- RTL rendering for Arabic content (dir=rtl at render), bilingual per-element content.
- Site chrome editor: header brand text, up to 8 nav links + 4 action links with a
  page-address picker, footer lines + links, presets; site design: 5 color roles,
  one system font family, corner radius, staged preview before site-wide save.
- Product cards and repeating lists with v1 consent; individually bound elements
  (one field of one consented product) with v2 consent; fail-closed revocation hide.
- Preview is authenticated-only; publish stays a deliberate separate action.

## Verified gaps (block a faithful clone today)

G1. PARTIALLY RESOLVED 2026-11-26: catalog search shipped as header chrome
    (theme.header.search_enabled/search_target/search_placeholder, editable in
    Style > Header, persisted per activation snapshot) plus a plain GET form and
    `?q=` filtering on collection repeat pages. The filter matches only the
    disclosed heading field of consented, published, in-allowlist products;
    unconsented queries render an escaped bilingual no-results notice; the
    current page language is preserved through submission via a hidden lang
    input. Live-verified on the visitor route (form renders, q filters to the
    matching laptop only, unconsented query leaks nothing, HTML injection is
    escaped, ?lang=en survives the submit). Remaining: an in-page "search this
    page" filter block (needs the first visitor-side JS - platform decision)
    and a GET-form static-content site search (needs an endpoint decision) from
    docs/studio-search-form-design.md are still not implemented.
G2. PARTIALLY RESOLVED 2026-11-25: header logo image by URL shipped (theme.header.logo,
    safe /path or https URL, rendered as an escaped img in both renderers, editable in
    Style > Header as "Logo URL (optional)"). Header icon links shipped 2026-11-26
    (c0f41f08): a bounded icon row (whatsapp/cart/heart/user/phone/globe, up to 6,
    safe links only) editable in Style > Header and rendered in both renderers;
    these are visual links, not wired cart/account functions. Remaining: no
    functional cart/account wiring, no sticky header control, no upload-based logo (G3).
G3. RESOLVED 2026-12-05: image upload and storage are built, tested and live in production.
    Backend: GET/POST/DELETE `/site/media` (tenant-scoped, permission `site.manage`, 5 MB cap, real
    file-signature checks plus a full PIL decode, JPEG/PNG/GIF/WebP only, delete refused with 409
    while the file is still referenced) - `system/core/backend/app/platform/site/media.py`, tests in
    `tests/test_site_media.py`. Serving goes through the recorded-file readback route
    (`app/framework/uploads_readback.py`), not a blanket static mount.
    Editor: `MediaPickerField` is mounted on the image element's `src` field and on Style > Header's
    logo, so a normal user uploads and picks instead of pasting a URL.
    Catalog: product images have their own upload and remove (`POST/DELETE /products/{id}/image`,
    inventory permission, buttons in `ProductDetail`, and the «صورة الصنف» field on the product
    form, `ProductPicture`). The stored address takes its extension from the file's type, so every
    accepted upload passes the card's image-path check.
    Storage is self-hosted: `UPLOAD_DIR=/data/uploads`, bind-mounted to `/srv/data/mizan/uploads` on
    production, with a database-backed fallback (v122) where there is no writable disk. All of this
    is an ancestor of the deployed commit 97abd081. The old "no BLOB_READ_WRITE_TOKEN" note was true
    only of the Vercel test host, which has neither a disk nor a blob token.
    Remaining: no upload has ever been made on production (the directory is empty), so the live path
    is unproven there and needs one smoke test (upload, serve, delete) in a deploy window.
G4. MOSTLY RESOLVED 2026-12-05 (#223): headings accept a bounded inline set -
    accent (<mark>), bold (<strong>/<b>), italic (<em>/<i>) and a line break
    (<br>). Every other tag escapes, as does any tag carrying attributes, and the
    output is balanced, so a stored heading cannot break the page around it. The
    heading toolbar offers accent / bold / italic on the selection. Text blocks
    keep their wider sanitized set (lists, links, code). Remaining by design: no
    links or lists inside a heading.
G5. Partially addressed 2026-11-25 (icon_list shipped): the icon_list block now
    renders a bounded inline-SVG set (20 icons, no icon font, no network fetch)
    in both renderers, unknown stored names fall back to a dot, and the native
    editor exposes it end to end: an Icon list Insert preset, per-item icon
    picker + label editing, and tree validation (previously icon_list trees
    failed native-editor load entirely). Footer social icons shipped 2026-11-26
    (ad901c45): theme.footer.socials, up to 6 entries over a named set
    (whatsapp/facebook/instagram/x/youtube/linkedin), sanitized label + safe link
    (/, #, https://) per entry, editable in Style > Footer, rendered as
    mz-footer-socials with accessible labels in both renderers; live-verified
    UI-authored save > publish > visitor SSR (RTL desktop + mobile).
    This was an implementation gap, not an authorization gate (2026-11-25, main).
    Repair-card checkmarks are covered by N2.
G6. MOSTLY RESOLVED 2026-11-25 (36c0c30c): native form block shipped - title,
    always-on email + message fields, optional name/phone toggles, editable
    labels/submit/success text, live visitor POST with Website inbox storage and
    admin read. This covers the FUNCTION of the CTA band's device-request input
    (a visitor submits free text and it lands in the Website inbox). It does NOT
    reproduce the original layout: an inline single-line input inside a colored
    CTA band row. The form block is a vertical form section; email is always
    required, so a message-only composition is not possible. Inline-band input
    remains unsupported.
G7. MOSTLY RESOLVED 2026-12-05 (#221): typography offers IBM Plex Sans Arabic as
    a text family (self-hosted woff2, arabic + latin subsets per weight, served
    from the site's own origin at /site/assets/fonts/) and an optional heading
    family (Cairo or IBM Plex Sans Arabic), so Arabic/Latin pairing and a
    distinct display face are now reachable. Heading size control shipped
    earlier (451132c2): headings accept size auto/s/m/l rendered as bounded
    font-size clamps (mz-size-*) in both renderers. Remaining: no customer font
    upload (the families are fixed ids, not arbitrary names), and no separate
    heading/text size scales.
G8. MOSTLY RESOLVED 2026-12-05 (#222): heading and text blocks accept a bounded
    `tone` (primary / muted / on_dark) rendered as an mz-tone-* class on the node
    wrapper, so one heading or paragraph can take the accent color, a muted tone
    or the on-dark text color without changing its section. Earlier (2026-11-25,
    N1): theme gained a second surface pair (dark / dark-foreground) and
    sections/columns accept background=dark, so dark/light alternation is
    reachable. Remaining by design: colors stay theme roles, never arbitrary
    per-element hex values, and buttons/images have no per-element tone.
G9. RESOLVED 2026-11-26: doc drift - the "Category cards" preset already exists
    (eabbc70e, Catalog category: artwork + name + text + browse link per card,
    editable in Studio) and covers the category card grid; the service price list
    is composable with the pricing_cards preset (Arabic preset names for
    category_cards/icon_list/check_list/contact_form added in the same change -
    Arabic UI previously fell back to English for those four).
G10. RESOLVED 2026-11-26: multi-column footer shipped (theme.footer.groups: up to
    4 titled link groups, 6 links each, rendered as mz-footer-groups columns in
    both renderers, editable in Style > Footer as "Footer link groups"). Footer
    social icons shipped 2026-11-26 (ad901c45, see G5).

G11. RULE 2026-12-01 (owner decision): cart, wishlist, account and similar
    visitor-facing functionality are website features, NOT tied to any module;
    they live entirely on the website side. Their Studio blocks go under a
    dedicated "Functions" block category in the builder, not under Catalog or
    any other module category. The cart/checkout/orders build items in this
    plan follow that rule.

## Judgment

With current capabilities a normal user can reproduce the page's STRUCTURE and
Arabic RTL copy (hero, two cards, services list as pricing_cards, CTA band as
heading+text+button, footer links) at a recognizable but visually plainer level.
A faithful clone is blocked mainly by G6 remainder (inline-band input layout).
G3 (images), G4 (heading rich text), G7 (fonts, except customer upload) and
G8 (color depth, except arbitrary hex values) are addressed, see the entries. G1 catalog
search shipped 2026-11-26 (header chrome + `?q=` filtering); only the in-page
filter and static-content site search variants remain open there.

## Next useful unblocked implementation (proposal, in priority order)

N1. SHIPPED 2026-11-25 (feat/studio-render-parity): section/column background role
    "dark" plus dark / dark-foreground theme tokens (renderer, SDK manifest,
    settings validation, editor style tab and format panel, both preview CSS
    copies). Per-section explicit color override remains open.
N2. SHIPPED 2026-11-25 (feat/studio-render-parity): text block variant
    check_list (both renderers + registry + Format panel) plus a "Check list"
    Insert preset. Bullets render with a primary-colored check mark, no icon
    system and no new data. Unblocks the repair card.
N3. SHIPPED 2026-11-25 (feat/studio-render-parity): literal <mark>..</mark>
    pairs in heading text render as primary-colored accent spans in both
    renderers (attributes, nesting and all other markup escape); the heading
    editor has an Accent toggle on the current selection.
N4. Category card preset (image + label + href grid) — degraded to art placeholders
    until G3 storage is approved.
N5. SHIPPED 2026-11-25 (feat/studio-render-parity): kit columns keep mobile padding
    's' by default (was 'none' for non-card columns, crushing text edge-to-edge on
    phones); affects future kit applications.
N6. SHIPPED 2026-11-25 (feat/studio-render-parity): image src and button href fall
    back across languages only when unset in the active language; explicit empty
    stays blank, labels never fall back, unlabeled buttons stay hidden. Both
    renderers share the rule (render.py _content_ref, treerender contentRef).
N7. SHIPPED 2026-11-25 (feat/studio-render-parity): content editing language
    persists across ALL in-app page switches; page titles gate only the first-load
    default (an English-only title no longer resets an Arabic editing session).
N8. SHIPPED 2026-11-25 (feat/studio-render-parity, commit b8c869f): header logo via
    URL + footer link groups in shared site chrome. Backend check_settings validates
    and preserves both losslessly (logo: trimmed, <=300 chars, /path or https://,
    page_url-checked; groups: <=4 titled groups, <=6 links each, same link rules as
    flat links); render.py emits escaped img and mz-footer-groups columns; frontend
    mirrors in treerender ThemeHeader/ThemeFooter, chromeProblems, the classic
    Project chrome round-trip (model/pagetree/sitePages) and the Style panel editor
    (Logo URL field, add/remove group, per-link label+URL rows). Live-verified on
    the test deployment through the no-code flow: logo /studio-assets/tech-laptop.svg
    and one Arabic footer group (الشركة > من نحن) saved via Style panel and confirmed
    in GET /api/site/settings plus canvas pixels. Draft page titles are now bilingual
    on all four recreation drafts (Home الرئيسية, Contact تواصل معنا).
N8 follow-ups 2026-11-25 (commits 7f6f8aa, +button rhythm): footer links now inherit
    color and drop underline in both renderers (were UA default blue); button blocks
    carry the shared 24px bottom margin like headings/text (stacked CTAs no longer
    touch - root-caused, no draft mutation needed). Verified live on Arabic content
    with English chrome: 24px CTA gap, inherited link color, dir=rtl, zero footer
    overflow at the 390px mobile frame.
Draft data fixes 2026-11-25: selected-product card recomposed through editor
controls only (1-col row -> 2 columns via Insert, heading+price moved with the
Move drag handle, image width full) - balanced text-left/image-right on desktop,
stacked on mobile, saved and API-verified.
Blocked and NOT proposed until approved: image storage provisioning (G3), the
remaining search variants (G1 remainder - design researched in
docs/studio-search-form-design.md; the numbered consent points there gate any
live enabling), font upload (G7). Form elements shipped 2026-11-25 (36c0c30c,
see G6); the G5 icon set shipped 2026-11-25/26 (icon_list + header icon row +
footer socials).

## Hosted evidence, 2026-11-26 (isolated test host)

- G6 inline request band: resolved. Authored in the Studio UI (name off, email
  off, inline layout), published, and a visitor submission reached the Website
  inbox as a message-only payload.
- Category template (`/site/studio/<page>/c/<category-id>`): authored in the
  Studio UI with "Category products from the page link", published with
  per-page approval of `inventory.category_products`. A visitor sees only the
  products of that category; an unknown id returns 404.
- Product detail template (`/site/studio/<page>/p/<product-id>`): heading and
  text elements bound to "Product from the page link" (name, price,
  description). Revoking public data made the URL return 404; re-approving
  restored it. A bug hid the field selector for URL-bound elements; fixed in
  aa6f8c4b.
- Still open: a live product grid on the Products page, category cards linking
  to `/c/<id>`, product images (test products have none), and the Settings
  audit.
- Test data only: six test products and three categories on the test tenant.
- Products page (2026-11-26): the live grid is bound to `inventory.products`
  in both languages and the category cards link to `/c/<id>` through buttons.
  Finding: a static sibling column in the same row as a repeat column made the
  publish approval fail with a generic "data source not exposable" message.
  Removing the sibling fixed it. The refusal message should name the cause.

## Repeated cards as a multi-column grid (2026-11-26)

- No new code was needed. The row that holds a repeat column already has a
  "columns" setting (1 to 6). Setting it to 3 on the row makes the repeated
  copies flow into a three-column grid for visitors (mobile still stacks).
  The row is selected on the canvas; it is not listed in Layers.
- Adding a child to a repeat column (for example an image) is refused while a
  repeat is attached ("Unsupported repeat template", slots are fixed). The UI
  path is: detach the repeat in each content language, add the element, then
  attach `inventory.products` again in each language.
- Evidence: visitor EN screenshots of the Products page on the test host show
  six product cards with name, price and uploaded image in three columns.
- Regression test: `test_declared_column_count_lays_out_expanded_repeat_copies_as_a_grid`
  in `system/core/backend/tests/test_public_access.py`.
- Open usability gaps: the row cannot be picked from Layers, and the refusal
  message for editing a repeat column does not say to detach the repeat first.

## Header shapes: the navigation band and per-language search text (2026-12-09)

- The reference storefront keeps the brand, the search and the account icons in
  the first row and the site navigation in a second band next to the call to
  action, which is what lets the search take most of the row. `layout` now has a
  third shape, `band`: the renderer moves the links and the actions into
  `.mz-header-bar`, leaves the main row without a nav, keeps the CTA on the far
  side, and still lists every link behind the mobile hamburger. The Studio's
  header shapes offer it as "Navigation band". Inline and centered are untouched,
  and a site that never set a shape keeps the markup it had.
- The search placeholder is now per language: `search_placeholder_labels.ar` and
  `.en` win over the single `search_placeholder`, which stays the fallback so no
  site loses its placeholder. The header panel writes the selected label language
  into `search_placeholder_labels` and shows the shared value as the placeholder
  hint.
- Evidence: `system/core/backend/tests/test_header_band_layout.py` pins the band
  markup and CSS, and the Studio panel's per-language field is covered by the
  shared-chrome tests. The test host was flipped to the band shape through the
  panel and re-shot in both languages.

## Header icons: per-language labels and a badge the block can draw (2026-12-09)

- An icon label is per language now: `icons[].labels.ar` / `.en` win on the page's
  language and the plain `label` stays the fallback, the same order the nav links and
  the search placeholder use. The Studio's header panel writes the selected label
  language into `labels` and shows the plain label as the placeholder hint, so an icon
  that already exists keeps working without a second edit.
- An icon can carry a badge: `icons[].badge: true` makes the block draw
  `<span class="mz-header-icon-count">` inside the icon link, but only when the code
  that renders the page supplies a count for that icon name
  (`_theme_chrome(..., icon_counts={"cart": 3})`). Nothing supplies a count yet: the
  storefront passes the live cart count when the cart exists. A zero count draws
  nothing, a count over 99 draws `99+`, and the badge takes its background and ink
  from the palette's primary pair rather than one token for both.
- The editor preview draws a sample count of 2 for a flagged icon, so the owner sees
  the shape before any count is real.
- Evidence: `system/core/backend/tests/test_header_icon_labels.py` and
  `system/erp/frontend/src/platform/site/studio/headerIcons.test.ts`.
- Still open, and storefront rather than header: on the allwirya test tenant
  `/allwirya-cart`, `/allwirya-wishlist` and `/allwirya-account` are static copy with no
  cart, wishlist or sign-in block, and no product page carries an add-to-cart form, so
  there is no state for a badge to count yet.

## Product-card consent could not be saved from the panel at all (fixed)

A normal owner could not consent a single product, so the whole storefront was
unreachable from the UI. The panel's save body carried the availability display field
it shows as an owner checkbox, and `CardPublicationIn` refused unknown keys
(`extra='forbid'`) without listing it, so FastAPI answered 422 with a validation error
before `put_cards` ran. Nothing about the owner's selection was wrong, and the reader
had always accepted the field: `cards.card_policy` treats `show_availability` as an
optional v4 key.

- `CardPublicationIn` now accepts `show_availability` (default off, so a client that
  never sends it saves as before), and `publication_value()` writes it into the
  recorded policy. Before this, even a save that got past the model would have dropped
  the owner's availability choice while reporting success.
- The panel no longer locks itself after a refused save. It used to clear the edit
  token, which disables the whole fieldset, so an owner who hit one failure could not
  retry without closing the Data tab, and their ticks stayed on screen as if a save
  were pending. A refused save writes nothing, so the panel now re-reads the stored
  policy: the ticks go back to what the server holds, the token comes back, and the
  error stays visible.
- Evidence: `system/core/backend/tests/test_website_card_publication_save.py` and the
  "refused save restores the stored policy" case in
  `system/erp/frontend/src/platform/site/studio/WebsiteCardSettings.render.test.ts`.
- Not a defect, checked and left alone: the Data tab shows one card-policy panel. The
  outer and inner `section.website-module-settings` elements in the DOM are the
  `WebsiteModuleSettings` wrapper and its card and helpdesk children, which share that
  class name.

## A deactivated product made the card-consent panel unsavable (fixed)

The panel held stored selections it could not show. Deactivating a product the owner had
already consented leaves its id in the stored policy, the choices list only returns active
products, so that id had no checkbox anywhere in the panel, and every save re-submitted it.
The writer refuses any id that is not active in the workspace, so the whole policy was
refused with `Selected website products are unavailable.` and the owner had no way to clear
what they could not see. On the rebuild tenant this blocked the panel completely: six
deactivated products sat in the policy and no card policy could be saved at all.

- `GET /site/module-settings/inventory/choices` now returns `products.unavailable`: the
  stored selections the catalogue no longer offers, each with its name and a reason
  (`inactive`, `unlisted` or `missing`), computed by `stale_selections()` in `cards.py`.
- The panel renders them as checked rows marked unavailable, with a note saying the save
  stays refused until they are cleared. Unticking one removes it from the submitted set,
  which is the only way an owner could ever get out of that state.
- The writer is unchanged. A consent record must never name a product the workspace cannot
  serve; the defect was the panel's, not the rule's.
- Evidence: `system/core/backend/tests/test_website_card_stale_selections.py` and the
  "stored selection the catalogue no longer offers" case in
  `system/erp/frontend/src/platform/site/studio/WebsiteCardSettings.render.test.ts`.
