#!/bin/bash
# Copy Mizan's uploaded files off the machine, encrypted, to S3-compatible object storage (Cloudflare
# R2 by default; SYSTEM-REVIEW R1). Run nightly by mizan-uploads-offsite.timer. A release never runs it.
#
# Off until configured. All of these, or none:
#   /srv/mizan/uploads-offsite.env  UPLOADS_S3_ENDPOINT, UPLOADS_S3_BUCKET, UPLOADS_S3_ACCESS_KEY_ID,
#                                   UPLOADS_S3_SECRET_ACCESS_KEY (root, 600); optional:
#                                   UPLOADS_S3_REGION (auto), UPLOADS_LIMIT_RATE (curl --limit-rate)
#   /srv/mizan/uploads.passphrase   the encryption passphrase (root, 600). It never leaves this machine
#                                   except as the copy kept in SECRETS.txt: without it nothing in the
#                                   bucket can be read, by anyone.
# With none of them it prints one line and exits 0. With some but not all it refuses (exit 78).
#
# What goes up: /srv/data/mizan/{uploads,private_uploads} as one tar stream, encrypted here (gpg,
# AES-256), in parts of UPLOADS_PART_SIZE (256M), each sent with its MD5 and read back:
#   uploads/<chain>/<seq>-<full|incr>-<time>.tar.gpg.<part>, then <same>.manifest (sizes, SHA-256s)
# A chain is a full archive, then each night's changes (tar --listed-incremental, state in
# /var/lib/mizan/uploads-offsite); a new chain every UPLOADS_FULL_EVERY_DAYS. An archive without its
# manifest was cut off and a restore skips it; the state moves on only once the manifest is up.
# Nothing here deletes or overwrites: the bucket locks each object 35 days and deletes it after 63.
# Setup, restore and the drill: docs/uploads-offsite-restore-drill.md.
#
#   uploads-offsite.sh                                     the nightly run
#   uploads-offsite.sh --list                              the archives in the bucket, by chain
#   uploads-offsite.sh --restore <chain>[:<seq>] <empty dir> [<path> ...]
#       downloads the chain's archives (up to <seq>), checks every part against its manifest, decrypts
#       and extracts them in order into <empty dir>: the files as they were that night (or only <path>s)
set -euo pipefail
ENV_FILE=${UPLOADS_OFFSITE_ENV:-/srv/mizan/uploads-offsite.env}
PASSFILE=${UPLOADS_PASSFILE:-/srv/mizan/uploads.passphrase}
DATA=${UPLOADS_DATA:-/srv/data/mizan}
STATE=${UPLOADS_STATE:-/var/lib/mizan/uploads-offsite}
WORK=${UPLOADS_WORK:-/mnt/media/backups/mizan-uploads-offsite}
FULL_EVERY_DAYS=${UPLOADS_FULL_EVERY_DAYS:-28}
PART_SIZE=${UPLOADS_PART_SIZE:-256M}
MAIL_ENV=${MAIL_ENV:-/srv/mizan/mizan.env}
SELF=$(readlink -f "$0")
# shellcheck disable=SC1090
[ -f "$ENV_FILE" ] && . "$ENV_FILE"

alert() {
  [ -f "$MAIL_ENV" ] || return 0
  MAIL_ENV="$MAIL_ENV" python3 - "$1" <<'PY' || echo "alert email failed" >&2
import os, smtplib, ssl, sys
from email.message import EmailMessage
env = {}
for line in open(os.environ["MAIL_ENV"]):
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.rstrip("\n").split("=", 1)
        env[k] = v.strip().strip("\"'")
m = EmailMessage()
m["Subject"] = "Mizan off-site uploads copy failed"
m["From"] = env["EMAIL_FROM"]; m["To"] = "ammar0xf@gmail.com"
m.set_content(f"{sys.argv[1]}\nSee: journalctl -u mizan-uploads-offsite on homie. The files on homie are unaffected.")
port = int(env.get("EMAIL_SMTP_PORT", "587"))
if port == 465:
    s = smtplib.SMTP_SSL(env["EMAIL_SMTP_HOST"], port, timeout=20, context=ssl.create_default_context())
else:
    s = smtplib.SMTP(env["EMAIL_SMTP_HOST"], port, timeout=20); s.starttls(context=ssl.create_default_context())
s.login(env["EMAIL_SMTP_USER"], env["EMAIL_SMTP_PASSWORD"]); s.send_message(m); s.quit()
PY
}

missing=()
for v in UPLOADS_S3_ENDPOINT UPLOADS_S3_BUCKET UPLOADS_S3_ACCESS_KEY_ID UPLOADS_S3_SECRET_ACCESS_KEY; do
  [ -n "${!v:-}" ] || missing+=("$v")
done
[ -s "$PASSFILE" ] || missing+=("$PASSFILE")
if [ "${#missing[@]}" -eq 5 ] && [ -z "${1:-}" ]; then
  echo "uploads-offsite: off, not configured ($ENV_FILE and $PASSFILE absent): uploads are not copied off this machine"
  exit 0
fi
if [ "${#missing[@]}" -gt 0 ]; then
  echo "uploads-offsite: refusing to run, configuration incomplete; missing: ${missing[*]}" >&2
  [ -n "${1:-}" ] || alert "The uploads copy is partly configured and did not run. Missing: ${missing[*]}."
  exit 78
fi

URL="${UPLOADS_S3_ENDPOINT%/}/$UPLOADS_S3_BUCKET"
# The key pair reaches curl through a file descriptor, never its command line (which ps shows).
# No overall time limit: a part takes as long as the uplink needs; a stalled transfer is cut off.
s3() {
  curl -fsS --connect-timeout 30 --speed-limit 1024 --speed-time 120 --retry 3 \
    ${UPLOADS_LIMIT_RATE:+--limit-rate "$UPLOADS_LIMIT_RATE"} \
    --aws-sigv4 "aws:amz:${UPLOADS_S3_REGION:-auto}:s3" \
    -K <(printf 'user = "%s:%s"\n' "$UPLOADS_S3_ACCESS_KEY_ID" "$UPLOADS_S3_SECRET_ACCESS_KEY") "$@"
}

# Every key under a prefix, as "<key> <size>" lines (ListObjectsV2, all pages).
list_keys() {
  local token="" page
  while :; do
    page=$(s3 "$URL?list-type=2&prefix=$1${token:+&continuation-token=$token}" | python3 -c '
import sys, urllib.parse, xml.etree.ElementTree as ET
ns = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
root = ET.fromstring(sys.stdin.read())
for c in root.findall("s:Contents", ns):
    print("K", c.findtext("s:Key", "", ns), c.findtext("s:Size", "", ns))
if root.findtext("s:IsTruncated", "", ns) == "true":
    print("T", urllib.parse.quote(root.findtext("s:NextContinuationToken", "", ns), safe=""))')
    sed -n 's/^K //p' <<<"$page"
    token=$(sed -n 's/^T //p' <<<"$page")
    [ -n "$token" ] || break
  done
}

# "<md5 base64> <sha256 hex>" of a file, in one read.
digests() {
  python3 - "$1" <<'PY'
import base64, hashlib, sys
md5, sha = hashlib.md5(), hashlib.sha256()
with open(sys.argv[1], "rb") as f:
    for block in iter(lambda: f.read(1 << 20), b""):
        md5.update(block); sha.update(block)
print(base64.b64encode(md5.digest()).decode(), sha.hexdigest())
PY
}

# One object from a file: sent with its MD5 (the store rejects a corrupted upload), then its size is
# read back.
put_object() {  # put_object <file> <key> <content type> [<md5 base64>]
  local size got md5=${4:-}
  size=$(stat -c %s "$1")
  [ -n "$md5" ] || md5=$(digests "$1" | cut -d' ' -f1)
  s3 -o /dev/null -H "Content-Type: $3" -H "Content-MD5: $md5" -T "$1" "$URL/$2"
  got=$(s3 -I "$URL/$2" | tr -d '\r' | sed -n 's/^[Cc]ontent-[Ll]ength: //p')
  [ "$got" = "$size" ] || { echo "uploaded $2 but the bucket reports ${got:-no} size instead of $size bytes" >&2; return 1; }
}

case "${1:-}" in
  --put-part)   # split's --filter (below): one part from stdin
    tmp=$(mktemp -p "$WORK" part.XXXXXX)
    trap 'rm -f "$tmp"' EXIT
    cat > "$tmp"
    read -r md5 sha < <(digests "$tmp")
    put_object "$tmp" "$2" application/octet-stream "$md5"
    echo "part $2 $(stat -c %s "$tmp") $sha" >> "$WORK/parts.list"
    exit 0 ;;
  --list)
    list_keys "uploads/" | sort | python3 -c '
import collections, sys
archives = collections.OrderedDict()
for line in sys.stdin:
    key, size = line.split()
    base, _, suffix = key.rpartition(".")
    a = archives.setdefault(base, {"size": 0, "parts": 0, "manifest": False})
    if suffix == "manifest":
        a["manifest"] = True
    else:
        a["size"] += int(size); a["parts"] += 1
for base, a in archives.items():
    _, chain, name = base.split("/", 2)
    print(chain, name, "%d bytes" % a["size"], "%d part(s)" % a["parts"],
          "complete" if a["manifest"] else "incomplete: no manifest, a restore skips it", sep="  ")'
    exit 0 ;;
  --restore)
    [ $# -ge 3 ] || { echo "usage: $0 --restore <chain>[:<seq>] <empty dir> [<path> ...]" >&2; exit 64; }
    chain=${2%%:*} until=999; [[ "$2" == *:* ]] && until=$(( 10#${2#*:} ))
    dest=$3; shift 3
    if [ -e "$dest" ] && [ -n "$(ls -A "$dest")" ]; then
      echo "$dest is not empty: restore into an empty scratch directory, never over live files" >&2; exit 64
    fi
    mkdir -p "$dest"
    tmpdir=$(mktemp -d); trap 'rm -rf "$tmpdir"' EXIT
    keys=$(list_keys "uploads/$chain/")
    manifests=$(cut -d' ' -f1 <<<"$keys" | grep '\.manifest$' | sort || true)
    [ -n "$manifests" ] || { echo "no complete archive in chain $chain (see --list)" >&2; exit 1; }
    for m in $manifests; do
      n=$(basename "$m"); [ $(( 10#${n%%-*} )) -le "$until" ] || continue
      s3 -o "$tmpdir/manifest" "$URL/$m"
      echo "restore: ${m%.manifest}"
      set +e
      while read -r kind key size sum; do
        [ "$kind" = part ] || continue
        s3 -o "$tmpdir/part" "$URL/$key" || exit 1
        [ "$(stat -c %s "$tmpdir/part")" = "$size" ] && [ "$(digests "$tmpdir/part" | cut -d' ' -f2)" = "$sum" ] ||
          { echo "$key does not match its manifest (size or SHA-256)" >&2; exit 1; }
        cat "$tmpdir/part"
      done < "$tmpdir/manifest" |
        gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$PASSFILE" -d |
        tar --extract --listed-incremental=/dev/null --numeric-owner --file=- -C "$dest" "$@" 2> "$tmpdir/tar.err"
      status=("${PIPESTATUS[@]}")
      set -e
      if [ "${status[0]}" != 0 ] || [ "${status[1]}" != 0 ]; then
        echo "restore stopped at $m: a part is missing or damaged, or the passphrase is wrong" >&2; exit 1
      fi
      if [ "${status[2]}" != 0 ]; then
        # With <path>s, an incremental archive that does not hold them is not an error.
        if [ $# -eq 0 ] || grep -q -v -e 'Not found in archive' -e 'Exiting with failure status' "$tmpdir/tar.err"; then
          cat "$tmpdir/tar.err" >&2; echo "restore stopped at $m: tar failed" >&2; exit 1
        fi
      fi
    done
    for p in "$@"; do [ -e "$dest/$p" ] || { echo "$p is not in chain $chain" >&2; exit 1; }; done
    echo "restored chain $chain$([ "$until" = 999 ] || echo " up to $until") into $dest"
    exit 0 ;;
esac

trap 'alert "The nightly uploads copy stopped at line $LINENO."' ERR
mkdir -p "$STATE" "$WORK"
chmod 700 "$STATE" "$WORK"
exec 9>"$STATE/lock"
flock -n 9 || { echo "uploads-offsite: another run holds $STATE/lock" >&2; exit 1; }
rm -f "$WORK"/part.* "$WORK/parts.list" "$WORK/manifest" "$WORK/snapshot.next"

sources=()
for d in uploads private_uploads; do [ -d "$DATA/$d" ] && sources+=("$d"); done
[ "${#sources[@]}" -gt 0 ] || { echo "uploads-offsite: neither $DATA/uploads nor $DATA/private_uploads exists" >&2; false; }

now=$(date -u +%Y%m%dT%H%M%SZ)
chain=$(cat "$STATE/chain" 2>/dev/null || true)
started=$(cat "$STATE/chain_started" 2>/dev/null || echo 0)
if [ -z "$chain" ] || [ ! -f "$STATE/snapshot" ] || [ ! -f "$STATE/seq" ] ||
   [ $(( $(date +%s) - started )) -ge $(( FULL_EVERY_DAYS * 86400 )) ]; then
  chain=$now seq=0 kind=full
else
  seq=$(( 10#$(cat "$STATE/seq") + 1 )) kind=incr
  cp "$STATE/snapshot" "$WORK/snapshot.next"
fi
name="uploads/$chain/$(printf '%03d' "$seq")-$kind-$now.tar.gpg"

# tar 1 means a file changed while it was read (an upload in progress): it goes up the next night.
trap - ERR
set +e
tar --create --file=- --listed-incremental="$WORK/snapshot.next" --no-check-device \
    --warning=no-file-changed -C "$DATA" "${sources[@]}" |
  gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$PASSFILE" \
      --symmetric --cipher-algo AES256 --compress-algo none -o - |
  split -b "$PART_SIZE" -d -a 3 --filter="\"$SELF\" --put-part \"\$FILE\"" - "$name."
status=("${PIPESTATUS[@]}")
set -e
if [ "${status[0]}" -gt 1 ] || [ "${status[1]}" != 0 ] || [ "${status[2]}" != 0 ]; then
  echo "uploads-offsite: failed (tar ${status[0]}, gpg ${status[1]}, upload ${status[2]}); $name is incomplete and goes again next night" >&2
  alert "The nightly uploads copy failed (tar ${status[0]}, gpg ${status[1]}, upload ${status[2]}). $name has no manifest, so a restore skips it; the next night sends it again."
  exit 1
fi
trap 'alert "The nightly uploads copy stopped at line $LINENO."' ERR

{
  echo "mizan-uploads-offsite 1"
  echo "chain $chain"; echo "seq $seq"; echo "kind $kind"; echo "created $now"; echo "sources ${sources[*]}"
  cat "$WORK/parts.list"
} > "$WORK/manifest"
put_object "$WORK/manifest" "$name.manifest" text/plain || {
  alert "The nightly uploads copy sent every part of $name but not its manifest, so a restore skips it; the next night sends it again."
  exit 1
}

mv "$WORK/snapshot.next" "$STATE/snapshot"
echo "$chain" > "$STATE/chain"
echo "$seq" > "$STATE/seq"
[ "$kind" = incr ] || date +%s > "$STATE/chain_started"
bytes=$(awk '{s += $3} END {print s + 0}' "$WORK/parts.list")
echo "uploads-offsite: $kind $name ($(wc -l < "$WORK/parts.list") part(s), $bytes bytes) in $UPLOADS_S3_BUCKET"
rm -f "$WORK/parts.list" "$WORK/manifest"
