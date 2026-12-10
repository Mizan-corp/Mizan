# The card block

Status: added 2026-12-08, additive to the page engine. No existing page tree changes meaning,
and nothing here deploys on its own.

A card is a container a normal user can put inside a column: a surface that holds basic blocks
and carries a border, a background, a corner radius, padding and a resting shadow. It is what the service cards
on allwirya.live are built from, and the reason the page-block catalog grew a `border` setting.

## Declaration

`PAGE_BLOCKS["card"]` in `system/core/backend/app/framework/manifest.py`, copied byte for byte
into `sdk/python/mizan_sdk/manifest.py`:

| field | value |
| --- | --- |
| category | `layout` (it holds children) |
| children | `blocks` (the basic blocks: heading, text, image, button, icon, icon_list, form, and the storefront blocks) |
| settings | `visible`, `border`, `padding`, `background`, `shadow`, `rounded`, `hover`, plus the shared motion settings |
| content | `href` |

A card is the only `layout` block allowed among the basic blocks, so it sits inside a column
and never replaces a row. A row of cards is one `columns` row holding one column per card,
which is what makes the cards share a height.

## The border setting kind

`border` is a new settings kind, not a borrowed choice list. It carries its own tokens,
`PAGE_BORDER = ("none", "hairline", "strong", "brand")`, and the validator accepts only those:

- `none` draws nothing.
- `hairline` is a 1px edge at 16% of the card's own text colour, so it follows the theme and
  the background the card sits on.
- `strong` is the same edge at 45%.
- `brand` is a 1px edge in the site's primary colour.

The renderer emits one `.mz-border-*` rule per token and the studio's inspector lists the same
four, generated from the same list. No width, colour or style is expressible from the page
tree, so a card can never carry raw CSS.

## One card, one link

`content.href` turns the whole card into a single link. The card's surface (border, background,
radius, padding) is drawn on the element inside the block wrapper, so the anchor covers the
padding too: clicking anywhere on the card follows the link, and the focus ring sits on the
surface. Like a button's link, `href` falls back across languages and is resolved the same way:
a site-relative address (`/services`) is prefixed with the page's base (`/site/<slug>/services`),
while an absolute or protocol-relative one is left alone. The two blocks shared a link field but
not its resolution until 2026-12-10, so a site-relative card link pointed outside the site.

A linked card may not hold a control the anchor would swallow: a button, a form, or the
add-to-cart block, which renders a form of its own. A link inside a link is not valid HTML, and
the browser would break the card open, so `page_problems()` refuses each of those combinations
with a message naming the block (`CARD_LINK_CONFLICTS` in the manifest keeps the three in one
place), and the studio's tree assert refuses them too: the editor shows it as
"Structure edit refused: …" and the edit does not land. A card without an `href` holds any of
them like any other container.

## Equal height across a row

The grid stretches each cell to the tallest one, but a cell is the column's own wrapper — the
`.mz-node` that carries the column's padding — not the `.mz-column` element inside it. A card
stops at its content height unless every element in that chain passes the height down, so the
first version of this block still came out ragged: two cards in one row measured 341px and
389px, and forcing the column to `height:100%` by hand made both 389px. The chain is now four
rules, all scoped to columns that actually hold a card:

```
.mz-node:has(>.mz-column > .mz-node > .mz-card){display:flex;flex-direction:column}
.mz-node:has(>.mz-column > .mz-node > .mz-card)>.mz-column{flex:1 0 auto;min-height:0}
.mz-column:has(>.mz-node>.mz-card){display:flex;flex-direction:column}
.mz-column>.mz-node:has(>.mz-card){display:flex;flex-direction:column;flex:1 0 auto;min-height:0}
.mz-column>.mz-node:has(>.mz-card)>.mz-card{flex:1 0 auto}
```

Flex rather than a percentage height, because a percentage inside the wrapper's padding does
not resolve: the wrapper is the stretched grid item, so it hands its height to the column, the
column hands it to the card's wrapper, and the card fills that. The wrapper rule is one `:has()`
with descendant combinators, never a `:has()` inside a `:has()`: a nested one is an invalid
selector and the browser drops the whole rule, which is exactly how the first fix silently did
nothing. A column with no card in it is
untouched, and so is every other block inside a column that holds a card.

## Shadow at rest

`shadow` is the setting the column and the section already carry, with the same tokens (`s`,
`m`, `l`) and the same rule: the token lands on the block wrapper and the shared
`.mz-node.mz-shadow-*>:first-child` rule draws it on the card's surface, so the shadow follows
the card's corner radius and sits under the border. It is the one thing the allwirya.live
service cards have that the block was missing: a white card on the page background reads as a
surface because of the shadow, not the hairline. A new card still starts with no shadow, so
nothing that exists today changes shape.

## Hover

`hover` is the same setting the column node already offers: `lift` (a 3px rise with a soft
shadow) or `glow` (a brand-coloured ring). It applies to the card surface, honours
`prefers-reduced-motion`, and a new card starts with `lift`.

## Where it lives in the studio

- Tree rules: `nativeTree.ts` — the settings schema, the `href` field, the parent/child chain
  (a card under a column, basic blocks under a card, no card inside a card) and the linked-card
  rule.
- Structure rules: `nativeStructure.ts` — a card is offered under a column, a card dropped on a
  section is wrapped in the row and column it needs, and a card dropped straight into a row
  arrives inside a new column.
- Add panel: `library/blocks/catalog.ts` (`card_row`, three finished cards in one row) and the
  studio palette, which now inserts a real card node instead of a column styled to look like one.
- Inspector: the border, background, padding, shadow, rounded and hover controls are generated
  from the schema; the link field comes from the content fields.
- Preview: `treerender.tsx` and the `.preview-frame` rules in `studio.css` mirror the document
  block for block.

## What a user still cannot do

- Nest a card in a card. Nested surfaces are a different feature (an inner panel), not a
  composition this block allows.
- Choose a border width, colour or style, or a dashed edge. The four tokens are the whole set.
- Put a button inside a card that is already one link, for the HTML reason above.
- Keep a card's link in one language only: `href` is language-neutral and falls back, like a
  button's.
- Anchor the card to a specific spot on the target page. The link is a page address or an
  external URL, not a fragment-plus-offset.
- Make one card taller than its row on purpose: the row sets the height, and a card's own
  `min_height` is not part of this block.

## Connecting a placed card (one move)

A card's binding lives on its column, not on the heading, text or image the author picks,
so an element inside a card column now says so and puts the column one click away.

The column's own panel leads with **Repeat from catalogue** (كرّر من الكتالوج). It derives
the three targets from the column's own children (heading for the name, text for the price,
image for the picture), connects the column to `inventory.website_cards`, and opens the
product picker in the same click. Picking the three targets by hand is still possible, for a
column whose children are not the template's.

A connected card that renders nothing says what it is waiting for: the canvas shows a note
naming the card and the two things it waits on (products approved in the module's data, then
a publish). It no longer sits there as a blank sample that reads as a broken block.

The insert library's catalogue tiles carry the same sentence the panel does: the block
repeats real products, the cards follow the catalogue, and typing a card by hand is the
static option that goes stale.

## When the live preview cannot resolve

A card whose products cannot be read used to leave the canvas blank under one generic line,
because the server's reason was dropped on the floor. The canvas now says the reason and the
one action that fixes it: a consent or source-set refusal names the same approval the publish
dialog names ("open Data and approve product cards"), a product-selection refusal names the
picker, and anything else is named as something the owner cannot fix from here. The published
page is untouched by this: it is a studio-preview state only.

The card hint inside an element, the panel, and this message all follow the interface
language, not the language the author is writing content in. The Arabic strings for the
catalogue tiles live in `library/ar.ts`, separately from the English catalogue, so a change to
a tile's English description needs its Arabic entry changed with it.
