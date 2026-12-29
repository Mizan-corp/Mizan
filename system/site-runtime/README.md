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
| `core` | Boot (`data-mz-js` on `<html>`), the module loader, `mz:<name>` events, haptics (`[data-mz-haptic]`, 8 ms on touch screens), and the page-state attributes on `<html>`: `data-scrolled` past 8 px, `data-long` on a page taller than 2.5 screens, `data-far` past 1.5 screens on a page taller than 3, `data-down` on the way down past 64 px, `data-nav` (`forward`, `back`, `tab`) for the page transitions. `[data-mz-back]` links go back in the history when the visitor came from this site; `[data-mz-top]` scrolls to the top in 1.1 s. |
| `motion` | What moves in a section: entrances, photos tied to the scroll, and what follows the pointer. See below. |
| `overlay` | Everything that opens over the page: drawers, sheets, full-screen panels, the menu, the lightbox, dropdowns and toasts. See below. |
| `forms` | A visitor's form: checked field by field, sent without leaving the page. See below. |
| `carousel` | The arrows of a list that scrolls sideways (`[data-mz-carousel]`): each shows only where there is more to see, and moves four fifths of what is in view. |
| `cart` | Adding to the cart from a card (`form[data-mz-add]`) without leaving the page: the count, a tick and a message; what the server refuses is said in the page's words (`data-mz-cart`). Without it the form posts and the page says it. |
| `share` | The product page's share button: the phone's share sheet, else the address copied. |

A module is a file in `src/modules/` exporting `init(runtime)` (`src/runtime.ts`); its name must be
one of the names a variant may declare (`RUNTIME_MODULES` in `sections/declare.py`).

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
