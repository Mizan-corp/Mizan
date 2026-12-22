# A services page reads business data

2026-12-08. Why a visitor could not ask for a service, and the rule that now says so.

## What was wrong

The serving path was already complete. `website_api/routers/public_pages.py` loads the
merchant's published offerings for any page that carries a services catalogue or a request
form (`_services_items`, through the Help Desk module's own consent-scoped provider), and
`render.py` renders the real names, descriptions, starting prices and dropdown options when
it receives them. With no data it renders its sample rows instead, which is what a visitor
saw: "Sample service / Another service" and the note that the published site shows only what
the merchant publishes.

The data never arrived because the page could not be given connected-data access. That
operation refuses a page that "reads no business data", and the check behind it,
`_has_bound_node`, only recognised `bindings`, `card` and `repeat` payloads. The two Help
Desk blocks read the module's publication without any of those, so the page looked static to
the gate and live to the renderer. Every attempt to publish the offerings therefore ended in
the sample path.

## The rule

`app/platform/site/data_reads.py` owns it, free of framework imports so it can be tested
directly:

- `has_data_reads(tree)`: true when the tree carries a binding, a card plan, a repeat plan,
  or a `services_catalog` / `service_request` block.
- `data_read_sources(tree)`: the sorted `module.source` pairs the tree reads, including
  `helpdesk.services` for those two blocks.

`service.py` delegates its `_has_bound_node` and `bound_sources` to those two functions, so
every gate that asks the question gets the same answer.

## What the gates do with it

- Making a page public in synthetic scope refuses a page that reads business data. A services
  page therefore cannot be made public with sample data; it needs the connected-data
  approval.
- Enabling connected-data access requires such a page and records `helpdesk.services` in
  `approved_sources`.
- Publishing a page into an activation that is already public in synthetic scope is refused,
  and republishing a connected page refuses a source set wider than the approved one. Adding
  a services block to an already approved page is inside the approval; adding a binding to a
  different module is not.

## How a merchant makes the offerings live

1. Publish the page. If the page reads connected data and the address is not approved for
   it yet, the publish is refused and the dialog offers the approval in place (see below).
2. Confirm the audience wording. The approval pins the sources the page reads.
4. The visitor page then renders the published offerings, and the request form's dropdown
   lists exactly those, each with the opaque key the form posts. Each offering prints its name
   in the page's language: `helpdesk_offerings.name_en` (migration v143) is served on an
   English page, and an offering with no English name keeps its own. The consent is unchanged,
   since the name in a second language is the same consented field
   (docs/helpdesk-consent-scope-v1.md).

## Approving connected data from the publish refusal

A publish is refused in two cases: the address has no connected-data approval yet, and the
draft reads a source the approval does not cover. Both refusals carry the same fix, so the
publish dialog shows the same wording the home page's connected-data section uses, and the
button records the approval without leaving the dialog.

The recorded set is the sources of the published tree **and** the draft, resolved at the
moment the owner clicks. The draft is included because the refusal that sends an owner here
happens when the draft reads something the published tree does not; without it the approval
could never cover the page the owner is trying to publish. It is not a widening: `publish()`
re-checks that the tree it is about to publish reads a subset of the approved set, so a draft
that grows another source afterwards is refused again and asks again. The consent record is
the versioned one (`AUDIENCE_POLICY_CONNECTED`), so an approval given under older wording
never covers a capability that wording did not describe.

A page that is public in synthetic scope is refused the same way, and the approval replaces
the synthetic activation instead of asking the owner to turn public access off first.

## What is still missing

- **The Studio canvas shows the samples.** Previews, exports and the canvas never receive
  live offerings, so the sample rows stay there by design while the published page is real.
- **The data panel lists the source, not a picker.** `GET /site/data` discovers
  `helpdesk.services` from the collection registry when the module is active. The services
  blocks do not need a binding to read it: the module's website publication is the
  selection.
