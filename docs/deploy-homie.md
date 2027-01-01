# Deploying to homie (allmizan.live)

Production runs on `homie` (see `deploy/server/README.md`). There is **no GitHub runner on homie**.
A release is a manual GitHub Actions run on a hosted runner that builds the images and then
connects to homie over SSH with a restricted key. Nothing else deploys: no push, pull request
or schedule trigger. Vercel hosts only the isolated test site (`deploy/studio-test`), never production.

## How a release works

Actions > **Deploy (homie)** > Run workflow (`.github/workflows/deploy-server.yml`, `workflow_dispatch` only).

1. `build` (hosted runner): builds `mizan-api` and `mizan-web`, pushes them to GHCR tagged with the commit.
2. `verify` (hosted runner): the release guard, `deploy/server/verify-release.sh`. It refuses the
   release unless the commit is the current master head and every required check on it is green, or
   has passed on exactly the same files (*The release guard*).
   It runs before the `deploy` job, so a refused commit never reaches the environment or the key.
3. `deploy` (hosted runner): waits until a **required reviewer** approves the `production` Environment,
   then runs `ssh mizan-deploy@<homie> "deploy <commit sha>"`, sending the job's short-lived
   `GITHUB_TOKEN` on stdin.
4. On homie the forced command logs in to GHCR with that token, then runs `/srv/mizan/deploy.sh <sha>`:
   say which of homie's files differ from this release's (*Updating the scripts on homie*), back up,
   migrate, bring up the idle slot, wait for it, move the edge, prove it, stop the old slot
   (see *Two slots and an edge*). A failed migration leaves the running version untouched.

Master's own CI must be green on the commit before you dispatch: the `verify` job refuses a
release whose checks are not successful on that commit, and refuses a commit that is not the
current master head. That means a release does not follow a merge immediately - the merge
commit's CI is still running at that moment, including the full lane. Wait for it, then release.
The check is the sequencing rule, not an obstacle to route around.

## Two slots and an edge

Until 2026-12-10 a release ran `docker compose up -d --remove-orphans`, which stops the old api
container before starting the new one. The new API takes 40-60 s to boot, so `127.0.0.1:18000`
had nothing listening for that window and the site answered 502 - 12 times in 7 days, about
twice a day, which is what the owner's uptime worker logged.

Now `deploy/server/compose.yaml` runs two slots and an edge:

| Service | Port (loopback) | What |
|---|---|---|
| `api-a`, `api-b` | 18010, 18011 | The same API, one tag each. One serves, the other waits. |
| `web-a`, `web-b` | 18081, 18082 | The four apps behind nginx, stateless. |
| `edge` | **`api:8000`**, **`web:8080`** | nginx. What Traefik's `api` and `web` names resolve to. Proxies to the slot `edge/active.conf` names. |

**The public path is Traefik, and this is the part that has to be right.** `allmizan.live` and
`*.allmizan.live` are proxied A records pointing at the box's public IP, not CNAMEs to
`cfargotunnel.com`. Requests arrive at `stack-traefik-1` (Traefik v3.5.6, project `stack`), which
holds 80 and 443 on that address and reads its routes from a file, `/srv/stack/traefik/routes.yaml`.
Its services are `mizan-web -> http://web:8080` and `mizan-api -> http://api:8000`, and Traefik is
attached to `mizan_default`, so it resolves `api` and `web` as Docker names on that network. Neither
mizan container carries a single Traefik label: routing is entirely in that file.

So the edge takes both names as network aliases and listens on both ports. When the legacy `api`
and `web` containers stop, Traefik's next dial to `api` finds the edge. Nothing here edits
`routes.yaml`, and nothing here depends on the tunnel: the `mizan-homie` tunnel is healthy, has one
connector, and is an unused fallback today. It is left exactly as it is - the ingress still names
`api:8000` and `web:8080`, which now means the edge, so if it is ever used again it lands on the
same place.

The published loopback ports (`127.0.0.1:18000`, `127.0.0.1:18080`) are only for checks run on the
host itself - `deploy.sh` and `mizan-cron.sh` - and are not the public address. The web image's
storefront block proxies a tenant host on to `api:8000`, which is the edge, for the same reason: it
names no slot.

**The network.** `compose.yaml` declares no top-level `networks:`, so every service joins the
project's default network, `mizan_default` (the project is `mizan`). The edge is the only service
that names a network, and it names `default`, to add the aliases; the tunnel service declares
nothing, so it is on `mizan_default` as well. The cutover proves this instead of assuming it: once
the edge is up it resolves `api` and `web` from a throwaway container on `mizan_default` and
requires both to be the edge's own address, then fetches `https://api.allmizan.live/api/version`
and requires the release tag. That last fetch is the gate, not a smoke test: it goes Cloudflare ->
Traefik -> the edge -> the API, which is the whole public path in one request.

**No Traefik restart, and why keep-alive is not a trap here.** Traefik's file provider holds the
services as URLs with hostnames in them (`http://api:8000`), so the name is resolved when it dials,
not when the file is read; it holds no resolved address of its own. The pooled connections it had to
the legacy containers break when those containers are removed - the peer goes away - and the next
dial re-resolves `api` through Docker's DNS on `mizan_default` to the edge. On the one request that
races a dead pooled connection, Go's transport (which is what Traefik uses) retries an idempotent
request - a GET or HEAD - on a fresh connection before the client sees anything, so a page load in
that instant is served by the edge. A POST that lands in exactly that window can still see one 502,
which is why the edge is fully up and answering before the legacy containers are removed, and why
the public URL check is the gate. Restarting `stack-traefik-1` would drop every host on the box, not
just this one, and is not needed; there is no `serversTransport` change either.

A release (`deploy.sh <sha>`):

1. backs up and migrates the new tag (a failed migration stops here, the old slot keeps serving);
2. starts the idle slot on the new tag, from `.env.next`, on its own port;
3. waits up to 300 s for `/api/health` on that slot to answer 200 (ready: the database answers,
   has this release's migrations and the `mizan_app` role is usable; a 503 names what is not, and
   the job log carries the last answer; `deploy/server/README.md`, "Readiness and liveness"), and
   150 s for the web slot;
4. rewrites `edge/active.conf` in place and reloads the edge (`nginx -t` first; a graceful
   reload, so connections in flight finish on the slot that answered them);
5. proves it through the edge - `/api/version` must report the new commit and the website host
   must answer - and switches back if either does not. Both are retried for 30 s
   (`EDGE_VERIFY_TRIES` x `EDGE_VERIFY_SLEEP`, 15 x 2 s by default): a graceful reload lets the
   old workers finish their connections, so a single request can land on the previous upstream,
   and one attempt cannot tell that race from a routing fault. When it does give up, the job log
   carries the edge's own `docker logs`, its nginx error log and the `active.conf` it loaded;
6. only then stops the previous slot, and writes `active-slot` and `.env`.

The edge logs what the http context does to `/var/log/nginx/edge-error.log` inside the container,
at `notice`, and the release dump reads it with `docker compose exec -T edge tail`. That file exists
because `docker logs mizan-edge-1` is not enough to diagnose a failed release: nginx logs a reload
and a refused upstream below `warn`, so a `warn` stderr log shows nothing but the entrypoint's own
startup lines, and a recreated container takes its logs with it. The file is inside the container,
so it resets when the edge is recreated and needs no rotation.

`edge/nginx.conf` is a bind mount, so a change to it goes live with `nginx -t` and
`nginx -s reload` - no container recreate, no dark window.

Anything that fails at 3-5 stops the new slot, leaves the serving one alone and exits non-zero.
The edge answers 502 in about a second if the slot behind it is down (`proxy_connect_timeout 2s`,
`proxy_next_upstream off`) rather than holding the request.

`edge/active.conf` is a single-file bind mount into the container: rewrite it **in place**
(`> file`), never with `mv`. A replaced file leaves the container reading the old one, and a
release would report a switch that never happened.

### The release lock and the guard

`deploy.sh` holds `/srv/mizan/deploy.lock` with `flock` for the whole release. `mizan-guard.sh`
(`deploy/failover`) starts the API when it is down; while a release holds the lock the guard
starts nothing, which ends the race that logged "marked for removal" and tried to start a
container compose was in the middle of replacing. The guard resolves the container it watches
from `/srv/mizan/active-slot` (`mizan-api-a-1` or `mizan-api-b-1`), falling back to
`mizan-api-1` on a host that has not been cut over.

A container that is running is not the same as an API that can serve. The guard also polls
`/api/health` on the slot that serves (`127.0.0.1:18010` or `:18011`, with the API's host header;
from inside the container on a host that has not been cut over). A slot younger than five minutes is
booting, not wedged, and is left alone; three failed checks in a row restart it once; still not
ready five minutes after that restart, the guard logs an alarm and emails the owner (at most once
per six hours) and restarts nothing more. On 2026-12-30 heavy disk I/O slowed queries past the
connection pool's timeout, every pooled connection stayed busy and the API answered 503 until
someone restarted it, while Docker's healthcheck - `/healthz`, liveness only - kept saying the
container was fine. The pool and statement limits that keep it from happening again are in
`system/core/backend/app/db/base.py` and are set from the API's environment
(`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_STATEMENT_TIMEOUT_MS`,
`DB_IDLE_IN_TRANSACTION_TIMEOUT_MS`).

A restarted container can come back at another address while nginx keeps the old one: the API is ready
and the public path answers 502. When the API is ready and the edge answers 502 or 504 for it, the
guard reloads nginx, and emails when three reloads did not help.

## The one-time cutover to slots

The host that ran the single-slot layout has to be moved once. The script is safe to run again:
it reads what is actually running, so a run that died halfway is finished by the next one.

```sh
# 1. copy the release's files next to the ones already there. Nothing that is live is replaced:
#    the new compose goes in as compose.slots.yaml and the new release script as deploy.slots.sh.
scp deploy/server/compose.yaml        homie:/srv/mizan/compose.slots.yaml
scp deploy/server/deploy.sh           homie:/srv/mizan/deploy.slots.sh
scp deploy/server/cutover-to-slots.sh homie:/srv/mizan/
scp -r deploy/server/edge             homie:/srv/mizan/
scp deploy/failover/mizan-guard.sh    homie:/srv/mizan/mizan-guard.sh

# 2. on homie, as the owner. It detaches itself and returns at once: the session that starts it
#    can be cut at 30 s, and the cutover runs longer than that.
cd /srv/mizan && ./cutover-to-slots.sh

# 3. poll the log from anywhere. It ends with "Cut over." or with the reason it stopped.
tail -f /srv/mizan/cutover.log
grep -q '^Cut over\.' /srv/mizan/cutover.log && echo done

# 4. only after the cutover has finished, install the guard that knows about the lock and the slots
sudo install -m 755 /srv/mizan/mizan-guard.sh /usr/local/sbin/ && sudo systemctl restart mizan-guard
```

**Why it runs detached.** The way in is an SSH command with a 30 s wall clock, and a cutover that
is killed halfway is the one state this script exists to avoid. So the script re-execs itself under
`setsid nohup` with its output in `cutover.log` and the caller gets a pid and the log path back
immediately. `--foreground` runs it inline, for a console on the host itself. The log is the record
of the run either way, and the last line is `Cut over.` or the reason it stopped.

**Why `deploy.slots.sh` and not `deploy.sh`.** The release script that is live has to match the
layout that is live. Copying the slots script over `deploy.sh` before the cutover opens a window
where a release that lands in the middle runs the slots script against a box that still has one
api and one web container - and that release is the one that takes the site down. So the copy
never touches the live script: `cutover-to-slots.sh` keeps the live one as `deploy.legacy.sh` and
installs `deploy.slots.sh` as `deploy.sh` as its very last step, after the edge has served a real
request. The same rule orders the guard: it is restarted after the cutover, and the cutover writes
`active-slot` before it finishes, so the guard never reads a slot file that is not there yet (and
on a host without one it still watches `mizan-api-1`).

The cutover also holds `/srv/mizan/deploy.lock` while it runs and refuses to start if a release is
already running, so the two cannot interleave.

Before it starts anything, the cutover checks memory. At its peak it holds the legacy containers,
both slots and the edge at the same time, and homie is a 2 GB box that runs close to its limit. The
threshold is measured, not guessed: the script starts the edge once in a throwaway container on no
network with a stub config, reads its footprint from `docker stats`, reads one API slot the same way
from the container that is running now, and requires `MemAvailable` to cover one slot plus the edge
plus 64 MB. If the box cannot take the peak it stops there: nothing is started, nothing is renamed,
`deploy.sh` is untouched, and running the cutover again when the box is quieter is the whole fix.

It prints `free`, `MemAvailable` and swap in use side by side, and it decides on `MemAvailable`. That
distinction is the whole point on this box: `free` leaves out the page cache, so it reads 107 MB
where `MemAvailable` reads 648 MB, and a reader who takes the small number would think the cutover
refused for the wrong reason. The line that prints the requirement says which number it used.

Swap is a second gate, and the level alone is not the signal. A box can sit on old swap for hours and
be fine, which is why 772 MB of swap at 09:49 was not the warning sign; the storm was a rate, pages
going out at 8,600 a second with 78% iowait and nothing building. So the preflight also samples
`/proc/vmstat` for ten seconds and prints `pswpin` and `pswpout` alongside the level:

```
swap activity over the 10 s sample: <n> pages in, <n> pages out
```

Either one is pressure: the level above a quarter of swap (512 MB minimum, so 1.5 GB on this host),
or any page going out during the sample. On pressure the cutover stops and asks for the flag:

```sh
cd /srv/mizan && ./cutover-to-slots.sh --allow-swap-pressure
```

That is not a refusal, it is a decision left to whoever is on the box: the memory is there, but a box
already pushing pages out reclaims cache slowly, and a slow reclaim inside the dark window is the
failure the window cannot afford. Look at what is swapping before passing the flag.

The cutover keeps the running `compose.yaml` as `compose.legacy.yaml` and the running `deploy.sh`
as `deploy.legacy.sh` before anything else, and prints the command that puts the box back exactly
as it is today:

```sh
docker rm -f mizan-edge-1 mizan-api-a-1 mizan-api-b-1 mizan-web-a-1 mizan-web-b-1 \
  && cd /srv/mizan && cp deploy.legacy.sh deploy.sh && docker compose -f compose.legacy.yaml up -d --remove-orphans
```

The `cp` is part of it: the single-slot layout needs the single-slot release script, and that is
what `deploy.legacy.sh` is.

It then checks the edge config twice, because the two checks prove different things. First with the
upstreams stubbed: nginx resolves an upstream name when it loads the config, so the real
`active.conf` cannot be checked before the slot containers exist, and a syntax error still shows up
here. Then, once both slots are up and answering on their own ports, the real `active.conf` is
checked in a throwaway container on `mizan_default`, which is the check that proves its upstream
names resolve. If that one fails the slots are stopped again, nothing else has changed and the
legacy containers still serve.

The upstreams in `active.conf` are the compose **service** names (`api-a`, `web-a`), not the
container names (`mizan-api-a-1`). Compose gives every container an alias for its service name, so
those resolve whatever docker calls the container; a name built from the container naming would
stop resolving the day that naming changed, and the edge would then fail to start on the public
ports.

It then stops and removes the legacy `mizan-api-1`/`mizan-web-1`, starts the edge, proves that
`api` and `web` resolve to the edge from a container on `mizan_default`, proves a real request
through the edge and one through the public host, and only then lets `compose.slots.yaml` become
`compose.yaml`. Between removing the legacy pair and the edge coming
up, `api` and `web` resolve to nothing, which is why that window is kept to the edge's own start -
a second or two - and why nothing else happens in it. Every release after the cutover has none.

## Verifying what is live

`GET /api/version` answers with the release the running process is on:

```json
{"commit": "f881ae7b06f47c14cf58fa291fdccac6b1be3b89", "commit_short": "f881ae7b"}
```

The compose file passes the image tag (the commit SHA) to the api container as
`MIZAN_COMMIT`, so the answer comes from the same value that chose the image. A
local run has no such value and answers `null` rather than a guess.

The endpoint belongs to the api host: `https://api.allmizan.live/api/version`. The
marketing host serves the built frontend, and its router answers every unknown
path, `/api/version` included, with the app's own 404 page, so a 404 there says
nothing about the release. Check the api host, or read the `Deployed <sha>` line
in the release job's log, which is the record a rollback starts from.

## The release guard

`deploy/server/verify-release.sh` runs as its own job between `build` and `deploy` and exits
non-zero, refusing the release, when:

- the commit is not the current `master` head (an older SHA is still deployable, because its
  images stay in GHCR, and `deploy.sh` migrates the database, which is not rolled back);
- a required check on the commit is missing, still running, or not successful;
- any other check-run on the commit failed (this workflow's own in-flight jobs are ignored,
  and skipped or neutral checks do not refuse the release).

**A check that hasn't finished on the commit may have passed on the same files elsewhere.** A release is
one pull request, and its branch and its merge hold the same tree, so *CI full* run by hand on the branch
stands for master's own, which starts at the merge and takes about 50 minutes. `deploy/server/green-tree.sh <commit>`
finds such a run and says why it leaves out another. It counts only when, as GitHub tells it:

- it is this repository's own *CI full*, not a fork's and not a pull request's;
- its commit has exactly the tree of the commit being released;
- its commit holds the released commit's parent: the migrations' history and the structure list are compared with
  the master of the moment, so it has to be the master the release was added to;
- it finished green, with every job green or skipped.

Its jobs stand only for those of the same name that haven't finished on the commit. One that finished there and isn't
green refuses the release as before, and so does an unfinished check the other run doesn't have. Without such a run,
master's own is waited for.

Required check names are matched as they arrive, which is two shapes: a pull request run gives
the bare name (`Unit tests (backends · installer · sdk)`), a master run wraps it in the reusable
workflow that produced it (`Fast tiers (frontend · backend · unit · manage) / Unit tests (backends
· installer · sdk)`). A required name matches a check-run whose name equals it or ends with ` / `
plus it, so renaming the reusable workflow does not need a guard change. A refusal prints the
required name it could not satisfy and then every check the commit actually carries, so the truth
is in one place.

It is additive to the reviewer, not a replacement: the guard decides *which* commit may be
released, the reviewer decides *when*. Its tests are `system/core/backend/tests/test_deploy_release_guard.py`,
which drive the script with a stub `gh`.

## The deploy identity (on homie)

| Thing | Value |
|---|---|
| User | `mizan-deploy`: no password (locked), not in `sudo` or `docker`. Password logins are impossible for it. |
| Key | ed25519, `authorized_keys` entry starts with `restrict,command="/usr/local/sbin/mizan-deploy-entry"`: no shell, no pty, no port or agent forwarding. |
| Forced command | `/usr/local/sbin/mizan-deploy-entry` (root-owned) accepts only `deploy <40 hex chars>`; anything else is refused. |
| Privilege | `/etc/sudoers.d/mizan-deploy` allows exactly one thing: run `/usr/local/sbin/mizan-deploy-run <sha>` as user `ammar` (who owns `/srv/mizan` and can use Docker). |
| Network | The existing public SSH port 22 (DuckDNS). Nothing new is exposed. Global `sshd` settings are unchanged. The host key is pinned in the workflow. |

Copies of the two scripts are in `deploy/server/mizan-deploy-entry` and `mizan-deploy-run`.

## GitHub settings

- Environment `production`: required reviewer (the owner), administrator bypass off, no wait timer.
- Environment secret `DEPLOY_SSH_KEY` (the private key). Only the `deploy` job, after approval, can read it.
- Environment variables `DEPLOY_HOST` and `DEPLOY_KNOWN_HOSTS` (the host's public key, not secret).
- Fork pull request workflows are disabled for the repository, and the deploy workflow has no PR trigger.
- Third-party actions are pinned to commit SHAs.

## Rotate or revoke the key

- Revoke now: on homie `sudo rm /home/mizan-deploy/.ssh/authorized_keys` (or `sudo passwd -l`/`userdel mizan-deploy`).
- Rotate: `ssh-keygen -t ed25519 -N '' -f key`, put `restrict,command="/usr/local/sbin/mizan-deploy-entry" <key.pub>` in
  `/home/mizan-deploy/.ssh/authorized_keys`, and replace the `DEPLOY_SSH_KEY` environment secret.

## `compose.yaml` is the record of production

The release does not copy `compose.yaml` to homie; the copy in `/srv/mizan` is what actually
runs. When the two differ, homie is the reference and the repo file is reconciled to it, unless
a documented reason says the live copy is the one that should change. Reconciled 2026-12-09:
the tunnel pinned to `cloudflare/cloudflared:2026.9.3`, `--protocol http2` on the tunnel command,
and container limits postgres 384m / api 512m / web 128m, all of which production already ran
while the repo still said `:latest` and carried the older limits.

Before copying this file to homie, diff it against the live copy: a copy overwrites what
production runs, and the tunnel settings in it are the fallback path for a public site whose real
path is Traefik
and one that is down with no release behind it. `system/core/backend/tests/test_deploy_compose_parity.py`
pins the three values and refuses a floating image tag.

## Updating the scripts on homie

homie keeps its own copies of `deploy.sh`, `compose.yaml`, the job scripts and the systemd units, and no
release installs them. `deploy/server/host-files.txt` lists each one with its path on homie, and the API
image carries a copy of each. Before the backup, every release has `/srv/mizan/host-drift.sh` compare the
two, under `== host files against <sha>` in the job log:

| Line | Meaning |
|---|---|
| nothing | Every file matches. |
| `!! differs: <path> (host …, release …)` | homie has another version. The two values start each file's sha256. |
| `!! comments only: <path> (…)` | The same, but only comment lines differ, so it behaves the same. |
| `-- missing: <path>` | Never installed. Expected for the three `uploads-offsite` files until the bucket is configured. |
| `-- host-only: <path>` | A `mizan-*` script or unit that the list does not name. Bring it into the repo. |
| `host files not compared: …` | The check could not run. The release goes on. |

- **The diff stays on homie.** The job log is public, so it gets no line of any file. The full diff is in
  `/srv/mizan/host-drift/<sha>.diff` (mode 600, the last five are kept): `-` is homie's line, `+` the
  release's.
- **It only warns**, and it is cut off after 60 seconds, so it can never stop a release or a rollback.
  **After a rollback, do not act on the lines:** they compare homie with an older release.
- **Nothing from the image runs on homie.** The copies come out of a container that is created and never
  started. From the image's list, `host-drift.sh` accepts only paths under `/srv/mizan/`,
  `/usr/local/sbin/mizan-*`, `/etc/systemd/system/mizan-*` and a `mizan-*.conf` in a unit's `.d` folder there.

To install a file, work between releases, from a checkout of the released commit. Keep the old copy in
`/srv/mizan/before/`: next to a script in `/usr/local/sbin` or a unit it would show up as host-only.

```bash
# /srv/mizan: deploy.sh, compose.yaml, mizan-cron.sh, backup.sh, backup-offsite.sh, host-drift.sh
f=deploy.sh
scp deploy/server/$f homie:/srv/mizan/$f.new
ssh homie "cd /srv/mizan && mkdir -p before && cp -p $f before/$f.\$(date +%F) && chmod --reference=$f $f.new && mv $f.new $f"
# the first time there is no old copy: scp it straight to its place, and chmod 755 a script

# the edge's nginx.conf: written in place, because the container mounts this one file and would keep
# reading the old one after a mv
scp deploy/server/edge/nginx.conf homie:/srv/mizan/edge/nginx.conf.new
ssh homie 'cd /srv/mizan && mkdir -p before && cp -p edge/nginx.conf before/nginx.conf.$(date +%F) &&
  cat edge/nginx.conf.new > edge/nginx.conf && rm edge/nginx.conf.new &&
  docker compose exec -T edge nginx -t && docker compose exec -T edge nginx -s reload'

# /usr/local/sbin (mode 755) and /etc/systemd/system (mode 644): copy the file to homie, then on homie
scp deploy/failover/mizan-guard.service homie:/tmp/
f=mizan-guard.service; to=/etc/systemd/system; mode=644
mkdir -p /srv/mizan/before && cp $to/$f /srv/mizan/before/$f.$(date +%F) && sudo install -m $mode /tmp/$f $to/$f
sudo systemctl daemon-reload              # after a unit
sudo systemctl restart mizan-guard        # after mizan-guard.sh or mizan-guard.service

# the memory drop-ins (deploy/server/README.md, "Memory on homie"): copy both files to homie, then on homie
sudo install -D -m 644 /tmp/mizan-system-slice.conf /etc/systemd/system/system.slice.d/mizan-memory.conf
for unit in apt-daily apt-daily-upgrade packagekit fwupd-refresh man-db; do
  sudo install -D -m 644 /tmp/mizan-background-memory.conf /etc/systemd/system/$unit.service.d/mizan-memory.conf
done
sudo systemctl daemon-reload && systemctl show system.slice -p MemoryLow
```

Then compare again, with the running release: `sh /srv/mizan/host-drift.sh "$(sed -n 's/^MIZAN_TAG=//p' /srv/mizan/.env)"`.

If `nginx -t` refuses the new file, the edge keeps running the old one: put it back with
`cat before/nginx.conf.<date> > edge/nginx.conf` before anything restarts the edge.

A release starts only the `api` and `web` slots from `compose.yaml`. A change to `postgres`, `edge` or
`tunnel` in it takes effect when that service is recreated; a memory floor doesn't wait for that
(deploy/server/README.md, "Memory on homie"). Never `docker compose up` without `--no-deps` here: it would
recreate postgres too, if its lines have changed.

The cutover to slots is the exception to all this: it uses `deploy.slots.sh`, because the live script
must match the live layout (above).

## Roll back

Manual run on homie as the owner: `/srv/mizan/deploy.sh <previous commit sha>` (the previous release's
images are kept; the script prints the tag, and also writes it to `/srv/mizan/prev-tag`). It goes
through the same start, wait, switch, stop path, so a rollback does not take the site down either.
The database is not rolled back, and doesn't have to be:

- **The older code runs on it.** It ignores the migrations it doesn't know, finds nothing to run and reports itself
  ready. This holds for code from before modules had their own migrations too (`<owner>/<file name>` records).
- **One release back is safe**, because every migration must work with the code that was running when it shipped
  ([DATABASE_DESIGN.md](DATABASE_DESIGN.md), section 4). Before going further back, read the migrations in between
  for a `DROP` or `RENAME` of something the older code uses.
- **The next release comes from master**, which has every migration the database has. A fix made on top of the old
  commit is refused if it brings a migration of its own, and the message says so: merge master into it.
- **Don't undo the change that gave modules their own migrations (#637) once one of their files has been released.**
  Production would carry on, but new installs would lack what those files add.

A shop's own server needs none of this: an update that fails puts back the old version and the data it had.

Before the cutover to slots the rollback was the same command on the single-slot layout. After it,
`compose.legacy.yaml` still holds that layout, and the command the cutover script prints restores it
(it removes the slots and the edge first, because they hold 18000 and 18080).

## Known limits

- A public SSH port that also accepts passwords for other users is the weak point of this setup; the deploy
  key cannot do anything but the forced command, but the port itself is exposed. Moving the deploy path
  to Tailscale is the documented alternative if that changes.
- Not yet run end to end for a real release; the first run needs the owner's approval in the Actions UI.
