# ADR-011: Self-hosted production (Vercel and Neon replaced by Mizan's own server)

## Status
Accepted and done (2026-11-13). Production moved at 15:48 UTC; the Vercel projects, their Blob
store, the domain on Vercel and the Vercel secrets and workflows were removed the same day. Neon
is kept read-only for a few days as a fallback.

A power cut on homie (2026-11-13, 16:34 UTC) sent production back to Vercel + Neon for a few
hours; it returned to the server the same evening (Neon copied back and kept read-only, DNS on
the tunnel again, the temporary Vercel files removed). The Vercel projects stay unlinked as a
fallback; how to use it is in the operations notes. A UPS and off-site backups are the next
safeguards. Replaces the hosting parts of ADR-003 and ADR-008 (the domains
and the four products stay as they were).

Amended 2026-12-10: the public path is not the tunnel. `allmizan.live` and `*.allmizan.live` are
proxied A records to the box's public IP, and requests land on `stack-traefik-1`, whose file
provider (`/srv/stack/traefik/routes.yaml`) holds `mizan-web` -> `http://web:8080` and `mizan-api`
-> `http://api:8000` on `mizan_default` (recorded the same day in `deploy/server/compose.yaml` and
the cutover notes). The tunnel is connected and healthy and its public hostnames still list api and
web, so it stays documented as the fallback, but it carries no public traffic. The line in Decision
below that says the tunnel "stays the way in" is the 2026-11-14 record, not the current path.

Also recorded here because it is a cost of the same layer: the api's stop waited for the proxy's
pooled keep-alive connections to it (uvicorn `--timeout-keep-alive 30` s against docker's
ten-second stop grace), which cost eleven seconds of outage on every release until
`deploy/server/Dockerfile.api` bounded the graceful shutdown.

## Context
Production ran on Vercel (8 projects: 4 apps, 4 serverless APIs) with Neon for the database.
The free plan is for non-commercial use, allows 100 deployments a day (8 per release), runs
nothing between requests (jobs needed GitHub's scheduler), keeps no disk (files needed Vercel
Blob) and needed Vercel's nameservers for the workspace wildcard. The owner decided to stop
deploying on Vercel and run production on Mizan's own server, `homie` (Core 2 Duo, 2 GB RAM,
HDD, home connection with a changing IP), the first node of a future cluster.

## Decision
- **Docker Compose on the server**, not Kubernetes yet. k3s was installed and measured: its
  control plane alone took ~830 MB of the 2 GB and kept the disk saturated. When a stronger server
  arrives it becomes the k3s control plane and `homie` joins as a worker (an agent is ~200 MB).
  **Done (2026-11-14):** `latitude-e6530` (4 cores, 7.6 GB, SSD, on all the time) runs the k3s
  control plane (v1.37, Traefik, ServiceLB and metrics-server disabled; Cloudflare Tunnel stays the
  way in) and `homie` joined as a worker. Cluster traffic goes over Tailscale (`--flannel-iface
  tailscale0`; API `https://100.112.4.15:6443`). Labels `mizan/role=control|worker`. The join token
  is in `~/SECRETS.txt` on homie. Production still runs on Docker Compose on homie; moving it onto
  the cluster is the next step, piece by piece (apps and APIs first, the database last).
- **The four APIs in one process** (`deploy/server/asgi.py`): each API stays its own FastAPI app,
  picked by host; one interpreter and one copy of the kernel (~190 MB for all four).
- **The four apps from one nginx** (`deploy/server/nginx.conf`), routed by host exactly as the
  Vercel rewrites did: `allmizan.live` and `dev.` the website, `/owner/`, `/admin/` the panels,
  every other `*.allmizan.live` the ERP (`app.allmizan.live` when no workspace is involved).
- **PostgreSQL on the server** (Neon abroad would add ~60–150 ms per query); nightly `pg_dump`
  to another partition and before every release. Uploaded files on disk (`UPLOAD_DIR`).
- **Cloudflare** for DNS (nameservers moved from Vercel; Hostinger stays the registrar), TLS
  for `allmizan.live` and `*.allmizan.live`, and a **Cloudflare Tunnel** as the only way in: no
  open ports, the changing home IP doesn't matter. The rate limiter trusts `CF-Connecting-IP`
  only when `MIZAN_BEHIND_CLOUDFLARE` is set (since 2026-12-25 also only from Cloudflare's
  published ranges: `docs/anonymous-rate-limits.md`).
- **Releases stay push-to-deploy** (`.github/workflows/deploy-server.yml`): images build on
  GitHub while CI runs and go to GHCR (private); when CI passes, a GitHub runner on the server
  (label `homie`, only this job) pulls the changed layers, backs up, migrates, switches, and keeps
  the previous release for rollback. Images are layered so a release moves only the code.

## Consequences
- One machine: its disk, power and connection are production's. Backups must also leave the
  machine (to do: encrypted copies off-site, e.g. Cloudflare R2).
- 2 GB is tight; the API is one worker. RAM is the first upgrade.
- No more deployment quota, Blob or Neon; scheduled jobs could move onto the server.
- On-site installs released before this check in at the old Vercel owner API address until they
  update (new builds use `owner-api.allmizan.live`).
- The database copied from Neon kept Neon's default privileges (for `neondb_owner`), so tables the
  server's login role `mizan` created afterwards (v74, v75, `whatsapp_message_log`) had no grants
  for `mizan_app` and workspace requests touching them failed with "permission denied" until
  2026-11-13. Every migrate path now grants `mizan_app` on all tables and sets default privileges
  for the current login role (`APP_ROLE_GRANTS` in `app/db/migrations.py`).
- **CI and scheduled jobs run on Mizan's own machines** (2026-11-14), after GitHub's free hosted
  minutes ran out: CI on latitude-e6530 (runner `latitude-ci`), the release and the scheduled jobs
  on homie. See `.github/RUNNERS.md`.
- Details and operations: `deploy/server/README.md`.

### Database failover (2026-11-16)
homie's database streams to a standby on latitude. latitude promotes it only when homie's database is
unreachable over Tailscale **and** Cloudflare (the witness) shows no tunnel connector from homie, for
3 minutes; it writes `primary=latitude` to a KV flag first. homie's guard owns homie's tunnel: it stops
it after 90 s without Cloudflare, and keeps homie fenced (no tunnel, no API, no releases) while the flag
says latitude. Switching back is manual. Details and runbook: `deploy/failover/README.md`.
The automatic promotion was turned off on 2026-12-25 (below).

### Scheduled jobs run from the server (2026-11-16)
GitHub's scheduler is best effort: it fired the five schedules (about 30 runs a day) only 4 to 10 times a
day, with gaps of 4 to 5 hours, and a wrong runner label (`[self-hosted, homie]`, while homie's runner has
only `homie`) left every run queued from 14 to 16 Nov. The schedules now run from systemd timers on homie
(`deploy/server/mizan-cron.sh`), calling the API on loopback: reliable, free, independent of GitHub and of
the tunnel. `.github/workflows/jobs.yml` keeps only a manual run.

### Off-site backups in Cloudflare R2 (2026-11-17)
Until now every backup lived on homie (another partition) plus the streaming standby on latitude, which
copies deletions and corruption too. The nightly dump is now also encrypted (gpg, AES-256) and uploaded
to the R2 bucket `mizan-backups` (Eastern Europe) with a key scoped to that bucket. A bucket lock keeps
each object for 30 days, so even a compromised homie cannot delete recent backups; objects are deleted
after 35 days. At about 0.5 MB a night this stays far inside R2's free tier. Restore runbook in
`deploy/server/README.md`.

### Automatic promotion turned off (2026-12-25)
Owner decision (2026-12-25, after the system review's R9): production stays on homie for now;
automatic failover promotion into a cluster that cannot serve is turned off; a rented VM comes before
the site builder's acceptance run (M5).

Why, from the repo:
- A promotion moved only the database: the `primary=latitude` flag, `pg_promote` on the standby and
  the k3s `postgres` Service (`deploy/failover/mizan-db-watchdog.sh`). It started nothing that serves.
  The cluster's `api` and `tunnel` were at 0 replicas on 2026-12-10, on an image tag applied by hand
  that no release updates (`deploy/k3s/README.md`).
- Since 2026-12-10 the public path is proxied A records to homie's IP, not the tunnel (amendment
  above), so even a running cluster would get no traffic without a DNS change.
- After a promotion, homie's guard reads the flag and fences homie: API and tunnel stopped, releases
  refused until the manual switch-back. An outage of homie longer than three minutes (the power cut of
  2026-11-13 lasted hours) would have stayed an outage after homie came back.

What changed:
- latitude's watchdog emails when homie looks gone and when it is back, and changes nothing
  (`AUTO_PROMOTE=0`, the default). Promotion is a manual command (`mizan-db-watchdog.sh --promote
  --yes`) inside the "Manual failover" runbook in `deploy/failover/README.md`.
- `deploy/k3s/mizan.yaml` carries `api`, `web` and `tunnel` at 0 replicas, so applying it never puts an
  untracked release behind the tunnel. The edge guard on latitude has nothing to guard and is to be
  disabled.
- Kept: the streaming standby on latitude and the `pg-bridge` it replicates through (the newest
  off-machine copy of the database, next to the nightly encrypted dump in R2), and homie's guard (it
  only acts on the flag, which now only a manual promotion writes).

What the repo cannot show: whether the watchdog and the edge guard are enabled on latitude, what
`/etc/mizan-failover.env` holds, the cluster's replicas today and the KV flag. Those are checked and
changed on the hosts (`deploy/failover/README.md`, "Install").

Automatic promotion comes back only when the standby side serves the current release as part of
every release and the public DNS reaches it when homie is gone; the rented VM is where that is
expected to happen.

### No standby; an hourly dump off the machine (2026-12-30)
k3s and `pg-bridge` were removed from homie, and docker on latitude was wiped with the standby in it. The
section above that keeps the standby is therefore history: latitude can't be promoted, by hand or by
itself, and the nightly dump in R2 was all that left the machine, so a dead disk could lose a day.

Until there is a standby again, `backup-offsite.sh --hourly` dumps the database every hour, encrypted, and
keeps two days on homie and in R2, apart from the nightly and pre-release dumps, which are kept as before.
A dead disk then loses up to an hour. Uploads and mail aren't covered by it. What to do when homie fails:
`deploy/failover/README.md`.
