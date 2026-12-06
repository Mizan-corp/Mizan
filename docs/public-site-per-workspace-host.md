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
  page_path)` instead of the constant `studio`, and shows the address
  `https://<pattern with slug>/site/<slug>/<page>`.
- A host that does not match the pattern, no matching tenant, or no enabled activation row
  all return the same 404 as today. A malformed host never reaches the database.
- The deploy dispatcher (`deploy/server/asgi.py`) sends pattern hosts to the website
  backend. Labels already used by the four APIs (`api`, `owner-api`, `web-api`,
  `admin-api`) keep their meaning.

## Choosing a shape

The shape is limited by DNS, not by this code. Two facts decide it:

1. DNS and Cloudflare tunnels only accept a wildcard as the whole leftmost label
   (`*.example.com`). `*-c.example.com` is not a wildcard.
2. Cloudflare's free universal certificate covers `example.com` and `*.example.com`, one
   level only. `*.c.example.com` needs Advanced Certificate Manager (paid).

On `allmizan.live` today, `*.allmizan.live` already exists as a proxied wildcard to the
tunnel, and the tunnel's catch-all lands on the web container. So:

- `{slug}-c.allmizan.live` needs no DNS record and no tunnel change. It is one level under
  `allmizan.live`, so the free certificate covers it. What is missing is routing: the web
  container must send those hosts to the API. One server block in the web image does it:

  ```nginx
  server {
      listen 8080;
      server_name ~-c\.allmizan\.live$;
      location / {
          proxy_set_header Host $host;
          proxy_set_header X-Forwarded-Proto $scheme;
          proxy_pass http://api:8000;
      }
  }
  ```

- `{slug}.c.allmizan.live` needs a new `*.c.allmizan.live` wildcard record, a tunnel
  ingress rule for it, and a paid certificate. Not worth it while `-c` works.
- Adding one Cloudflare public hostname per workspace (`<slug>-c` -> `http://api:8000`)
  needs no code and no image rebuild, but it is manual for every new workspace.

## Not covered yet

The anonymous write and asset routes (`public_cart`, `public_forms`, `public_accounts`,
`public_track`, `public_requests`, and the `uploads` public-asset check) still compare
against a literal host and answer 404 in pattern form. They need the same handling before a
pattern host can run carts, checkout or forms. Follow-up PR.
