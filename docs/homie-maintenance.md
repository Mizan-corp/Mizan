# Homie maintenance

How the production server (homie, allmizan.live) keeps itself healthy: what is backed up,
when, where it lands, and what to check when something feels off. See
[deploy-homie.md](deploy-homie.md) for deployments.

## Backups

| What | Schedule | Where | Kept |
| --- | --- | --- | --- |
| Mizan database | 00:30 nightly (mizan-backup.timer), and before every release | `/mnt/media/backups/mizan`; the nightly one also off-site, encrypted | newest 14 here; 35 days off-site |
| Mizan database, hourly | every hour at :45 (mizan-backup-hourly.timer), not while a release runs | `/mnt/media/backups/mizan/hourly` + `hourly/` off-site, both encrypted | 2 days ([setup](../deploy/server/README.md#the-hourly-off-site-dump)) |
| Mizan uploads (`/srv/data/mizan/uploads`, `private_uploads`) | 02:15 nightly (mizan-uploads-offsite.timer), once configured | encrypted, in the off-site bucket `mizan-uploads` ([setup, restore and drill](uploads-offsite-restore-drill.md)) | full every 28 days + nightly changes; each object locked 35 days, deleted after 63 |
| Wirya database + uploads | 00:50 nightly (wirya-backup.timer) | `/mnt/media/backups/wirya` | newest 14 |
| Service configuration (this repo's deploy dir, `/srv/stack`, `/srv/wirya/app`, `~/SECRETS.txt`) | 03:40 nightly (ammar's cron, `~/bin/homie-config-backup.sh`) | `/mnt/media/backups/configs`, files chmod 600 | newest 14 |

The configuration backup runs its tar through sudo: several env and key files are
root-readable only. Databases are dumped with `pg_dump -Fc`; uploads are tarred.
There is no standby (since 2026-12-30): what happens when homie fails is in
[deploy/failover/README.md](../deploy/failover/README.md).
All of it stays on the second partition (`/mnt/media`) plus Mizan's off-site copies. Until
`/srv/mizan/uploads-offsite.env` and `/srv/mizan/uploads.passphrase` exist, Mizan's uploads exist only on
homie's disk, and no other machine has them: the timer logs
`uploads-offsite: off, not configured` each night.

## Health

- `~/bin/homie-health.sh` (06:00 daily, ammar's cron) appends a snapshot to
  `~/backups/logs/health.log`: stopped containers, disk and memory pressure, failed
  systemd units. Look there first when the server feels wrong.
- Platform jobs run from systemd timers (`mizan-cron@hourly/six-hourly/nightly/daily/weekly`);
  a failure emails the owner, at most once per 6 hours per group.
- `systemctl --failed` should be empty.

## Housekeeping rules

- **Swap files are removed only at a quiet moment, never under load.** homie has 1967 MB of RAM
  and two swap files: `/swapfile` (2 GB, priority -2) and `/mnt/media/swap.img` (4 GB, priority 10,
  `nofail` in `/etc/fstab`). Taking a swap file out with `swapoff` pulls every page held in it back
  into RAM first. Measured 2026-12-07 17:46: 632 MB available against 586.7 MB held in
  `/mnt/media/swap.img`, so a `swapoff` then would have put the box one allocation away from the OOM
  killer, which takes the API that serves the sites. Remove it after a reboot, or at a quiet hour
  with the API not serving, and check `free -m` against `cat /proc/swaps` immediately before.
- Old release images stay pullable from ghcr.io; only the running and the previous release's
  images need to stay local. Delete superseded tags freely.
- The working clones live in `/tmp` (`/tmp/mizan-site`, `/tmp/wirya-website`): fine between
  reboots, gone after one. Anything worth keeping belongs in a pushed branch.
- CI scratch (`/tmp/ci-cache`) is disposable by definition.

## Known items (2026-12-01)

- The `/mnt/media` filesystem was last checked at the Nov 19 boot and that check was cut
  short (SIGTERM at boot timeout, not a disk error; the disk has written backups daily
  since). Run a full fsck on it at the next maintenance reboot.
- Eight stopped containers from older experiments (`marzoq-*`, `dashy`, `comp-syrn-1`)
  are left alone pending their owner's call; they hold no running state.
- `/srv/wirya/app/backups` keeps two November 23 backup pairs that predate the move to
  `/mnt/media`; unique copies, kept until explicitly pruned.
