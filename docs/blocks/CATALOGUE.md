# Section catalogue: every type and variant from the four reference sites

Accepted with [ADR-021](../decisions/ADR-021-section-types-themes-and-one-editor.md) on 2026-12-25. Nothing here is built. The reference inventories and the owner's decisions are in the design repository [Mizan-corp/mizan-design](https://github.com/Mizan-corp/mizan-design/tree/0348b7a) (private; links pinned to commit `0348b7a`).

This is the merged list of section types Mizan's public sites need to rebuild four reference sites
through the editor, with no site-specific code:

| Code | Site | Kind | Source inventory |
|---|---|---|---|
| **AW** | allwirya.live | electronics shop + repair workshop + books + guides (Suez, Egypt) | [allwirya-blocks/INVENTORY.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/allwirya-blocks/INVENTORY.md) (§2 pages, §3 chrome, §5 motion, §7 classification) |
| **DT** | Dentop | dental clinic, 4 languages, online booking | [reference-sites/dentop/INVENTORY.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/reference-sites/dentop/INVENTORY.md) |
| **ZY** | ZAYMO | streetwear shop, size × colour, glass look | [reference-sites/zaymo/INVENTORY.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/reference-sites/zaymo/INVENTORY.md) |
| **JZ** | Jeanzy | denim shop, 77 products / 966 variants, promotions | [reference-sites/jeanzy/INVENTORY.md](https://github.com/Mizan-corp/mizan-design/blob/0348b7a/reference-sites/jeanzy/INVENTORY.md) |

Source references such as "AW §2.1 H4a", "DT H5", "ZY §3.6" or "JZ #31" point into those files (JZ and ZY
`#n` are rows of each inventory's §13 mapping table).

Rules this catalogue follows (ADR-021 D1–D4, D8, D9):

- **One type, one content schema.** Every variant of a type reads the same fields. A variant that draws
  fewer fields or items leaves the rest stored and listed as «مش ظاهر في الشكل ده» (not shown in this
  layout).
- **Looks come from the theme.** No variant carries colours, fonts or radii; it uses theme tokens and the
  section's `surface` (`default`, `paper`, `soft`, `ink`, `brand`).
- **Motion comes from the theme**, with a per-section override per motion slot (`entrance`, `stagger`,
  `hover`, `scroll`, `pointer`, `signature`).
- **Nothing site-specific.** Every item an inventory flagged "too custom" becomes a generic capability
  (§9) or a generic section type.

## 1. How to read an entry

```
### `type-id`: name
Where: pages | templates | group <name>    Today: <what Mizan has on master>
Variants: `variant` (source) description · …
Content: fields (kinds from ADR-021 D2)
Data: static | settings.<area> | <module>.<collection> (binding modes)
Settings: bounded owner choices
Runtime: public runtime modules it loads (ADR-021 D10)
Motion: slots and allowed presets; measured values from the sources
```

- **Content kinds** are ADR-021 D2's: `text`, `rich_text`, `media`, `link`, `icon`, `number`, `money`,
  `duration`, `choice`, `bool`, `date`, `time`, `record`, `list`, `token text`. Every `text`/`rich_text` is
  per language.
- **The common heading.** Most content types start with the same optional group:
  `eyebrow` text 60 · `title` text 120 · `lead` rich_text 400 · `link` link. Entries write it as
  **heading**. It replaces AW's standalone `section-heading / split-with-link` (AW §2.1 H5): the heading
  belongs to the section it introduces.
- **Data sources** are ADR-021 D19's providers: `inventory.products`, `inventory.categories`,
  `inventory.brands`, `helpdesk.services`, `repairs.tickets`, `appointments.slots`, `staff.public`,
  `content.articles`, `content.digital_products`, `reviews.items`, `branches`, plus settings areas
  `settings.shop` (name, logo, phones, WhatsApp, socials, address, hours), `settings.commerce` (delivery
  zones, free-delivery threshold, payment methods, returns, warranty) and visitor state (`cart`, `saved`,
  `recent`). Binding modes: `query`, `pick`, `route`, `context`.
- **Today** says what Mizan has on master (written at `574b511d`, re-checked at `d4422aeb`):
  - **block** `name`: a `PAGE_BLOCKS` type does this job (`system/core/backend/app/framework/manifest.py:657-893`);
  - **simple** `kind`: a Simple Studio gallery kind builds it from primitive rows
    (`system/core/backend/app/platform/site/simple/sections.py:36-39`: `products, category, categories,
    services, banner, why, reviews, faq, hours, whatsapp`);
  - **chrome**: drawn from `site_settings` by the renderer (`site/render.py`, `site/service.py`);
  - **new**: nothing does this job.

Paths: backend paths are relative to `system/core/backend/app/` unless they start with `website/` or
`system/`; `site/` = `platform/site/`; `GEN/` = `activities/general/modules/`; `INV/` =
`GEN/inventory/`; `WAPI/` = `website/backend/website_api/routers/`. Facts were read at master `574b511d`
and the line references re-checked at `d4422aeb`.

## 2. Shared parts (partials, not section types)

These are drawn by many sections and styled by the theme. The owner picks their style inside the section
that uses them, never as a section.

| Part | Styles (source) | Fields / behaviour | Today |
|---|---|---|---|
| **product card** | `standard` (AW: plate photo, brand, 2-line name, up to 3 spec chips, price + compare-at, availability, add, WhatsApp, heart, compare) · `mini` (AW home rows: photo, name, price, add) · `media-dots` (ZY: photo gallery with dots, alt photo on hover, quick-add size row on desktop, heart) · `fashion-sizes` (JZ: hover photo, brand line, discount %, size boxes from variants, "N colours, N sizes", tag badges, quick view, heart) · `book-3d` (AW books: the `book-3d` media style) | toggles per section: brand, specs line, badges, add button, WhatsApp, heart, compare, quick view, size boxes; badges from tags, discount and low stock | one card drawn by `site/storefront/card_projection.py` with add-to-cart and wishlist toggles |
| **price** | `plain` · `from` («يبدأ من») · `compare-at` with «وفّر X» (AW) · `after-promotion` (JZ: struck original + promotion price) · `quote` (text such as «فحص مجاني», AW services) | money in the shop currency (ADR-021 D14) | compare-at only (ADR-020 P2-D1) |
| **media** | any image or video with `focal`, `srcset`, intrinsic size; styles `plain`, `plate` (AW contained photo on grey), `book-3d` (AW, sm/md/lg), `circle` (ZY story ring), `inline-video` (JZ: phone and desktop sources, poster, plays in view) | ADR-021 D2 `media` | `<img>` without `srcset` or size (`site/render.py:769`, `:788`) |
| **status rail** | `steps` (AW ticket and order rails, 4–6 steps, current dot ping) · `caption` (container narrower than 22 rem: «الخطوة 2 من 4») | from the record type's stages (§9 C14) | fixed steps in `maintenance_track` |
| **rating** | stars + count + source link | `reviews.items` | new |
| **breadcrumbs** | `on-band`, `on-paper` (AW) | from the page tree or the route record | in `page_band` (`crumbs` setting) |
| **language switch** | `link` (AW, ZY) · `pill-menu-flags` (DT, 4 languages) · `disclosure` (JZ upper row) | site languages (ADR-021 D11); keeps the page | header link (`?lang=`) |
| **WhatsApp link** | builds `wa.me` with a prefilled message `{tokens}` (`{product}`, `{query}`, `{order.code}`) | number from `settings.shop`; country rules (ADR-021 D14) | trusted outside link (`site/outside_links.py`) |
| **empty, loading and error states** | each data section declares its states (ADR-021 D3); loading = shimmer (AW 1.3 s, ZY 1.2 s) | copy per state | `empty_state` block |

## 3. Group sections (site-wide)

### 3.1 Header group

### `announcement-bar`: Announcement bar
Where: group `header` · Today: **new**
Variants: `strip` (AW primary strip; JZ offer bar `static-strip`) one line · `ticker` (ZY: phone shows one
item at a time cross-fading, ≥ 750 px all items in a row with icons) · `carousel` (JZ: one item, auto-slide
4 s, ‹ › arrows)
Content: `items` list 1–6 {`icon` icon, `text` token text 120, `link` link?}
Data: static; item text may bind facts (`{commerce.free_delivery_above}`, `{commerce.cod}`,
`{commerce.exchange_days}`, ZY §2.1); or `promotions.active` (JZ offer bar: hidden outside the promotion's
dates)
Settings: surface, rotate on/off, interval, hide on scroll
Runtime: `carousel` (ticker and carousel only)
Motion: signature `autoplay`/`ticker` (ZY 9 s loop, ±5 px fade; JZ 300 ms slide every 4 s); stops under
reduced motion and has a pause control (ADR-021 D9)

### `header`: Header
Where: group `header` · Today: **chrome**, `header.layout` `inline | centered | band` with search, icons,
CTA and a link bar (`site/service.py:594-624`, `site/render.py:1841`, `:2246`)
Variants: `two-row` (AW: logo, wide search combobox, icons, CTA; second row = `category-bar`; Mizan's
`band`) · `inline` (Mizan today) · `centered` (Mizan today) · `overlay-on-hero` (DT: transparent over the
first section, solid and condensed after 80 px, hides when scrolling down after 200 px) · `glass-pill` (ZY:
floating dark glass pill inset 8 px, radius 999) · `utility-row` (JZ: logo start, nav centre, icons end,
upper row with language and links)
Content: `nav` menu (links with optional children), `actions` choice set (`search`, `account`, `saved`,
`compare`, `cart`, `whatsapp`, `phone`, `language`), `cta` link, `search_placeholder` text
Data: logo and name from the site document; cart and saved counts from visitor state
Settings: sticky, condense on scroll, hide on scroll, transparent on pages whose first section allows it,
density
Runtime: `core` (scrolled state), `search` (when the search action shows the combobox)
Motion: chrome presets `glass-on-scroll` (AW 0–120 px; ZY background at 40 px, 300 ms), `condense` and
`hide-on-scroll` (DT 700 ms; the rebuild animates transform and background only), `logo-settle` (AW)

### `category-bar`: Category bar
Where: group `header` · Today: **chrome**, the header's link bar (`.mz-header-bar`, `site/render.py:1841`)
Variants: `pill-row` (AW second header row: category pills, horizontal scroll)
Content: `all` link? (all products, first), `nav` menu or bound to the shop's categories, `extra_links` list
≤ 4 {`link`, `icon`?}; one in a button style sits at the end (AW «احجز صيانة»)
Data: `nav` ← `inventory.shop_categories` (on the site, holding something it shows, in the owner's order)
Settings: show from (tablet | desktop), highlight current
Runtime: none
Motion: hover `underline-grow`

### `mega-menu`: Mega menu
Where: group `header` · Today: **new**
Variants: `link-columns-promo` (JZ ≥ 960 px: child links in columns + a promo card)
Content: per top-level menu item: `columns` list ≤ 4 {`title` text, `links` list}, `promo` {media, title,
link}?
Data: a menu; or generated from `inventory.categories` children / a product field such as cut (JZ #4)
Settings: open on hover or click, columns
Runtime: `overlay` (dropdown)
Motion: overlay `dropdown` (JZ panel opacity 500 ms, chevron rotate)

### 3.2 Phone group

The phone shell (app bar mode, title, back target, bottom bar, active tab) is per template and page
(ADR-021 D6, "The phone shell is data"); these types draw it.

### `phone-app-bar`: Phone app bar
Where: group `phone` · Today: **chrome** (the phone header collapses into the `<details>` menu,
`site/render.py:2246`)
Variants: `home` (AW: logo, search field, WhatsApp) · `inner` (AW: back, title, contextual action share /
filter / search) · `floating-pill` (ZY: language start, logo centre, menu end; 374 × 48, inset 8)
Content: `search_placeholder`; the title comes from the page or route record, the actions, WhatsApp and which
variant is drawn from the page's phone shell (`site/shell.py`), whatever the section stores
Data: route record title, cart count
Runtime: `core` (back, scroll direction), `share`
Motion: chrome `hide-on-scroll`; stays still during page transitions

### `tab-bar`: Tab bar
Where: group `phone` · Today: **chrome**, derived from the header links or set as `tabs`
(`site/render.py:2547-2593`, ADR-020 D4)
Variants: `five-tabs` (AW: icons 1.75 / 2.25 stroke, labels, badges) · `glass-dock` (ZY: floating dark
glass dock with count badges)
Content: `tabs` list 3–5 {`icon` icon, `label` text 16, `link` link, `badge` choice (`cart`, `saved`,
`none`)}
Data: badge counts from visitor state
Settings: hide while typing (AW), hide on templates whose shell says `buy`/`total`/`submit`
Runtime: `core`, `nav` (`phone-tab` transition)
Motion: chrome `hide-on-input`; ZY `dock-hide` (translateY 130 %, 250 ms) when the buy bar shows

### `action-bar`: Bottom action bar
Where: group `phone` (shown by the shell's bottom-bar mode: `buy`, `total`, `submit`) · Today: **new**
Variants: `docked` (AW: WhatsApp square, «أضف للسلة», «اشترِ الآن»; cart total + «إتمام الطلب»; checkout
total + submit, 48 px buttons) · `floating-glass` (ZY: glass bar that slides in after the buy box leaves
view) · `with-variant-summary` (JZ: chosen size/colour + «غيّر» + add; full width on desktop too)
Content: labels per mode (`add`, `buy_now`, `checkout`, `submit`, `change`)
Data: route record (product, cart, checkout form)
Settings: show WhatsApp, show buy now
Runtime: `cart`, `forms`
Motion: ZY `bar-in` (translateY 140 % → 0, 300 / 200 ms); none in AW (always visible)

### 3.3 Footer group

### `trust-strip`: Trust strip
Where: group `footer`, pages, templates · Today: **chrome**, ≤ 4 trust items above the footer
(`site/render.py:2596-2610`, ADR-020 D5)
Variants: `icon-strip` (AW home; Mizan today) · `grid-2` (AW product page) · `rows` (ZY product page; JZ
callouts in a box) · `accent-band` (JZ footer: 4 columns on an accent band) · `statement-band` (JZ product
page: 3 serif statements) · `inline` (JZ delivery line: one line of facts)
Content: `items` list 1–6 {`icon` icon, `title` text 60, `text` text 160, `link` link?}; with the commerce settings,
also `show_if` choice (`cod_on`, `pickup_on`, `free_delivery_on`, `warranty_set`, `returns_set`, `always`)
Data: facts from `settings.commerce` (AW: «ادفع عند الاستلام» only when cash on delivery is on)
Settings: surface, columns
Runtime: none (phone strip scrolls with snap, CSS)
Motion: entrance `rise`/`fade`; stagger `items`

### `newsletter`: Newsletter sign-up
Where: group `footer`, pages · Today: **new** (no subscriber list; [ERP-GAPS.md](ERP-GAPS.md) G32)
Variants: `inline-row` (ZY, JZ: heading + email field + button)
Content: heading, `consent_text` rich_text, `success` text
Data: writes a subscriber with consent (ERP-GAPS)
Settings: ask for phone instead of email
Runtime: `forms`
Motion: entrance `fade`

### `footer`: Footer
Where: group `footer` · Today: **chrome**, `footer.layout` `split | stacked` with columns
(`site/service.py:755-758`)
Variants: `cta-columns` (AW: CTA row, contact block, link columns, payment and area lists; Mizan `split`) ·
`stacked` (Mizan today) · `cta-top-columns` (DT: brand + CTA row, 3 columns, social row) ·
`glass-card-over-photo` (ZY: everything on one glass card over a photo) · `dark-accordion` (JZ: dark
columns that turn into accordions on phones, newsletter row, language)
Content: `cta_title`, `cta_text`, `cta_actions` ≤ 2, `contact` list ≤ 6 {`icon`, `text`, `link`}, `columns` list ≤ 5
{`title` text, `links` list, `text`}, `socials` list ≤ 3 {`network`, `link`}, `about` text, `bottom_text` token text
(`{year}`, `{shop.name}`); later `media` (ZY photo)
Data: once the ERP holds the business profile (PLAN E1-07) and the commerce settings, contact, hours and socials
from `settings.shop`, payment methods and delivery areas from `settings.commerce`
Settings: show logo, show language
Runtime: `core` (the phone accordions are `<details>`)
Motion: none by default

### `payment-chips`: Payment methods
Where: group `footer`, templates (product, cart, checkout) · Today: **new** (checkout is cash on delivery
only, `WAPI/public_cart.py:627-628`)
Variants: `chips` (AW: icon + label per enabled method)
Content: heading
Data: `settings.commerce.payment_methods` (ADR-021 D13); hidden methods never show
Settings: show instructions link
Runtime: none
Motion: none

### 3.4 Overlays group

Every overlay has an enter and an exit animation, a backdrop, focus trap, Escape, scroll lock and, on
phones, closes on back (ADR-021 D9 "Overlays").

### `cart-drawer`: Cart drawer
Where: group `overlays` · Today: **new** (cart is a page with form posts, `WAPI/public_cart.py`)
Variants: `side-or-sheet` (AW: side drawer from the inline end on desktop, bottom sheet on phones, 360 ms)
· `inset-sheet` (ZY: inset end sheet with free-delivery progress) · `side-drawer` (JZ: free-delivery bar,
prepaid button) · `added-confirmation` (JZ: shows the added line with progress lines and an upsell slot;
full screen from the top on phones, popover on desktop; **no forced hold**, unlike JZ's 20 s)
Content: title, empty copy, `empty_links` list ≤ 4, notes label, labels
Data: `cart`; free-delivery progress from `settings.commerce`; promotion progress from `promotions.active`;
upsell from `inventory.products` mode `context` (`cart_context`, §9 C17)
Settings: open on add (AW product page) or toast only (AW cards), show notes, show upsell
Runtime: `cart`, `overlay`
Motion: overlay `side-drawer` / `bottom-sheet` (AW 360 ms + backdrop 250 ms; ZY 320 / 200 ms; JZ 500 ms)

### `search-overlay`: Search
Where: group `overlays` · Today: **chrome**, a header search box that sends `GET` to a listing page
(`site/service.py:606-624`)
Variants: `header-combobox` (AW desktop: suggestions under the header field) · `full-screen` (AW phone) ·
`top-sheet-chips` (ZY: top sheet, popular chips, no suggestions) · `sheet-suggest` (JZ: bottom sheet on
phones, side drawer on desktop, products and collections suggested)
Content: placeholder, `popular` list ≤ 8 {text}, empty copy, per-type titles
Data: the site search index (§9 C7): products, categories, services, articles, from 2 characters, Arabic
normalised, per-type limits
Settings: types shown, show popular chips
Runtime: `search`, `overlay`
Motion: overlay `full-screen` (AW 220 ms) / `top-sheet` (ZY translateY −16 px, 320 / 200 ms)

### `nav-drawer`: Menu drawer
Where: group `overlays` · Today: **chrome**, a `<details>` menu below the header on phones
(`site/render.py:2246`)
Variants: `full-screen-sheet` (AW: menu sheet with staggered links) · `category-sheet` (AW 768–1023 px:
categories in a bottom sheet) · `dropdown-panel` (DT: full-width panel dropping from the header; Mizan's
current menu) · `category-thumbs-sheet` (ZY: inset sheet with category thumbnails, swipe to close) ·
`drill-down` (JZ: nested levels with back, account row, language at the bottom)
Content: `nav` menu (as the header), `categories` (a menu, or the shop's categories), `all` link
Data: `categories` ← `inventory.shop_categories` (later thumbnails, counts)
Settings: show contact, show account and language; side (inline start / end) with the drawer variants
Runtime: `overlay`
Motion: overlay `menu-stagger` (AW 45 ms + 40 ms), `side-drawer` (ZY 30 px, 320 / 200 ms, `swipe-dismiss`
≥ 70 px), `dropdown` (DT height 500 ms), `drill-down` (JZ 500 ms)

### `quick-view`: Quick view
Where: group `overlays` · Today: **new**
Variants: `compact-sheet` (JZ: one photo, title, price, variant picker, add; opened from a card)
Content: labels (`view_full`)
Data: the card's product (`inventory.products`, `route`-like binding to the opened record)
Settings: none
Runtime: `overlay`, `cart`, `gallery`
Motion: overlay `bottom-sheet` on phones, `dialog` on desktop. Must open by keyboard (JZ opened on hover
only).

### `consent-banner`: Consent banner
Where: group `overlays` · Today: **new**
Variants: `bottom-bar` (AW: text, «موافق», «لا»; changeable from the privacy page and footer)
Content: `text` rich_text, labels
Data: shows only when an owner analytics id is set (ADR-021 D12)
Settings: position
Runtime: `consent`, `analytics`
Motion: overlay `bottom-sheet`

### `toasts`: Toasts
Where: group `overlays` · Today: **new** (after a form post the page shows its success copy)
Variants: `stack` (AW: above the bottom bar, ≤ 3, 3.2 s or 5 s with an action; DT; ZY's "pick a size" is
a toast kind)
Content: message templates per event (`added`, `saved`, `removed`, `copied`, `error`, `pick_option`)
Data: runtime events
Settings: position
Runtime: `overlay`
Motion: overlay `toast` (AW in 250 / 400 ms, exit animated; ZY `shake` on the size chips for "pick a size")

### `back-to-top`: Back to top
Where: group `overlays` · Today: **new**
Variants: `floating` (AW, JZ)
Content: label
Shown from a screen and a half down a page three screens long, not on phones (AW)
Runtime: `core` (1.1 s); `smooth-scroll` when on
Motion: fade + lift (JZ 500 ms)

### `install-card`: Install the app (PWA)
Where: group `overlays` · Today: **new**
Variants: `floating` (AW phones: icon, text, install, dismiss)
Content: title, text, labels
Data: PWA manifest from the site document
Settings: delay, pages
Runtime: `pwa`
Motion: overlay `bottom-sheet`

### `floating-actions`: Floating actions
Where: group `overlays` · Today: **new** (WhatsApp is a section kind, `site/simple/sections.py`)
Variants: `whatsapp-presets` (ZY: button + panel of preset questions; on product pages the message carries
`{product}`)
Content: `greeting` text, `presets` list ≤ 6 {text}, `actions` choice set (`whatsapp`, `phone`)
Data: `settings.shop` numbers; route record for `{product}`
Settings: side, hide on templates, stay clear of the bottom bar
Runtime: `overlay`
Motion: `rise` panel (ZY 280 ms)

### `floating-notice`: Floating notice
Where: group `overlays` · Today: **new**
Variants: `pill` (JZ app banner: dismissible, remembered)
Content: `text` text, `link` link, `media` icon
Data: static
Settings: templates it shows on, phone only, remember dismissal (days), keep clear of controls
Runtime: `overlay`
Motion: `fade`

### `intro-splash`: Intro splash
Where: group `overlays` · Today: **new**
Variants: `logo-fade-once` (DT: full-screen logo on first visit, 820 ms in, fades at 900 ms)
Content: `media` (logo by default)
Settings: once per visitor, max duration (never blocks more than 1.5 s; never under reduced motion)
Runtime: `core`
Motion: own preset; skipped under reduced motion

### `ambient-effect`: Seasonal effect (optional, late)
Where: group `overlays` · Today: **new**
Variants: `snow` (JZ: 22 flakes, 12 on phones, CSS only)
Content: none
Settings: start and end dates, pages
Runtime: none (CSS); below content, `pointer-events: none`, off under reduced motion
Motion: own loop

### `chat-widget`: Assistant (later)
Where: group `overlays` · Today: **new**
Variants: `assistant` (DT: launcher + chat panel with streaming answers and a booking flow)
Content: greeting, suggested questions, consent notice
Data: an assistant module over site collections (§9 C36); not in the first milestones
Runtime: own module, loaded on click only
Motion: DT `pop-in` 220 ms, `panel-in` / `panel-out` 220 / 160 ms; mirrored in Arabic

## 4. Page sections: marketing and content

### `hero`: Hero
Where: pages, templates (above the core) · Today: **block** `shop_hero` (dark band, two CTAs, ≤ 4 feature
cards); **simple** `banner`
Variants: `split-paths` (AW home: textured band, two-tone title, 1–3 path cards) · `banner` (the photo across
the page, the words over its foot, each path its first button) · `split` (the words beside a photo, each path a
row), these three from the approved editor mockup · later: `promise-side-panel` (AW services: promise copy and
guarantees, with a side slot that holds a `guided-picker`) · `photo-bottom-text` (DT: full-viewport photo,
gradient, text at the bottom, scroll cue) · `glass-card-over-photo` (ZY: full-screen photo, title bottom-start
on a dark glass card) · `slideshow` (JZ: slides with separate phone images, fade, autoplay with a progress dot)
· `band-feature-cards` (Mizan today: `shop_hero`)
Content: `eyebrow`, `title` text 120, `accent` text 80 (the end of the title, in the accent colour), `lead` rich_text
300, `pill` link and `pill_icon`, `photo` media, `cards` list ≤ 3 {`tone` choice (`light` | `dark`), `icon`, `title`,
`text`, `points` list ≤ 4, `photo`, `products` list ≤ 3 {`photo`, `link`} (data slot), `note`, `actions` list ≤ 2
{link with style, `icon`}}; `slideshow` adds a list of further slides
Data: static; a card's `products` bind to `inventory.products` (`query` or `pick`, limit 3), those without a photo
left out; later the token `{catalog.min_price}` in `note` (AW «تبدأ من»)
Settings: surface, height (`auto`, `screen`), text position, overlay strength, show scroll cue
Runtime: `carousel` (slideshow only)
Motion: entrance `rise`, `line-reveal`; scroll `photo-settle` (ZY 1.06 → 1 over 1.4 s; DT Ken Burns 1.1 →
1 over 12 s), `parallax-soft` (ZY 18 % on exit, desktop only); signature `autoplay` (JZ 5 s fade 300 ms)

### `page-header`: Page header
Where: pages, templates (above the core) · Today: **block** `page_band` (`normal` / `compact`,
surfaces, crumbs, optional photo)
Variants: `band` (AW inner pages; Mizan `page_band` normal) · `band-compact` (AW shop and account; Mizan
`compact`) · `band-narrow` (AW guides and policies: narrow container, meta row) · `band-photo` (AW shop and
category: photo on the far side, fact chips) · `band-actions` (AW contact: call / WhatsApp / map buttons
under the lead) · `split-panel` (DT: full-screen inner hero, title at the bottom, bordered side panel) ·
`simple` (DT, ZY title + count, JZ centred crumbs + title, AW title + lead on cart and checkout)
Built: the first five and `simple`. An empty title is the page's or the record's (`title_from_page`)
Content: `eyebrow`, `title`, `lead`, `photo` media?; `chips` list ≤ 4 {`icon`, `text`}; `actions` list ≤ 3 {`link`, `icon`};
later `panel` rich_text?
Data: route record (category name, description and image; service name and price); `{listing.count}`
Settings: surface, breadcrumbs, size
Runtime: none
Motion: page transition `title-swap` (AW: shared `page-title`, 380 ms group, old 140 ms, new 300 ms + 80 ms)

### `rich-text`: Text
Where: pages, templates · Today: primitives `heading` + `text` (`manifest.py:702-714`)
Built: all but `statement` (with DT)
Variants: `prose` (AW guide and about bodies; ZY/JZ pages) · `prose-card` (AW warranty and privacy: prose on
a paper card) · `split-heading` (AW home "about": heading column 4/12 + prose 8/12; AW services SEO copy; DT
`lenis` layout) · `statement` (DT: one centred line as a pull quote) · `clamp-on-phone` (AW shop intro:
clamped with «اقرأ المزيد» on phones)
Content: heading; `body` rich_text long (lists, h3/h4, quotes, links resolved at render); `links` list ≤ 3;
`show_if` per paragraph is not offered (fact sentences use tokens)
Data: static; rich text may hold `{tokens}` from settings
Settings: width (`narrow`, `normal`), surface, spacing, anchors on headings (for a table of contents)
Runtime: `core` (clamp toggle)
Motion: entrance `fade`, `line-reveal` (title); scroll `parallax-soft` + `fade-scrub` (DT statement)

### `image-with-text`: Photo with text
Where: pages, templates · Today: primitives (`columns` + `image` + `text`)
Variants: `side-by-side` (AW about story; DT results: text start, tall image end) · `panel` (a panel in a tone of its
own, the photo filling half of it; JZ marketplace) · `portrait-quote` (DT founder: portrait, blockquote, name and role)
Content: heading; `body` rich_text; `photo` media; `caption` text; `quote`, `quote_name`, `quote_role` text; `actions`
list ≤ 2 {`link`, `icon`}. Without a photo the words stand alone
Data: static; later the `staff.public` record for the quote's person (DT)
Settings: photo side (start / end), photo ratio, panel colour, surface, spacing
Runtime: none
Motion: entrance `slide` (DT ∓40 px, 1.4 s), scroll `scale` (DT .9 → 1), `clip-reveal` (DT inset 15 % → 0);
hover `zoom` (DT 1.03–1.05 over 1.8–2 s)

### `features`: Features
Where: pages, templates · Today: **simple** `why`; feature cards inside `shop_hero`; `icon_list`
Variants: `icon-cards` (AW about «ماذا نقدم؟», 3 columns) · `big-word-rows` (AW promises: big word, title,
text per row) · `big-word-grid` (AW services promises) · `numbered-list` (DT values: heading column + numbered
rows; without the numbers, the mockup's simple list)
Content: heading (its link sits beside the title); `items` list 1–12 {`icon` icon, `word` text 20, `title` text 80,
`text` rich_text 300, `link` link? (the title becomes it)}
Data: static
Settings: columns, surface, spacing, numbers on/off
Runtime: none
Motion: entrance `rise` (AW 32 px, 800 / 1000 ms; title `line-reveal` 90 ms per line); stagger `items`
(AW rows lack it today; the rebuild offers it)

### `steps`: Steps
Where: pages, templates · Today: **new**
Built: all four
Variants: `numbered-columns` (AW home «كيف نعمل»: one column per group) · `numbered-cards` (AW services) ·
`hairline-grid` (AW about: 4 columns with hairlines, mono numbers) · `timeline` (DT journey: one line per
milestone, optional date)
Content: heading; `steps` list 2–12 {`group` text?, `icon` icon?, `title` text, `text` rich_text, `date`
date?}. `numbered-columns` draws one column per distinct `group`, numbered from one; a step without a
group goes with the one before it, and the first icon in a column is the column's. `date` is short text
(a year, a month, "after the check"), not a calendar date.
Data: static
Settings: columns, surface
Runtime: none
Motion: entrance `rise`; stagger `items`

### `stats`: Numbers
Where: pages · Today: **new**
Variants: `counters-row` (DT: 4 big numbers with labels between hairlines)
Content: heading; `items` list 2–6 {`value` number, `prefix` text?, `suffix` text 8, `label` text 60}
Data: static
Settings: surface
Runtime: `motion` (counter)
Motion: signature `counter` (DT 0 → value over 1.5 s, once)

### `marquee`: Marquee
Where: pages · Today: **new**
Variants: `words` (DT: endless line of words separated by dots; italic is a theme type style)
Content: `items` list 2–20 {`text` text 40 | `media` logo}
Settings: speed, direction follows the language (DT runs empty in Arabic; must be `+50 %` there)
Runtime: none (CSS)
Motion: signature `marquee` (DT 30 s linear); pause control; stops under reduced motion

### `link-cards`: Link cards
Where: pages, templates · Today: **new**
Built: `intent-grid`, `two-up`, `link-bar`, `icon-rows`; `name-price-rows` and `pick` come with the records (M3, M4)
Variants: `intent-grid` (AW home «إيه اللي محتاجه؟»: icon, kind badge, title, hint, extra links) ·
`two-up` (AW phone shortcut tiles) · `link-bar` (AW dark finder bar: icon, one line, arrow) · `icon-rows`
(AW categories page lists of services and books) · `name-price-rows` (AW service page "related services")
Content: heading; `items` list 1–12 {`icon` icon, `badge` {label text, tone choice}?, `title` text,
`hint` text 120, `link` link, `extra` list ≤ 3 {`link`}, `price` money? (with `name-price-rows`)}; the badge
is two fields, `badge` text 20 and `tone` (`brand`, `green`, `amber`)
Data: static, or `pick` of records (pages, services, categories, products); an unpublished target falls back
to its listing, never a 404 (AW)
Settings: columns, surface
Runtime: none
Motion: hover `lift` / ring; entrance `rise`

### `bento`: Feature tiles
Where: pages · Today: **built** `feature-tiles` (7/5 with a tall first tile)
Variants: `feature-tiles` (AW home repair section: 12-column grid, 7/5 with a tall first tile)
Content: heading; `tiles` list 1–4 {`kind` choice (`photo`, `list`, `example`), `icon`, `badge` text?, `title`
text, `text` rich_text?, `photo` media?, `points` list ≤ 7 {text}, `code` and `device` text?, `link` link?};
`service_link`. A list shows its services with their prices, or its points; an example is a repair ticket with
the points as its stages, and always says «مثال».
Data: `helpdesk.service_prices`: each tile's services (`pick`; AW's slug slots become picks) and the row of small
tiles below (`query` or `pick`)
Settings: surface, spacing; later a layout preset (`6-6`, `8-4`)
Runtime: `motion` (pointer effects)
Motion: pointer `tilt` (AW rotateX −py × 4°, rotateY px × 5°, 600 ms), `spotlight` (AW 24 rem radial);
desktop and fine pointers only

### `cta-band`: Call to action
Where: pages, templates, group `footer` · Today: **simple** `banner`, `whatsapp` (primitive rows)
Built: `icon-text-buttons`, `centered-buttons`, `thumbs-band`
Variants: `icon-text-buttons` (AW bridge «اشترِ القطعة، ونركّبها لك.» on ink) · `centered-buttons` (AW final
CTA on a soft panel with 3 buttons; DT dark centred) · `brand-grid` (AW services closing band with a grid
texture) · `linked-offer` (AW guide CTA bound to a service or product) · `thumbs-band` (AW books band: icon
tile, badge, text, strip of 4 thumbnails) · `split-panel` (DT about and contact: heading column + panel with
contact facts or text) · `rounded-dark` (ZY mindset card) · `review-request` (AW «قيّمنا على جوجل», shown
only when a review link is set)
Content: `eyebrow`, `title`, `text` rich_text 300; `icon` icon; `badge` text 20; `actions` list ≤ 3 {`link`, `icon`}; `thumbs` list
≤ 4 {`photo`, `link`} (data slot); later `media`, a badge's rule, `panel` rich_text and `record`
Data: `thumbs` ← `inventory.products` (`query` or `pick`, limit 4), those without a photo left out; later `record` from any
provider, other collections (AW hides the band when its books are empty, and shows «قريبًا» when every one is
`coming_soon`) and `settings.shop.review_url`
Settings: panel colour (each variant has its own by default), the thumbnails' shape, surface, spacing
Runtime: none
Motion: entrance `rise`; hover `arrow-nudge`

### `request-form`: Request
Where: pages, templates · Today: **block** `service_request` (posts a Help Desk enquiry,
`site/render.py:1172`)
Variants: `chat-prefill` (AW «اطلب أي جهاز أو قطعة»: a dark panel, the fields and the button in one line; **in**) ·
`item-request` (AW service page aside: name, phone, note; creates a request coded `WQ-YYMM-0001` with a secret link; M3-04)
Content: heading; `fields` list 1–4 {`kind` choice (`text`, `long_text`, `phone`, `name`, `email`), `label` text, `example`
text?, `required` bool}; `submit` text; `success` text; `chat` link?; `note` text? (heard, not seen, on a phone);
`consent_text` rich_text?
The request is posted and kept like a `form`'s, so it works without JavaScript and nothing is lost when WhatsApp isn't
there. The WhatsApp button beside it takes along what was typed; without JavaScript it opens with its own words.
Data: writes a submission (owner inbox) and notifies the people who handle messages; `item-request` adds
`helpdesk.services` (`route` on the service template)
Settings: `panel` (`ink`, `brand`, `soft`, `paper`)
Runtime: `forms`
Motion: entrance `rise`

### `faq`: Questions
Where: pages, templates · Today: **simple** `faq` (primitive rows)
Built: `accordion`, `beside-title`, `open-list`
Variants: `accordion` (cards that open; JZ with icons) · `beside-title` (AW services: the title in a narrow column,
plain rows that open beside it, one at a time) · `open-list` (AW guide: always open)
· `side-title-cards` (DT booking: heading column + always-open cards) · `cards-over-photo` (ZY: glass Q&A
cards in a snap rail over a photo)
Content: heading; `items` list 1–40 {`q` text 160, `a` rich_text 2000, `icon` icon?}; `media` media?
(backdrop); `cta` link
Data: static; or the route record's FAQ field (AW services and guides); optional `FAQPage` JSON-LD
Settings: exclusive open, columns, surface, spacing, emit `FAQPage`
Runtime: `core` (disclosure), `carousel` (`cards-over-photo`)
Motion: open / close animated (AW 380 / 350 ms; JZ 400 ms); entrance `rise`; stagger `items`

### `reviews`: Reviews and testimonials
Where: pages, templates · Today: **simple** `reviews` (quotes typed as text)
Variants: `cards` (AW Google reviews, 3 per row, hidden under 3 reviews) · `rating-summary-cards` (DT:
rating summary card + review cards, rail on phones, disclaimer, link to Google) · `quote-screenshot-cards`
(JZ: curated WhatsApp quotes with a tag and a "view the chat" image dialog)
Content: heading; `min_shown` number (AW 3); `disclaimer` text; `cta` link
Data: `reviews.items` (`query`: source owner / Google / curated, rating ≥ N, language, limit); aggregate
rating and count; `AggregateRating` JSON-LD
Settings: columns, show source, show dates
Runtime: `carousel` (phone rail), `overlay` (screenshot dialog)
Motion: entrance `rise` (DT 18 px, 450 ms; cards 420 ms, stagger 60 ms); hover `lift` (DT −3 px, 420 ms)

### `gallery`: Gallery
Where: pages, templates · Today: **block** `gallery` (`mode` `grid` / `slider`, `manifest.py:724`)
Variants: `grid` (Mizan today) · `slider` (Mizan today) · `stories` (DT patient stories: 9:16 row with a
"follow us" link; tilted stagger on phones)
Content: heading; `items` list 1–40 {`media` media, `caption` text?, `link` link?}
Data: static
Settings: columns, ratio, lightbox
Runtime: `carousel`, `gallery` (lightbox)
Motion: entrance `rise`; stagger `items` (DT 0 / 100 / 200 / 300 ms)

### `before-after`: Before and after
Where: pages · Today: **new**
Variants: `compare-slider` (DT needs it; today one composite PNG)
Content: heading; `items` list 1–6 {`before` media, `after` media, `caption` text}
Settings: start position, orientation
Runtime: `gallery` (drag, keyboard, Arabic-aware direction)
Motion: none

### `video`: Video
Where: pages, templates · Today: **block** `video_embed` (YouTube / Maps embeds, `manifest.py:727`)
Variants: `embed` (Mizan today) · `inline` (uploaded file with phone and desktop sources and a poster; JZ
category and grid video tiles need the same media)
Content: heading; `video` media (kind video) or `url` link (embed host); `poster` media
Settings: autoplay muted in view (needs a pause control), loop, ratio
Runtime: `motion` (play in view)
Motion: signature `video-in-view` (JZ plays at 20 % visible, 400 ms fade)

### `team`: Team
Where: pages · Today: **new**
Variants: `person-cards` (DT about: heading column + staff cards)
Content: heading; `limit` number
Data: `staff.public` (`pick` or `query`: role, bookable); photo, name, role, bio, links
Settings: columns, show bio
Runtime: none
Motion: entrance `rise`; stagger `items`

### `contact`: Contact details
Where: pages, templates · Today: **simple** `hours` (free-text address and hours + map link)
Variants: `info-tiles` (AW contact: phone, WhatsApp, email, address with map, hours; DT 4 tiles) ·
`help-panel` (DT booking help: call, email, hours beside a heading) · `quick-cards` (ZY contact cards)
Content: heading; `show` choice set in the owner's order (`phone`, `whatsapp`, `email`, `address` with its map link,
`hours`, `socials`); `hours` list ≤ 7 {`days` text, `time` text}; `note` rich_text
Data: the business profile (PLAN E1-07): only what the owner shows on the site, read by `site/shop_details.py`. Opening
hours are written in the section until the ERP keeps them (ERP-GAPS G27). Later: `branches` when there are several
Settings: columns 2–4 (later: a map in the page)
Runtime: none
Motion: entrance `rise`

### `form`: Form
Where: pages, templates · Today: **block** `form` (fixed name / phone / email / message; inbox `site/forms.py`)
Variants: `stacked` (Mizan today; ZY, JZ contact) · `side-title-card` (DT contact: heading column + form
card) · `beside-contact` (AW contact: info tiles on one side, form on the other)
Content: heading; `fields` list 1–12 {`kind` choice (`name`, `phone`, `email`, `text`, `long_text`,
`choice`, `date`, `consent`), `label` text, `required` bool, `options` list?}; `submit` text; `success`
text; `consent_text` rich_text?; `show` and `hours` as in `contact`, for `beside-contact`
A phone and an email that are both optional: one of them is needed, and the form says so. The phone follows the
country profile (ADR-021 D14) and is kept in E.164. The rules are `site/form_posts.py`, the same with script and without
Data: writes a submission (owner inbox, every answer with its label) and notifies the people who handle messages;
`beside-contact` reads the business profile
Settings: none of its own; the honeypot is always there. Later: owner alert channel
Runtime: `forms`
Motion: entrance `rise`; field focus states

### `notice`: Notice
Where: pages, templates · Today: **new**
Variants: `info` (AW books «مثال» notice) · `example-card` (AW track aside: an illustrated "where is my
code" card)
Content: `icon` icon, `title` text, `text` rich_text, `media` media?, `link` link?
Settings: tone (`info`, `success`, `warning`)
Runtime: none
Motion: none

### `empty-state`: Empty state and not found
Where: templates (core of `not-found`), states of data sections · Today: **block** `empty_state`
(`manifest.py:847`)
Variants: `card-actions` (AW books empty; Mizan today) · `big-number` (AW 404: huge «404» on ink) · `chips`
(ZY 404: number, line, home and search buttons, popular chips) · `simple` (DT, JZ, AW error page)
Content: `icon` icon, `title` text, `text` text, `actions` list ≤ 3 (AW's 404 has three), `chips` list ≤ 8 {link}
The number «404» is the not-found template's own. A site that published none gets the platform's (`site/not_found.py`)
Settings: show search
Runtime: none
Motion: entrance `fade`

### `policy`: Policy
Where: pages · Today: site kit policies are static copy (`activities/*/site_kit.json`, key `policies`)
Variants: `bullets-card` (AW shipping and returns: sections of bullets on a card) · `document` (ZY, JZ
policies)
Content: heading; `topic` choice (`shipping`, `returns`, `warranty`, `privacy`, `terms`, `payments`);
`intro` rich_text; `extra` rich_text; owner sentence templates per generated paragraph
Data: generated from `settings.commerce` (zones with fees and days, free threshold, payment methods,
return days, exchange rules, warranty) so the page, the product-page callouts and the FAQ cannot
disagree (JZ #50; ZY §12)
Settings: which generated parts show
Runtime: none
Motion: none

### `consent-preferences`: Privacy choices
Where: pages (privacy) · Today: **new**
Variants: `toggle-card` (AW: status line, grant / withdraw)
Content: title, status texts, labels
Data: consent cookie; owner analytics ids
Runtime: `consent`
Motion: none

### `section-nav`: In-page tabs
Where: pages, templates · Today: **new**
Variants: `sticky-tabs` (AW services: sticky blurred bar of category pills with scroll-spy)
Content: `source` (the groups of a section on the page, or a list of anchors {label, section})
Data: groups of a bound collection (`helpdesk.services` categories with icons)
Settings: sticky offset (under the header)
Runtime: `core` (scroll-spy), `smooth-scroll`
Motion: tab state 200 ms

### `guided-picker`: Guided picker
Where: pages, templates · Today: **new**
Variants: `chips-to-offer` (AW services «إيه مشكلة جهازك؟»: pick a symptom, see the best fitting service
with price, duration and warranty, and the list below dims non-fits)
Content: heading; `options` list 2–16 {`label` text, `icon` icon, `targets` list of records (ordered: first
is "best")}; `result` labels (`best`, `fits`)
Data: records from any collection (`helpdesk.services` here); price, duration, warranty from the record
Settings: which collection section on the page it drives
Runtime: `core`
Motion: AW: non-fits to 60 % opacity over 300 ms; flags `offer-in` 380 ms, panel 420 ms

### `size-guide`: Size guide
Where: pages, template `product` (part link opens it as a sheet) · Today: **new**
Variants: `table` (ZY size-chart page; replaces ZY's image chart) · `finder-card` (ZY home: height + weight
→ size, on a card over a photo) · `chart-and-finder` (JZ dialog: chart per colour, reference-brand finder,
how to measure)
Content: heading; `how_to_measure` media + rich_text; labels
Data: size charts and fit rules per product type, and reference-brand conversion (ERP-GAPS); the result
links to the listing with the size filter applied (ZY)
Settings: units (cm / in), show finder
Runtime: `forms`, `overlay`
Motion: result `rise` (ZY 400 ms)

### `lookbook`: Shop the look
Where: pages · Today: **new**
Variants: `editorial-mini-cards` (ZY: editorial photo + sticky side column of the pictured products)
Content: heading; `media` media; `products` (data slot)
Data: `inventory.products` (`pick`, ≤ 6)
Settings: media side
Runtime: `cart` (quick add)
Motion: entrance `rise`; stagger `items` (ZY 60 ms)

## 5. Collection sections (data-bound, on pages and templates)

### `product-rail`: Products
Where: pages, templates · Today: **block** `product_rail` (`source` `new` / `category`, limit 3–12);
**simple** `products`, `category`; **built** `compact`, from `inventory.category_rows` (the repeat per category
below; the newest products where no category has three to buy) or `inventory.shop_products` (newest or picked)
Variants: `rail` (ZY rail with arrows; AW related; JZ recommended; Mizan today) · `compact` (AW home
category rows: mini cards, «تبدأ من {category.min_price}», «عرض الكل») · `tabs` (JZ «DENIM PICKS»: one tab
per set, sliding underline) · `mini-rows` (JZ «in your size» rows in the cart and the added popup) ·
`grid` (AW guide products: 4 mini cards)
Content: heading; `sets` list 1–6 {`label` text, `binding`}; `rail` and `grid` draw the first set, `tabs`
all of them; `card` style (§2)
Data: `inventory.products` with modes `query` (category, brand, tag, sort, in stock), `pick`, `context`
(`related`: same category, ±40 % price, linked guides; `cart_context`: same category and size, in stock, not
in the cart, JZ #41), `recent` (visitor's recently viewed, hidden when empty), and the setting **repeat per
category** (AW: the first 3 categories with ≥ 3 products, 5 cheapest in stock each)
Settings: limit, card style, arrows, see-all link
Runtime: `carousel`, `cart`, `saved` (recently viewed)
Motion: hover per card (ZY `lift` −4 px 250 ms + `zoom` 1.03 / 700 ms + alternate photo; AW `zoom` 1.04 /
700 ms); entrance `rise` + stagger `items` (ZY 60 ms, cap 6); JZ `tab-underline` 500 ms

### `category-nav`: Categories
Where: pages, templates · Today: **block** `category_tiles` (name, address word and count, no image,
`INV/storefront/catalog.py:486-491`); **simple** `categories`; **built** `photo-strip`, from
`inventory.category_photos` (the category's own photo, else the one of its newest product that has one, else an icon)
Variants: `photo-strip` (AW home: round on phones, squares from 640 px, 7 columns from 1024 px) · `pills`
(AW shop pills; JZ «Find your fit» chips) · `photo-cards` (AW categories page with counts; ZY and JZ
collections pages; Mizan today) · `circles` (ZY story circles with a ring) · `tall-glass-label` (ZY tall
tiles with a glass label) · `media-label-bar` (JZ tall video or photo cards with a label bar)
Content: heading; `items` mode `auto` or a list ≤ 24 {`target` (category, page or link), `media` media
override, `label` text override}
Data: `inventory.categories` (all, or children of one, with counts and images); auto mode can be generated
from a product field such as cut (JZ)
Settings: show counts, active state on the current category, trailing link
Runtime: none (CSS snap)
Motion: hover ring / `zoom` (ZY 1.04 / 800 ms); JZ video plays in view

### `service-menu`: Services
Where: pages, templates (core of `service-list`) · Today: **block** `services_catalog` (published Help Desk
offerings, name always, description and starting price when consented); **simple** `services`; **built**
`compact-priced` (with a dark bar over the cards and two buttons under them) and `spot-tiles`, from
`helpdesk.service_prices`
Variants: `grid` (AW services: cards with price, duration, button) · `grid-flagship` (AW: first item large on
a photo) · `spotlight-band` (AW data recovery: one category as a full-bleed ink band with tips) ·
`compact-priced` (AW home on phones: 2 columns with price rule) · `spot-tiles` (AW home on desktop: small
tiles in a rail) · `alternating-rows` (DT treatments: zig-zag photo and text, number, rule, «Explore»; rail
on phones) · `call-only-cards` (DT special services: a call button instead of booking) · `detail-cards`
(DT services page: one full card per service, each an anchor)
Content: heading; `group_by` choice (`none`, `category`); `search` bool (instant filter, AW); labels
(`from`, `book`, `call`, `details`)
Data: `helpdesk.services` (`query` by category, flags; `pick`): name, summary, photo, price rule (number,
«from», text), duration, warranty, icon, flags `featured`, `popular`, `flagship`, `spotlight`,
`booking_mode` (`online`, `call`, `request`), `show_on_home`, `home_order` (AW slug slots and DT fields
become these, ERP-GAPS)
Settings: columns, card style, show prices
Runtime: `core` (instant filter with the Arabic normaliser; `guided-picker` states `best | match | dim`)
Motion: hover `lift` (AW shadow 250 ms, transform 400 ms), pointer `spotlight` (AW 350 ms), `tilt` on the
flagship; DT `hover-rule-grow` and `zoom` 1.8 s

### `article-list`: Articles
Where: pages, templates (core of `article-list`) · Today: **new** (no content records; [ERP-GAPS.md](ERP-GAPS.md) G28)
Variants: `icon-cards` (AW guides strip: icon + title, 3 or 4 across) · `cards` (DT posts: cover, category,
title, excerpt; ZY, JZ blogs) · `grouped` (AW guides page: grouped by category with filter chips)
Content: heading; `group_by` choice; `filter_chips` bool; labels
Data: `content.articles` (`query` latest / category / tag; `context` linked to the route record; English
pages list only articles with English, AW)
Settings: columns, limit, show dates
Runtime: none
Motion: entrance `rise`; press `tap`

### `facts-list`: Facts and prices
Where: pages, templates · Today: **new**
Variants: `definition-grid` (AW book facts: two-column label / value) · `price-rows` (AW service page price
list: name, price, note)
Content: heading; `items` list 1–30 {`label` text, `value` token text | money, `note` text?}
Data: static; or fields of the route record (service price lines, product facts)
Settings: columns
Runtime: none
Motion: none

## 6. Template cores and their parts

Each core is locked on its template (ADR-021 D6). Parts can be hidden and reordered where marked optional.

### `product-listing`: Product listing
Template: `shop`, `category`, `brand` · Today: **block** `product_listing` (12 or 24 per page, filters
on / off, sort, scope all / route)
Variants: `sidebar` (AW filters beside the grid; JZ collapsible sidebar ≥ 960 px; Mizan today) ·
`toolbar-sheet` (ZY sticky glass chip bar + filter sheet; JZ sticky bar + drawer; AW phones' bottom sheet) ·
`featured-first` (ZY: first card spans 2 × 2 from 990 px)
Parts: grid (required), empty state (required), filters, sort, chips of active filters, count, search in
results, pager (`pages`, `load-more` (JZ), `infinite` on phones with restore), promo tiles (JZ video tile
at a grid position)
Content: titles, labels, `promo_tiles` list ≤ 3 {media, link, position}
Data: `inventory.products` scoped by the route; facets from typed attributes, variant options (size,
colour), brand, price, sale, availability, each with counts (§9 C10, C11); URL state
Settings: columns per breakpoint, page size, default sort, card style
Runtime: `listing` (filters and paging without reload), `cart`, `saved`
Motion: JZ `veil` 500 ms while results swap; facet `accordion` 400 ms; chip select 150–300 ms

### `product-main`: Product page
Template: `product`, `digital-product` · Today: **block** `product_detail` (related on / off, WhatsApp on /
off)
Variants: `split` (AW: gallery start, buy box end; Mizan today) · `stacked-gallery` (JZ two-column photo
grid; ZY mosaic, both beside a sticky buy box) · `full-bleed-sheet` (ZY phones: full-bleed snap gallery with
a counter, info card overlapping it; offered as `variant_phone`) · `digital` (AW books: object start, formats
end)
Parts and their styles:
- gallery: `swipe-thumbs-lightbox` (AW: snap, dots, thumbs, magnifier 1.9×, lightbox), `snap-counter` (ZY
  phones), `mosaic` (ZY desktop), `two-col-grid` (JZ desktop); shows the chosen colour's photos (JZ)
- heading: brand, condition, title (h1), SKU (JZ), up to 4 spec chips (AW)
- price: plain, compare-at, after promotion (JZ), promotion note (JZ lime box)
- availability: in stock, on order with date, low stock «باقي N» (JZ thresholds), out of stock with notify-me
- variant picker: `pills` (ZY), `chips-swatches` (JZ size chips + photo swatches, crossed-out sizes per
  colour, «اختار المقاس» validation), `rows` (AW book formats with their own action)
- quantity, primary action: buy box style `cart` (add, then the drawer), `order-now` (inline cash-on-delivery
  form with governorate and live fee), `buy-bar` (phones: `action-bar`); a new shop starts with `cart` and
  `buy-bar` (owner, 25 Dec 2026)
- secondary: wishlist, compare, share, WhatsApp order, size guide link
- delivery estimate (zone fee and days, plus the product's lead time when it is sold to order, AW; ERP-GAPS G35), payment methods, policy summary (warranty, returns), trust
  badges (`trust-strip` style), short description
- details: `collapsible` (AW specs table, box contents, description; accordions on phones, open on desktop),
  `accordion-card` (ZY), `tabs-accordion` (JZ: tabs ≥ 960 px)
Data: `inventory.products` (`route`) with variants, attributes, brand, media per option, stock state, lead
days; `settings.commerce`; `promotions.active`; digital formats and grants (AW)
Runtime: `gallery`, `cart`, `saved`, `share`, `forms` (order-now)
Motion: AW dots 150 ms; add button check for 2.5 s then the drawer; JZ `lightbox-zoom` 333 ms; ZY
`chip-select`, `pop` on the heart (450 ms), `success` green 200 ms; shared-element transition from the
clicked card (ADR-021 D9)

### `search-results`: Search results
Template: `search` · Today: **partial**, the listing with `q` (`INV/storefront/catalog.py:61-76`)
Variants: `grid` (ZY field + H1 with count + grid + popular chips when empty; JZ with facets) ·
`type-tabs` (AW search covers products, services and guides; results grouped by type)
Parts: results (required), empty state (required), type tabs, facets
Data: the site search index (§9 C7)
Runtime: `search`, `listing`
Motion: as `product-listing`

### `cart`: Cart
Template: `cart` · Today: **block** `cart` (form posts, `WAPI/public_cart.py`)
Variants: `lines-summary` (AW, ZY, JZ: lines + summary card)
Parts: lines (required: photo, name, options, stepper, remove; JZ line edit «غيّر المقاس أو اللون»),
totals (required), checkout action (required), notes (AW keeps them for checkout), free-delivery progress,
promotion progress and savings (JZ), upsell (`product-rail` `mini-rows`), WhatsApp order
Data: `cart`; `settings.commerce`; `promotions.active`
Runtime: `cart` (stepper, swap variant without reload)
Motion: progress width (AW 500 ms; JZ 200 ms)

### `checkout`: Checkout
Template: `checkout` · Today: **block** `checkout` (name, phone, address, notes; cash on delivery only)
Variants: `three-steps` (AW one page in three steps: contact, fulfilment, payment; summary aside; total
jump link on phones) · `one-page` (ZY, JZ hosted checkouts: contact, governorate, address, method)
Parts: contact (required), fulfilment (delivery zone by governorate, pickup) (required), payment (required),
summary (required), submit (required), notes, account hint, terms, marketing opt-in (unticked by default;
JZ pre-ticks it)
Content: step titles, labels, hints, placeholders
Data: `cart`; `settings.commerce` (zones, fees, days, methods with instructions, per-method discount, JZ);
country phone rules (ADR-021 D14)
Runtime: `forms` (validation; focus the first error; phone rules)
Motion: active step outline 250 ms (AW)

### `order-status`: Order
Template: `order` · Today: **partial**, the checkout success copy and `account_orders` statuses
Variants: `ticket-rail` (AW: confirmation band, receipt card with punched hole, status badge, rail, lines,
totals, payment instructions, WhatsApp) · `simple` (Mizan today)
Parts: confirmation (on `?new=1`), status (required), lines (required), totals (required), payment
instructions (required for manual methods), downloads (digital), rate-us (`cta-band` `review-request`),
WhatsApp
Data: the order by code + secret token (ADR-021 D15); stages from the order record type
Runtime: `analytics` (`purchase` once per order code)
Motion: AW rail fill 900 ms after 200 ms; current dot ping 1.2 s × 2

### `booking-form`: Booking
Template: `booking` · Today: **partial**, `service_request` (name, phone, service, note → Help Desk
enquiry)
Variants: `stepped-live-summary` (AW repair: 4 steps (device, problem, contact, review) with a live summary
card and a progress line) · `hero-form-card` (DT: hero copy beside a card with service, date, live slots and
contact)
Parts: steps (required), summary (required), submit (required), slot picker (appointments), device fields
(repair), custom fields of the activity variant (DT teeth; electronics IMEI and accessories)
Content: step titles, labels, hints, `done` copy with `{code}`
Data: `helpdesk.services` or `appointments.services`; `appointments.slots` (`?date=` → times, "no slots" vs
"all taken"); creates a ticket (`WR-`), request (`WQ-`) or appointment with a secret link
Runtime: `forms` (stepped forms, live summary, slot picker)
Motion: step change `fade-rise`; progress line

### `status-lookup`: Find my order or ticket
Template: `track`, account claim · Today: **block** `maintenance_track` (code + phone; one-time result token,
`WAPI/public_track.py:137`)
Variants: `code-and-secret` (AW track: code + phone, help aside) · `claim` (AW account: attach a past record
to the account with its code and token)
Content: heading, labels, `not_found` text
Data: the record types the workspace has (orders, tickets, requests, appointments)
Runtime: `forms`
Motion: none

### `status-tracker`: Ticket
Template: `ticket` · Today: **partial**, the `maintenance_track` result (device, current step, public note)
Variants: `ticket-rail` (AW: 6-step rail, record facts, quote approve / decline slip) · `dated-log` (AW
timeline of events) · `example` (AW home bento: sample data, no record)
Parts: status rail (required), record facts (required), quote approval, timeline, rate-us, WhatsApp
Data: `repairs.tickets` (or any record type with stages; §9 C14) by code + secret token
Runtime: `forms` (approve / decline)
Motion: rail fill and ping as `order-status`

### `service-main`: Service page
Template: `service` · Today: **new** (no service detail route; DT uses anchors on one page)
Variants: `header-price-aside` (AW: header with price, body with price list and FAQ, sticky aside with the
request form)
Parts: title and price rule (required), primary action (required: book, request, call), price list
(`facts-list`), FAQ, related services, related articles
Data: `helpdesk.services` (`route`)
Runtime: `forms`
Motion: as the sections it embeds

### `article-main`: Article
Template: `article` · Today: **new**
Variants: `content-sticky-aside` (AW guide: narrow header, body with heading anchors, table of contents as
`<details>` on phones and a sticky aside with a CTA on desktop, linked products, FAQ, related guides)
Parts: title (required), body (required), TOC, aside CTA, linked products (`product-rail` `grid`), FAQ,
related (`article-list`), author, reading time
Data: `content.articles` (`route`)
Runtime: `smooth-scroll` (anchors offset by the header, AW −88 px)
Motion: reading progress (chrome)

### `account`: Visitor account
Template: `account` (modes: hub, sign-in by a WhatsApp code, dashboard, profile with optional email, orders,
bookings, tickets, requests, downloads, addresses, saved; no passwords, ADR-021 D15) · Today: **block** `account` (phone code), `account_addresses`,
`account_orders`, `account_wishlist` (`manifest.py:753-793`)
Variants: `card-on-band` (AW: the form card over the page band) · `card-centered` (DT; the hosted ZY/JZ
sign-in) · `hub-list` (AW `/me` on phones: grouped menu rows with the sign-in card, language and theme)
Content: per mode titles, labels, empty and error copy
Data: visitor session; the customer's orders, appointments, tickets, requests, downloads, addresses, saved
products (ADR-021 D15); verified contacts (DT)
Runtime: `forms`
Motion: none

### `saved-products`: Saved products
Template: `wishlist`; group `overlays` (sheet) · Today: **block** `account_wishlist` (signed-in only)
Variants: `grid` (AW wishlist page) · `sheet` (ZY end-side sheet of mini cards)
Content: heading, empty copy, labels
Data: `saved` (guest list merged into the account on sign-in, §9 C16)
Runtime: `saved`, `cart`
Motion: overlay `side-drawer` for the sheet

### `comparison-table`: Compare
Template: `compare` · Today: **new**
Variants: `sticky-labels` (AW: sticky label column; rows price, availability, delivery, then every
attribute any compared product has)
Content: heading, labels
Data: `saved` compare list (≤ 3); typed attributes (§9 C10)
Runtime: `saved`
Motion: none

## 7. Where each site's pages land

| Site page | Sections, in order (type / variant) |
|---|---|
| AW home | `hero/split-paths` · `cta-band/thumbs-band` · `link-cards/intent-grid` · `bento/feature-tiles` (desktop) or `service-menu/compact-priced` + `link-cards/link-bar` + `link-cards/two-up` (phones, by `show_on`) · `category-nav/photo-strip` · `product-rail/compact` (repeat per category) · `request-form/chat-prefill` · `cta-band/icon-text-buttons` · `steps/numbered-columns` · `article-list/icon-cards` · `trust-strip/icon-strip` · `rich-text/split-heading` · `features/big-word-rows` · `reviews/cards` · `cta-band/centered-buttons` |
| AW services | `hero/promise-side-panel` + `guided-picker` · `section-nav/sticky-tabs` · `service-menu/grid`, `grid-flagship`, `spotlight-band` (per category) · `steps/numbered-cards` · `features/big-word-grid` · `rich-text/split-heading` · `article-list/icon-cards` · `faq/accordion` · `cta-band/brand-grid` |
| AW repair, track, ticket | `page-header/band-photo` · core `booking-form/stepped-live-summary`; `page-header/band` · core `status-lookup` + `notice/example-card`; core `status-tracker/ticket-rail` + `dated-log` + `cta-band/review-request` |
| DT home | `hero/photo-bottom-text` · `marquee/words` · `rich-text/statement` · `stats/counters-row` · `service-menu/alternating-rows` · `service-menu/call-only-cards` · `image-with-text/side-by-side` (later `before-after`) · `image-with-text/portrait-quote` · `reviews/rating-summary-cards` · `gallery/stories` · `cta-band/centered-buttons` |
| DT booking | core `booking-form/hero-form-card` · `contact/help-panel` · `faq/side-title-cards` |
| ZY home | `hero/glass-card-over-photo` · `category-nav/circles` · `product-rail/rail` · `category-nav/tall-glass-label` · `lookbook/editorial-mini-cards` · `size-guide/finder-card` · `product-rail/rail` · `cta-band/rounded-dark` · `product-rail/rail` (recent) · `faq/cards-over-photo` |
| ZY product | core `product-main/stacked-gallery` (phone `full-bleed-sheet`) with `trust-strip/rows`, details `accordion-card` · `product-rail/rail` (related, recent) · `action-bar/floating-glass` |
| JZ home | `hero/slideshow` · `category-nav/media-label-bar` · `product-rail/tabs` · `reviews/quote-screenshot-cards` · `product-rail/tabs` · `image-with-text/tinted-band` |
| JZ collection | `announcement-bar/strip` (promotion) · `page-header/simple` · `category-nav/pills` · core `product-listing/toolbar-sheet` (sidebar on desktop) with a video promo tile and load more |

## 8. Motion presets, merged

Measured values from the four sites, mapped onto ADR-021 D9's slots. Theme tokens set the timings; the
values below are the reference each theme copies.

| Slot | Preset | AW | DT | ZY | JZ |
|---|---|---|---|---|---|
| entrance | `fade` | 800 ms | 0.45 s | – | – |
| entrance | `rise` | 32 px, opacity 800 / transform 1000 ms, `(.16,1,.3,1)` | 60 px over 1.4 s, same curve ("cinematic") | 14 px, 450 ms | 40 px, 500 ms (shipped, switched off) |
| entrance | `slide` | – | ∓40 px, 1.4 s | – | – |
| entrance | `line-reveal` | lines 118 %, 1000 ms, 90 ms per line | – | – | – |
| entrance | `scale`, `clip-reveal` | – | scrub .9 → 1; inset 15 % → 0 | – | – |
| stagger | `items` / `menu` | 80 ms; menu 45 + 40 ms | lists of delays (0 / 150 / 300 / 450) | 60 ms, cap 6 | 67 ms |
| hover | `lift` | – | −3 px, 420 ms | −4 px + shadow, 250 ms | – |
| hover | `zoom` | 1.04, 700 ms | 1.03–1.05, 1.8–2 s | 1.03 / 700, 1.04 / 800 ms | – |
| hover | `alt-photo` | – | – | second photo fades in | second photo, 300 ms |
| hover | `arrow-nudge`, `underline-grow` | arrow 300 ms | underline + tracking 600 ms; rule 3 → 5 rem | – | button fill 300 ms |
| scroll | `photo-settle` | 1.12 → 1 | Ken Burns 1.1 → 1 over 12 s | 1.06 → 1 over 1.4 s | – |
| scroll | `parallax-soft` | – | 6 % scrub | 18 % on exit, desktop | – |
| pointer | `tilt`, `spotlight`, `magnetic` | 4° / 5°, 600 ms; 24 rem; .18 / .3 | – | pointer light 160 px on glass | – |
| signature | `marquee`, `ticker`, `autoplay`, `counter`, `video-in-view`, `book-3d` | book turn 500 ms | marquee 30 s; counter 1.5 s | ticker 9 s | slideshow 5 s, fade 300 ms; video at 20 % |
| overlay | `side-drawer` / `bottom-sheet` | 360 ms + backdrop 250 ms | – | 320 in / 200 out, `(.32,.72,0,1)` | 500 ms |
| overlay | `full-screen`, `dropdown`, `drill-down`, `lightbox`, `toast` | search 220 ms; toast 250 / 400 ms | menu height 500 ms; panel 220 / 160 ms | top sheet −16 px; swipe ≥ 70 px | drill 500 ms; lightbox 333 ms |
| chrome | `glass-on-scroll`, `condense`, `hide-on-scroll` | 0–120 px; app bar 64 px, 260 ms | 80 / 200 px, 700 ms | background at 40 px, 300 ms | not sticky |
| page | `fade-rise`, `title-swap`, `shared-element`, `phone-push` / `pop` / `tab` | 150 / 320 + 60 ms; 380 ms; 420 ms; 260 / 300 ms; 120 / 180 ms | click progress bar only | none | leave overlay 300 ms (`fade`) |
| press | `tap` | .96, 120 ms | – | .9, 120 ms | – |

Component motions that are not owner choices (they belong to the runtime part): stepper and chip
selection (150–300 ms), heart `pop` (ZY 450 ms), "pick a size" `shake` (ZY 450 ms), added `success` (ZY
200 ms), image `shimmer` (AW 1.3 s, ZY 1.2 s), busy line (JZ 1.4 s), rail ping (AW 1.2 s), tab underline (JZ
500 ms), accordion height (AW 380 / 350 ms, JZ 400 ms), progress width (AW 500 ms, JZ 200 ms).

Bugs not to copy: AW home tiles lose their `rise` to a utility class; AW rows set `--i` and never stagger;
AW never animates history back and closes the menu, search and toasts instantly; DT runs four scrubbed
tweens and a `clip-path` per smooth-scroll frame (p50 33 ms per frame on home); DT's marquee runs empty in
Arabic; JZ's autoplays ignore reduced motion.

## 9. Generic capabilities that replace every "too custom" item

Each row names the custom items it replaces, where it lives, and what exists in Mizan on master (`d4422aeb`)
(**no**, **partial**, **yes**). Effort and order are in [ERP-GAPS.md](ERP-GAPS.md) and [PLAN.md](PLAN.md).

| # | Capability | Replaces (source) | Lives in | Exists today |
|---|---|---|---|---|
| C1 | Section types with variants over one content schema | every "same content, different design" (ZY §13), AW's 135 variant rows, DT's `split-heading` layout repeated in 9 sections | site registry (ADR-021 D3) | **no**: rows are anonymous primitives (`framework/manifest.py:657-893`); Simple guesses a section from its shape (`system/erp/frontend/src/platform/site/simple/edit/editModel.ts`) |
| C2 | Visibility per device and a phone variant, rendered once and switched by CSS | AW home's User-Agent switch (H4 / H14) | section `show_on`, `variant_phone` | **partial**: `visible` and device settings for padding, gap, columns and stack only (`site/render.py:1668-1721`) |
| C3 | Motion presets per section, timings from the theme | AW tilt, spotlight, magnetic, rise, line reveal; DT GSAP scrubs, count-up, Framer; ZY reveals; JZ reveal switched off | theme tokens + `motion` runtime | **partial**: 4 entrance keyframes on load (`manifest.py:897`); phone overrides dropped |
| C4 | Page transitions and soft navigation | AW view transitions; JZ leave overlay; DT click bar | `nav` runtime | **no** |
| C5 | Overlay manager (enter and exit, focus, back closes) | AW drawers and sheets; ZY `<dialog>`s; JZ drawers and popup; DT menu | `overlay` runtime | **no**: phone menu is `<details>` (`site/render.py:2246`) |
| C6 | Smooth scrolling as a theme switch | AW and DT Lenis | `smooth-scroll` runtime | **no** |
| C7 | Site search index (products, categories, services, articles; Arabic normaliser; suggestions) | AW header combobox, full-screen search, services instant filter; ZY search sheet; JZ suggestions | platform search endpoint + `search` runtime | **partial**: header search box sends `GET` to a listing (`site/service.py:606-624`); listing `q` filter (`INV/storefront/catalog.py:61-76`) |
| C8 | Fact tokens and show-if rules bound to settings | ZY facts typed into copy; JZ contradictions; AW `{if:cod}` trust rows | `token text` kind, `show_if` | **no** |
| C9 | Policies generated from settings | AW shipping and returns; ZY and JZ policies | `policy` type + commerce settings | **partial**: static policy copy in site kits (`activities/*/site_kit.json`, key `policies`); warranty and returns lines as free text (`site_promises`, `site/delivery.py:28-31`) |
| C10 | Typed attributes per category → facets, spec chips, compare rows | AW hard-coded spec keys and English regex normalisers (S4); JZ facets | inventory | **partial**: untyped workspace-wide specs (`INV/models/product.py:133-158`), no attribute facets |
| C11 | Product variants (options × values, own SKU, price, stock, photos) | ZY size × colour; JZ 966 variants with one SKU per colour; AW book formats | inventory | **no** ([ERP-GAPS.md](ERP-GAPS.md) G9) |
| C12 | Guided picker over any collection | AW problem finder | `guided-picker` type | **no** |
| C13 | Stepped forms that create records (code format, secret link, messages, WhatsApp hand-off) | AW repair booking, service request | `forms` runtime + module record types | **partial**: `service_request` → Help Desk enquiry; tickets are created by staff only (`site/maintenance.py`) |
| C14 | Stages per record type, set by the activity variant (status → step, terminal states, quote approval) | AW ticket and order rails; DT appointment statuses | module pipelines (ERP-GAPS) | **no**: fixed tuples (`site/models.py:166`, `GEN/storefront/service.py:13`, `GEN/helpdesk/enquiries.py:164`) |
| C15 | Cart without reload, server cart fragments, swap a line's variant | AW drawer; ZY drawer swap; JZ line edit | `cart` runtime + JSON answers on `WAPI/public_cart.py` | **partial**: cart works by form posts |
| C16 | Saved products: guest wishlist merged on sign-in, recently viewed, compare | AW, ZY, JZ | `saved` runtime + site tables | **partial**: signed-in wishlist only (`site/models.py:265-285`) |
| C17 | Recommendation modes: related, cart context, repeat per category | AW related (±40 % price) and category rows; JZ «in your size» | providers (`context`) | **partial**: a related row inside `product_detail` |
| C18 | Size charts and fit rules per product type, reference-brand conversion | ZY size finder and image chart; JZ size guide dialog | inventory + `size-guide` type | **no** |
| C19 | Promotions (tiered, dated, eligibility) and a discount per payment method | JZ New Year offer and prepaid −5 % | commerce | **no** live engine; coupons only in the suspended module (`GEN/storefront/models.py:120-136`) |
| C20 | Manual payment methods with instructions and owner confirmation | AW InstaPay, Vodafone Cash, card on delivery | commerce settings (ADR-021 D13) | **no**: cash on delivery hard-coded (`WAPI/public_cart.py:627-628`) |
| C21 | Delivery zones by governorate with fee, days and free threshold | AW Suez home zone; ZY and JZ governorates | site delivery, extended | **partial**: zones with fee, `free_above` and days (`site/models.py:144-160`); no regions |
| C22 | Digital delivery (private files, expiring grants) and notify-me lists | AW books (formats, free download, notify me); ZY back-in-stock app | commerce + private files | **no** (private file storage exists, `framework/files.py:306-344`) |
| C23 | Reviews: owner-entered, curated testimonials, Google Business Profile sync | AW and DT Google reviews; JZ WhatsApp quotes | `reviews` module | **no**: typed quotes only |
| C24 | Appointments: services with duration, staff, weekly schedule, exceptions, public slots | DT booking | appointments (on `healthcare_clinic`) | **partial**: staff-only clinic scheduling (`activities/healthcare/modules/healthcare_clinic/models.py:62-104`) |
| C25 | Typed custom fields on bookings, tickets and customers, with an activity editor | DT dental chart; electronics IMEI and accessories | `framework/fields.py`, extended | **partial**: fields from activity variants only; the owner API was removed (`platform/settings/designer.py:1-6`) |
| C26 | Contact verification by one-time code (WhatsApp, SMS, email) | DT verify contacts; ZY and JZ email codes | platform | **partial**: phone code; by default the owner reads the code and tells the visitor (`site/code_sender.py`) |
| C27 | Structured hours with exceptions; branches | DT contradicting hour texts; AW business hours | settings + branches | **no**: free text (`site/simple/sections.py:62-63`) |
| C28 | Menus driving header, mega menu, drawers, footer and tab bar | DT, JZ mega nav, AW nav | site document | **partial**: header links and footer columns in `site_settings` (`site/service.py:524-774`) |
| C29 | Category photo, English name and slug; brand logo and page | AW `categoryPhoto()` slug map; ZY and JZ tiles | inventory | **partial**: `Category.image_url` with no ERP field and no English name (`INV/models/product.py:13-24`) |
| C30 | Per-language addresses with redirects | JZ translated handles (and its wrong «نحيف») | site routes | **no** |
| C31 | Newsletter list with consent | ZY, JZ footers | site + contacts | **no** |
| C32 | Consent and analytics (own counters; GA4 and Meta Pixel after consent) | AW GA4 with consent; ZY and JZ trackers | `consent`, `analytics` runtime | **no** for shop sites (`platform/site_analytics` counts Mizan's own site) |
| C33 | Responsive images and inline video (widths, WebP/AVIF, intrinsic size, phone source, poster) | every site; JZ 11 MB of home video | media pipeline | **no**: uploads stored as sent (`site/media.py:30-31`) |
| C34 | Import Markdown into sections | AW about page built from Markdown | editor helper | **no** |
| C35 | Dismissible notice, intro splash, seasonal effect | JZ app banner and snow; DT splash | overlay types | **no** |
| C36 | Assistant with booking actions | DT chatbot | later module | **no** |
| C37 | Before and after comparison | DT composite PNG | `before-after` type | **no** |
| C38 | Presentation flags on records (featured, popular, flagship, spotlight, icon, call-only, show on home, home order) | AW slug slots; DT `booking_mode`, `show_on_home` | Help Desk services fields | **partial**: publication consent on offerings (`GEN/helpdesk/storefront/provider.py`) |
| C39 | Stock states: low stock thresholds, lead days for products sold to order (ERP-GAPS G35), on-order dates | JZ «باقي N»; AW delivery estimate | inventory | **partial**: one rule for in stock / available to order / out of stock (`INV/storefront/stock.py:25-41`) |
| C40 | Quick view and order-now (a compact product core in a sheet; inline cash-on-delivery form) | JZ quick view; the Egyptian order-now pattern | `product-main` parts | **no** |
| C41 | System strings the owner can edit per language | JZ rewrites "cart" to "bag" with a script | site document | **no** |

## 10. Not rebuilt

- Stub and placeholder pages: JZ's eight heading-only pages, `/pages/swatch-tool`, `/pages/app`; the
  placeholder blog art; the demo text in JZ's contact form.
- Owner HTML, CSS or JavaScript blocks (owner decision). Today's `html` block (`manifest.py:890`, sanitised
  markup) goes with the schema-1 reset.
- Back-office screens that the sites ship in their public bundles (DT doctor dashboard): they belong in the
  ERP ([ERP-GAPS.md](ERP-GAPS.md)).
- Each site's bugs, listed in its inventory (AW §11, DT §8, ZY §14, JZ §14):
  Arabic pages without right-to-left layout (JZ), English policies on Arabic pages (ZY), stock numbers in
  public page data (JZ), pre-ticked marketing opt-in (JZ), forced popups (JZ), English-only titles in every
  language (DT).

## 11. Tally

| Group | Types | Variants |
|---|---|---|
| Header group | 4 | 11 |
| Phone group | 3 | 8 |
| Footer group | 4 | 13 |
| Overlays | 13 | 23 |
| Page sections | 28 | 82 |
| Collection sections | 5 | 24 |
| Template cores | 14 | 29 |
| **Total** | **71** | **190** |

Types whose variants cite each site: AW 55, ZY 34, JZ 34, DT 27; 39 types are used by two or more
sites. 37 of the 71 types have something doing the job in Mizan today (a block, a Simple kind or
chrome); none of them stores a section type or a variant, so all are rebuilt on the new registry. The
order in which they are built is in [PLAN.md](PLAN.md).
