#!/bin/sh
# Say which files on this host differ from a release's copies of them (host-files.txt).
#   host-drift.sh <tag>      deploy.sh runs the host's copy of this before the backup; also by hand
#
# It prints, for each file, one line:
#   !! differs / !! comments only    with the first 12 characters of both files' sha256
#   -- missing                       listed, and not on this host
#   -- host-only                     a mizan-* script, unit or drop-in here that the list does not name
# The release's log is public, so no line of any file is printed. The full diff goes to
# /srv/mizan/host-drift/<tag>.diff on this host, mode 600; the last five are kept.
#
# The API image gives data and never code: its copies come out of a container that is created and never
# started, nothing among them is run, and its list is not trusted (allowed, below).
#
# It changes nothing else and exits 0 whatever it finds. MIZAN_HOME and MIZAN_HOST_ROOT exist for
# tests/test_host_drift.py.
umask 077
LC_ALL=C
export LC_ALL
tag=${1:-}
home=${MIZAN_HOME:-/srv/mizan}
root=${MIZAN_HOST_ROOT:-}
box=mizan-host-files
if [ -z "$tag" ]; then echo "usage: host-drift.sh <tag>"; exit 0; fi

not_compared() { echo "host files not compared: $1"; exit 0; }

copies=$(mktemp -d) || not_compared "no temp directory"
trap 'docker rm -f "$box" >/dev/null 2>&1; rm -rf "$copies"' EXIT
trap 'exit 0' HUP INT TERM

docker rm -f "$box" >/dev/null 2>&1   # left by a release that was cut off
docker create --name "$box" "ghcr.io/mizan-corp/mizan-api:$tag" >/dev/null 2>&1 || not_compared "docker could not open the image"
if ! said=$(docker cp "$box:/srv/mizan/deploy-host/." "$copies" 2>&1); then
  case "$said" in
    *"Could not find the file"*) echo "no host-file list in this image"; exit 0 ;;
    *) not_compared "docker could not copy them out of the image" ;;
  esac
fi
# A link among the copies could point at any file on this host.
[ -z "$(find "$copies" ! -type f ! -type d)" ] || not_compared "the image's copies hold something other than files"
list="$copies/host-files.txt"
if [ ! -r "$list" ]; then echo "no host-file list in this image"; exit 0; fi

allowed() {   # allowed <path in the repo> <path on the host>
  case "$1:$2" in *..*|*[!A-Za-z0-9._/@:-]*) return 1 ;; esac
  case "$2" in
    *.env*|*passphrase*) return 1 ;;
    /srv/mizan/?*|/usr/local/sbin/mizan-?*|/etc/systemd/system/mizan-?*) return 0 ;;
    /etc/systemd/system/?*.d/*/*) return 1 ;;
    /etc/systemd/system/?*.d/mizan-?*.conf) return 0 ;;
  esac
  return 1
}
short() { sha256sum < "$1" | cut -c1-12; }
code() {   # code <file>: the file without its comment lines; a #! on the first line is code
  awk '!/^[ \t]*#/ || (NR == 1 && /^#!/)' "$1"
  echo .   # keeps the blank lines at the end, which $( ) would drop
}

diffs="$home/host-drift"
out="$diffs/$tag.diff"
mkdir -p "$diffs"
rm -f "$out"
n=0
while read -r repo host rest; do
  n=$((n + 1))
  case "$repo" in ''|'#'*) continue ;; esac
  if [ -n "$rest" ] || ! allowed "$repo" "$host"; then echo "!! line $n of the image's list is not one this host accepts: skipped"; continue; fi
  here="$root$host"
  copy="$copies/$repo"
  if [ ! -e "$here" ]; then
    echo "-- missing: $host"
  elif [ ! -f "$here" ] || [ ! -r "$here" ] || [ ! -r "$copy" ]; then
    echo "!! not compared, cannot read the host's file or the release's: $host"
  elif ! cmp -s "$here" "$copy"; then
    what=differs
    if [ "$(code "$here")" = "$(code "$copy")" ]; then what="comments only"; fi
    echo "!! $what: $host (host $(short "$here"), release $(short "$copy"))"
    diff -u -L "host $host" -L "release $repo" "$here" "$copy" >> "$out"
  fi
done < "$list"

for here in "$root"/usr/local/sbin/mizan-* "$root"/etc/systemd/system/mizan-* "$root"/etc/systemd/system/*.d/mizan-*; do
  [ -e "$here" ] || continue
  host=${here#"$root"}
  awk -v host="$host" '!/^#/ && $2 == host { listed = 1 } END { exit !listed }' "$list" || echo "-- host-only: $host"
done

if [ -s "$out" ]; then
  echo "the diff is on this host: $out"
  echo "to install a file: docs/deploy-homie.md, \"Updating the scripts on homie\""
fi
ls -t "$diffs"/*.diff 2>/dev/null | tail -n +6 | while read -r old; do rm -f "$old"; done
exit 0
