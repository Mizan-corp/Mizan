# Consent wording: the product name in every language (v4 amendment)

Status: **deliberate wording change** (main, 2026-12-08 14:15 EET: "extend it
properly to the route-item reader, and change the consent wording on purpose").
No new schema version and no migration: the wording names the product's own
name in the languages Inventory already records for it, which is the field the
v0-v4 wordings have always covered ("أسماء المنتجات المختارة"). Nothing new is
retrievable: the same row's `name_en`, no new column class, no new audience.

## What changed

- The consent question and the panel summary now say the product name shows in
  every language recorded for it in Inventory (Arabic and English).
- `_read_item_row` (scoped element reads and URL-selected detail reads) selects
  `Product.name_en` next to `Product.name`, exactly as the card readers already
  did, so a product's own page prints its name in the page language instead of
  falling back to Arabic.
- The pinned column-set tests for those readers were updated to the new
  contract with a comment saying it changed on purpose. Optional display fields
  (price, image, description, availability) stay out until each is opted in;
  those assertions are unchanged in substance.

## Why no v5

v1-v4 each added something a reader could newly retrieve: lists, bound
elements, public pages, category membership, URL-selected records, the
description field. This adds none of those. The name in its other language is
the same consented field, so a new recorded version would tell the owner their
consent was narrower than it is. If the owner wants the record itself to show
the amended words as a distinct version, that is a one-line version bump and
the writer can stamp v5 without changing what is read.

## The rule this pins

The approval covers the name in every language recorded for it, including a name
entered after the approval was saved. The owner enters both names in their own
ERP; typing an English name for a product is a request for the site to show it
in English, so serving it is their intent rather than a new disclosure. No
re-approval step and no fresh opt-in gate. A product outside the approved set
still never appears at all. Pinned by
`tests/test_route_item_bindings.py::RouteItemReadTests::test_an_approved_item_shows_the_name_in_each_page_language`.

The same rule governs `helpdesk_offerings.name_en` under the Help Desk v0
services wording (docs/helpdesk-consent-scope-v1.md): the name field in a second
language is the same field, so the v0 "names only" wording covers it while the
description and the starting price stay refused.

Decision (2026-12-09 12:20 EET): keep this behaviour instead of adding a
localized-name opt-in, because a language is not a new data category. Pinned end
to end for both modules by `tests/test_old_approval_name_language.py`, whose
synthetic row is the consent JSON a writer saved before the localized name column
existed: the English name is served, and no column beyond id, name and name_en is
selected.

## Scope of the change

Older saved rows keep their recorded version and their recorded scope. The
readers accept v4 as before; only the wording shown when saving a policy
changed, so a re-save records the same v4 version under clearer words.
