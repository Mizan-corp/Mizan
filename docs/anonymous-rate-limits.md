# Anonymous rate limits on the public site

The public website routes answer strangers, so each one carries a fixed-window
limit. Those limits used to live in process memory, which means a second
instance, a restart or a serverless cold start handed every caller a fresh
allowance. They now count in the database, in `site_rate_hits`, so every
instance shares one count (migration `v138_site_rate_hits`).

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
| visitor bursts (forms, cart, checkout, track, service request) | 60 s | 2 minutes | 2 |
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
the shared count but never weaker than the behaviour before this change.

## Which routes are covered

| route | window and limit |
| --- | --- |
| service request (`public_requests.py`) | 5 per 60 s per visitor, 60 per hour per site |
| visitor forms (`public_forms.py`) | 10 per 60 s per visitor, page and node |
| cart mutations and checkout (`public_cart.py`) | 20 per 60 s per visitor; checkout 5 per 60 s per visitor and per cart token |
| code requests (`public_accounts.py`) | 5 per 300 s per visitor |
| code verification (`public_accounts.py`) | 30 per 24 h per phone and site |
| maintenance tracking (`public_track.py`) | 5 per 60 s per visitor |

Page rendering keeps its in-memory limit on purpose: it is the hottest path and a
shared counter there would put a database write in front of every page view.
