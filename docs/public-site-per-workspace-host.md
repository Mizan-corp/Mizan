# Per-workspace public site host

`PUBLIC_SITE_HOST` selects how the visitor route (`/site/<slug>/<page>`) is addressed.

## Literal form (unchanged)

`PUBLIC_SITE_HOST=c.example.com` serves one host. The workspace slug in every
`site_activation` row is the fixed synthetic slug `studio`. Nothing about this form
changed: same host match, same lookup, same 404s.

## Suffix form (new)

`PUBLIC_SITE_HOST=.c.example.com` (or `*.c.example.com`) gives each workspace its own host:
`<tenant slug>.c.example.com`.

- The workspace is the tenant whose `tenants.slug` equals the single DNS label in front of
  the suffix. The label is checked against the activation row's tenant, so the request path
  never selects a workspace. The slug in the URL path must equal the label, otherwise 404.
- Studio keys `site_activation` by `(host = <slug>.<suffix>, slug = <tenant slug>, page_path)`
  instead of the constant `studio`. The public address it shows is
  `https://<slug>.c.example.com/site/<slug>/<page>`.
- A host with no matching tenant, a tenant with no enabled activation row, a bare suffix,
  or a multi-label host all return the same 404 as today. A malformed host never reaches the database.
- The deploy dispatcher (`deploy/server/asgi.py`) sends one label under the suffix to the
  website backend. Labels already used by the four APIs (`api`, `owner-api`, `web-api`,
  `admin-api`) keep their meaning.

## Infrastructure

- DNS: proxied wildcard `*` CNAME for the `c` zone label, pointing at the tunnel
  (`<tunnel-id>.cfargotunnel.com`).
- Tunnel ingress: `*.c.example.com` -> `http://api:8000`, above the catch-all.
- Universal SSL covers only one level (`*.example.com`). A two-level wildcard such as
  `*.c.example.com` needs Advanced Certificate Manager or a different host shape.

## Not covered yet

The anonymous write and asset routes (`public_cart`, `public_forms`, `public_accounts`,
`public_track`, `public_requests`, and `uploads` public-asset checks) still compare against a
literal host and answer 404 in suffix form. They need the same label handling before a suffix
host can run carts, checkout or forms.
