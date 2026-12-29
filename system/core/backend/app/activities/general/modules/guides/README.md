# Guides

`guides`: a business module of the `general` activity (active). Its contract is
`manifest.json`; the layout and rules are in docs/MODULE_STANDARD.md.

A shop writes short guides for its website. Each has a title, a text, a photo if there is one, and at its end a
service or product of the shop's. The approved design is `guides/DESIGN.md` in the redesign folder.

- **A draft needs nothing; publishing needs a title and a text in the website's main language, and a service or
  product** when the shop has any on its website. Saving a published guide changes the website at once.
- **English is optional.** A guide without it isn't on the English pages.
- **The address** is made from the title when the guide is first published, and stays.
- **The service or product** is read each time through `framework/site_records.py`, so its name, photo and price are
  today's. This module names no other: a module that has records on the website describes them itself.
- **On the website** (`site/public.py`, framework/public_pages.py): the page of all guides, one page each, their cards and
  who may see a photo. The website draws them. The form's preview is that same drawing (`POST /guides/preview`).
- **Off hides, never deletes.** There is no unfinished work to ask about: a draft can wait.
