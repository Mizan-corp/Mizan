# Maintenance tracking slice: repair requests, merchant status, visitor tracking

> **Superseded in part (owner's decision, 2026-12-27).** Repair tickets are now an ERP module of their
> own, `repairs` (`activities/general/modules/repairs/README.md`): a shop needs no website to use them.
> D1 (records are website-side) no longer holds: the table is `repair_tickets` since v169, the API is
> `/repairs/tickets` on `repairs:view` and `repairs:manage`, and the merchant's screen is `/repairs`.
> D2 (the code is the capability) and D4 (the public lookup) still do; the site reads the tickets
> through the neutral registry in `app/framework/tracking.py`.
>
> **The result may ask a question (v178).** When the repair has a price nobody answered, the result shows
> the exact amount with two buttons. They post a one-time token (30 minutes, `POST
> /track/{slug}/{page}/answer`) that names that price and nothing else: no code or phone travels again,
> a price that changed since isn't answered, and the page then shows the new one. Answers have a rate
> limit of their own.

Status: DESIGN, first slice of the owner-approved build list item 2
("maintenance tracking", Wirya's تتبع جهازك; continue-the-plan message of
2026-12-02 09:22 EET). Follows the same one-concern-per-PR slicing as the
store commerce build (docs/studio-commerce-design.md).

## Context

The clone-acceptance target (allwirya.live) has a repair-tracking page:
a visitor enters a ticket code plus the phone number they booked with and
sees their device and its repair step ("Step 2 of 6 · Diagnosis"). Booking
itself (احجز صيانة) is already covered: the native form block lands any
visitor request in the Website inbox (G6). The missing function is the
record the merchant tracks and the visitor looks up.

Per the owner rule G11 (2026-12-01): visitor-facing functionality is a
website feature, NOT tied to any module; it lives entirely on the website
side and its Studio blocks go under the "Functions" block category. The
cart/checkout/orders build followed that rule; maintenance tracking does
too. No helpdesk or field_service dependency: a repair shop that only uses
the website builder must get booking + tracking without enabling ERP
modules.

## Design decisions

**D1 - Records are website-side.** A new tenant-scoped table
`site_maintenance_requests` (same posture as `site_carts`: RLS tenant
isolation, default tenant from the request context) holds: tracking code,
customer name and phone, device label, fault description, status step,
public note, internal note, timestamps. Phone and free text are
length-capped at the model's own columns, matching the checkout fields.

**D2 - The tracking code is the capability.** Code format
`MNT-` + 8 Crockford-base32 characters from a cryptographic RNG (~40 bits
of entropy against online guessing, which the rate limit in D4 makes the
only practical path). Sequential or date-derived codes (Wirya's own
WR-2611-0042 shape) are rejected: they make every ticket enumerable.
The code is shown to the merchant on the record and to the customer on
the merchant's own channels (receipt, WhatsApp); the site never lists
codes.

**D3 - Merchant surface is the Website tab.** Next to Orders: a
maintenance list (newest first, filter by step, search by code/phone/
device), a create form (the merchant books devices that arrive by phone
or in person), and a step update. Every route is guarded by `site.manage`
and workspace-scoped, exactly like the orders surface. Editing customer
fields and deleting records stay out of v1; a wrong record is cancelled,
not edited.

**D4 - The public lookup is a POST with a uniform failure.** The visitor
posts code + phone; the phone is normalized to digits and compared
exactly. Wrong code, wrong phone and malformed input all get the SAME
"not found" rendering: no oracle about which half failed. The endpoint
reuses the public_forms boundary posture (host match, activation triple,
block existence in the published tree, Origin allowlist, streamed body
cap) with a stricter per-IP rate limit, the checkout's per-IP shape
(5 posts / 60 s). A correct pair never reveals more than: device label,
the ticket's code (the one the visitor typed, so a customer with two
devices can tell them apart), current step with its position ("Step 2 of
6"), the public note and the last-update date. Customer name, phone, internal note and every other
column never leave the server. The result comes back through a 303 to
the same page carrying a one-time, five-minute result token
(`?tr=<random>`), so codes and phones never appear in URLs, logs or
browser history; a refreshed or shared link shows nothing.

**D5 - Steps are a fixed bilingual ladder.** Six steps, stored as an
index: received (تم الاستلام), diagnosis (الفحص والتشخيص), waiting for
parts (بانتظار قطع غيار), repairing (جارٍ الإصلاح), ready (جاهز
للاستلام), delivered (تم التسليم); plus cancelled (ملغي), which the
visitor sees as a plain cancellation without a step number. Custom step
labels are a later slice; the ladder covers the acceptance target's
"Step N of 6" shape exactly.

**D6 - Studio surface.** A "Maintenance tracking" block under the
Functions category (next to cart and checkout): canvas previews render
the two-field form inert (it can never post anywhere, same rule as the
checkout block); live behavior exists only on the published visitor
route. Block content keys: title, code/phone labels, submit label,
not-found text, per-step display is the renderer's from D5.

**D7 - No visitor accounts and no notifications in v1.** Tracking is the
code + phone pair; nothing is emailed or messaged. Booking automation
(form submission creating a request) is a separate later decision, not
assumed here.

## Slices (one concern per PR)

1. This design doc.
2. `site_maintenance_requests` model + migration (RLS, indexes) +
   Website tab maintenance surface (list, create, step update) with
   backend tests.
3. Public track endpoint: code+phone boundary, uniform failure, rate
   limits, one-time result token, with abuse tests mirroring the
   checkout suite.
4. Studio Functions block + visitor render (form, found state, not-found
   state, cancelled state) with block and rendering tests.

## Abuse and privacy limits

- The lookup is the only unauthenticated read; it returns the D4 minimum
  and nothing else, and it cannot enumerate (D2 + uniform failure + rate
  limit).
- Result tokens are single-use, expire after five minutes, and carry no
  data themselves.
- Customer PII is name + phone + device + fault, capped at model column
  lengths; internal notes never render publicly by construction (the
  public read selects its fields, it does not filter a wider row).
- Records expire with the workspace; no separate retention promise in v1.

## Out of scope for v1

Editing or deleting requests, custom step ladders, booking automation
from the form block, customer notifications (WhatsApp/SMS/email),
attachments (device photos), parts and cost tracking on the request,
visitor accounts.
