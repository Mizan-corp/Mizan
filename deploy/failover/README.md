# Database failover between homie and latitude (ADR-011)

Goal: `allmizan.live` keeps working when either machine is down, with two machines and nothing paid.

**Automatic promotion is off (2026-12-25, ADR-011 "Automatic promotion turned off").** Production
stays on homie. latitude's cluster does not serve the current release (its `api`, `web` and `tunnel`
were at 0 replicas on 2026-12-10, `deploy/k3s/README.md`) and the public DNS points at homie's IP,
not the tunnel, so a promotion kept nothing up: it only wrote the `primary=latitude` flag, which
fences homie when it comes back. The watchdog now emails when homie looks gone and again when it is
back; promoting latitude is the manual command in "Manual failover" below. The standby keeps
streaming: it is the newest off-machine copy of the database.

| Piece | homie | latitude |
|---|---|---|
| Database | primary (`mizan-postgres-1`, compose) | streaming standby (`mizan-postgres-standby`, docker) |
| App and APIs | compose (`api`, `web`) | k3s (`api`, `web`), not serving: 0 replicas |
| Tunnel connector | compose `tunnel`, owned by `mizan-guard` | k3s `tunnel`, 0 replicas |
| Failover piece | `mizan-guard.service` | `mizan-db-watchdog.service` (emails only; `AUTO_PROMOTE=0`) |

Replication goes through homie's k3s `pg-bridge` (`100.112.4.10:15433` → the primary on loopback):
role `replicator` (password in homie's `~/SECRETS.txt`, `PG_REPLICATOR_PASSWORD`), slot
`latitude_standby`, `pg_hba.conf` allows it from the Docker gateway `192.168.80.1`. homie keeps at most
2 GB of WAL for the slot (`max_slot_wal_keep_size`), so a long latitude outage can't fill homie's disk
(the standby then needs a fresh `pg_basebackup`).

## How it decides

Two machines can't tell "the other one died" from "the link between us broke". Cloudflare is the
witness: it sees each machine's tunnel connector and stores one flag, `primary`, in the KV namespace
`mizan-failover`.

**homie counts as gone** when, for 3 minutes in a row:
- latitude's standby receives no WAL and homie's database can't be reached over Tailscale, **and**
- Cloudflare shows no tunnel connector from any address but latitude's own.

If Cloudflare can't be asked, homie doesn't count as gone. With `AUTO_PROMOTE=0` (the default since
2026-12-25) the watchdog then emails `ALERT_TO` once ("homie looks down (no automatic failover)") and
once more when homie answers again; it changes nothing. A promotion, by hand (`mizan-db-watchdog.sh
--promote --yes`) or with `AUTO_PROMOTE=1`, writes `primary=latitude` to KV, promotes the standby
(`pg_promote`), points the k3s `postgres` Service at `pg-bridge-latitude` and emails `ALERT_TO`. The
cluster's API, if it runs, reconnects by itself (`pool_pre_ping`).

**homie's guard** owns homie's tunnel connector (compose `restart: "no"`):
- Cloudflare unreachable for 90 s → stops the tunnel (before latitude's 3 minutes are up).
- Flag says `latitude` → fenced: tunnel and API stay stopped, `/var/lib/mizan/fenced` is written and
  `deploy.sh` refuses to release.
- After its own start (a boot) or a self-fence, the tunnel comes back only when latitude's standby
  streams from homie again, or the flag is still absent 120 s after Cloudflare answers.
- It watches the API's **health**, not only its container: a slot that has been up for five minutes
  and has not answered `/api/health` with 200 for three checks in a row is restarted once, and if it
  is still not ready five minutes after that the guard emails `ALERT_TO` (at most once per six hours)
  and restarts nothing more. Docker's healthcheck is `/healthz`, liveness only, so a wedged but
  running container used to stay down until a person noticed (2026-12-30: an exhausted connection
  pool while the disk held up every query).

| Situation | Result (automatic promotion off) |
|---|---|
| latitude down | homie keeps serving; latitude's connector is just gone |
| homie down (power, crash) | the site is down until homie is back (the public DNS points at homie). The watchdog emails at 3 min and when homie answers again; homie comes back unfenced and serves. If homie will not come back: "Manual failover" |
| homie's internet down, homie running | homie stops its tunnel at 90 s; the watchdog emails at 3 min; when homie's internet returns the guard restarts the tunnel and nothing else changed |
| Tailscale between them broken, both online | Cloudflare still sees homie: not counted as gone, no email |
| Cloudflare API unreachable | not counted as gone; homie stops its own connector, which is only the witness (the public path is the A records to homie, unaffected) |
| a release is running (`/srv/mizan/deploy.lock` held) | the guard starts and restarts nothing: the release is moving traffic between the two API slots, and a `docker start` in the middle of that is what logged "marked for removal" |
| the API is up but `/api/health` fails (a wedged pool, a database that answers nothing) | the guard restarts it once, then emails and stops restarting: a restart cannot fix a database that is down, and a loop of them would take the site down for good |

Still on homie only: uploads (NFS) and mail. After a failover they're unavailable until homie is back.
Once configured, the uploads also have a nightly encrypted copy off the machine; getting them back from
it is a manual restore (`docs/uploads-offsite-restore-drill.md`).

## Install

On both machines, as root: `/etc/mizan-failover.env` from `mizan-failover.env.example` (chmod 600),
with that machine's token (`mizan-failover-latitude` or `mizan-failover-homie`; the values are in
homie's `~/SECRETS.txt`).

```bash
# latitude
install -m 755 mizan-db-watchdog.sh /usr/local/sbin/ && install -m 644 mizan-db-watchdog.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now mizan-db-watchdog
# homie
install -m 755 mizan-guard.sh /usr/local/sbin/ && install -m 644 mizan-guard.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now mizan-guard
```

Check without changing anything: `mizan-db-watchdog.sh --once` (latitude; it says whether automatic
promotion is on; `SIMULATE_GONE=1` also prints what a failover would do) and `mizan-guard.sh --status`
(homie; it names the API container it watches - the slot in `/srv/mizan/active-slot` - says whether
that slot answers `/api/health`, and whether a release is running). Logs: `journalctl -u mizan-db-watchdog` / `-u mizan-guard`.

`AUTO_PROMOTE` in `/etc/mizan-failover.env` on latitude is `0` (or absent). Set it to `1` only once
latitude can serve on its own: the cluster's `api`, `web` and `tunnel` run the current release as
part of every release, and the public DNS reaches latitude when homie is gone. Neither is true today
(`deploy/k3s/README.md`).

Turning automatic promotion off on a latitude that runs an older copy of the watchdog (2026-12-25):

```bash
# latitude, as root, from a checkout of this repo
systemctl disable --now mizan-db-watchdog          # takes effect at once; the standby keeps streaming
install -m 755 deploy/failover/mizan-db-watchdog.sh /usr/local/sbin/
install -m 644 deploy/failover/mizan-db-watchdog.service /etc/systemd/system/
sed -i '/^AUTO_PROMOTE=/d' /etc/mizan-failover.env   # the default is off
systemctl daemon-reload && systemctl enable --now mizan-db-watchdog
systemctl disable --now mizan-edge-guard           # nothing to guard while latitude does not serve
mizan-db-watchdog.sh --once                        # "... automatic promotion: off"
journalctl -u mizan-db-watchdog -n 5               # "after 180s gone: email only, automatic promotion is off"
```

The standby was made with:

```bash
docker run --rm --network host -v /home/ammar/mizan-standby-data:/var/lib/postgresql/data -e PGPASSWORD=… \
  postgres:18-alpine pg_basebackup -h 100.112.4.10 -p 15433 -U replicator -D /var/lib/postgresql/data -Fp -Xs -P -R -S latitude_standby
docker run -d --name mizan-postgres-standby --restart unless-stopped -e PGDATA=/var/lib/postgresql/data \
  -v /home/ammar/mizan-standby-data:/var/lib/postgresql/data -p 127.0.0.1:15432:5432 postgres:18-alpine
```

## Manual failover (homie will not come back)

Not rehearsed: written from this repo on 2026-12-25. Promote only when homie is gone for longer than
the steps below take, because afterwards homie is fenced and switching back is the next section.

1. Confirm homie is gone: the "homie looks down" email, `mizan-db-watchdog.sh --once` on latitude
   (`homie db: down, homie on cloudflare: offline`), and https://status.allmizan.live.
2. Bring the cluster up on homie's last release: the commit is the last successful run of
   `.github/workflows/deploy-server.yml` (homie's `/srv/mizan/.env` is out of reach). Migrations only
   ever run on homie, so the cluster must run exactly that commit.
   `sed "s/:MIZAN_TAG/:<commit>/" deploy/k3s/mizan.yaml | kubectl apply -f -`, then
   `kubectl -n mizan scale deploy/api deploy/web --replicas=1` and
   `kubectl -n mizan rollout status deploy/api`.
3. Promote: `mizan-db-watchdog.sh --promote` prints the plan; `mizan-db-watchdog.sh --promote --yes`
   writes the flag, promotes the standby and points the `postgres` Service at latitude.
4. Route the public traffic to latitude: `kubectl -n mizan scale deploy/tunnel --replicas=1`, and in
   Cloudflare DNS replace the proxied A records of `allmizan.live` and `*.allmizan.live` (homie's IP)
   with proxied CNAMEs to the `mizan-homie` tunnel (`<tunnel id>.cfargotunnel.com`). Until then the
   public hosts still resolve to homie.
5. Check: `curl -s https://api.allmizan.live/api/version` names the commit from step 2 and
   `curl -s https://api.allmizan.live/api/health` answers `"status":"ok"`. Uploads (NFS from homie)
   and mail stay unavailable until homie is back.

## After a failover (manual)

latitude is the primary and homie is fenced. To make homie the primary again, during a quiet hour:

1. On homie, keep the guard stopped while you work: `systemctl stop mizan-guard`.
2. Make homie's database a copy of latitude's: stop `mizan-postgres-1`, move its data directory aside,
   `pg_basebackup` from latitude (expose latitude's database to homie over Tailscale for this, e.g.
   scale `pg-bridge-latitude` and use `100.112.4.15:15433`), add `standby.signal`, start it, and wait
   until it streams.
3. Switch: stop the k3s API's writes for a moment (`kubectl -n mizan scale deploy/api --replicas=0`),
   promote homie (`SELECT pg_promote()`), point the Service back
   (`kubectl -n mizan patch svc postgres -p '{"spec":{"selector":{"app":"pg-bridge"}}}'`, scale
   `pg-bridge` to 1 and `pg-bridge-latitude` to 0), scale the API back to 1.
4. Rebuild latitude's standby from homie (the `pg_basebackup` above, after recreating the slot
   `latitude_standby` on homie).
5. Clear the fence: delete the KV key `primary`, `rm /var/lib/mizan/fenced` on homie and
   `/var/lib/mizan/promoted` on latitude, then `systemctl start mizan-guard` on homie.

## The edge guard (latitude's link to the database)

Not in use while latitude does not serve (2026-12-25): latitude's connector stays at 0 replicas, so
there is nothing to guard, and the guard could put back a connector it once took out, in front of an
API that is not running. Disable it on latitude (`systemctl disable --now mizan-edge-guard`); the
description below is for when latitude serves again.

Cloudflare spreads requests between homie's connector and latitude's. latitude's API reaches the database
on homie over Tailscale, so while that link is slow (it was seen on a relayed path at 2 to 3 seconds per
round trip) about half of all requests hang or time out, and long jobs such as `measure_storage` fail
with a Cloudflare 524. `mizan-edge-guard` (on latitude) watches the link and keeps the connector out of
the tunnel while it is bad:

- every 15 s it measures the median of three connects to homie's database bridge (`100.112.4.10:15433`);
- **out:** 4 probes in a row at 400 ms or more (or no connection), so within about a minute: `kubectl -n mizan scale deploy/tunnel --replicas=0`; homie serves everything;
- **back:** 12 probes in a row at 150 ms or less (3 minutes);
- it only restores what it removed (`/var/lib/mizan/edge-guard-down`), never overrides a manual scale, and does nothing once latitude is the primary (`/var/lib/mizan/promoted`): then latitude must serve;
- an email goes out on each change; `touch /var/lib/mizan/edge-guard-off` stands the guard down;
- no release applies the manifest (`deploy/k3s/README.md`); if someone scales the connector up while the link is bad, the guard removes it again within a minute.

If homie itself is down the probe fails too, so the guard also takes latitude out; that is harmless (the
site has no database anyway) and a promotion puts the connector back.

Install: `install -m 755 mizan-edge-guard.sh /usr/local/sbin/ && install -m 644 mizan-edge-guard.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now mizan-edge-guard`.
Check: `mizan-edge-guard.sh --once`. Test the decisions: `EDGE_FAKE_MS=900 DRY_RUN=1 INTERVAL=1 SLOW_CYCLES=2 mizan-edge-guard.sh`.
