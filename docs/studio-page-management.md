# Managing pages in the Studio, 7 December 2026

The Studio's Pages panel no longer says page creation, renaming and archiving are not connected. A
workspace can now build a site of any size from the Studio: create a page, name it in Arabic and
English, give it an address, open and edit it, rename it, publish it and archive it, and a published
page serves on the workspace's own public host in both content languages.

## What a page is

Nothing new. A page is still one `site_pages` row with the same columns the seven existing pages use:
`slug`, `titles` (one title per content language), `draft_tree`, `published_tree`,
`published_titles`, `status` and the revision history. This work adds no parallel model and no new
table. Everything the Studio shows is read from the same endpoints the editor already used.

## Creating

New page takes a title in Arabic and/or English (at least one) and an address. The address is
suggested from the English title and stops following it as soon as someone edits it by hand. The
form builds the same section › columns › column › heading tree the editor uses, with one heading
text per language given, so a new page opens in the editor as an ordinary draft. Duplicate addresses,
a forbidden account and an uncertain network result are handled as before: input is kept, a conflict
never replaces a page, and an uncertain result blocks a repeat submit until the list is refreshed.

## Renaming

`PUT /site/pages/{page_id}/titles` takes `{"titles": {"ar": …, "en": …}}` and writes only the
`titles` column, through the same validation the editor already applies (known language keys,
1–120 characters, at least one title). It refuses an archived page with 409, and it does not touch
the slug, the draft tree, the published tree or the revision count. The published page keeps serving
the titles it was published with until the next publish, which is what `published_titles` is for: a
rename is visible publicly only when the page is published again.

## Archiving

Archive sets the status to `archived`. It deletes nothing: titles, draft tree, published tree,
published titles and revisions all stay, and the public page stops serving (404) because the public
read only serves `status = 'published'`. Reopen restores the previous status, so an archived page
comes back exactly as it was.

## Where it lives

- `system/core/backend/app/platform/site/service.py`: `rename_page`, plus the existing
  create/publish/archive/reopen paths it reuses.
- `system/core/backend/app/platform/site/router.py`: the titles route.
- `system/erp/frontend/src/platform/site/studio/`: `NewPage.tsx` and `newPage.ts` (creation),
  `PageActions.tsx` (rename, archive, reopen), `SitePagesPanel.tsx` (the Pages list shared by the
  explorer and the empty workspace), and the wiring in `NativeLibrary.tsx`, `NativeStudio.tsx` and
  `PreviewSession.tsx`.

## Validation

Backend, in the api image with the full checkout mounted against a real postgres: the erp suite
`511 passed, 85 warnings in 541.53s (0:09:01)` and the website suite `274 passed, 15 warnings in
11.16s`. Frontend: `tsc -b && vite build` passes (`✓ built in 19.42s`), and the Studio's unit tests
are `Test Files 66 passed (66)`, `Tests 418 passed | 1 skipped (419)`.

Live, on a throwaway tenant of a local stack: create 201, draft, publish, public-access, rename,
republish; then, with fresh requests rather than the state right after the click, the public page
serves the Arabic title with `lang="ar"` and hreflang, `?lang=en` serves the English title with
`dir="ltr"` and no Arabic title, `?lang=fr` falls back, an archived page 404s publicly while its row
keeps `status=archived`, `published=true` and both titles, and reopen returns it to published.

Not verified: the Studio UI was not driven as a person in a browser, so there is no browser-level
post-reload evidence, only the API and public-page one. The frontend lane covered the
`system/erp/frontend` workspace only, not a build of every workspace. Nothing ran against the
production tenant or the live `allmizan.live` hosts.
