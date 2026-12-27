# Anonymous rate limits on the public site

The public website routes answer strangers, so each one carries a fixed-window
limit. Those limits used to live in process memory, which means a second
instance, a restart or a serverless cold start handed every caller a fresh
allowance. They now count in the database, in `site_rate_hits`, so every
instance shares one count (migration `v138_site_rate_hits`).

## Whose address

A "visitor" in the keys below is `client_ip(request)` (`app/core/client_ip.py`),
the one answer every API uses, the ERP's sign-in limits included
(`app/core/ratelimit.py`). The production path is Cloudflare, then Traefik, then
the edge nginx, then uvicorn (`deploy/server/README.md`):

- uvicorn trusts `X-Forwarded-For` only from the private networks the proxies run
  on (`FORWARDED_ALLOW_IPS` in `deploy/server/Dockerfile.api`) and reads it from the
  right, so `request.client.host` is the first address outside them: the Cloudflare
  edge that connected, or whoever reached the server without Cloudflare. The
  left-most entries, which the client writes, are never used. Until 2026-12-25 the
  image trusted every peer (`--forwarded-allow-ips "*"`), which made the left-most
  entry the address, so one forged header per request was a fresh allowance.
- When that address is in Cloudflare's published ranges (vendored in
  `app/core/cloudflare_ranges.py`, with the date they were fetched) and the
  deployment sets `MIZAN_BEHIND_CLOUDFLARE`, the visitor is `CF-Connecting-IP`,
  which Cloudflare sets on every request it forwards. From any other address
  that header is ignored.
- Local development and on-site installs have no proxy and no Cloudflare: the
  address is the connection's own.

## The table

| column | meaning |
| --- | --- |
| `bucket` | `<window seconds>:<SHA-256 of the caller key>`, primary key with `window_start` |
| `window_start` | the fixed window's start, as a Unix second |
| `hits` | calls seen in that window |

No tenant column: a visitor has no workspace when the limit is applied. No raw
address, phone number or cart token is stored; the bucket is a hash. Counting is
one atomic `INSERT ... ON CONFLICT DO UPDATE ... RETURNING hits` per call, so two
concurrent requests cannot read the same count. A caller can burst up to twice
its limit across a window boundary, exactly as with the in-memory counter.

## Growth is capped

A row is only useful inside its own window, so a caller deletes rows older than
two of its own windows, at most once every 30 seconds per process. Retention is
therefore two of a class's windows:

| class | window | retention | rows per key |
| --- | --- | --- | --- |
| visitor bursts (pages, forms, cart, checkout, track, service request) | 60 s | 2 minutes | 2 |
| account actions (codes, verifying, addresses, wishlist, deleting) | 300 s | 10 minutes | 2 per action |
| site-wide service request cap | 1 hour | 2 hours | 2 |
| per-phone code verification | 24 h | 2 days | 2 |

On a 2 GB box this stays small. A flood of 200 requests a second from distinct
addresses is at most about 24,000 live rows in the 60 second class, roughly 3 MB
with the index. The one-hour class adds one row per active site per hour. The
24-hour class adds two rows per phone-and-site pair that ever verifies, so even
10,000 verifying pairs a day is about 20,000 rows, about 2.5 MB.

## If the database is unavailable

The limit falls back to the process's in-memory counter, so a database problem
never blocks real visitors. That is logged once when it starts and once when it
recovers, never per request. The fallback is per instance, which is weaker than
the shared count but never weaker than the behaviour before this change. Each
fallback store holds at most 4,096 keys (`BoundedHits` in `app/core/ratelimit.py`,
which the ERP's in-memory limiter uses too) and drops the least recently written
key beyond that, so a flood of distinct addresses costs a fixed amount of memory.

## Which routes are covered

| route | window and limit |
| --- | --- |
| site pages, unknown site addresses and `robots.txt` (`public_pages.py`, `public_robots.py`) | 300 per 60 s per visitor and host |
| service request (`public_requests.py`) | 5 per 60 s per visitor, 60 per hour per site |
| visitor forms (`public_forms.py`) | 10 per 60 s per visitor, page and node |
| cart mutations and checkout (`public_cart.py`) | 20 per 60 s per visitor; checkout 5 per 60 s per visitor and per cart token |
| code requests (`public_accounts.py`) | per phone and site: one a minute, 10 per 24 h; 20 per 300 s per visitor |
| code verification (`public_accounts.py`) | per phone and site: 30 per 24 h (and 5 tries per code); 40 per 300 s per visitor |
| deleting one's account; each address action; each wishlist action (`public_accounts.py`) | 10; 30; 60 per 300 s per visitor, each action counted alone |
| signing out (`public_accounts.py`) | none: a limit must never keep someone signed in |
| maintenance tracking (`public_track.py`) | 5 per 60 s per visitor |

Page views have the most generous limit. Egyptian mobile carriers put many visitors behind one
address, and Cloudflare already absorbs floods, so it was raised from 60 to 300 on 2026-12-25.
Over the limit, a page view answers **429 with `Retry-After`** (the seconds left in the window),
not 404: a search engine reads 404 as "this page is gone" and 429 as "slow down", and a shop
can ask to be indexed («يظهر في جوجل»). The limit is checked before any lookup, the site root's
home page included, so the 429 says nothing about which sites or pages exist. A visitor gets it as
a fixed page (`website_api/limits.py`), in the language of the address or the browser: nothing is
read, so it has no logo or colours of the shop. `robots.txt` keeps its plain text.

A public form over its limit answers 429 with `Retry-After` too, as a page of the site
(`website_api/limits.py`): its header, footer and language, when to try again, and the way back. The
words are the same whichever limit it was, and no limit reads the accounts, so the answer says
nothing about a phone number. Two answers keep the visitor's step instead: a second code request
within the minute goes to the code step, which says a code is there, and a checkout over its cart's
limit goes back to the form with what was typed. Until 2026-12-28 every account action shared one
count of 5 per 300 s per visitor, and a refusal was a raw 404: the sixth, a sign-out, left the
visitor signed in (sf12 trial). The page route's in-memory fallback counts in the same
fixed windows as the database: one (window, count) pair per address, whatever the limit.

Page rendering joined the shared count on 2026-12-25. It had kept an in-memory
limit to spare the hottest path a database write, but that dictionary never
dropped a key, so every new address grew the process for as long as it ran. A
page view already makes several database reads; the upsert is one more short
statement on its own connection.
