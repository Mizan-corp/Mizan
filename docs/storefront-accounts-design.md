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
- **No paid tools or subscriptions** (standing owner constraint), and the OTP
  channel is **WhatsApp through the self-hosted OpenWA gateway on homie**
  (owner decision 2026-12-05, after the SMS route was ruled out on cost). The
  merchant-visible code stays only as a development and degradation fallback.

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
- **The code delivery channel exists as a deployment, not as code in this
  repo.** OpenWA (`ghcr.io/rmyndharis/openwa:latest`) is already on homie as
  the container `marzoq-openwa`, exited (code 137) six weeks ago, with its data
  volume at `/home/ammar/OpenWA/data` (sqlite databases, `.env.generated`,
  `sessions/`, `plugins/`) and an API key at `/home/ammar/openwa.api.key`. It
  needs to be brought back and given a **new, dedicated session** for OTP; the
  Marzoq session in the same instance is not ours to send from. Nothing in the
  Mizan backend talks to it yet, and the repo's own WhatsApp Business module is
  still a scaffold (`whatsapp_message_log` plus three routes, empty service).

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

**D3a - The merchant-visible sender keeps a reversible copy, and that is the one
exception.** That sender cannot deliver anything itself: the merchant has to
read the code out to the visitor, so the plaintext has to be recoverable for the
code's five-minute life. `site_customer_codes.code_plain` holds it, and it is
cleared the moment the code is used, the moment it expires (the sweep clears it
with the row), and the moment a newer code for the same phone replaces it -
which also retires the older row. Verification never reads it: it compares
against `code_hash` with a constant-time check. The column stays NULL for any
sender that delivers the code itself, and the merchant panel only ever shows
rows that are unused and unexpired. This is a deliberate, written-down exception
to "hashed at rest", not an oversight, and it disappears with the sender that
needs it.

**D4 - Sessions are opaque tokens, hashed at rest, exactly like the cart.** A
256-bit token in an `HttpOnly; SameSite=Lax; Secure` cookie scoped to the site
path; the database stores only its SHA-256 hash, plus `created_at`,
`last_seen_at` and `expires_at` (30 days, sliding). Sign-out deletes the row.
Changing the phone on an account revokes every session for it.

**D5 - Code delivery sits behind one interface with three implementations,
and WhatsApp is the v1 sender.** A `CodeSender` interface with: (a) *whatsapp*,
the v1 sender, posting to the OpenWA gateway on homie (see the sender section
below); (b) *merchant-visible*, the development and degradation fallback: the
code appears in the Website tab's Customers panel for that site, labelled as
interim, and it is what a visitor's sign-in falls back to when the WhatsApp
session is not ready; (c) *provider SMS*, kept as a documented escape hatch and
switched on only by an explicit owner decision, because it needs a provider
account, its API credentials as deployment secrets rather than in the database,
a per-message cost the owner accepts, sender-ID registration where the provider
requires it, and his approval for that spend. Nothing outside the sender knows
how the code travels, so switching between them is one small PR.

**Nothing that needs a real phone number is built until the owner supplies a
dedicated number.** Until then the whatsapp sender stays disabled by
configuration, the merchant-visible sender is the only one enabled, and the
WhatsApp code path is exercised against a test session only.

**Implemented in slice 3.** `app/platform/site/code_sender.py` holds the
interface and the two enabled senders. `OTP_SENDER` selects one and defaults to
`merchant_visible`; the whatsapp sender is only built when `OTP_SENDER=whatsapp`
*and* `OPENWA_BASE_URL`, `OPENWA_SESSION_ID` and `OPENWA_API_KEY` are all set, so
a default deployment cannot reach a gateway. The code request writes the row as
the merchant-visible fallback first, then asks the sender: a sender that carries
the code clears `code_plain` and records `sent_via`, and a sender that is down
changes nothing and the visitor still gets the same uniform answer. A send never
claims delivery - the gateway's 201 means accepted, not received.

**Delivery settings and retries moved to their own document.**
`docs/storefront-otp-delivery.md` carries the environment variables, the gateway
contract, the one-retry policy and every failure case. One thing it records that
belongs here too: an **email fallback is deferred**. A visitor has no address on
file - `site_customers` is keyed by phone and the sign-in form posts a phone only -
so the only fallback today is the merchant-visible panel. Adding email would mean
collecting an address on the sign-in form and changing the uniform-answer rule,
which is the owner's decision, not a wiring change.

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

The code-entry state says where the code went (sf9 trial): «بعتنالك كود على
واتساب على +20 100 ••• ••67» when a sender carried it, «المحل هيتواصل معاك على …
ويقولك الكود» when it waits in the merchant's list (`sent_via`), then that the
code works for five minutes, «غيّر الرقم» back to the phone form, and «ابعت تاني»
once the sixty-second cooldown is over. It reads the code row named by a
`mizan_acode_<slug>` cookie (`HttpOnly`, `SameSite=Lax`, the code's five minutes,
the row's id only), so no number rides in a URL; the number is shown masked, and
the verify form carries it in a hidden field instead of asking again. This
cookie goes where the pages are: `/` on a shop's own host, `/site/<slug>` on a literal host. The
session cookie goes on `/` on both, because the visitor's forms post to `/account/…` and `/cart/…`.

**D12 - No oracle, no enumeration, no PII in URLs.** Every code request answers
with the same 303 whether the phone is known or not. Account pages are
activation-gated like any other site page, so an unknown (host, slug, path)
answers like any other unknown page. Sessions and codes are only ever carried
in cookies or POST bodies.

## The sender: self-hosted OpenWA on homie

Ground checked on 2026-12-05 against the project's own repository and docs, and
against homie itself. It is written down here because every fact below is one
we would otherwise rediscover the hard way.

**Which project.** `github.com/rmyndharis/OpenWA` (homepage `www.open-wa.org`),
MIT licensed, free, self-hosted, Docker-native, multi-session, with a dashboard,
API keys, webhooks and Swagger docs. It is *not* `@open-wa/wa-automate`
(`openwa.dev`), which carries the Hippocratic + Do Not Harm license and needs a
Restricted or Premium feature key to start a chat with a new number, which is
exactly what an OTP to a visitor is. The MIT project is the only free path, and
it is the one already on homie.

**Engine.** Pin `ENGINE_TYPE=whatsapp-web.js`, the default. The project's own
guidance: whatsapp-web.js drives a real headless Chromium, so it looks like
genuine WhatsApp Web traffic and carries the **lower** ban risk, at roughly
**300-500 MB RAM per session**; Baileys speaks the multi-device WebSocket
directly, is easier to fingerprint (**higher** risk) and uses 30-80 MB. For one
low-volume OTP session the memory is affordable and the risk profile is the
better one, so the engine is pinned rather than left to the dashboard default.

**What it needs on homie.** The `openwa-api` container listening on
`127.0.0.1:2785`, and a persistent volume at `/app/data` holding the sqlite
databases, `.env.generated`, `plugins/` and `sessions/` — the linked-device
profile lives there, so losing that volume means re-pairing by QR. The compose
file's default `mem_limit` is 2g, which is more than the whole box: it must be
pinned well below that (see memory below).

**Homie's actual numbers.** 1967 MB RAM total, about 950 MB available, 77 MB
free, with 6 GB of swap of which 843 MB is in use; `/` has 46 GB free and
`/srv` 122 GB free, so disk is not the constraint. A whatsapp-web.js session at
300-500 MB plus Chromium next to traefik, postgres, the mail server, MeshCentral
and the Mizan containers is a **tight fit**, and the existing `marzoq-openwa`
container exited with code 137, which is what an OOM kill looks like. So: pin
`OPENWA_MEM_LIMIT` to roughly 600-700m, run **one** session, keep
`OPENWA_PIDS_LIMIT` at its 2048 default (Chromium is process-heavy and a low
ceiling kills a session mid-spawn), and treat "OpenWA moves to its own host" as
the answer if it starts thrashing. This is the one part of the design that can
fail for reasons outside our code.

**QR pairing, once per number.** `POST /api/sessions` creates the session,
`GET /api/sessions/:id` reports its status
(`created | initializing | qr_ready | authenticating | ready | disconnected |
action_required | failed`), and the QR arrives as the `session.qr` event (needs
`sessions:pair`) and on the dashboard. The owner scans it once from the
dedicated number's WhatsApp. `AUTO_START_SESSIONS` brings the session back after
a restart, and the volume keeps it linked. Two known gates: some accounts are
asked for a passkey when linking a companion device and then never complete, on
either engine, and a session that is logged out can only be restored by scanning
a new QR. Neither is something code on our side can work around.

**Sending.** `POST /api/sessions/{sessionId}/messages/send-text` with the key in
an `X-API-Key` header (never in a URL) and a body of
`{"chatId": "<E.164 digits>@c.us", "text": "..."}`; the text cap is 4096
characters, which an OTP message never approaches. `201` means the gateway
accepted the message, **not** that the visitor received it, so delivery is never
claimed. `GET /api/sessions/:id/contacts/check/:number` answers whether a number
is on WhatsApp at all before we send.

**Pacing and limits.** The gateway ships `SEND_PACING_ENABLED` with a per-session
daily allowance that grows with session age (`SEND_PACING_WARMUP_SCHEDULE`), a
separate cap on new conversations (`SEND_PACING_COLD_DAILY_CAP`), a
consecutive-failure breaker, `delayBetweenMessages` for bulk work and a typing
simulation for single sends; the project's guidance is that a few messages per
minute per session is sustainable and thousands per hour is not. Its
`RATE_LIMIT_*` variables are API-abuse protection, not send caps. Our own OTP
caps (sixty-second resend cooldown, five attempts, per-phone daily window) sit
underneath these and are the ones that matter for a login flow.

**Ban risk, honestly.** OpenWA is an unofficial client. The project says plainly
that the risk of restriction or ban is never zero, that the number must be
dedicated and disposable, that a fresh number must be warmed up like a human for
days, and that cold-blasting strangers is the fastest way to get restricted. An
OTP to a visitor who has never messaged the site is a cold first message, which
is the risky class even though the project lists "OTP to your own users" among
the safest workloads. Two concrete failure modes are documented rather than
hypothetical: a **first** message to a brand-new contact can be dropped by
WhatsApp's own trust policy while the API still answers success (project issue
#830), and datacenter IPs are flagged more aggressively than residential ones.
The project also says outright that it is not approved for regulated
environments. That is why the merchant-visible fallback exists and why the
sender is never allowed to be the only way a visitor can get in.

**When the session drops.** The sender reads `GET /api/sessions/:id` before
sending and treats anything other than `ready` as down. A down sender never
fails a visitor's request and never retries in a loop: the OTP request still
answers the same uniform 303, the code is delivered through the
merchant-visible fallback, the Website tab shows that the WhatsApp session is
down and that codes are in the panel, and one row is logged for the merchant.
The same path covers `action_required` (the passkey gate) and a `failed` start.

## Slices (one concern per PR)

1. This design doc.
2. `site_customers`, `site_customer_codes` and the code request/verify
   endpoints: normalization, hashing, TTL, attempts, resend cooldown, rate
   limits, uniform answers. Backend tests mirror the cart and form abuse cases.
2b. The merchant-visible code panel in the Website tab: pending codes for this
   site, customers and their orders, with the panel reading the plaintext copy
   D3a describes.
3. The WhatsApp sender: the `CodeSender` interface, the OpenWA client (send,
   health, uniform failure handling), configuration for gateway URL, session id
   and API key, the merchant-visible fallback wiring, and tests against a stubbed
   gateway. Disabled by default until a dedicated number exists.
4. `site_customer_sessions`: sign-in completion, the session cookie, sign-out,
   and the Account block rendering its three states on the visitor runtime.
5. The account page sections: orders and statuses, addresses (add, edit,
   delete, set default), wishlist add/remove from product cards.
6. Checkout integration: `customer_id` on signed-in orders, prefill from the
   default address, and claiming a past guest order by matching the verified
   phone.
7. Studio polish for the Account block: canvas preview states, bilingual copy,
   tests. (May fold into slice 4 if it stays small.)

## Abuse and privacy limits

- Codes: six digits, hashed, five minutes, single use, five attempts, sixty
  second resend cooldown. Rate limits: 5 code requests per 300 s per (IP, host,
  slug) and 30 verification attempts per 24 hours per (host, slug, phone), on top
  of the 10-codes-per-phone daily guard that is read from the rows themselves.
  Every one of those windows counts in `site_rate_hits`, so all instances share
  one count, and the bucket is a SHA-256 of the key, so no address or phone is
  stored. The in-memory counter is only the fail-open fallback when the database
  is unreachable: docs/anonymous-rate-limits.md.
- Sessions: 256-bit tokens, hashed at rest, `HttpOnly`, `SameSite=Lax`,
  `Secure`, path-scoped, 30-day sliding expiry, revoked on sign-out and on any
  phone change.
- The merchant sees only their own site's customers. The visitor sees only
  their own orders, addresses and wishlist. No phone numbers in URLs, no
  account-existence answers, no codes in logs.
- Deleting an account is a merchant-side action in v1 (archive the row, keep
  the orders), not a visitor self-service flow.
- The WhatsApp sender holds one dedicated, disposable number. It is never the
  owner's personal or business number, its session volume is a secret-bearing
  artifact, and its API key is a deployment secret sent only in a header.
- A visitor's phone number reaches the gateway and nothing else about them does:
  the message body is the code and the site name, no order details, no name.

## Out of scope for v1

Passwords and password resets, email accounts, social sign-in, cross-merchant
identity or a shared login, visitor-side order cancellation or refunds,
notification sending beyond the sign-in code (order updates stay
merchant-initiated), loyalty or points, saved payment methods (there is no
online payment in v1), account deletion by the visitor, and any account surface
inside the ERP's planned `customer_portal` module.

Also out of scope until the owner supplies the number: connecting a real
WhatsApp session, sending a real code, and any change to the gateway's own
deployment beyond bringing the existing instance back with a dedicated session.
