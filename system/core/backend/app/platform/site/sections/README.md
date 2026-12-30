# Section types

The registry of section types for schema-2 site documents (ADR-021 D2, D3, D5). Each type has one
content schema; its variants are layouts that read the same content, so switching a variant never
loses anything.

| File | Holds |
|---|---|
| `kinds.py` | The content and settings kinds (`Text`, `RichText`, `Media`, `Link`, `List`, …): checks, rich-text cleaning, JSON Schema. |
| `declare.py` | `SectionType`, `Variant`, `Slots`, `DataSlot` and the checks on a declaration. |
| `registry.py` | Finds the types in their folders; `registry().available(active_modules)`. |
| `validate.py` | One stored section: `section_problems`, `clean_section`, `switch_variant`, `hidden_fields`, `upgrade_section`. |
| `schema.py`, `router.py` | `GET /site/sections`: the registry as JSON Schema plus editor hints. |

## Adding a type

A folder named after the type id with `-` written as `_` (`rich-text` → `rich_text/`), here for a
platform type or in `<module>/site/sections/` for a module's (offered only while the module is active):

- `__init__.py` (empty) and `section.py` defining `SECTION = SectionType(...)`;
- `presets/<id>.json`: `{name: {ar, en}, variant, content, settings}`, at least one;
- `fixtures/v<version>.json`: one whole section per schema version, kept when the version goes up;
- `<variant>.html`: one Jinja template per current variant (a missing one makes the type broken),
  plus optional `section.css` and `<variant>.css` written against the `--mz-*` tokens. A page
  links them as one file per type, `/_m/<hash>/<folder>.css`, after the base `/_m/<hash>/base.css`
  (`site/runtime_files.py`).

`tests/test_site_sections.py` checks every type: its declaration, that each fixture upgrades to the
current version and passes the publish checks, that each preset is publishable and stored clean,
and that switching to any variant and back keeps the content byte for byte.
`tests/test_site_assemble.py` draws every variant of every type in Arabic and English.

To look at a type, open the variant gallery on the website API in development: `/_dev/sections`
(`site/gallery.py`). It draws every type × variant × state from the newest fixture, with links that
switch theme, language and width. `/_dev/sections/frame?lang=en&only=<type>--<variant>--<state>`
draws one entry alone, for screenshots; a part of a group is drawn in its group, over example sections. A declared state the gallery cannot draw is listed in red.

## Variant templates

The page assembler (`site/assemble.py`) renders a template in a sandboxed, autoescaped Jinja
environment with undefined names refused. A template receives:

| Name | Holds |
|---|---|
| `c` | The content fields, `None` for those the variant does not render; lists cut to its `items_max`. |
| `s` | `id`, `type`, `variant`, `settings` (defaults filled in) and `data` (slot → provider rows). |
| `h` | The heading tag of each declared heading (`h.title`, `h["items.q"]`), one level up in the section that holds the page's `h1`. |
| `ids` | `base` and `title`: ids unique on the page (the phone variant gets its own). |

The site's own parts (header, phone bars, footer) also ask the page, through the macros of
`_partials/chrome.html` where they can: `brand(on_dark)` (the logo, linked home), `menu(name)` (a menu's links
that lead somewhere), `action(name)` (account, saved, compare, cart, whatsapp, phone, with the visitor's
count), `search_target()`, `other_languages()`, `target(to)`, `is_current(href)` and `icon(name)`. Each answers
`None` or nothing where the site has no page for it, so a part never draws a dead link.

A type at the top of a page may set `title_from_page`: an empty `title` is then the page's own, and still its
`h1`. `crumbs()` is the way to the page. A full-width dark band wraps its content in `<div class="mz-band">`, which
draws the theme's texture; `.mz-accent` is the accent colour, readable as text on every surface. The gallery's
example photos are `/uploads/gallery/{dark,product-1,product-2,product-3}.webp`, served in development only.

What the content sections share, in `_base.css`: `spacing()` (`common.py`) as the setting `spacing`, the room above and
below a section (`l` the theme's own, `m` about half, `s` a quarter; between two sections on the page's own
background it is the second one's); `section_heading(c, tag, id, size)`, whose link sits beside the title; `.mz-split`, a
narrow heading column beside the rest; `.mz-panel` with a `.mz-surface-*` of its own; `.mz-icon-tile`; `.mz-plate` under a
product's photo; and `link_to(l, arrow=True)`. Words of 24 px and more may use `--mz-accent-large`, nearer the
brand's own colour than `--mz-accent`.

The shop's details are never typed twice: `reach()` (`common.py`) declares which of the business profile's facts a
section shows, `shop_facts(c.show, c.hours)` gives them ready to draw, only what the owner shows on the site, and
`_partials/contact.html` draws one. A visitor's form is `form_body(form_view(ids.base, s.id, c), c, ids.base)` from
`_partials/form.html`: `site/form_posts.py` holds what each field accepts, for the page and for the post, and
`_forms.css` the looks of a field. `form_view` also carries what came back after a post: the problems at their fields
and the visitor's words, or that it was sent (the gallery's states `refused` and `sent`).

A shop's blocks belong to the inventory module (`inventory/site/sections/`) and share three parts. A `.mz-strip`
is a list that scrolls sideways, moved with a finger on a phone and with `strip_arrows()` (`_partials/strip.html`) by a
mouse, where there is more to see (runtime module `carousel`). `product_mini(p, tag)` (`_partials/product_card.html`) is the small product card, and the
row's `offer` says what a visitor can do with it: `add` posts a form to the cart (in place with the runtime module `cart`,
as a page load without it), `ask` opens WhatsApp for a product without a price, which is never sold, and `none` is sold
out. `cart_words()` on the section carries what `cart` says. Their rows come from `inventory/storefront/rows.py`; a slot
only records can fill is declared `by_hand=False`, and a section without rows draws nothing and leaves the page's `h1`
to the next one.

A service's price is drawn in one place, `service_price(p)` (`_partials/service_card.html`), from a row of
`helpdesk.service_prices`: «من», one price, «مجانًا» for a fixed price of 0, «حسب الحالة», or nothing when the owner keeps
prices off the site. `service_name(p, link)` leads where the owner chose, else to a WhatsApp question that names the
service. `example_ticket()` (`_partials/ticket.html`) is a repair ticket that always says «مثال»: a section never draws a
made-up ticket without it.

What moves is declared, never written in a section's CSS: a variant's `motion=Slots(...)` names the presets it allows,
the theme's own first, and the page says what plays (`data-mz-motion`). `_motion.css` draws the presets and the runtime's
`motion` module plays them. A template marks two things: `data-mz-items` on a list whose items come in one by one, lift or
take the light under the mouse, and `data-mz-photo` on the box that clips a photo tied to the scroll (`overflow:clip`;
`hidden` would tie it to the box itself). A new preset needs its rule there; `tests/test_site_motion.py` checks.

Copy goes through `| tx` (text), `| rich` (written copy, cleaned again) and `| plain` (an
attribute); `x is shown` says whether a field has copy in the page's language. Somebody's own words, such as a
customer's, aren't translated: the field takes `one_language=True`, and `tx(own=true)`, `rich(own=true)` and `is shown(true)`
draw it in whichever of the site's languages it is. It comes bare: `| said_in` is the language it is really in, for the
`lang` and `dir` of what holds it. Links go through
`partials/link.html`, which draws nothing when the target does not resolve. The shared partials in
`_partials/` (heading, link, media, price, rating, status rail, product card) are imported
`with context`. `media(m, sizes=…)` draws a photo with its widths (AVIF and WebP `srcset`),
`width` and `height` when the media pipeline made them (`site/images.py`, at upload): give
`sizes` as wide as the variant draws it (`100vw` by default), and `eager=true` for the first
large photo of a page. The platform draws the `<section>` around the template, the skip link, `<main>` and
the groups; `_base.css` holds the skeleton. Anything that opens over the page is drawn with `overlay()`
(`_partials/overlay.html`, `_overlay.css`; how it behaves: `system/site-runtime/README.md`). Every `--mz-*` token, and the colours of the surfaces a
section can sit on, come from the site's theme (`site/themes.py`, `app/themes/site/`): a section's CSS
names a token, never a colour, so it reads on every surface of every theme. Templates never
carry a `<script>`: behaviour comes from the runtime modules a variant names (`runtime=`), which the
runtime's core loads on the page (`system/site-runtime`, PLAN M1-13).

## Changing a type

Adding an optional field or a variant keeps the version. Renaming, splitting, removing or retyping a
field raises `version` by one and adds `migrations[old] = up_old_to_new`, a pure function over one
section dict; a removed field moves into `retired`. A removed variant stays declared with
`replaced_by`. Keep the old fixture and add `fixtures/v<new>.json`: `tests/test_site_versions.py`
runs every fixture through its chain and checks that each migration is pure.

A release moves the stored documents (`site/versions.py`, deploy/server/deploy.sh): right after
`db migrate`, `manage.py site upgrade-documents --dry-run` runs every stored section's chain,
revisions and snapshots included, and a failure stops the release; once the new release serves,
`site upgrade-documents` writes drafts and published documents (each changed draft snapshotted
first, each page audited). Until then, and for anything saved by the previous release meanwhile,
the renderer upgrades in memory. A restored revision or snapshot is upgraded as it goes back into
the draft. Before removing a variant or a type, `manage.py site census` shows what still uses it.

## Documents

Sections live in schema-2 documents (`site/documents.py`): pages, templates (one per system route,
holding exactly one core section) and groups (header, phone, footer, overlays), all rows of
`site_pages` with `kind` and `template`. `service.check_document` runs the checks when a document
is saved (shape, rich text cleaned, section ids unique in the site) and when it is published (also
what is missing in the page's languages).

The **site document** (`site/site_document.py`, ADR-021 D7) holds what belongs to the whole site:
theme, identity, languages, analytics ids, phone shell defaults and menus. It is the one
`site_pages` row of kind `site`, so it is drafted, published, snapshotted and restored like a
page. `POST /site/publish` («انشر») publishes every changed schema-2 document and the site
document in one transaction, after checking all of them in the site document's languages.
