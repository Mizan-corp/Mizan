# Per-workspace public site host

`PUBLIC_SITE_HOST` selects how the visitor route (`/site/<slug>/<page>`) is addressed.

## Literal form (unchanged)

`PUBLIC_SITE_HOST=c.example.com` serves one host. The workspace slug in every
`site_activation` row is the fixed synthetic slug `studio`. Nothing about this form
changed: same host match, same lookup, same 404s.

## Pattern form (new)

Put `{slug}` in `PUBLIC_SITE_HOST` and each workspace gets its own host:

| Setting | A workspace with slug `shop-one` serves at |
| --- | --- |
| `{slug}-c.allmizan.live` | `shop-one-c.allmizan.live` |
| `{slug}.c.allmizan.live` | `shop-one.c.allmizan.live` |
| `site-{slug}.allmizan.live` | `site-shop-one.allmizan.live` |
| `{slug}.allmizan.live` | `shop-one.allmizan.live` |
| `.c.allmizan.live` (shorthand) | `shop-one.c.allmizan.live` |
| `*.c.allmizan.live` (shorthand) | `shop-one.c.allmizan.live` |

Nothing in the code assumes a separator, a label, or the domain: the whole shape is the
setting. `.` and `*.` prefixes are only shorthand for `{slug}.` in front.

- The workspace is the tenant whose `tenants.slug` equals the part of the host that fills
  `{slug}`. The label is checked against the activation row's tenant, so the request path
  never selects a workspace. The slug in the URL path must equal that label, otherwise 404.
- Studio keys `site_activation` by `(host = <pattern with slug>, slug = <tenant slug>,
  page_path)` instead of the constant `studio`, and shows the clean address
  `https://<pattern with slug>/<page>` (below).
- A host that does not match the pattern, no matching tenant, or no enabled activation row
  all return the same 404 as today. A malformed host never reaches the database.
- The deploy dispatcher (`deploy/server/asgi.py`) sends pattern hosts to the website
  backend. Labels already used by the four APIs (`api`, `owner-api`, `web-api`,
  `admin-api`) keep their meaning.
- A workspace's own address is `<slug>.allmizan.live` (ADR-008), so a workspace may not take a
  URL name that fills the first label of a shop host (`site_host_label` in
  `app/platform/tenancy/service.py`, read from this same setting): with `{slug}-c.allmizan.live`,
  no name ending in `-c`; with `site-{slug}.allmizan.live`, none starting with `site-`; with a
  literal host, not its first label.
- The reverse: a workspace may not take a URL name whose own shop host would be another
  workspace's address (`shop_host_taken`): with `{slug}-c.allmizan.live`, not `shop` while a
  workspace `shop-c` exists (one made before the rule above). With a literal host, a fixed first
  label or a `{slug}.x` shape, no shop host can land on another workspace's address, so this
  check refuses nothing. A rename that keeps the workspace's name, or moves `shop-c` itself to
  `shop`, is not refused.
- The owner and admin panels refuse both (422, «هذا الاسم محجوز لمواقع المتاجر؛ اختر غيره.» /
  "This URL name is reserved for shop sites; choose another"); sign-up and new workspaces, whose
  name is derived from the business name, skip them (`Shop C` gets `shop-c-2`; `Shop` gets
  `shop-2` while `shop-c` exists). Existing workspaces keep their names and their own address.
- Search engines: a pattern host does not get the APIs' `noindex` from the dispatcher. The
  website backend answers per site by the owner's «يظهر في جوجل» (off by default), and
  everything that is not a published page stays `noindex`. A literal host is always `noindex`.
  See [shop-search-indexing.md](shop-search-indexing.md).

## Clean addresses

On a pattern host the site's pages are at clean addresses (ADR-021 D11, PLAN M1-09a;
`app/platform/site/addresses.py`, `website_api/site_addresses.py`):

| Address | Page |
|---|---|
| `/`, `/about`, `/product/<address>`, `/category/<address>` | the site's default language |
| `/en`, `/en/about`, `/en/product/<address>` | another language, under its code |

- **Old addresses move.** `/site/<slug>/…` and `?lang=<code>` answer **301** to the clean address,
  with the rest of the query as it was. The routes still work in that shape inside: the middleware
  hands them a clean address as `/site/<slug>/…`, and points their redirects at clean addresses.
- **A prefix the site does not need** (`/ar/about` on an Arabic site, `/fr/about` on one without
  French) answers 302 to the unprefixed address.
- **Not pages, so never rewritten:** `/_m/`, `/uploads/`, `/studio-assets/`, `/site/assets/fonts/`,
  `/robots.txt`, `/sitemap.xml`. Forms still post to `/cart/<slug>/…`, `/account/<slug>/…`,
  `/forms/<slug>/…`, `/requests/<slug>/…` and `/track/<slug>/…`.
- **Reserved page names** (`addresses.RESERVED`): the language codes, `api`, `site`, `healthz`.
- **A literal host** serves `/site/<slug>/<page>` with `?lang=`, as before.

## Choosing a shape

The shape is limited by DNS, not by this code. Two facts decide it:

1. DNS and Cloudflare tunnels only accept a wildcard as the whole leftmost label
   (`*.example.com`). `*-c.example.com` is not a wildcard.
2. Cloudflare's free universal certificate covers `example.com` and `*.example.com`, one
   level only. `*.c.example.com` needs Advanced Certificate Manager (paid).

On `allmizan.live` today, `*.allmizan.live` already exists as a proxied wildcard to the
tunnel, and the tunnel's catch-all lands on the web container. So:

- `{slug}-c.allmizan.live` needs no DNS record and no tunnel change. It is one level under
  `allmizan.live`, so the free certificate covers it. The web image now carries the routing:
  at build time it reads `PUBLIC_SITE_HOST_PATTERN` (default `{slug}-c.allmizan.live`) and
  generates the server block below with `{slug}` turned into a one-label matcher. With a
  pattern that has no `{slug}` in it, no block is generated and per-workspace hosts keep
  today's behaviour. The shape therefore lives in two places and nowhere else:
  `PUBLIC_SITE_HOST` in `mizan.env`, and the build arg of the same shape.

  ```nginx
  server {
      listen 8080;
      server_name ~^[a-z0-9][a-z0-9-]*-c\.allmizan\.live$;
      resolver 127.0.0.11 valid=10s ipv6=off;
      set $mizan_api api:8000;
      location / {
          proxy_set_header Host $host;
          proxy_set_header X-Forwarded-Proto $scheme;
          proxy_pass http://$mizan_api;
      }
  }
  ```

  The name is resolved per request through Docker's DNS, so the web container still starts
  when the API is not up yet.

- `{slug}.c.allmizan.live` needs a new `*.c.allmizan.live` wildcard record, a tunnel
  ingress rule for it, and a paid certificate. Not worth it while `-c` works.
- Adding one Cloudflare public hostname per workspace (`<slug>-c` -> `http://api:8000`)
  needs no code and no image rebuild, but it is manual for every new workspace.

## Covered routes

Every anonymous visitor route shares the same host boundary
(`public_pages._workspace_gate`): the visitor pages, the cart and checkout, the
forms, the account endpoints, the maintenance track, the service requests, and the
uploads check that decides whether an asset is referenced publicly. On a pattern host
each of them keys its activation row on the tenant's own slug and accepts posts only
from that host's own origin. The literal form is unchanged on all of them.

## Sessions

A site host never reaches an ERP session (ADR-021 D10 "Origins"; `docs/SECURITY_STANDARDS.md` §3b):
no API sets a cookie for a parent domain, and the four APIs give a site host's origin no CORS answer,
whatever `CORS_ORIGINS` and `CORS_ORIGIN_REGEX` say (`app/core/origins.py` reads `PUBLIC_SITE_HOST`
the same way as the routes above). So pick a shape that cannot match the ERP's
`<workspace>.allmizan.live` or the panels' hosts: `{slug}.allmizan.live` would turn every workspace
address into a site host, and those addresses would lose their CORS answer.
