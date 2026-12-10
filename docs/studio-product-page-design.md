# A product page a card can open

Design for the gap found on 2026-12-10: the catalogue page shows products with prices and
pictures, and nothing on a card opens the product. Not a rendering accident - the card emits
a plain `<div class="mz-card">` (95 of them on the live Arabic catalogue, zero anchors).

## The route, as it already is (settled by reading the code, 2026-12-10)

The product route is built and it is already slug-addressed, not id-addressed:

- `public_pages.py` serves `/site/{slug}/product/{item_slug}` (`public_product`). The segment is
  resolved by `inventory_cards.resolve_route_item_slug` into a consented product id, and the page
  rendered is the published page whose path is `product`.
- The canonical address is `/product/<slug>`. The older page-scoped `/product/p/<id>` shape stays
  reachable and permanently redirects to the canonical one, and it is what keeps an old link
  working after a slug change.
- **Renames.** A changed slug retires the old slug address (it 404s) and the id address still
  resolves and redirects to the new canonical. That is the answer the contract needed: the rename
  is deliberate, not an accident, and nothing silently keeps serving the old address.
- **Collisions.** The resolver refuses an ambiguous key - two products on one slug resolve to
  nothing rather than picking one, so a collision is a dead address, never the wrong product. A
  product with no slug falls back to its normalized name.
- Resolution is consent-scoped: the segment only matches inside the recorded v4 policy's product
  list, so an unconsented product answers exactly like a missing one.
- The read is built: `SourceContext.route_item` carries the item key, item bindings read it, and
  the publish dry-run resolves the tree once per real exposable record.

## The one thing the route does not do yet

`Product.slug` is a single column. There is no Arabic slug and no English slug, so "the Arabic
page links to the Arabic slug and the English page to the English one" is not true today: one
product has one address in both languages. Making the item segment per language is therefore an
inventory-side change (a slug per language, its uniqueness rule, and the migration), not a
routing change - and it is the first build step, because the card's link has to know which
address to emit for the page's language.

## What already exists (checked in the code, not assumed)

- **Route-parameterized pages.** A published page whose tree carries a v2 *route* binding
  (`mizan.page-bindings.experimental.v2`, `mode: "route"`) is rendered per URL item:
  `_route_references()` in `service.py` reports the `p` (product) and `c` (category) reads a
  tree performs, and the publish dry-run resolves the tree once per real exposable record, so a
  template that breaks on a real product is refused at approval, not at a visitor.
- **The read itself.** `SourceContext.route_item` carries the item key; item bindings read it
  through `storefront/item_bindings.py`, and `storefront/registry.py` resolves a slug to an item
  (`route_item_by_slug`, `resolve_route_item_slug`).
- **Authoring the fields.** The Studio already offers route binding for `heading`, `text`,
  `image` and `add_to_cart` (`itemBindingNodeTypes`, `itemRouteOnlyNodeTypes`), so an owner can
  bind a product's name, description, picture and add-to-cart today.
- **The link plumbing.** The renderer already emits `<a class="mz-card" href>` when a card's own
  `href` copy is set, and `_site_link()` prefixes a site-relative link with the page's base.

## What is missing

1. **A card cannot bind anything.** `itemBindingNodeTypes` covers four leaf types; `card` is not
   among them, and a card's `href` is author-typed static copy only. That is why a catalogue
   card cannot link to its product, and why a hand-typed link would go stale the same way the
   typed prices in text nodes do.
2. **The item segment has no contract.** The route is `/site/<slug>/<page_path>`, keyed in
   `site_activation` by (host, slug, page_path). What appends the product segment to a template
   page's path, and what that segment is (slug or id), is not written down anywhere I have
   found; `resolve_route_item_slug` suggests slug. This is the first thing to settle, because
   both the card's link and the published page's address depend on it.
3. **No way to say "this page is the product template".** Publishing a page that carries route
   bindings creates its activation row, but nothing in the Studio marks a page as *the* product
   page for a collection, so nothing can hand a card the right path to link to.

## The three steps, smallest first

Order changed 2026-12-10 (the owner): the card binding comes first, on the single slug that
exists. Per-language slugs are their own item, after the storefront can open a product at all.

1. **Let a card carry its product's route.** A card inside a product collection gets a route
   link the same way `add_to_cart` gets one: the collection's module/source, resolved per item,
   rendered as `href` on the card's anchor. The card then links without anyone typing a URL,
   and the link cannot go stale. See "Step 2, answered from the code" below for why this is
   three small pieces and not a rewrite.
2. **Make the product page authorable.** The owner creates a page in the Studio, binds the
   product fields into it (already possible), and marks it as the product template for the
   collection; publishing it is what gives it an address. The card in step 1 needs that mark to
   know which path to link to.
3. **Make the item segment per language.** A slug per language on the product, its uniqueness
   rule (per language, per workspace), and the migration; the resolver matches the slug of the
   language the page is being served in, and the card emits the address for the page's language.
   Deferred: `Product.slug` is one column, so there is no per-language address to link to yet,
   and a product that opens in one language is worth more than two addresses for one that
   cannot be reached at all.

## The constraint that decides whether this ships

It has to work through the Studio UI. If step 3 needs a developer to hand-write a template or
hand-edit a tree, that is the point to stop and say so rather than ship a page nobody can
author. My reading of the code says it does not: the binding UI, the route mode and the publish
path all exist. The honest risk is step 2, where the card's link has to be authored in the
Studio's card controls, and those controls are the most constrained surface in the editor.

## Step 2, answered from the code (2026-12-10)

The card controls cannot carry a route binding today. The reason is three facts in the code,
each checked rather than assumed:

- **A card's only link is author-typed copy.** `content[lang].href`, entered in
  `NativeContentControls` as "Link destination" (`/page or https://...`). One value, so one
  address for every card a row projects.
- **Catalogue cards are not authored per product.** `card_projection.project_cards` clones the
  card template once per consented product and fills exactly three targets - name, price, image.
  It never writes `href`, so a typed address would be stamped onto every product's card and land
  on the wrong product.
- **No binding can target a link.** `itemRouteBindingTargets` and `itemBindingTargets` list
  heading/text/image/add_to_cart and no `href`; `itemBindingNodeTypes` has no `card`; and
  `changeItemBinding` refuses a node that carries `repeat` or `card` at all.

So the operator's only way from the card controls to a card that opens a product is typing a URL
per card, which is the thing that was ruled out. That is a stop, reported before building.

### The smallest change that stays inside the UI

1. **The projection writes the link.** For each clone, `project_cards` fills
   `content[lang].href` from the row it already has: the product's public slug
   (`public_slug_for_item`, cards.py:530) and the product path `/product/<slug>`, which
   `public_pages.public_product` already serves at `/site/<slug>/product/<item_slug>`.
2. **One control on the card plan.** The product-card control already writes a `CardPlan`
   (`{module, source, limit, targets}`). A boolean `link_to_product` on that plan is the whole
   authoring surface: one checkbox, saved with the draft, no URL field.
3. **The card must apply the site prefix.** Measured, not assumed: a card whose `href` is
   `/about` renders `href="/about"`, while a button with the same `href` renders
   `/site/allwirya/about` - the card branch calls `_safe_href()` where the button branch calls
   `_site_link()`. Without this the link from piece 1 lands outside the site prefix.

Piece 3 is a defect on its own and is worth fixing whatever happens to step 2: an owner who
types a site-relative address into a card today gets a link that leaves the site.

## Not in scope

- The typed prices in the category cards' text nodes (gap register 27). A card that links to its
  product is the same argument, but a price needs a bound number, which is a separate read.
- Any change to how a category page filters its list (`c` route plans) - it works today.
