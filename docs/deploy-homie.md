# Deploying to homie (allmizan.live)

Production runs on `homie` (see `deploy/server/README.md`). There is **no GitHub runner on homie**.
A release is a manual GitHub Actions run on a hosted runner that builds the images and then
connects to homie over SSH with a restricted key. Nothing else deploys: no push, pull request
or schedule trigger. Vercel hosts only the isolated test site (`deploy/studio-test`), never production.

## How a release works

Actions > **Deploy (homie)** > Run workflow (`.github/workflows/deploy-server.yml`, `workflow_dispatch` only).

1. `build` (hosted runner): builds `mizan-api` and `mizan-web`, pushes them to GHCR tagged with the commit.
2. `verify` (hosted runner): the release guard, `deploy/server/verify-release.sh`. It refuses the
   release unless the commit is the current master head and every required check on it is green.
   It runs before the `deploy` job, so a refused commit never reaches the environment or the key.
3. `deploy` (hosted runner): waits until a **required reviewer** approves the `production` Environment,
   then runs `ssh mizan-deploy@<homie> "deploy <commit sha>"`, sending the job's short-lived
   `GITHUB_TOKEN` on stdin.
4. On homie the forced command logs in to GHCR with that token, then runs `/srv/mizan/deploy.sh <sha>`:
   back up, migrate, switch, health check. A failed migration leaves the running version untouched.

Master's own CI must be green on the commit before you dispatch: the `verify` job refuses a
release whose checks are not successful on that commit, and refuses a commit that is not the
current master head. That means a release does not follow a merge immediately - the merge
commit's CI is still running at that moment, including the full lane. Wait for it, then release.
The check is the sequencing rule, not an obstacle to route around.

### Merges and releases take turns

The head check makes a merge and a release mutually exclusive in time. A merge that lands while a
release is in flight moves master under it, `verify` refuses the release ("<sha> is not the current
master head"), and the build is wasted. So the order is fixed: merge, wait for the merge commit's
CI, release, and only then merge the next change. A batch that should ship together merges first and
releases once; it never merges while the release carrying it is running.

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
production runs, and the tunnel settings in it are the difference between a working public site
and one that is down with no release behind it. `system/core/backend/tests/test_deploy_compose_parity.py`
pins the three values and refuses a floating image tag.

## Updating the scripts on homie

The release does not copy `compose.yaml` or `deploy.sh` to homie. When they change, copy by hand
as the owner: `scp deploy/server/{compose.yaml,deploy.sh,backup.sh,backup-offsite.sh,mizan-cron.sh} homie:/srv/mizan/`.
The two `mizan-deploy-*` scripts are installed once into `/usr/local/sbin` (root-owned, mode 755).

## Roll back

Manual run on homie as the owner: `/srv/mizan/deploy.sh <previous commit sha>` (the previous release's
images are kept; the script prints the tag). The database is not rolled back.

## Known limits

- A public SSH port that also accepts passwords for other users is the weak point of this setup; the deploy
  key cannot do anything but the forced command, but the port itself is exposed. Moving the deploy path
  to Tailscale is the documented alternative if that changes.
- Not yet run end to end for a real release; the first run needs the owner's approval in the Actions UI.
