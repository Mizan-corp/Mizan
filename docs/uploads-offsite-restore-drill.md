# Off-site copy of uploads: setup, restore and the drill

Uploaded files live on homie's disk only: `/srv/data/mizan/uploads` (site images, product photos,
served at `/uploads/`) and `/srv/data/mizan/private_uploads` (clinical images, consent signatures,
served only through the API). The database has two copies off the machine: latitude's standby and the
nightly encrypted dump in R2 (ADR-011). The files had none (SYSTEM-REVIEW R1). This document covers
the copy that closes that gap: what it does, what the owner sets up once, how to restore, and the
drill that proves a restore works.

## What it does

`deploy/server/uploads-offsite.sh`, run nightly at 02:15 on homie by `mizan-uploads-offsite.timer`:

- **Encrypts on homie.** Both directories go out as one tar stream, encrypted with gpg (AES-256,
  passphrase in `/srv/mizan/uploads.passphrase`). The bucket never sees a file, a file name or the
  passphrase.
- **A full archive, then the changes.** Each night sends what changed since the night before (GNU
  tar `--listed-incremental`); a new chain with a full archive starts every 28 days.
- **Every part is checked.** Parts of 256 MB are sent with their MD5 (the store refuses a corrupted
  upload) and read back. A manifest, written last, records each part's size and SHA-256; a restore
  skips an archive without one. The state moves on only once the manifest is up, so a failed night
  is sent again the next night. A failure fails the unit and emails the owner.
- **Nothing is deleted or overwritten by the script.** The bucket keeps every object locked for 35
  days (not even homie's key can delete it) and deletes it after 63.
- **Off until configured.** With no configuration it logs `uploads-offsite: off, not configured ...`
  and succeeds; with part of it, it refuses (exit 78, the unit fails, an email names what is
  missing). A release never runs it, so it cannot fail a deploy.

**What can be restored:** any night of the current chain and of the previous one, so at least the
last 28 nights and at most the last 56. On average the bucket holds about 2.25 times the uploads
plus 63 nights of changes.

### Why tar, gpg and curl

- **Nothing new on homie.** The database's off-site copy already uses the same gpg and curl
  (`backup-offsite.sh`), and GNU tar and `split` come with the OS. There is no new binary to pin
  or trust, and a restore needs the same tools on any Linux machine.
- **They fit a bucket that cannot delete.** With an object lock and bounded retention, every object
  has to be safe to expire by age alone. A full archive plus increments is exactly that: when a
  chain ages out, a newer complete one is already there.
  - **restic** deduplicates better, but it relies on `forget`/`prune`, which delete and rewrite
    objects. A lock blocks those, and a key that can run them can also destroy the backups.
  - **rclone** (`copy` with `crypt`) mirrors file by file. A lifecycle rule would then expire a
    photo that never changed while it still exists on homie, and the lock forbids rewriting it.

## Setup (owner, once)

Nothing here is configured yet: the PR that added this ships it switched off. The steps below
assume Cloudflare R2 in the account that already holds `mizan-backups`. Any S3-compatible store
works; see "Cost" for Backblaze B2.

1. **The bucket and its two rules.** On a machine logged in with `npx wrangler login`:

   ```sh
   npx wrangler r2 bucket create mizan-uploads
   npx wrangler r2 bucket lock add mizan-uploads keep-35-days "" --retention-days 35
   npx wrangler r2 bucket lifecycle add mizan-uploads expire-63-days "" --expire-days 63
   npx wrangler r2 bucket lock list mizan-uploads        # the rule is there
   npx wrangler r2 bucket lifecycle list mizan-uploads   # and this one
   ```

   - **A separate bucket**, not `mizan-backups`: that bucket's rules (30 and 35 days) are
     shorter than a chain.
   - **The jurisdiction is the owner's choice.** `private_uploads` holds clinical images. To keep
     the bucket in the EU, add `--jurisdiction eu` to the three commands; the endpoint then
     becomes `https://<ACCOUNT_ID>.eu.r2.cloudflarestorage.com`.
2. **An API token for this bucket only.** In the dashboard, go to R2, then Manage API tokens, then
   Create Account API token. Choose permission **Object Read & Write**, scoped to `mizan-uploads`.
   Note the Access Key ID and the Secret Access Key: the secret is shown once.
3. **The configuration on homie**, as root. These are the env names and where they go:

   ```sh
   install -m 600 /dev/null /srv/mizan/uploads-offsite.env
   cat > /srv/mizan/uploads-offsite.env <<'EOF'
   UPLOADS_S3_ENDPOINT=https://<ACCOUNT_ID>.r2.cloudflarestorage.com
   UPLOADS_S3_BUCKET=mizan-uploads
   UPLOADS_S3_ACCESS_KEY_ID=<from step 2>
   UPLOADS_S3_SECRET_ACCESS_KEY=<from step 2>
   EOF
   (umask 077; openssl rand -base64 48 > /srv/mizan/uploads.passphrase)
   ```

   Optional settings in the same file:
   - `UPLOADS_S3_REGION` (default `auto`, right for R2);
   - `UPLOADS_LIMIT_RATE` (for example `2M`), which caps the upload if the first full copy slows
     the sites. homie serves them over the same line.

   **Copy the passphrase and the four `UPLOADS_S3_*` lines into `SECRETS.txt` on homie and
   latitude** (`MIZAN_UPLOADS_PASSPHRASE=<passphrase>`). Keep one more copy of the passphrase off
   both machines. Without it, nothing in the bucket can be read; with homie gone, homie's copy is
   gone too.
4. **Install and start**, from a checkout on homie:

   ```sh
   sudo install -m 755 deploy/server/uploads-offsite.sh /srv/mizan/
   sudo cp deploy/server/mizan-uploads-offsite.service deploy/server/mizan-uploads-offsite.timer /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now mizan-uploads-offsite.timer
   sudo systemctl start mizan-uploads-offsite            # the first full copy, now
   journalctl -u mizan-uploads-offsite -n 5              # "uploads-offsite: full uploads/<chain>/000-full-... (N part(s), B bytes) in mizan-uploads"
   ```

   - **The timer can be installed before step 3.** Each night then logs the "off, not configured"
     line and succeeds.
   - **The first full copy's duration** depends on the size of the uploads and homie's upload
     speed, which are not recorded in this repo. Check the size on the host:
     `sudo du -sh /srv/data/mizan/uploads /srv/data/mizan/private_uploads`.
   - **Work space:** the script stages one part at a time in `/mnt/media/backups/mizan-uploads-offsite`.

## Restore

From any Linux machine with bash, curl (7.75 or newer), gpg, GNU tar and python3. It does not need
homie.

```sh
grep '^UPLOADS_S3_' ~/SECRETS.txt > uploads-offsite.env
sed -n 's/^MIZAN_UPLOADS_PASSPHRASE=//p' ~/SECRETS.txt > uploads.passphrase
chmod 600 uploads-offsite.env uploads.passphrase
export UPLOADS_OFFSITE_ENV=$PWD/uploads-offsite.env UPLOADS_PASSFILE=$PWD/uploads.passphrase
deploy/server/uploads-offsite.sh --list
#   <chain>  000-full-<time>.tar.gpg  <bytes>  <n> part(s)  complete
#   <chain>  001-incr-<time>.tar.gpg  ...
deploy/server/uploads-offsite.sh --restore <chain> /srv/restore/uploads          # the newest night
deploy/server/uploads-offsite.sh --restore <chain>:<seq> /srv/restore/night-n    # an earlier night
deploy/server/uploads-offsite.sh --restore <chain> /tmp/one private_uploads/t/<id>/<file>   # one file
```

- **What the restore does:**
  - It writes only into an empty directory and refuses anything else, so it can never overwrite
    live files.
  - It checks every part's size and SHA-256 against the manifest before decrypting, and stops at
    the first mismatch.
  - It needs about 256 MB free in `$TMPDIR` for one part at a time.
- **Putting the files back** on a rebuilt homie or a new host:
  1. Stop the API.
  2. Run `rsync -a /srv/restore/uploads/uploads/ /srv/data/mizan/uploads/`, and the same for
     `private_uploads`.
  3. Start the API.

  The files keep their numeric owner. Compare it with the live directory first:
  `stat -c '%u:%g' /srv/data/mizan/uploads`.

## The drill

**Run it after setup, then every three months**, on latitude or any machine other than homie. It
proves the restore end to end, including the passphrase in `SECRETS.txt`.

1. **On homie**, take a fresh copy, then record what is live:

   ```sh
   sudo systemctl start mizan-uploads-offsite && journalctl -u mizan-uploads-offsite -n 1
   sudo sh -c 'cd /srv/data/mizan && find uploads private_uploads -type f -print0 | sort -z | xargs -0 -r sha256sum' > /tmp/uploads-live.sha256
   ```

2. **On the drill machine**, run the restore steps above into an empty scratch directory with the
   newest chain, then compare:

   ```sh
   scp homie:/tmp/uploads-live.sha256 .
   (cd /srv/restore/uploads && sha256sum --quiet -c ~/uploads-live.sha256) && echo "all files match"
   ```

   - A file uploaded between steps 1 and 2 shows up as missing: run step 1 again.
   - Any `FAILED` line is a failed drill.
3. **Delete the scratch copy and the hash list.** They hold decrypted clinical images and their
   names:
   `rm -rf /srv/restore/uploads ~/uploads-live.sha256` (and `/tmp/uploads-live.sha256` on homie).
4. **Record the result below.**

| Date | Machine | Chain / last seq | Files | Bytes | Restore time | Result |
|---|---|---|---|---|---|---|
| not run yet: nothing is configured | | | | | | |

## Cost

These are the official prices, read on 2026-12-25. The size of the uploads is not recorded in this
repo, so the figures below are worked examples, not a measurement. Measure the real size with the
`du` command in setup step 4.

**Cloudflare R2**, Standard storage (https://developers.cloudflare.com/r2/pricing/):

| Item | Price |
|---|---|
| Storage | $0.0185 per GB-month. Accounts subscribed before 2027-01-01 keep $0.015 until 2027-03-15. |
| Class A operations (PUT, List) | $4.50 per million |
| Class B operations (HEAD, GET) | $0.36 per million |
| Egress | free |
| Free tier, each month | 10 GB-month of storage, 1 million Class A, 10 million Class B |

- **The free tier is shared** with `mizan-backups`, which holds about 0.5 MB a night for 35 days.
- **Operations:** a night uses one PUT and one HEAD per part, plus the manifest. That is a few
  hundred operations a month, inside the free tier.

**Backblaze B2**, for comparison (https://www.backblaze.com/cloud-storage/pricing and
https://www.backblaze.com/cloud-storage/transaction-pricing):

- **Storage:** $6.95 per TB a month. The first 10 GB are free.
- **Egress:** free up to 3 times the average stored, then $0.01 per GB.
- **Calls:** Class A, B and C calls are free on pay-as-you-go. That covers every call the script
  makes: PUT, HEAD, GET and ListObjectsV2. The transaction page still quotes an older storage rate;
  the figure above is the one on the main pricing page.

B2's Object Lock has to be enabled when the bucket is created, and its lifecycle rules hide files
before deleting them. The setup above is written for R2. The script itself only uses plain S3 calls
(PUT, HEAD, GET, ListObjectsV2), but it has not been run against B2.

**Storage needed:** about 2.25 × U + 63 × d on average, where U is the size of the uploads and d is
what changes in a day. Worked examples at R2's $0.0185, after the 10 GB free tier:

| U (uploads) | d (a day) | Stored on average | R2 a month | B2 a month |
|---|---|---|---|---|
| 5 GB | 20 MB | about 12.5 GB | about $0.05 | about $0.02 |
| 50 GB | 200 MB | about 125 GB | about $2.13 | about $0.80 |
| 200 GB | 500 MB | about 482 GB | about $8.72 | about $3.28 |
