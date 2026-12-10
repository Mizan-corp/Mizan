# Consent scope change: the whole catalogue, one switch (v5)

Status: **design for the owner's decision. Not authorized, not implemented.** This document
exists so the question is a choice between two written things. The consent model does not change
until the site owner says which of the two he is granting.

Grounded in the operator's own experience (2026-12-10): a careful person with a written brief
spent an hour building a catalogue page and never found the data-bound path, partly because
consent meant a per-product checkbox list of 95 items plus three display toggles, all off by
default. Same reversible pattern as v1, v2 and v4 (`docs/studio-consent-scope-v1.md`,
`-v2.md`, `-v4.md`): no auto-upgrade, no migration, older rows keep their recorded scope, and
re-saving under an older wording narrows back, fail-closed.

## Why v4 does not cover it

v4 records two things separately: **which** products may be shown (an explicit list of ids) and
**which fields** may be shown (price, image, description, availability, each its own boolean, all
default off). The per-product list is the disclosure gate: a product that is not in it answers
exactly like a product that does not exist.

"Use all products, with name, price and image on" is broader than v4 in three separate ways:

1. **Products that do not exist yet.** A list is a snapshot of a decision. "All" is a standing
   permission, so a product created next month is public without another act.
2. **Fields on by default.** Under v4 an owner names price and image as separate opt-ins. Under
   the switch they are on because the switch says so, which means the default posture moves from
   name-only to name, price and picture.
3. **No curation.** The per-product list is also how an owner keeps something out. Under "all"
   the only way to keep a product off the site is to deactivate it in inventory, which changes
   the shop, not just the site.

Any one of those is a change to what a site owner agrees to expose. That is why this is his
decision and not a UI improvement.

## What the switch would say

English:

> **Show my catalogue on my site.** Every product in your catalogue is shown with its name, its
> display price and its picture, including products you add later. Turn this off to choose
> products one at a time.

Arabic:

> **اعرض كتالوجي على موقعي.** كل منتج في الكتالوج بيظهر باسمه وسعر العرض وصورته، بما في ذلك
> المنتجات اللي هتضيفها بعد كده. اقفل الخيار ده عشان تختار المنتجات واحد واحد.

The per-product list and the four display toggles stay, under an "Advanced" fold, as the
override for anyone who wants to curate. Turning the switch off restores exactly the v4 shape.

## Storage

`mizan.inventory-website-cards.experimental.v5`:

| field | rule |
| --- | --- |
| `schema` | `...experimental.v5` |
| `scope` | `"all"` or `"selected"` |
| `products` | `[]` when `scope` is `"all"`; the v4 rules when `"selected"` (bounded, UUIDs, unique) |
| `show_price`, `show_image` | booleans, as v4 |
| `show_description`, `show_availability` | optional booleans, as v4 |
| `currency` | required when `show_price`, and only then, as v4 |

`scope: "all"` with a non-empty `products` is refused, and so is `scope: "selected"` with an empty
list: the record always says which of the two things it is.

## Readers

Every reader that validates a schema version today must learn v5 or refuse it. The five are
`read_cards`, `read_route_item`, `resolve_route_item_slug`, `public_slug_for_item` and
`element_consent`. Under v5 with `scope: "all"` each resolves the product set at read time from
the live catalogue, still bounded by `is_active` and the workspace publication allowlist, so the
exposure boundary stays the same boundary it is today - it is the *set* that is wider, not the
gate.

The slug resolvers keep their ambiguity rule unchanged: two products that normalize to the same
public key resolve to nothing rather than to one of them. With a larger set that rule will fire
more often, which is the correct outcome, and it is worth saying out loud in the panel copy.

## Migration

None. Nothing rewrites a stored record:

- A v4 row stays v4 and reads exactly as it does today.
- A site that granted v4 sees no change on its published pages, ever, until its owner saves again
  under the v5 wording. The new switch appears in Module data, off, with the v4 list still
  showing.
- Saving under v4 again (an older build, or a deliberate narrowing) keeps the explicit list and
  fails closed, exactly as v1 -> v2 -> v4 already behave.

## What a v4 site sees the day v5 ships

The same pages, the same fields, the same consent record, plus one switch in Module data that is
off and one fold that says "Advanced: choose products one at a time". No page re-renders
differently and no approval is re-asked.

## The three questions this document puts to the owner

1. **Future products.** Does "all" mean every product that exists now, or every product that ever
   exists? A snapshot keeps the "one act, one decision" property; a standing permission is what
   makes the switch worth having.
2. **Fields.** Name, display price and picture on by default - or name only, with price and
   picture still separate opt-ins? The operator's complaint was about three toggles, not about
   price being public.
3. **The publication allowlist.** Does "all" mean all active products, or all products the
   workspace publication allowlist already covers? The second is narrower and needs no new gate.

## Not in scope

- Category membership linkage and URL-selected detail stay exactly as v4 records them.
- No change to who may publish, or to the approval dry run.
- No automatic upgrade of any existing record, in either direction.
