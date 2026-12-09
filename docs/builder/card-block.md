# The card block

Status: added 2026-12-08, additive to the page engine. No existing page tree changes meaning,
and nothing here deploys on its own.

A card is a container a normal user can put inside a column: a surface that holds basic blocks
and carries a border, a background, a corner radius and padding. It is what the service cards
on allwirya.live are built from, and the reason the page-block catalog grew a `border` setting.

## Declaration

`PAGE_BLOCKS["card"]` in `system/core/backend/app/framework/manifest.py`, copied byte for byte
into `sdk/python/mizan_sdk/manifest.py`:

| field | value |
| --- | --- |
| category | `layout` (it holds children) |
| children | `blocks` (the basic blocks: heading, text, image, button, icon, icon_list, form, and the storefront blocks) |
| settings | `visible`, `border`, `padding`, `background`, `rounded`, `hover`, plus the shared motion settings |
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
surface. Like a button's link, `href` falls back across languages.

A linked card may not hold a control the anchor would swallow: a button, a form, or the
add-to-cart block, which renders a form of its own. A link inside a link is not valid HTML, and
the browser would break the card open, so `page_problems()` refuses each of those combinations
with a message naming the block (`CARD_LINK_CONFLICTS` in the manifest keeps the three in one
place), and the studio's tree assert refuses them too: the editor shows it as
"Structure edit refused: …" and the edit does not land. A card without an `href` holds any of
them like any other container.

## Equal height across a row

The grid already stretches each cell to the tallest one. Inside a column, a card used to stop at
its own content height, so a row of cards came out ragged and a user had to reason about the
column's own content height. Two rules fix it, scoped to columns that actually hold a card:

```
.mz-column:has(>.mz-node>.mz-card){display:flex;flex-direction:column}
.mz-column>.mz-node:has(>.mz-card){display:flex;flex-direction:column;flex:1 0 auto;min-height:0}
.mz-column>.mz-node:has(>.mz-card)>.mz-card{flex:1 0 auto}
```

A column with no card in it is untouched.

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
- Inspector: the border, background, padding, rounded and hover controls are generated from the
  schema; the link field comes from the content fields.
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
