# The public sites' runtime

Mizan's own JavaScript for the public sites (ADR-021 D10, PLAN M1-13): TypeScript, no framework,
built into ES modules. Owners cannot add code; the only other scripts a site may carry are the
owner's GA4 and Meta Pixel after consent (PLAN M1-19).

**Progressive enhancement is a hard rule.** Every page works without this runtime: links are links
and forms post. A module upgrades what is already on the page and never draws what a visitor needs.

## How a page loads it

- A page loads one script, `core`, as a module from its own host:
  `<script type="module" src="/_m/<hash>/core.js">`. No page carries an inline script, so the
  pages' policy allows scripts from `'self'` only.
- A section's variant names the modules it needs (`runtime=` in its `section.py`); the page lists
  them on `<html data-mz-runtime="…">`, and an element may name its own (the product page's share
  button). Core imports only those, and only if this build holds them.
- `<hash>` is taken from this folder's sources (`src/`, `package.json`, `tsconfig.json`,
  `build.mjs`) by `system/core/backend/app/platform/site/runtime_files.py`, so an address never
  changes what it holds and is cached for a year.

## Modules

| Module | Does |
|---|---|
| `core` | Boot (`data-mz-js` on `<html>`), the module loader, `mz:<name>` events, haptics (`[data-mz-haptic]`, 8 ms on touch screens), and the page-state attributes on `<html>`: `data-scrolled` past 8 px, `data-long` on a page taller than 2.5 screens, `data-far` past 1.5 screens on a page taller than 3, `data-down` on the way down past 64 px. `[data-mz-back]` links go back in the history when the visitor came from this site; `[data-mz-top]` scrolls to the top in 1.1 s. |
| `nav` | Going from page to page without loading each one whole, with the theme's transition. On every page. See below. |
| `smooth-scroll` | The mouse wheel or trackpad moves the page smoothly, at allwirya.live's pace, where the theme asks for it (`motion.smooth_scroll`). See below. |
| `motion` | What moves in a section: entrances, photos tied to the scroll, and what follows the pointer. See below. |
| `overlay` | Everything that opens over the page: drawers, sheets, full-screen panels, the menu, the lightbox, dropdowns and toasts. See below. |
| `forms` | A visitor's form: checked field by field, sent without leaving the page. See below. |
| `carousel` | The arrows of a list that scrolls sideways (`[data-mz-carousel]`): each shows only where there is more to see, and moves four fifths of what is in view. |
| `cart` | Adding to the cart from a card (`form[data-mz-add]`) without leaving the page: the count, a tick and a message; what the server refuses is said in the page's words (`data-mz-cart`). Without it the form posts and the page says it. |
| `share` | The product page's share button: the phone's share sheet, else the address copied. |
| `editor-bridge` | Only in the site editor's preview (`app/platform/site/preview.py`): says to the editor which section was pressed, marks the one it is on, and puts on a new draft without loading the whole page. It answers the origin in `data-mz-editor` alone. |

A module is a file in `src/modules/` exporting `init(runtime)` (`src/runtime.ts`); its name must be
one of the names a variant may declare (`RUNTIME_MODULES` in `sections/declare.py`).

## From page to page

A press on a link fetches the next page's HTML, puts its `<main>` in place of this one's and changes in the header, the
bars and the footer only what differs (`src/modules/nav.ts`, `src/nav/`). `sections/_nav.css` holds the transitions, at
allwirya.live's times; the theme picks one (`--mz-page`): `app` slides on a phone and rises in on a computer, `fade`, or
`none`. A tab fades on a phone. Reduced motion gets no transition.

- **What it can't put on is loaded as a link always was**: another site, a file, another language, theme or release, a page
  not built from sections, an answer that isn't a page or doesn't come. Between two of those the browser cross-fades by
  itself where it can (`@view-transition`).
- **The history is the browser's own.** Each entry has a key in `history.state` (`mzKey`, `mzAt`), beside what other modules
  keep there. Back and forward return to the height the visitor left, also for a page read from the right. The last 8 pages come
  back as they were left, for 5 minutes.
- **A page is fetched ahead** once a pointer or finger rests on its link for 65 ms, and is used for 15 s; not with data saving on.
  Sending a form or changing the cart drops what was fetched.
- **`data-nav`** on `<html>` says which way the visitor goes: `forward`, `back` or `tab` (a link's own `data-nav`).
- **A module that starts on elements it finds** does so again on `mz:page` (`{ main, back }`), when the next page is on; one page
  can come back, so it must not start twice on an element. `mz:page-leaving` says that this page is about to go.
- **From another module:** `runtime.visit?.(link, replace)` opens a link this way; `false` means the browser must.

## Smooth scrolling

[Lenis](https://github.com/darkroomengineering/lenis) (MIT), its version pinned in `package.json` and built into the module
like any other source.

- **Who gets it:** a visitor with a mouse or trackpad and without reduced motion; core doesn't load it for anyone else.
  Touch, the keys and the scrollbar are always the browser's own.
- **Where:** not on a page that is a form (cart, checkout, order, booking, tracking, account, or any page with a `form`
  section); the server decides (`site/assemble.py`). It stops and starts as the visitor goes from page to page.
- **What scrolls inside the page keeps its own wheel**: a drawer, a dialog, a text box, a list. Anything else that must says
  `data-lenis-prevent`.
- **A module that moves the page** calls `runtime.glide?.(top, ms)` where there is one, and otherwise scrolls it itself.
  A link to a place in the page glides too; the browser jumps first, so its history, focus and the header's height stay right.

## Overlays

A section draws an overlay closed, with `overlay()` from `sections/_partials/overlay.html`, and names
`overlay` in its variant's `runtime`. The looks and motion are in `sections/_overlay.css`.

- **Open it** with `<a href="#<id>" data-mz-open="<id>">`, or with a link to the page it stands for
  (`/cart`). `[data-mz-close]` inside closes it; so do Escape, a tap beside it and, on phones, the back button.
- **Presets** (`data-mz-overlay`): `side-drawer`, `bottom-sheet`, `full-screen`, `menu-stagger`, `lightbox`;
  `data-mz-phone` names another one below 768 px. `dropdown` is a `hidden` `.mz-drop` beside its opener.
- **From another module:** `runtime.emit('open-overlay', { id })`, `emit('close-overlay', { id })`, and
  `emit('toast', { kind, text, action: { label, href, open } })`; without `text` it says the site's own words
  for that kind (the `toasts` section). It tells `overlay-opened` and
  `overlay-closed` with `{ id }`.
- **While a modal one is open,** `<html>` has `data-overlay`; the phone's bottom bars hide on it. Toasts
  sit above a bar whose height the page gives as `--mz-bar-h`.
- **On phones each open overlay is a history entry** (`history.state.mzOverlays`). A link inside one takes the
  entry's place, so back never lands on a step that does nothing. Code that writes `history.state` keeps the
  rest of it.
- **Without the module** (no script, or an old browser) the opener's link shows the overlay as a panel
  through `:target`.

## Motion

The server writes what each section plays, `data-mz-motion="entrance:rise stagger:items …"`; `sections/_motion.css` holds
how it looks. A page loads the module only if something on it moves.

- **Entrances** (`src/motion/enter.ts`) follow allwirya.live's rule: nothing is hidden until the visitor first scrolls, and
  then only what is still below the fold (`data-mz-armed`). Each part comes in once as it comes into view, a row's items
  80 ms apart, a headline line by line; then the page is left as the server sent it. So a page nobody scrolls (a print, a
  whole-page capture, a reader) shows everything.
- **Photos tied to the scroll** (`src/motion/scroll.ts`) run in CSS where the browser has `animation-timeline: view()`;
  elsewhere the module writes the same progress as `--mz-p`.
- **The pointer** (`src/motion/pointer.ts`): a light, a tilt and a pull, only for a mouse or trackpad.
- With reduced motion, or without the module, everything is simply there. Nothing here moves on its own; a part that does
  for more than five seconds (a marquee, an autoplay) brings its own pause control.

## Forms

`sections/_partials/form.html` draws a form that works as it is: the browser checks what it can, and the server sends
the page back with each problem at its field (`site/form_posts.py`). The module upgrades it:

- The rules and the words come from the page (`data-mz-needed`, `data-mz-wrong`, `data-mz-phone`, `data-mz-one-of`), so
  the browser and the server accept the same things. `src/fields.ts` runs them.
- A field is checked when it is left with something in it, and all of them on send. A problem is tied to its field with
  `aria-invalid` and `aria-describedby`; on send a `role="alert"` line says there is one, and the first gets the focus.
  A field left by pressing a button is checked after the press, so the button doesn't move away from under it.
- It posts to the form's own address asking for JSON: `{sent: true}`, or 422 with `{errors: {field: problem}}`. Offline,
  or after too many tries, it says so and keeps every word.
- A WhatsApp link beside the form takes along what was typed in the field `data-mz-carry` names.
- Once sent, the thanks takes the form's place and the focus, and `runtime.emit('form-sent', { id })` tells other modules.

## Building and serving

```sh
npm run build -w system/site-runtime   # type-check, then dist/<module>.js
npm test -w system/site-runtime        # vitest with jsdom
```

- **Production:** the web image builds the modules and lays them out under `/srv/web/_m/<hash>/`
  with the page styles (`runtime_files.py publish`); nginx serves them on the storefront hosts
  (`deploy/server/storefront-hosts.sh`). The API image holds the sources only, for the hash.
- **Development:** the website API serves `/_m/` itself (`website_api/routers/public_runtime.py`),
  the modules from `dist/`. Build again after changing a source: until then the page names the new
  hash and the API answers with the old build, never cached.
