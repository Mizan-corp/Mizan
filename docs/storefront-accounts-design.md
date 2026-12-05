# Storefront accounts slice: visitor sign-in by phone code, account page, addresses, wishlist

Status: DESIGN, first slice of the storefront-accounts item (owner build list,
queued after the builder gaps and before Help Desk). Nothing here is merged or
deployed; every slice lands as its own PR and merges only on the owner's word.

## Owner decisions this design follows

- **Accounts are in scope for storefront v1** (owner instruction relayed
  2026-12-05): phone one-time code, no password; an account page with orders
  and status, addresses and a wishlist; scoped per merchant site; guest
  checkout stays as it is; one PR per slice.
- **UI in Studio, data in the ERP module** (2026-11-25 17:38): visitor-facing
  blocks are Studio; the merchant's view of customers lives in the Website tab.
- **Website tab manages orders** (2026-11-25 17:22): the same tab gains a
  Customers surface next to Orders and Maintenance.
- **Functions category** (2026-12-01 15:28): visitor-facing function blocks,
  including the account block, live under "Functions" in the Studio catalog.
- **No paid tools or subscriptions** (standing owner constraint): the code
  sender therefore ships as the merchant-visible interim in v1, and a real SMS
  provider is switched on only by an explicit owner decision.

This document extends `docs/studio-commerce-design.md`. That design put shopper
accounts out of scope for the cart/checkout slice; the owner has since asked
for them, so the trust boundary is designed here rather than bolted onto the
cart.

## What exists today

- **Orders already carry the identity the account needs.** `StorefrontOrder`
  stores `customer_name`, `customer_phone` (required, `String(32)`),
  `customer_email` (optional), `delivery_address`, `delivery_type`, status
  (`pending -> confirmed -> preparing -> out_for_delivery -> completed`, or
  `cancelled`) and the re-priced money fields. There is no `customer_id`.
- **The visitor write boundary is settled.** `website_api/routers/public_cart.py`
  and `public_forms.py` share one shape: configured-host match, an enabled
  `site_activation` row for the exact (host, slug, page_path) triple, block
  existence in the published tree, Origin allowlist, fixed-window rate limits,
  streamed body caps, a honeypot, and a uniform 303 answer that is never an
  oracle.
- **The visitor cart already proves the cookie pattern.** Cart identity is an
  opaque 256-bit token in an `HttpOnly; SameSite=Lax; Secure` cookie scoped to
  the mounted site path; the database stores only its SHA-256 hash.
- **Maintenance tracking already proves the capability pattern.**
  `site_maintenance_requests` + `site_maintenance_lookups` issue a one-time
  result token instead of exposing a guessable public order id.
- **The renderer ships zero visitor JavaScript.** Static escaped HTML; buttons
  are links, forms are plain HTML forms.
- **There is no code delivery channel.** No SMS provider anywhere in the repo
  (no Twilio, Vonage or local aggregator, no SMS client, no OTP table), and the
  WhatsApp Business integration is a scaffold: `whatsapp_message_log` plus
  `status`, `send-receipt` and `messages` routes, with `service.py` still
  empty. This is the one open owner decision below.

## Design decisions

**D1 - Accounts are website-side, tenant-scoped rows.** They live beside the
cart and the maintenance tables in `app/platform/site/models.py`, not in the
`storefront` module and not in the planned `customer_portal` module (which is
an ERP-side B2B surface for XMOD-13, a different audience). New tables:
`site_customers`, `site_customer_codes`, `site_customer_sessions`,
`site_customer_addresses`, `site_customer_wishlist_items`.

**D2 - The phone number is the identity, and there is no password.** The phone
is normalized to E.164 (`+20` default country, national trunk `0` stripped) and
stored normalized; the raw entry is kept only on the order, as today. A unique
constraint on `(tenant_id, phone_e164)` makes one account per phone per
merchant. No email-only accounts, no password column, no password reset flow,
nothing to leak or reuse.

**D3 - Sign-in is a one-time code, hashed at rest, with hard limits.** Six
digits, generated with `secrets`, stored as a per-row salted SHA-256 hash, five
minute expiry, single use, five wrong attempts burn the code, a sixty second
resend cooldown, and a fixed-window cap per (IP, host, phone) and per phone per
site. Codes are never logged and never rendered in a URL. The verification
answer is identical whether or not the phone has an account: a correct code
creates the account on first use.

**D4 - Sessions are opaque tokens, hashed at rest, exactly like the cart.** A
256-bit token in an `HttpOnly; SameSite=Lax; Secure` cookie scoped to the site
path; the database stores only its SHA-256 hash, plus `created_at`,
`last_seen_at` and `expires_at` (30 days, sliding). Sign-out deletes the row.
Changing the phone on an account revokes every session for it.

**D5 - Code delivery sits behind one interface, and the owner picks the
sender.** A `CodeSender` with two implementations: (a) *merchant-visible*, the
v1 default: the code appears in the Website tab's Customers panel for that
site, labelled as interim, so a visitor can be signed in today with no new
account and no per-message cost; (b) *provider SMS*, behind configuration,
switched on when the owner chooses a provider (this needs a paid account,
credentials and a per-message cost, so it is his decision and his money).
Switching senders is one small PR because nothing else knows how the code
travels. WhatsApp over the existing gateway becomes a third implementation once
that integration actually sends.

What the switch to a real sender needs, recorded here so it is not rediscovered
later: a provider account (an Egyptian SMS aggregator or an international one),
its API credentials stored as deployment secrets rather than in the database, a
per-message cost the owner accepts, sender-ID registration where the provider
requires it, and the owner's explicit approval for that spend. Until all of
that exists, the interim sender is the only one enabled, and it is labelled
interim in the Website tab and in this document.

**D6 - Accounts are scoped per merchant site and never shared.** Two merchants
in the same deployment keep separate customer rows for the same phone. There is
no cross-site identity, no shared session cookie, no directory of phones, and
one site's merchant cannot see another's customers.

**D7 - Guest checkout stays, and accounts are additive.** Checkout works
exactly as today without an account. `StorefrontOrder` gains a nullable
`customer_id`; a signed-in checkout sets it, a guest checkout leaves it NULL.
Claiming a past guest order requires the order's `customer_phone` to equal the
verified account phone; no other path links orders to an account.

**D8 - Addresses belong to the account, orders keep their own copy.** Up to ten
addresses per customer, one default, each with a label, recipient name, phone
and address text. Checkout may prefill from the default, but the posted
address is still validated and copied onto the order, so an order never
changes when an address is edited or deleted later.

**D9 - The wishlist is a list of product references, nothing more.** Unique
`(customer_id, product_id)` rows. An item is addable and visible only while
that product is exposable on the site through the same consent-checked
`read_route_item` path the cart uses; a product that stops being exposable
disappears from the wishlist view without deleting the row. The wishlist never
affects price, stock or checkout.

**D10 - The merchant surface is a Customers section in the Website tab.** Next
to Orders and Maintenance: search by phone, the customer's orders and statuses,
their addresses read-only, and, while the interim sender is active, the pending
codes for that site with their expiry. `site.manage` permission, workspace
scoped.

**D11 - The Studio surface is an Account block under Functions.** One block
that renders signed-out (phone form), code-entry and signed-in states on the
published runtime; canvas previews are static sample renderings with sample
copy, like the cart and checkout blocks.

**D12 - No oracle, no enumeration, no PII in URLs.** Every code request answers
with the same 303 whether the phone is known or not. Account pages are
activation-gated like any other site page, so an unknown (host, slug, path)
answers like any other unknown page. Sessions and codes are only ever carried
in cookies or POST bodies.

## Slices (one concern per PR)

1. This design doc.
2. `site_customers`, `site_customer_codes` and the code request/verify
   endpoints: normalization, hashing, TTL, attempts, resend cooldown, rate
   limits, uniform answers, plus the interim merchant-visible code panel in the
   Website tab. Backend tests mirror the cart and form abuse cases.
3. `site_customer_sessions`: sign-in completion, the session cookie, sign-out,
   and the Account block rendering its three states on the visitor runtime.
4. The account page sections: orders and statuses, addresses (add, edit,
   delete, set default), wishlist add/remove from product cards.
5. Checkout integration: `customer_id` on signed-in orders, prefill from the
   default address, and claiming a past guest order by matching the verified
   phone.
6. Studio polish for the Account block: canvas preview states, bilingual copy,
   tests. (May fold into slice 3 if it stays small.)

## Abuse and privacy limits

- Codes: six digits, hashed, five minutes, single use, five attempts, sixty
  second resend cooldown, per-(IP, host, phone) and per-phone fixed windows.
  In-memory windows, so per-instance on serverless: they blunt abuse, they are
  not a global quota.
- Sessions: 256-bit tokens, hashed at rest, `HttpOnly`, `SameSite=Lax`,
  `Secure`, path-scoped, 30-day sliding expiry, revoked on sign-out and on any
  phone change.
- The merchant sees only their own site's customers. The visitor sees only
  their own orders, addresses and wishlist. No phone numbers in URLs, no
  account-existence answers, no codes in logs.
- Deleting an account is a merchant-side action in v1 (archive the row, keep
  the orders), not a visitor self-service flow.

## Out of scope for v1

Passwords and password resets, email accounts, social sign-in, cross-merchant
identity or a shared login, visitor-side order cancellation or refunds,
notification sending (order updates stay merchant-initiated), loyalty or
points, saved payment methods (there is no online payment in v1), account
deletion by the visitor, and any account surface inside the ERP's planned
`customer_portal` module.
