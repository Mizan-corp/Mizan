# When homie fails (ADR-011)

**There is no failover (since 2026-12-30).** Everything runs on homie. k3s and its `pg-bridge` were removed
from homie that day, and docker on latitude was wiped with the standby in it: nothing receives the
database while it changes, and latitude can't serve Mizan or be promoted. If homie is down, the site is
down until homie is back or a new server is set up from the off-site copy (below).

| Piece | Today |
|---|---|
| Database | homie only (`mizan-postgres-1`, compose) |
| Off the machine | encrypted dumps in Cloudflare R2: one a night, and one an hour once `mizan-backup-hourly.timer` is enabled |
| Uploads | homie's disk only, until the off-site copy is configured ([`docs/uploads-offsite-restore-drill.md`](../../docs/uploads-offsite-restore-drill.md)) |
| Mail | homie only |
| `mizan-guard.service` | on homie, in use: see below |
| `mizan-db-watchdog.*`, `mizan-edge-guard.*`, [`deploy/k3s`](../k3s/README.md) | not in use: they need a standby and a cluster |

What each fault costs:

| Fault | The site | The data |
|---|---|---|
| Power, a crash, homie's internet | down until homie is back | nothing: the disk has it |
| homie's disk dies | down until a new server is set up | what was sold and entered since the last off-site dump: up to an hour with the hourly dumps, up to a day without them. The local dumps are on another partition of the same machine, so don't count on them. Uploads and mail are gone, unless they were copied off |
| Something deleted or damaged the data | up | go back to a local dump: newest 14 nightly and pre-release ones, or one an hour for two days |

## homie will not come back

Not rehearsed from end to end. Reading the off-site copy into an empty PostgreSQL 18 was tested on
2026-11-17.

1. A server with Docker, set up as in [`deploy/server/README.md`](../server/README.md) and
   [`docs/deploy-homie.md`](../../docs/deploy-homie.md). The passphrase and the bucket's keys are in
   `SECRETS.txt`; the copy that isn't on homie is on latitude.
2. The newest dump: "Restoring from the off-site copy" in `deploy/server/README.md`. Look at both the
   `hourly/` objects and the nightly ones, and take the latest.
3. Start the release homie ran last: the last successful run of `.github/workflows/deploy-server.yml`
   names its commit. A dump must not be opened by an older release than the one that wrote it.
4. In Cloudflare DNS, point the proxied A records of `allmizan.live` and `*.allmizan.live` at the new
   server's address.
5. Check: `curl -s https://api.allmizan.live/api/version` names that commit and
   `curl -s https://api.allmizan.live/api/health` answers `"status":"ok"`.

## homie's guard

`mizan-guard` owns homie's tunnel connector (compose `restart: "no"`) and watches the API. It still asks
Cloudflare for the flag `primary` (KV namespace `mizan-failover`), which only a promotion ever wrote:

- Cloudflare unreachable for 90 s → stops the tunnel. The public path is the A records to homie, so
  visitors notice nothing.
- After a boot or such a stop, the tunnel comes back when the flag is still absent 120 s after Cloudflare
  answers. (It also looks for a standby that streams; there is none.)
- Flag says `latitude` → fenced: tunnel and API stay stopped, `/var/lib/mizan/fenced` is written and
  `deploy.sh` refuses to release. Nothing writes that flag today. **If homie is ever found fenced, it is a
  mistake:** delete the KV key `primary`, `rm /var/lib/mizan/fenced`, `systemctl restart mizan-guard`.
  Never write the flag by hand or run `mizan-db-watchdog.sh --promote`: with nothing to promote, it would
  only take production down.
- It watches the API's **health**, not only its container: a slot that has been up for five minutes
  and has not answered `/api/health` with 200 for three checks in a row is restarted once, and if it
  is still not ready five minutes after that the guard emails `ALERT_TO` (at most once per six hours)
  and restarts nothing more. Docker's healthcheck is `/healthz`, liveness only, so a wedged but
  running container used to stay down until a person noticed (2026-12-30: an exhausted connection
  pool while the disk held up every query).
- **It doesn't restart an API that only waits for the disk.** A check missed while every task on the machine waited
  for the disk or for memory in 25% or more of the last 10 s (`/proc/pressure`, `STARVED_AT`) is counted apart, and
  brings a restart only after 30 (`STARVED_FAILS`, about 13 minutes). A restart reads the whole API again from that
  same disk: on 2027-01-01 it was 99 s of an outage of 200 s. When the disk is calm again and the API still doesn't
  answer, the three checks count as usual.
- Beside every missed check it writes those numbers, and how long a start took until the first answer.
- The morning after a day with missed checks, `ALERT_TO` gets one line: how many, from when to when, how many of them
  while the machine waited for its disk, and whether the API was restarted. A quiet day sends nothing.
- While a release holds `/srv/mizan/deploy.lock` it starts and restarts nothing.

Install, on homie as root (its settings are in `/etc/mizan-failover.env`, chmod 600, with the token
`mizan-failover-homie` from homie's `~/SECRETS.txt`):

```bash
install -m 755 mizan-guard.sh /usr/local/sbin/ && install -m 644 mizan-guard.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now mizan-guard
```

`mizan-guard.sh --status` changes nothing: it names the API container it watches, says whether that slot
answers `/api/health` and whether a release is running. Logs: `journalctl -u mizan-guard`.

## A standby again

It needs a second machine that stays on and a private link to homie's PostgreSQL (`pg-bridge` was that
link). How it was built, promoted and switched back: `git show 7c5ebfc47:deploy/failover/README.md`. Before
starting, look at the replication slot: a slot nobody reads keeps WAL on homie's disk, up to the 2 GB of
`max_slot_wal_keep_size`. Automatic promotion stays off until the standby's side runs the current release
and the public DNS reaches it (ADR-011, 2026-12-25).
