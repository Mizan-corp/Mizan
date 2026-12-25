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
| `core` | Boot (`data-mz-js` on `<html>`), the module loader, `mz:<name>` events, haptics (`[data-mz-haptic]`, 8 ms on touch screens), and the page-state attributes on `<html>`: `data-scrolled` past 8 px, `data-long` on a page taller than 2.5 screens, `data-far` past 1.5 screens on a page taller than 3, `data-nav` (`forward`, `back`, `tab`) for the page transitions. |
| `share` | The product page's share button: the phone's share sheet, else the address copied. |

A module is a file in `src/modules/` exporting `init(runtime)` (`src/runtime.ts`); its name must be
one of the names a variant may declare (`RUNTIME_MODULES` in `sections/declare.py`).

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
