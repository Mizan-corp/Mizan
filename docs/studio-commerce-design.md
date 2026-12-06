# Store commerce slice: cart, checkout, orders, stock effect

Status: DESIGN, first slice of the owner-approved build list item 1
("store commerce", continue-the-plan message of 2026-12-02 09:22 EET).
Nothing here is merged or deployed; every slice lands as its own PR and
merges only on the owner's word.

## Owner decisions this design follows

- **Functions category (stated 2026-12-01 15:28 EET, verbatim):** "For
  cart, and any functionality like that (website site or not module
  depend, put its blocks categories under \"functions\" in the builder)".
  Cart, checkout and similar visitor-facing function blocks are
  website-side, never module-tied, and live in a dedicated "Functions"
  category in the Studio block catalog.
- **UI in Studio, data in the ERP module** (2026-11-25 17:38): blocks and
  layout are Studio; products, stock and order management stay in their
  owning modules.
- **Website tab manages orders** (2026-11-25 17:22): orders placed on the
  site are managed from the Website module's tab, not from Inventory.
- **Inventory owns product data** (2026-11-25 17:20): names, images,
  prices and stock are Inventory's; the site only displays and sells
  against them.

## What exists today

- The Website tab already surfaces real `StorefrontOrder` rows
  (workspace-scoped, `site.manage`) with status transitions
  (`pending -> confirmed -> preparing -> out_for_delivery -> completed`,
  or `cancelled`).
- The legacy storefront module carries a full public checkout
  (COD/fawry, coupons, delivery fee, order numbering, merchant
  notification). Its public routes stay suspended; it is reference
  behavior, not a base to re-mount.
- The visitor runtime renders static escaped HTML with zero JavaScript
  (`sanitize_html` drops script content by design; buttons are links,
  forms are plain HTML forms).
- The public form POST (`website_api/routers/public_forms.py`) is the
  hardened visitor-write boundary: configured-host match, activation row
  for the exact (host, slug, page_path) triple, the block must exist in
  the published tree, Origin allowlist, per-(IP, host, page, node) fixed
  window rate limit, streamed body cap, exact-key validation, honeypot,
  uniform 303 redirects.
- Catalog display (collections, product cards, header search with `?q=`
  filtering) ships under the existing connected-data consent gates.
  The synthetic test boundary pins `allow_connected_data=False`; enabling
  connected data on an isolated test activation remains a separate,
  explicitly approved operation on test data only.

## Design decisions

**D1 - Server-side cart, no visitor JavaScript.** The cart is a
tenant-scoped server row (`site_carts`) keyed by an opaque 256-bit token
in an `HttpOnly; SameSite=Lax; Secure` cookie scoped to the site path.
Every cart mutation (add, set quantity, remove) is a plain POST form
answered with a 303 redirect, exactly like the contact form. A
client-side (localStorage) cart is rejected: it needs visitor JS, which
the renderer forbids, and it still requires server re-pricing.

**D2 - Visitor writes reuse the public_forms boundary.** Cart and
checkout endpoints get the same host match, activation triple, block
existence check, Origin allowlist, stricter rate limits, streamed body
caps and uniform 303s. Cart responses add no oracle: unknown product,
unknown block and over-limit posts all redirect identically.

**D3 - The server re-prices everything.** Posts carry product ids and
quantities only. Names, prices, line totals, delivery fee and order
total are computed from Inventory rows at render and at checkout. A
tampered id or quantity can only reference a product the workspace
already publishes to the site, at its real price.

**D4 - COD only.** v1 creates orders with `payment_method='cod'` and
`payment_status='unpaid'`. No payment gateway, no card data, no money
movement, no payment authority needed. Other methods stay out until an
explicit owner decision.

**D5 - Stock moves on merchant confirm, not on anonymous placement.**
Creating an order does not touch Inventory stock. When the merchant
moves an order to `confirmed` in the Website tab, the ordered quantities
decrement the products' stock through Inventory's own movement path;
`cancelled` from `confirmed` restores them. Anonymous visitors therefore
cannot drain stock by placing orders, and no reservation/expiry
machinery is needed in v1. Overselling between placement and confirm is
accepted and surfaced to the merchant as insufficient stock at confirm
time (confirm fails with a readable reason; the order stays pending).

**D6 - One order per cart.** A successful checkout creates the order,
marks the cart converted and clears it; a repeat submit of the same cart
redirects to the same confirmation instead of duplicating the order.

**D7 - Studio surface.** A "Functions" category in the block catalog
holds the cart and checkout blocks (and later wishlist/account). Canvas
previews are static sample renderings with clear sample copy; live
behavior exists only on the published visitor runtime. Product data
display on blocks stays under the existing consent gates; the cart block
itself is website-side and needs no module consent.

## Slices (one concern per PR)

1. This design doc.
2. Cart storage + public cart endpoints (add/update/remove), with
   backend tests mirroring the public_forms abuse cases.
3. Studio "Functions" category + cart block and add-to-cart entry on
   product cards (canvas preview + visitor render + tests).
4. Checkout block + POST creating `StorefrontOrder`/items (re-priced,
   COD, one-order-per-cart, confirmation page state).
5. Stock effect on merchant confirm/cancel in the Website tab
   (Inventory movement + insufficient-stock refusal + tests).

## Abuse and privacy limits

- The cart stays anonymous: its cookie is an unguessable random token with no
  personal data. Storefront accounts shipped after this design (see the status
  note at the end), so a signed-in checkout links the order to the account row
  (`customer_id`) while a guest order keeps it NULL.
- Checkout fields (name, phone, address, notes) are length-capped
  server-side at the model's own column limits; phone is required
  (merchant calls to confirm, matching the COD flow).
- Cart rows expire after 30 days of no activity; expiry is a documented
  cleanup, not a security control.
- Rate limits on cart/checkout POSTs are stricter than the contact form's: 20
  cart mutations per 60 s per visitor, and checkout 5 per 60 s per visitor plus 5
  per 60 s per cart token. They count in `site_rate_hits`, shared across
  instances, with the in-memory counter as the fail-open fallback
  (docs/anonymous-rate-limits.md).
- The visitor never sees stock quantities, cost prices or other
  workspaces' data; product visibility follows the existing publication
  selection owned by Inventory.

## Out of scope for v1

Online payments, coupons, taxes, refunds and visitor-side cancellation,
delivery zones, and order tracking for visitors (which needs the separately
reviewed unguessable capability per the boundary proposal).

## Status 2026-12-06

Two things in this document are now out of date, recorded here rather than
rewritten above:

- Wishlist and the account blocks are no longer out of scope. The wishlist, the
  address book, order history and the Account block shipped (slices 5a to 5c and
  6), together with visitor sign-in by phone code; see
  `docs/storefront-accounts-design.md`.
- The cart and checkout rate limits are no longer per-instance only: they count
  in `site_rate_hits` (docs/anonymous-rate-limits.md).
