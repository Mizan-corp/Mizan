# Self-hosted production (`homie`)

Mizan production runs on Mizan's own server with Docker Compose, replacing Vercel and Neon.
`homie` is a Core 2 Duo with 2 GB of RAM, so everything is sized for it. It is the only server: there is
no standby and no cluster (`deploy/failover/README.md`).

```
internet ─ Cloudflare (DNS, TLS, *.allmizan.live) ─ Traefik (80/443, file provider)
                                                     ├─ api   (the four APIs, one process)
                                                     ├─ web   (nginx: the four apps)
                                                     └─ postgres (on /srv)
```

`allmizan.live` and `*.allmizan.live` are proxied A records to the box's public IP, so the request
lands on Traefik (`stack-traefik-1`, project `stack`), whose routes live in
`/srv/stack/traefik/routes.yaml` and whose services are `http://api:8000` and `http://web:8080` on
`mizan_default`. The `mizan-homie` Cloudflare tunnel exists, is healthy, and is an unused fallback;
its ingress names the same two, so if it is ever used it lands in the same place.

| File | What |
|---|---|
| `compose.yaml` | The services. On the server in `/srv/mizan`, next to `mizan.env` (secrets) and `.env` (`MIZAN_TAG`, the running commit). Only `127.0.0.1` ports; Traefik is the way in. Two slots per app (`api-a`/`api-b`, `web-a`/`web-b`) and an `edge` nginx that holds 18000 and 18080, so a release moves traffic instead of restarting the site (below). |
| `asgi.py` | The four APIs in one process: picks the app by host (`api.`, `owner-api.`, `web-api.`, `admin-api.`) and drops the `/api` prefix, as Vercel's rewrites did. Every API answer carries `X-Robots-Tag: noindex`, and their `/robots.txt` disallows everything. A shop site's host (`PUBLIC_SITE_HOST`'s pattern) goes to the website app untouched, which answers per site by the owner's «يظهر في جوجل» ([docs/shop-search-indexing.md](../../docs/shop-search-indexing.md)). |
| `Dockerfile.api`, `Dockerfile.web` | The images. Dependencies sit in layers that change only with `pyproject.toml`/`package-lock.json`, so a release moves a few MB. |
| `nginx.conf`, `mizan-*.conf` | The apps by host: `allmizan.live` the website's pre-rendered pages (real 404s, 301s for trailing slashes and moved addresses, robots.txt and sitemaps, application pages `noindex`; ADR-016), `dev.` the developer platform, `/owner/` and `/admin/` the panels (`mizan-panels.conf`), any other host the ERP (`noindex`, robots `Disallow: /`). Text files are served from the `.gz` copies the image makes (`gzip_static`); Cloudflare adds brotli for browsers. |
| `host-files.txt`, `host-drift.sh` | homie keeps its own copies of `compose.yaml`, the scripts and the units (from here and `deploy/failover`), and no release installs them. The list names each one with its path on homie and the API image carries a copy. At every release homie's `host-drift.sh` says which ones differ: paths and short hashes in the log, the diff in a private file on homie. It only warns. Installing one: [`docs/deploy-homie.md`](../../docs/deploy-homie.md), "Updating the scripts on homie". |
| `deploy.sh` | A release: pull, compare the host's files with this release's (`host-drift.sh`), back up, migrate (`manage.py db migrate --production`, the one strict executor `app/db/migrate.py`: each migration in one transaction, the first failure rolls back and stops the release), check the site documents against the new section versions (`manage.py site upgrade-documents --dry-run` and `site census`; a failure stops the release), start the idle slot, wait for it, move the edge, prove it, stop the old slot, upgrade the site documents (`site upgrade-documents`); keeps the previous release for rollback (`deploy.sh <previous tag>`). |
| `edge/` | The edge's nginx config and `active.conf`, the one file a release rewrites to say which slot serves. |
| `cutover-to-slots.sh` | The one-time move from the single-slot layout to slots + edge. Safe to run again. |
| `backup.sh`, `mizan-backup.{service,timer}` | Nightly `pg_dump` to `/mnt/media/backups/mizan` (another partition), 14 kept. |
| `backup-offsite.sh` | Run by `mizan-backup.service` after the nightly `backup.sh` (not on releases): encrypts the newest dump (gpg, AES-256, passphrase in `/srv/mizan/backup.passphrase`) and uploads it to the R2 bucket `mizan-backups` (credentials in `/srv/mizan/r2.env`, scoped to that bucket). Each object is locked for 30 days and deleted after 35. See *Restoring from the off-site copy* below. |
| `backup-offsite.sh --hourly`, `mizan-backup-hourly.{service,timer}` | Every hour at :45: a dump of its own, encrypted as it is written, to `/mnt/media/backups/mizan/hourly` and, the same file, to `hourly/` in the bucket. Two days are kept in both. Not while a release runs. See *The hourly off-site dump* below. |
| `uploads-offsite.sh`, `mizan-uploads-offsite.{service,timer}` | Nightly at 02:15, on its own (a release never runs it): copies `/srv/data/mizan/uploads` and `private_uploads` off the machine, encrypted on homie (gpg, AES-256, passphrase in `/srv/mizan/uploads.passphrase`), to an S3-compatible bucket (credentials in `/srv/mizan/uploads-offsite.env`): a full archive every 28 days, the changes every night, each part checked against a manifest. Off until configured: with no configuration it logs one line and succeeds, with part of it the unit fails and emails. The bucket locks each object 35 days and deletes it after 63. Setup, restore and the drill: `docs/uploads-offsite-restore-drill.md`. Installed once: `sudo install -m 755 uploads-offsite.sh /srv/mizan/ && sudo cp mizan-uploads-offsite.service mizan-uploads-offsite.timer /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now mizan-uploads-offsite.timer`. |
| `mizan-cron.sh`, `mizan-cron@.service`, `mizan-cron-{hourly,six-hourly,nightly,weekly,daily}.timer` | The scheduled platform jobs (Paymob reconcile hourly, subscription expiry every 6 h, nightly clean-up, storage and the ledger reconciliation, weekly stale data, daily owner emails). Each is a POST to the API on loopback with `CRON_SECRET`; results in `journalctl -t mizan-cron`; a failure emails the owner (once per 6 h per group). Replaces GitHub's scheduler, which fired only 4 to 10 times a day. No release copies `mizan-cron.sh` or the units (`host-files.txt`); the units are installed once: `sudo cp mizan-cron@.service mizan-cron-*.timer /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now mizan-cron-{hourly,six-hourly,nightly,weekly,daily}.timer`. Run a group by hand: `sudo systemctl start mizan-cron@nightly`, or one job: `/srv/mizan/mizan-cron.sh measure_storage`. |
| `mizan-tunnel-watch.sh`, `mizan-tunnel-watch.{service,timer}` | Installed on homie, apparently not enabled (27 Dec 2026). Written to restart the tunnel container when `https://allmizan.live/robots.txt` fails from homie while the same page answers on loopback (at most once in 10 minutes, never while homie is fenced). The timer's interval is 2 minutes. |
| `mizan-system-slice.conf`, `mizan-background-memory.conf` | Drop-ins for homie's own systemd units: a floor of memory for the containers' slice, and a ceiling for the system's package jobs. See *Memory on homie* below. |

## Zero-downtime releases

A release used to stop the old api container before the new one was listening, so the site
answered 502 for the 40-60 s the new API took to boot (about twice a day). Now:

- two slots per app, one serving and one idle (`api-a` 18010, `api-b` 18011, `web-a` 18081,
  `web-b` 18082), and an `edge` nginx on **18000** and **18080** - the ports Traefik's
  `http://api:8000` and `http://web:8080` already reach, so nothing in Traefik or Cloudflare
  changed;
- `deploy.sh` starts the idle slot on the new tag, waits until `/api/health` on it answers 200
  (ready, below), rewrites `edge/active.conf` and reloads the edge (graceful), proves
  `/api/version` through the edge, and only then stops the old slot;
- a new slot that never gets ready is removed and the release fails, with the old slot still
  serving and the last `/api/health` answer in the job log; a switch that does not verify is
  switched back;
- the guard (`deploy/failover`) starts nothing while `deploy.sh` holds `/srv/mizan/deploy.lock`.

The one-time move from the single-slot layout is `cutover-to-slots.sh`; the commands and the
rollback are in [`docs/deploy-homie.md`](../../docs/deploy-homie.md).

### Readiness and liveness

| Path | Answers | Used by |
|---|---|---|
| `/api/health` (each API, through `asgi.py`) | **Readiness** (`system/core/backend/app/db/readiness.py`). 200 `{"status": "ok", "database": "connected", "migrations": "current", "app_role": "usable"}` only when the database answers, it has every migration this release carries (`schema_migrations` against `MIGRATIONS`), and the workspace role `mizan_app` exists and the login role may switch to it. Otherwise 503 with `"not_ready": [...]` naming `database`, `migrations` (with `pending_count` and the first `pending` ids) or `app_role`. Two `SELECT`s in a read-only transaction, at most 3 s, no address or error text in the body. | `deploy.sh` (the release gate), `cutover-to-slots.sh`, `deploy/uptime` (checks for `"status":"ok"`), `mizan-guard` (deploy/failover: a running slot that is not ready is restarted once, then alarmed) |
| `/healthz` | **Liveness**: answered by `asgi.py` itself, before any app or the database. | The container healthcheck in `compose.yaml` |

"Behind" means the database lacks a migration the code has. A database that is ahead is ready: the
release migrates before the new slot starts, so during that window the old slot runs older code on a
newer database and keeps answering 200 until the edge moves. A rollback (`deploy.sh <previous tag>`)
is the same case. `MIZAN_DB_APP_ROLE=""` turns the workspace role off on purpose and reads
`"app_role": "off"`, not a fault.

The container healthcheck stays on `/healthz` on purpose. Docker only marks the container with it, and
the edge chooses the slot from `active.conf`, so nothing reroutes on it; a database outage would
otherwise mark both slots unhealthy at once while a restart cannot fix it. Whether a slot may take
traffic is the release's question, and it asks `/api/health`.

The one thing that does act on readiness is `mizan-guard` (deploy/failover): a slot that has been
running for longer than its boot window and has not answered `/api/health` with 200 for three checks
in a row is restarted once, and if it is still not ready a boot window later the guard alarms and
stops restarting it. That is the failure of 2026-12-30, when heavy disk I/O slowed queries past the
pool timeout, every pooled connection stayed busy, and the API answered 503 until a person restarted
it: the container was running the whole time, so `/healthz` said fine. A check missed
while the machine itself waits for its disk doesn't count towards the three (2027-01-01).

## What a start costs

Every boot prints where its time went, so the next question about a slow release is answered by
`docker logs` instead of a guess:

```
startup: imports system 12.3 s, website 3.1 s, owner 1.4 s, admin 1.6 s (total 18.4 s) at 18.4 s
startup: no create_all in production: 333 tables checked, none missing (0.03 s)
startup: system lifespan 0.1 s
startup: website lifespan 0.0 s
startup: ready to serve at 18.6 s
```

`imports` is the four backends `asgi.py` loads into one interpreter, the `create_all` line is the
table check the system app runs at startup, and `ready to serve` is the moment
uvicorn can answer - the number the release waits on. The clock behind those numbers is
`startup_clock.py`, which reads the process's own age from `/proc`, so they line up with
`docker logs --timestamps`.

Production never runs `create_all` (`APP_ENV=production`, SYSTEM-REVIEW R4): one query with the
declared names as an array asks which of them are missing. When one is, the boot stops with
`startup: refused: N of the 333 tables the models declare are not in the database (...)`, the slot
never answers and the release does not move the edge to it; the release's migrate step refuses the
same thing before that (`--check-drift`). The fix is a migration that creates the table, with its
row-level security (docs/DATABASE_DESIGN.md). Local stacks and CI still create what is missing.

Most of `imports` is route assembly rather than business code, and three pieces of it were done
twice on every boot:

- the System API's routes were gathered into one aggregate `APIRouter` in
  `system_api/router.py` and then copied again into the app. FastAPI copies every route into the
  router it is included into, so `api_routers()` now hands `create_app` the list itself (each module
  router with the `require_activity` dependency it is mounted with), and the routes are assembled
  once. Same paths, same order, same dependencies;
- `manifest_index()` (the catalogue) and `discover_modules()` (the registry) each read and parsed
  all 166 `manifest.json` files. One read (`read_manifests`) now answers both, with the same skips
  and the same `registry.errors` entries;
- the activity gate walked every module route's dependency tree twice, once to find the signed-in
  routes and once to see whether each already checks its module. It walks each route once and stops
  at the first unguarded one.

What is left is importing 154 module routers at startup, which is a routing design question rather
than a mechanical cut: see the two-slot release above, which takes the boot out of the user's path.

## Memory on homie

homie has 2 GB and a hard disk. On 1 January 2027 the system's nightly package jobs took the memory, the
API's pages went to swap, it stopped answering, and the guard restarted it: two minutes without the site.

- **A floor for what serves the site.** `mem_reservation` in `compose.yaml` is the container's `memory.low`:
  the kernel takes from everything else first. It costs nothing while it isn't used. The API has 380 MB,
  postgres 180, the tunnel 48 and the edge 24.
- **A floor for the slice above them.** Theirs count only as far as `system.slice` has one of its own:
  `mizan-system-slice.conf`, 640 MB, which is their sum. Raise one and raise the other
  (`tests/test_memory_floors.py`). While a release runs both API slots, the two share it.
- **A ceiling for the background.** `mizan-background-memory.conf` keeps `apt-daily`, `apt-daily-upgrade`,
  `packagekit`, `fwupd-refresh` and `man-db` to 120 MB each. Above it they slow down; nothing is killed.

**How each container gets its floor.** A release creates the API's slot, so it comes with it. No release
recreates postgres, the edge or the tunnel, and nobody has to: `docker update` sets it on the running
container, without a restart, and it stays after one.

```bash
docker update --memory-reservation 180m mizan-postgres-1
docker update --memory-reservation 24m mizan-edge-1
docker update --memory-reservation 48m mizan-tunnel-1
docker update --memory-reservation 380m "mizan-api-$(cat /srv/mizan/active-slot)-1"   # only if its release had no floor yet
```

**Always `--no-deps`** with `docker compose up` on homie. Compose recreates a container whose lines in
`compose.yaml` have changed, and through `depends_on` that reaches postgres from any other service.

To see what the kernel has: `systemctl show system.slice -p MemoryLow`, and for a container
`cat /sys/fs/cgroup/system.slice/docker-<full id>.scope/memory.low`.

## Releasing

Manual: Actions > Deploy (homie) > Run workflow. A hosted runner builds the images; after the owner approves the
`production` Environment it SSHes to homie as the restricted `mizan-deploy` user (forced command, key in an
environment secret) and runs `deploy.sh`. No GitHub runner lives on homie. Details: [`docs/deploy-homie.md`](../../docs/deploy-homie.md).

## Secrets (`/srv/mizan/mizan.env`, mode 600, not in git)

`SECRET_KEY`, `LICENSE_SIGNING_KEY`, `POSTGRES_PASSWORD`, `DATABASE_URL`
(`postgresql+asyncpg://mizan:<password>@postgres:5432/mizan`), `CRON_SECRET` (also the GitHub
secret the scheduled jobs use), `PAYMOB_*`, `MIZAN_INSTALLERS`, `TUNNEL_TOKEN`, `TENANT_SECRETS_KEY`
(encrypts workspaces' secrets for other services; make it with `openssl rand -base64 48`; to change it,
see [SECURITY_STANDARDS §3](../../docs/SECURITY_STANDARDS.md)).

## Content-Security-Policy

nginx sends one on every app host (`nginx.conf`, `mizan-common.conf`, `mizan-panel-headers.conf`;
E1-12). The website, the owner panel and the admin panel share one origin (ADR-008). There are three
policies:

- **ERP:** `<workspace>.allmizan.live`, `app.` and custom domains.
- **Website:** `allmizan.live` and `dev.`, including the application pages `/signup` and `/login`.
- **Panels:** `/owner/` and `/admin/`.

An on-site install sends the ERP's policy from its own server (`app/onprem/server.py`), without the cloud API's
address. The hash of a page's own inline script it reads from the built page, so it isn't written there. The shop hosts keep the API's own policy (`public_pages.py`). Tests:
`deploy/server/tests/test_csp.py`.

Visitors don't get the page as nginx sends it: Cloudflare adds scripts of its own (its visitor counter, `beacon.min.js`),
which these policies block. `deploy/server/browser/test_apps_open.py` opens the built apps that way, behind these files, in
Frontend CI. Nothing in a page may take a script it finds there for Mizan's own without looking at its address.

| Allowed | Where | Why |
|---|---|---|
| `script-src 'self'` and one hash | ERP, panels | The hash is the inline script in the three `index.html` files: one quiet retry, then plain words, when the app's own file doesn't load. After a change to it, `system/erp/frontend/src/pageStart.test.ts` says the new hash. |
| `'wasm-unsafe-eval'` | ERP | WebAssembly from the app's own files: for the new till's camera, which reads barcodes that way where the browser can't by itself (iPhones). It doesn't allow `eval`. |
| the build's inline-code hashes (`$mizan_site_inline`) | website | The pre-rendered pages carry three kinds of inline code: the deferred app loader, React's streaming runtime (`$RC`, `$RB`, `$RV`), and beasties' `onload="this.rel='stylesheet'"` (allowed with `'unsafe-hashes'`). `scripts/prerender.mjs` hashes them all into `conf.d/mizan-site-scripts.conf` at build time, and `nginx -t` checks it in the image. That is about 20 hashes, about 1 KB. |
| `https://www.googletagmanager.com` scripts; `*.google-analytics.com`, `*.analytics.google.com`, `*.googletagmanager.com` connections | website | GA4, loaded only after the visitor consents (`src/analytics/ga4.ts`). These are Google's documented sources. The panels do not get them. |
| `style-src 'unsafe-inline'` | all | The pre-rendered pages inline their critical CSS (beasties) and carry style attributes from React. The apps and their libraries (sonner, motion) inject styles at run time. |
| `https://api.allmizan.live` fonts | ERP | The workspace theme's fonts (`/api/themes/assets/fonts/...`, ADR-010 D3). |
| `https://web-api.allmizan.live` fonts | website | The same fonts, previewed in the sign-up wizard's theme step. |
| `img-src https: data: blob:` | all | Logos, product photos and site images are addresses people enter. Previews and uploads use `blob:` and `data:`. |
| `connect-src` the app's API | each | ERP: `api.` (the hosted Studio too). Website: `web-api.`, `owner-api.` and `api.`. Panels: `owner-api.`, `admin-api.` and `api.`. Each is read from the app's `.env.production` in the test. |
| `frame-src` YouTube, Vimeo, Google Maps | ERP | The Studio's video and map blocks (`treerender.tsx` allows only these). The ERP also frames its own Studio preview (`'self'`). |
| `frame-src https://*.allmizan.live` | ERP | The site editor's preview is a page of the shop's own site, on its `<slug>-c.allmizan.live` host (ADR-021 D10). A policy can't name a part of a label, so the whole domain is allowed; each host still says itself who may frame it. |
| `frame-ancestors 'none'` / `'self'` | panels / others | The same as their `X-Frame-Options`. |

Always: `object-src 'none'`, `base-uri 'self'` and `form-action 'self'`. A new third-party script,
API host or embed needs its own line in `nginx.conf`, and the browser console names what it
blocked.

## Permissions-Policy

Only the ERP's own pages may ask for the camera (`camera=(self)`, to scan barcodes), and the browser
still asks the person. The website, `dev.`, the panels and the shop hosts send `camera=()`. No host gets
the microphone or the location. The ERP's and the website's values are in `nginx.conf`
(`$mizan_permissions`); the panels and the shop hosts have their own line. Tests:
`deploy/server/tests/test_permissions_policy.py`.

## Notes

- Uploads: `/srv/data/mizan/uploads` (`UPLOAD_DIR`), served by the system API at `/uploads`.
  Private files (clinical images, consent signatures): `/srv/data/mizan/private_uploads`
  (`PRIVATE_UPLOAD_DIR`), never served by URL; only authenticated routes read them.
- The client's address (rate limits, `app/core/client_ip.py`): uvicorn trusts `X-Forwarded-For`
  only from the private networks in `FORWARDED_ALLOW_IPS` (`Dockerfile.api`; the edge, Traefik,
  the web slots and the tunnel connector all live there) and reads it from the right, so the
  client's own entries never count. `CF-Connecting-IP` is read only with `MIZAN_BEHIND_CLOUDFLARE=1`
  and only when that address is in Cloudflare's published ranges (`app/core/cloudflare_ranges.py`).
  To narrow the trusted networks to this host's real subnet, set `FORWARDED_ALLOW_IPS` in the api
  slots' environment. Details: [`docs/anonymous-rate-limits.md`](../../docs/anonymous-rate-limits.md).
- The visitor's scheme: TLS ends at Cloudflare, and the edge forwards `X-Forwarded-Proto: https`.
  The web server passes that on to the API for shop hosts (`$mizan_forwarded_proto` in
  `nginx.conf`), never its own `$scheme`, which is http behind the edge. uvicorn takes the scheme
  from those trusted proxies. The API slots also run with `COOKIE_SECURE=always`, so every cookie is
  Secure whatever a hop reports (`app/core/cookies.py`; tests: `tests/test_forwarded_proto.py` and
  `system/core/backend/tests/test_cookie_secure.py`).
- Memory (measured): API ~190 MB, PostgreSQL ~60 MB, nginx ~5 MB.
- Ubuntu's own package check (`apt-daily`) runs at 04:20, when nobody sells and none of the jobs above is due, at the lowest
  CPU and disk priority (`Nice=19`, idle I/O): a systemd drop-in on the machine, not in this folder, so a new machine needs
  it too. At its own random hour it ran at noon on 31 December 2026, kept the disk busy and memory short for three minutes,
  and `/api/health` answered 503 (`database: timeout`) for under a minute.

## The hourly off-site dump

There is no standby, so what a dead disk loses is what came after the last dump that left the machine.

- **Kept apart.** The hourly dumps have a directory and a prefix of their own. `backup.sh` counts only the
  `mizan-*.dump` files beside it, so they can't push out a nightly or a pre-release dump. On homie an
  hourly one goes after two days, and only once a newer one is whole.
- **A release has the way.** `pg_dump` holds a lock on every table, and a migration would wait behind it.
  While `deploy.sh` holds `deploy.lock` no hourly dump starts, and one that is running is ended at the
  database. The next one comes an hour later.
- **Light.** One file, written once and already encrypted; `pg_dump` runs at the lowest CPU and disk
  priority inside its container, the rest under `Nice=19`, idle disk and 256 MB. A dump that takes over 20
  minutes is stopped.
- **One email.** The first failure in a row emails the owner, then once a day until a run succeeds. An email
  that couldn't be sent is tried again at the next failure.

**In the bucket, once, before the timer is enabled** (dashboard: R2, `mizan-backups`, Settings). Of several
lock rules the longest wins, and a lock comes before a deletion, so a 30-day lock on the whole bucket would
hold every hourly dump for 30 days. In this order, so that nothing is unlocked in between:

1. Lock rule: prefix `mizan-`, 30 days (the nightly dumps).
2. Lock rule: prefix `hourly/`, 2 days.
3. Lifecycle rule: prefix `hourly/`, delete after 2 days.
4. Only then remove the 30-day lock rule that has no prefix, if there is one. The rule that deletes after 35
   days stays as it is.

R2 deletes within a day after an object's time, so up to three days may be there. If these rules are
missing, nothing is lost: the hourly dumps only stay as long as the nightly ones. Look at them with
`npx wrangler r2 bucket lock list mizan-backups` and `npx wrangler r2 bucket lifecycle list mizan-backups`.

**On homie, once.** The script goes first: the old one doesn't know `--hourly` and would upload the nightly
dump again.

```sh
sudo install -m 755 backup-offsite.sh /srv/mizan/
sudo install -m 644 mizan-backup-hourly.service mizan-backup-hourly.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start mizan-backup-hourly && journalctl -u mizan-backup-hourly -n 5   # "off-site: hourly/mizan-…"
sudo systemctl enable --now mizan-backup-hourly.timer
```

An hourly dump that is still on homie:
`gpg --batch --pinentry-mode loopback --passphrase-file /srv/mizan/backup.passphrase -o mizan.dump -d <file>`.

## Restoring from the off-site copy

Works from any machine with `curl`, `gpg` and Docker, without homie. The passphrase and the bucket's
credentials are in `SECRETS.txt` (`MIZAN_BACKUP_PASSPHRASE`, `R2_*`) on homie and latitude; without the
passphrase the copies cannot be read.

```sh
sed -n 's/^MIZAN_BACKUP_PASSPHRASE=//p' ~/SECRETS.txt > pass; grep '^R2_' ~/SECRETS.txt > r2.env
export R2_ENV=./r2.env PASSFILE=./pass
backup-offsite.sh --list                                     # hourly/ first, then the nightly ones; newest last in each
backup-offsite.sh --get hourly/mizan-YYYYMMDD-HHMMSS.dump.gpg mizan.dump   # a nightly one has no hourly/
# into an empty PostgreSQL 18: the dump grants to these roles (three are left over from Neon)
psql -U postgres -c "CREATE ROLE mizan LOGIN SUPERUSER" -c "CREATE ROLE mizan_app LOGIN" \
     -c "CREATE ROLE neondb_owner NOLOGIN" -c "CREATE ROLE cloud_admin NOLOGIN" -c "CREATE ROLE neon_superuser NOLOGIN" \
     -c "CREATE DATABASE mizan OWNER mizan"
pg_restore -U postgres -d mizan --exit-on-error mizan.dump
```
Set the two roles' passwords to the ones in `mizan.env` before pointing the API at it. `mizan` is a
superuser, as on homie (the image's `POSTGRES_USER`): it owns the tables, and row-level security
(forced since v45 and v164) would otherwise hide every row from the jobs and pages that run without a
workspace. Tested on
2026-11-17 on latitude: the decrypted file matched homie's local dump byte for byte, `pg_restore` exited 0,
and tables, tenants, users and migrations matched production. A `DELETE` with homie's key is refused (409,
bucket lock).
