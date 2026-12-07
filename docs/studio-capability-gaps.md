# Studio capability gaps

What the Studio turned out to need, discovered by rebuilding a real site page by page.

This document exists because the rebuild's real output is this list, not the site. Each entry
states the capability, the symptom on the rebuild that exposed it, the general shape the fix
should take, and the proof required before it counts as done. It outranks any single page: a
shape that only works because one site happens to have it is not a capability.

## Rule zero: blocks arrive finished

A user takes blocks, and they already look excellent. Customisation is optional, for someone who wants it. No block may land unstyled or need styling before it looks finished.

Four things follow, and every entry below is judged against them:

1. Every block and every preset ships with a finished default look that would be acceptable on a real business site with no edits: real type scale, spacing, colour, radius and contrast from the site's own tokens, not a blank canvas.
2. Dropping a block in must never produce a worse-looking page than the page already was. If a block cannot look right without choices, it asks for them in the panel with sensible defaults already filled.
3. The rebuild's job is to prove this. A page that only looked right because someone styled it by hand is a defect in the block's defaults, not in the page.
4. Second-tenant proof is: drop the block in with no styling at all, publish, and it looks finished.

### Measured failures on the rebuild's five pages

Four blocks needed hand-styling on every page they were used on. Each is a default doing the wrong thing, not a user choice.

**1. Hero band: arrives on the page background.** It should ship as the dark, full-bleed hero, with the heading tone already set for a dark surface. All five pages needed both settings by hand.

**2. CTA band: the same two settings, and the plain default is wrong for the block's purpose.** Four pages sat as a light band on a light page until it was caught. It should ship dark and full-bleed with the heading tone set for a dark surface, because that contrast is what distinguishes it from a paragraph band.

**3. Page body card: the white surface behind a page's text is a Column background the author set by hand.** A page body should get the card surface by default.

**4. List variant: no marker anywhere in the editor.** Typed dashes were the only route to a bullet because the default variant renders no marker. The default should be a marked list.

The rest of the library is being checked the same way before the second-tenant proof: drop each block in with no styling, publish, and see whether it looks finished. Each entry below gains its default-look requirement as that check reaches it.

## The rule

Every gap ships as a general capability, and each one is proven on a **second tenant with
different content** before it is marked shipped. Where a capability needs a config field, the
field belongs on the **site**, not on the page. When an entry ships, replace its status with the
PR and one line naming the second-tenant proof.

Status legend: **shipped** (merged or in PR, second-tenant proof recorded), **in progress**,
**open**, **not a gap** (deliberate deviation, recorded so it is not re-litigated).

## Gaps

### 1. CTA block carries one button and one line of copy

- **Symptom:** the live repair band needs two actions, WhatsApp and Book a repair. The block
  offers one.
- **General shape:** a second button, or an editable button count, with the same label and
  destination rules per button and per language. The existing button settings (style, align,
  hover) apply to each.
- **Proof:** on a second tenant, a two-button band in Arabic and English, both buttons opening
  their own destination, and a one-button page still rendering unchanged.
- **Status:** open.

### 2. Public sites cannot publish external addresses, and the refusal is under the fold

- **Symptom:** a page with a `wa.me` link was refused at publish. The draft saved, the published
  tree did not change, and the reason appeared below the access controls and revision list.
- **General shape:** two separate fixes. (a) External addresses an author legitimately needs
  (`https` to a messaging service, `tel:`, `mailto:`) are allowed on a public site, with the
  synthetic-scope rule stated in the panel where the address is entered. (b) A refused publish
  states its reason at the top of the dialog, keeps the dialog open, and never marks the page
  published or moves its timestamp.
- **Proof:** on a second tenant, a `wa.me` and a `mailto:` destination published and served; and
  a deliberately refused publish whose reason is visible without scrolling.
- **Status:** in progress. The refusal surface is PR #270.

### 3. No contact block

- **Symptom:** the contact page had to be assembled from text blocks.
- **General shape:** one block with phone, email, address and opening-hours rows, each optional
  and each with its own label, plus a map link on the address. Rows are per-language like every
  other block text.
- **Proof:** on a second tenant, a contact block with four rows in two languages, one row left
  empty and not rendering.
- **Status:** open.

### 4. Footer groups capped at four, links only

- **Symptom:** a real footer needs more groups than four, and some columns are plain text
  (a short address, an opening-hours line), not links.
- **General shape:** raise the cap to what a footer actually uses, and let a group hold plain
  text items as well as links.
- **Proof:** on a second tenant, a footer with more than four groups and one text-only column.
- **Status:** open.

### 5. No contact fields in the footer settings

- **Symptom:** contact details had to be repeated as a block on each page.
- **General shape:** footer contact as **site chrome**: WhatsApp CTA, address, hours, phone and
  email set once for the site and rendered on every page.
- **Proof:** on a second tenant, footer contact set once, visible on two different pages, and
  edited in one place.
- **Status:** open.

### 6. Chrome labels are one language only

- **Symptom:** an Arabic site and an English site could not share one chrome configuration; the
  labels were single-language by construction.
- **General shape:** a per-language value on each chrome label, with the fallback order: active
  language, then the plain label, then the other language, then drop the label.
- **Proof:** on a second tenant, both languages rendering their own labels from one chrome
  configuration, and an existing single-language site unchanged.
- **Status:** shipped, PR #266. Second-tenant proof not yet recorded.

### 7. Header search box disappears silently, and its placeholder is one language

- **Symptom:** with the results-page field empty the search box vanished from the header with no
  explanation, and the placeholder was a single language.
- **General shape:** state the dependency in the panel ("the search box needs a results page"),
  and make the placeholder per-language.
- **Proof:** on a second tenant, an empty results field showing the stated dependency instead of
  a silent disappearance, and a two-language placeholder.
- **Status:** open.

### 8. Typed "- " dashes stand in for bullets

- **Symptom:** lists were authored as paragraphs starting with a dash, and the editor showed the
  dash rather than a bullet.
- **General shape:** a bullet-list variant that shows a marker in the editor as well as on the
  published page, for ordered and unordered lists.
- **Proof:** on a second tenant, a bulleted and a numbered list rendering real markers in the
  editor preview and on the published page, in both languages.
- **Status:** shipped, PR #267. Second-tenant proof not yet recorded.

### 9. A block cannot be moved into an existing column

- **Symptom:** the two-column icon-card band could not be authored, because a block could be
  dropped onto a section but not into a column that already existed.
- **General shape:** allow a block to be moved into an existing column, with the same
  composition rules the drop targets already enforce.
- **Proof:** on a second tenant, a block dragged into an existing column of a two-column row.
- **Status:** open.

### 10. Known deliberate deviations, not gaps

- The warranty page's eyebrow casing is a deliberate choice.
- The privacy page has no consent section until the consent block ships (PR #271).

## Product pages

Written from the acceptance walk on the rebuild tenant, once the product route actually rendered.

### 11. Nothing links to a product record

The connected product cards show name, price and image, and carry add-to-cart and save-for-later, but neither the image nor the name is a link. A visitor can reach a product page only by typing its address. The card is the one place a product is discovered, so the card has to lead to the record.

General shape: a card links its image and its name to that product's canonical address. The address is an address, not a display field: it is not something the site owner consents to display, it is how the record is reached, so it travels with the row the way the item key already does. Default look: the whole card surface is a link target, with a visible focus ring and a hover state that says it is clickable.

Second-tenant proof: a site with its own products, drop in the cards block, click a card, land on that product's page.

### 12. Two address shapes for one record

A product is reachable at `/<page>/p/<id>` and at `/product/<slug>`. The first is not guessable and the second is; keeping both means every link, every share and every future surface has to pick one, and they will not pick the same one.

Decision, applied rather than special-cased: one canonical public shape, `/product/<slug>`. The slug stays UTF-8 derived from the product's display name, because the audience reads Arabic and a transliterated address does not match the name on the page. Every layer already carries UTF-8 slugs end to end, verified on the live host: the edge, the route, the resolver and the render all handle a percent-encoded Arabic slug and return the page.

The item route keeps working for the surfaces that already use it (cart posts, bound elements), but it is not a public address anyone is given, and any public link the product generates points at the canonical shape.

## Also on the list, from the same pages

- **Hero band brand pattern:** the pattern applied as a layer rather than a section image does not
  persist. Needs background-image tests that cover a band pattern as a layer or `::before`, not
  only a section image.
- **Category bar renders no links with pills set:** fix the row, not the styling, and prove it on
  a published page with the style set to pills.
- **Paragraph maxlength rejection:** a text field refuses long copy with a maxlength rejection
  instead of accepting it or saying where the copy belongs.
