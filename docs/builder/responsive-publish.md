# Responsive publish, block padding, column borders and links

2026-12-08. Four changes to the page renderer and the studio insert defaults. All of them are
additive: no stored page value is rewritten, no migration runs, and a page that declares no
per-device value renders exactly as it did before.

## 1. Per-device settings reach the published page

**What changed.** The visitor page was rendered once from the desktop segment of the tree.
`visible` travelled as a class and `width`/`min_height` as custom properties, so those two were
already per-device; padding, gap and columns had no path at all. A page authored with mobile
padding `s`, a stacked mobile row and a 1-up mobile grid served desktop padding `l`, two
columns side by side, and 165px cards at a 390px viewport.

`render_document` now appends a media block after the base CSS and the theme CSS, built by
`_device_override_css` from the segments the tree actually declares:

- `tablet`: `(min-width:769px) and (max-width:1024px)`
- `mobile`: `(max-width:768px)`

The breakpoints are the same ones the editor's device switch uses, so what the studio preview
shows is what the visitor gets. Each rule is id-scoped to the node and emits only what that
segment declares, using registry tokens and whole column counts:

| Node | Rule |
| --- | --- |
| section | `#id>.mz-section{--mz-pad;gap}` padding and gap |
| columns | `#id>.mz-columns{grid-template-columns}`: `1fr` when `stack`, else `repeat(N,minmax(0,1fr))` for a valid count |
| columns | `#id>.mz-columns{gap}` |
| column | `#id{padding}` |
| card | `#id>.mz-card{padding}` |

**New default:** none. A page that declares no tablet or mobile value produces no rule and no
extra bytes.

**Pages built before the change:** nothing stored moves. A page that already declared mobile
values starts honouring them, which is the point of the change and the only visible difference.

**Still desktop-only, follow-up not in this change:** background, border, rounded, hover,
align, `min_height` in token form, and section `max_width`. They need the same treatment; they
were left out so this change stays small and reviewable.

## 2. Section padding was being emitted twice

**What changed.** `_render_node` put a block's token classes on the outer wrapper and on the
inner element for every block. A section's padding therefore landed on the wrapper `div` and on
the inner `<section>`, so a `padding-l` section served 64px top and bottom instead of 32px. A
card doubled its background, padding and border the same way.

Tokens owned by the inner box are now skipped on the wrapper: card (`background`, `padding`,
`border`) and section (`padding`).

**New default:** none, this is a render-time fix. **Pages built before the change:** they keep
their stored values and lose the doubled padding at render. Half of the vertical space that
made a published page read as a wall of emptiness came from this.

## 3. Block padding on insert

**What changed.** A block inserted into a section arrived inside its own single-column row with
a 32px (`m`) wrapper padding, so two neighbours sat 64px apart. The insert path now uses
`defaultBlockPadding(type)`:

- one-line blocks get no wrapper padding: `heading`, `text`, `button`, `icon`, `divider`,
  `spacer`, `add_to_cart`. They sit at the row seam, not at a padding of their own.
- every other block gets a wrapper column with `s` (16px).
- a new column arrives as `{desktop:{padding:'s'}}`; a card dropped into a row gets a bare
  column, because the card's own surface carries its padding.
- a new card arrives with `padding:'s'` (was `m`).
- presets follow: `card_row` cards, `quote` columns and `contact` columns moved from `m` to `s`.

**Seam rule.** Padding is the only thing that separates one row from the next, so two rows of
padded columns stacked 64px of air when each column carried 32px. The published CSS now gives
the columns of a row that follows another row no top padding, unless a column paints its own
background (a band needs its full box). The rule lives in `_BASE_CSS` in `render.py` and is
mirrored in `studio/studio.css` so the preview matches.

**New default:** 16px for a block that needs a box, nothing for a one-line block.

**Pages built before the change:** stored values keep. Two presentational changes apply at
render, and only these two: sections stop doubling their padding, and the seam between two
padded rows collapses from two paddings to one. No page is rewritten and no padding token is
changed on disk.

## 4. A column accepts a border

**What changed.** `column.settings` gained `border` with the same token list the card uses:
`none`, `hairline`, `strong`, `brand`. The API accepts it (it used to answer 422
`'border' isn't a column setting`), the renderer emits `mz-border-*` on the column wrapper, and
the studio inspector and native tree list the setting.

**New default:** `none`. **Pages built before the change:** a stored column has no `border`
key, so it renders as `none`. Nothing moves.

## 5. A raw apostrophe in a link

**What changed.** `href` now accepts a literal `'`. It is a legal URL sub-delimiter, and a
WhatsApp link with "I'd like..." in its text no longer has to be hand-encoded to `%27` before
the tree validator will take it. Angle brackets and double quotes are still refused. `url` and
`embed` still refuse the apostrophe, because those values can land inside a CSS style.

**Pages built before the change:** `%27` keeps working, so nothing moves.

## Next increment: the rest of the per-device surface

The media block above carries padding, gap, columns and card padding. Six settings still
render desktop-only, and each one is the same bug with a different property. They are listed
here so the next change starts from this list instead of rediscovering it:

| Setting | Where it has to land |
| --- | --- |
| `background` (section, column, card) | `background` / `background-image` on the same inner box the desktop value uses, tokens only; a background image is already restricted to the `url` kind |
| `border` (column, card) | `border` on the wrapper for a column, on `.mz-card` for a card |
| `rounded` (card, image) | `border-radius` |
| `hover` (card, image, button) | gate on `(hover:hover)`, not on a width breakpoint: it is a pointer capability, not a viewport size |
| `align` (heading, text, button) | `text-align` / `align-items` |
| `min_height` (section, canvas, token form) | `min-height` |
| `max_width` (section) | `max-width` on `.mz-section` |

The test shape is the one this change established, one test per setting in
`test_page_device_publish.py`: set the value on the mobile segment only, assert the served
markup gains the rule, and assert the desktop body is byte-identical to the same page rendered
without it. A setting that cannot change the served markup is not per-device yet, whatever the
inspector shows.

## The header collapses at mobile width

The storefront header keeps the same markup at every width and changes shape with one media
query. At 768px and below the inline nav and the header actions are hidden and the hamburger
(`details.mz-header-menu`) becomes the only navigation, carrying every header link: the main
links, the actions, the bar links and the call to action. The search box moves to its own row
and the language switch stays in the top row, in both RTL and LTR.

This is fixed chrome, not a per-device setting: the collapse cannot be switched off, because a
header that does not collapse at phone width wraps the desktop nav over several rows and pushes
links past the edge. A theme with no search, icons or bar still gets the hamburger, so hiding
the inline nav never leaves a visitor without navigation.

## Tests

- `system/core/backend/tests/test_page_device_publish.py`: a mobile-only setting changes the
  served markup while the desktop body stays byte-identical; padding, columns, gap, tablet
  breakpoint, junk tokens produce no rule, section padding lands once.
- `system/core/backend/tests/test_header_mobile_collapse.py`: the mobile rules hide the inline
  nav and actions inside the max-width block, the hamburger carries every header link, the
  search box and language switch stay, and a plain header still gets the menu.
- `system/core/backend/tests/test_block_spacing.py`: the seam rule and the document shape it
  matches, and a card keeping its padding on the surface.
- `system/core/backend/tests/test_card_block.py`: a column border token renders, an invalid one
  does not.
- `sdk/python/tests/test_pagetree.py`: the column border token list, and the apostrophe allowed
  in `href` but refused in a background URL.
- `nativeStructure.test.ts`, `treerender.test.ts`: insert defaults, bare one-line columns, and
  the column border and apostrophe classes.
