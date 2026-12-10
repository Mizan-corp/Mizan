# A card column that lists the whole catalogue

Status: implemented on the platform side (card listing mode, page-size allowlist, server pager).
The owner's consent wording is unchanged; listing reads the same recorded product selection and
display fields a card section reads, and adds nothing to what a visitor can see.

## One block, two modes

A product-card column already repeats selected products. Listing mode is the same connection with
`mode: 'list'` and a page size of 6, 12 or 24, so the author's column stays the template and the
catalogue becomes the source. A page with 95 products renders 12 cards per request and never
materialises the other 83 as nodes: the page number is a request parameter (`?p=`), so the same
tree serves every page.

The pager is part of the rendered page, not the editor: a `nav.mz-pager` with real anchors
(`rel="prev"`, `rel="next"`), the position in both languages ("صفحة 2 من 8" / "Page 2 of 8"), a
plain span where an end does not exist, and no pager at all when the catalogue fits on one page.
The studio canvas shows page one and states how many pages exist; it does not render the pager,
because the canvas is not the visitor's document.

## The constraint that decides a migration: the page node budget

A page holds at most **500 nodes**, and a listing's expansion is charged against that budget
before it is saved: a 12-card page counts as eleven extra rows of the template (44 nodes for the
four-node card column). This is a budget, not a bug.

The consequence is worth stating plainly, because it decides how an owner moves a hand-built
catalogue page onto a listing:

- A hand-built catalogue is expensive. 95 typed product cards at three nodes each (card, image,
  text) are **285 of the 500 nodes**, before any other section on the page.
- A listing is cheap at rest and charged at render: the same 95 products cost the tree one
  template, and cost the budget one page of expansion.
- So a page **cannot hold both** a hand-built catalogue and a listing of that same catalogue. On a
  page already carrying 95 typed cards the listing is refused, and the message names the page
  limit, not the card count.
- An owner migrating therefore **replaces** the typed cards with the listing. Adding a listing
  beside them will not fit, and no amount of raising the section card limit changes that.

The studio names the two limits separately because they lead to different actions: the page
budget says something has to come off the page, while the 12-card section limit says the section
itself is too big. Both messages are translated.

## Why a refusal has to be marked visible

The studio's notice bar hides routine lines in the app chrome
(`.mz-editor .studio-notice.routine-notice{display:none}`). The bar used to decide routine versus
important by testing the message for English words, so a refusal written in Arabic — the whole
point of the translated sentences above — was classified routine and never appeared. The owner's
switch to a catalogue list then failed silently: the radios stayed where they were and nothing
said why.

Refusals now carry an explicit level (`studioNotice.ts`: `refusalNotice` returns the message and
`important`), and the bar renders that level. The English keyword test stays only as a fallback
for older messages, never as the way a refusal is recognised. The rule for new work: a message the
owner has to act on is marked important at the call site, in whatever language it is written.
