#!/bin/bash
# Copy Mizan's database off the machine, encrypted, to Cloudflare R2 (ADR-011).
#   backup-offsite.sh             the newest local backup. Nightly, by mizan-backup.service after backup.sh.
#                                 Not run on releases (their backups stay local).
#   backup-offsite.sh --hourly    a dump of its own, by mizan-backup-hourly.timer: written once, already
#                                 encrypted, to $DIR/hourly, and the same file goes up as hourly/<name>.
#
# The hourly ones have a directory and a prefix of their own, so neither backup.sh, which keeps the
# newest 14 in $DIR, nor the bucket's rules for the nightly ones ever count them. Here they are deleted
# after two days, and only once a newer one is whole. A release has the way: while it holds deploy.lock
# there is no hourly dump, and one that is running stops, because a migration can't pass pg_dump's locks.
#
#   /srv/mizan/r2.env           R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ENDPOINT, R2_BUCKET (root, 600)
#   /srv/mizan/backup.passphrase  the encryption passphrase (root, 600); a copy is in SECRETS.txt on
#                                 homie and latitude: without it the off-site copies cannot be read
#
# The bucket keeps each nightly object locked for 30 days (it cannot be deleted or overwritten, even with
# this machine's key) and deletes it after 35; an hourly one, two days (the rules: deploy/server/README.md).
# The upload is checked by reading the object's size back. A failure marks the unit failed and emails the
# owner; the hourly one emails once, and again after a day if no run has succeeded since.
#
# Restore (any machine with gpg, curl and the passphrase; see deploy/server/README.md):
#   backup-offsite.sh --get <object-name> <out.dump>       # downloads and decrypts
#   backup-offsite.sh --list                                # the objects in the bucket
set -euo pipefail
DIR=${MIZAN_BACKUPS:-/mnt/media/backups/mizan}
R2_ENV=${R2_ENV:-/srv/mizan/r2.env}
PASSFILE=${PASSFILE:-/srv/mizan/backup.passphrase}
ENV_FILE=${ENV_FILE:-/srv/mizan/mizan.env}
ROOT=${MIZAN_ROOT:-/srv/mizan}
STATE=${MIZAN_STATE:-/var/lib/mizan}
HOURLY_MAX=${HOURLY_MAX:-1200}   # seconds: a dump that hangs must not keep its locks
s3() { curl -fsS -m 300 --retry 3 --aws-sigv4 "aws:amz:auto:s3" --user "$R2_ACCESS_KEY_ID:$R2_SECRET_ACCESS_KEY" "$@"; }

alert() {
  [ -f "$ENV_FILE" ] || return 0
  ENV_FILE="$ENV_FILE" python3 - "$1" "${2:-Mizan off-site backup failed}" "${3:-See: journalctl -u mizan-backup on homie. The local backup is unaffected.}" <<'PY' || { echo "alert email failed" >&2; return 1; }
import os, smtplib, ssl, sys
from email.message import EmailMessage
env = {}
for line in open(os.environ["ENV_FILE"]):
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.rstrip("\n").split("=", 1)
        env[k] = v.strip().strip("\"'")
m = EmailMessage()
m["Subject"] = sys.argv[2]
m["From"] = env["EMAIL_FROM"]; m["To"] = "ammar0xf@gmail.com"
m.set_content(f"{sys.argv[1]}\n{sys.argv[3]}")
port = int(env.get("EMAIL_SMTP_PORT", "587"))
if port == 465:
    s = smtplib.SMTP_SSL(env["EMAIL_SMTP_HOST"], port, timeout=20, context=ssl.create_default_context())
else:
    s = smtplib.SMTP(env["EMAIL_SMTP_HOST"], port, timeout=20); s.starttls(context=ssl.create_default_context())
s.login(env["EMAIL_SMTP_USER"], env["EMAIL_SMTP_PASSWORD"]); s.send_message(m); s.quit()
PY
}

encrypt() { gpg --batch --quiet --yes --pinentry-mode loopback --passphrase-file "$PASSFILE" --symmetric --cipher-algo AES256 "$@"; }

upload() {   # upload <file> <object name>; what went wrong is in $why
  local want got
  s3 -o /dev/null -H "Content-Type: application/octet-stream" -T "$1" "$URL/$2" || { why="R2 didn't take $2."; return 1; }
  want=$(stat -c %s "$1")
  got=$(s3 -I "$URL/$2" | tr -d '\r' | sed -n 's/^[Cc]ontent-[Ll]ength: //p')
  [ "$got" = "$want" ] || { why="Uploaded $2 but R2 reports $got bytes instead of $want."; return 1; }
  echo "off-site: $2 ($want bytes) in r2://$R2_BUCKET"
}

# Read from /proc/locks and never taken: holding deploy.lock, even for a moment, could refuse a release
# that starts just then. Twice, a second apart, because the guard takes it for an instant to look.
lock_held() { grep -qE "FLOCK +ADVISORY +WRITE +[^ ]+ [^ ]+:$(stat -c %i "$ROOT/deploy.lock") 0 EOF" /proc/locks; }
release_running() { [ -e "$ROOT/deploy.lock" ] && lock_held && sleep 1 && lock_held; }

db() { (cd "$ROOT" && docker compose exec -T "$@"); }
dump() {   # idle in its own container too: the unit's Nice doesn't reach into it
  db -e PGAPPNAME=mizan-hourly-dump postgres nice -n 19 ionice -c 3 pg_dump -U mizan -d mizan -Fc |
    encrypt --compress-algo none -o "$1"
}
stop_dump() {   # ends it at the server, which lets go of its locks at once
  for _ in 1 2 3 4 5; do
    kill -0 "$1" 2>/dev/null || return 0
    db postgres psql -U mizan -d mizan -qAtc "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = 'mizan-hourly-dump'" >/dev/null || true
    sleep 1
  done
  kill "$1" 2>/dev/null || true
}

hourly() {
  local dir="$DIR/hourly" name file pid
  why="It stopped before the dump."; part=; stamp="$STATE/backup-hourly.failing"   # not local: finish runs after this function
  finish() {
    local r=$?; trap - EXIT; [ -z "$part" ] || rm -f "$part"
    if [ $r != 0 ] && [ -z "$(find "$stamp" -mmin -1440 2>/dev/null)" ]; then
      alert "$why" "Mizan hourly off-site backup failed" "See: journalctl -u mizan-backup-hourly on homie. The nightly backup runs on its own.
It is tried again every hour. The next email about it comes in a day, if none has succeeded by then." &&
        mkdir -p "$STATE" && touch "$stamp" || true
    fi
    exit $r
  }
  trap finish EXIT; trap 'exit 143' TERM INT
  if release_running; then echo "a release is running: no hourly dump this time"; return 0; fi
  # shellcheck disable=SC1090
  . "$R2_ENV"; URL="$R2_ENDPOINT/$R2_BUCKET"
  umask 077; mkdir -p "$dir"; rm -f "$dir"/*.part
  name="mizan-$(date +%Y%m%d-%H%M%S).dump.gpg"; file="$dir/$name"; part="$file.part"
  why="The dump failed."; SECONDS=0
  dump "$part" & pid=$!
  while kill -0 $pid 2>/dev/null; do
    if release_running; then
      stop_dump $pid; wait $pid || true
      echo "a release started: the hourly dump stopped, the next one is in an hour"; return 0
    fi
    [ $SECONDS -lt "$HOURLY_MAX" ] || { stop_dump $pid; why="The dump wasn't done after $HOURLY_MAX seconds and was stopped."; return 1; }
    sleep 1
  done
  wait $pid
  mv "$part" "$file"; part=
  find "$dir" -maxdepth 1 -name 'mizan-*.dump.gpg' -mmin +2880 -delete
  upload "$file" "hourly/$name" || { why="$why The dump itself is on homie: $file"; return 1; }
  rm -f "$stamp"
}

case "${1:-}" in
  "") ;;
  --hourly) hourly; exit 0 ;;
  --list|--get) ;;
  *) echo "usage: $0 [--hourly | --list | --get <object-name> <out.dump>]" >&2; exit 64 ;;
esac
# shellcheck disable=SC1090
. "$R2_ENV"
URL="$R2_ENDPOINT/$R2_BUCKET"

case "${1:-}" in
  --list)
    s3 "$URL?list-type=2" | python3 -c '
import sys, xml.etree.ElementTree as ET
ns = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
for c in ET.parse(sys.stdin).getroot().findall("s:Contents", ns):
    print(c.findtext("s:LastModified", "", ns), c.findtext("s:Size", "", ns), c.findtext("s:Key", "", ns), sep="  ")'
    exit 0 ;;
  --get)
    [ $# -eq 3 ] || { echo "usage: $0 --get <object-name> <out.dump>" >&2; exit 64; }
    tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT
    s3 -o "$tmp" "$URL/$2"
    gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$PASSFILE" -o "$3" -d "$tmp"
    echo "restored $2 -> $3 ($(du -h "$3" | cut -f1))"
    exit 0 ;;
esac

trap 'alert "The nightly upload to R2 stopped at line $LINENO."' ERR
latest=$(ls -1t "$DIR"/mizan-*.dump | head -1)
enc=$(mktemp); trap 'rm -f "$enc"' EXIT
encrypt -o "$enc" "$latest"
upload "$enc" "$(basename "$latest").gpg" || { trap - ERR; alert "$why"; exit 1; }
