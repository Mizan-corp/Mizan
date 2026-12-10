#!/bin/sh
# One-time move from the single api/web containers to the two-slot layout with an edge
# (deploy/server/compose.yaml, docs/deploy-homie.md). Run by hand on homie as the owner.
#
# It starts itself in the background and logs to cutover.log. The session that starts it can be
# cut at 30 s - an SSH command, a tunnel - and the cutover takes longer than that, so the run must
# not depend on the caller staying connected:
#
#   cd /srv/mizan && ./cutover-to-slots.sh
#   tail -f /srv/mizan/cutover.log
#
# It prints the pid and the log path and returns at once. The last line of the log is either
# "Cut over." or the reason it stopped. --foreground runs it inline instead, for a console on the
# host itself.
#
# Safe to run again: it reads what is actually running, so a run that died halfway is
# finished by the next one instead of leaving two slots fighting over a port.
#
# The release script is installed at the very end, from deploy.slots.sh, and the one that is
# live is kept as deploy.legacy.sh. The live script and the live layout therefore never
# disagree: a release that lands in the middle of this run still uses the single-slot script,
# which is what the box still is.
#
# It changes nothing that already works until the very end, and it prints the one command
# that puts the box back exactly as it is today before it touches anything. The only gap is
# the second or two the edge takes to start: both slots are up and answering first, then the
# legacy containers release 18000 and 18080 and the edge takes them.
set -eu
ALLOW_SWAP_PRESSURE=${ALLOW_SWAP_PRESSURE:-0}
FOREGROUND=0
for arg in "$@"; do
  case "$arg" in
    --allow-swap-pressure) ALLOW_SWAP_PRESSURE=1 ;;
    --foreground) FOREGROUND=1 ;;
    --detach) FOREGROUND=0 ;;
    *) echo "Unknown argument: $arg" >&2; echo "Usage: $0 [--allow-swap-pressure] [--foreground]" >&2; exit 2 ;;
  esac
done
# Absolute path to this script, resolved before the cd below: the detached child is re-executed
# from a different working directory, and a relative $0 would not survive it.
case "$0" in
  /*) SELF=$0 ;;
  *) SELF=$(cd "$(dirname "$0")" && pwd)/$(basename "$0") ;;
esac
ROOT=${MIZAN_HOME:-/srv/mizan}
cd "$ROOT"

# Detached by default: re-exec in the background with a log, so a caller that is cut at 30 s leaves
# the cutover running instead of killing it halfway through. MIZAN_CUTOVER_DETACHED stops the child
# from detaching again.
if [ "$FOREGROUND" != 1 ] && [ "${MIZAN_CUTOVER_DETACHED:-0}" != 1 ]; then
  LOG=${CUTOVER_LOG:-$ROOT/cutover.log}
  : > "$LOG"
  if command -v setsid >/dev/null 2>&1; then
    MIZAN_CUTOVER_DETACHED=1 setsid nohup "$SELF" "$@" --foreground >"$LOG" 2>&1 </dev/null &
  else
    MIZAN_CUTOVER_DETACHED=1 nohup "$SELF" "$@" --foreground >"$LOG" 2>&1 </dev/null &
  fi
  pid=$!
  echo "started the cutover in the background: pid $pid, log $LOG"
  echo "poll it with:"
  echo "  tail -f $LOG"
  echo "  grep -q '^Cut over\\.' $LOG && echo done"
  exit 0
fi
LEGACY=compose.legacy.yaml
SLOTS=compose.slots.yaml
API_A=18010 WEB_A=18081 API_B=18011 WEB_B=18082
NET=${NET:-mizan_default}   # the project's default network: every service in compose.yaml joins it

has_edge() { grep -q '^  edge:' "$1" 2>/dev/null; }
running() { [ "$(docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null)" = true ]; }
wait_for() {   # wait_for <port> <host> <path> <tries>
  i=0
  while :; do
    if curl -fsS -m 5 -H "Host: $2" "http://127.0.0.1:$1$3" >/dev/null 2>&1; then return 0; fi
    i=$((i + 1))
    [ "$i" -lt "$4" ] || return 1
    sleep 5
  done
}

if has_edge compose.yaml && [ -f "$LEGACY" ]; then
  echo "Already cut over: compose.yaml has the edge, $LEGACY holds the single-slot file."
  echo "Serving slot: $(cat active-slot 2>/dev/null || echo '?')"
  exit 0
fi
if [ ! -f "$SLOTS" ]; then
  if has_edge compose.yaml; then SLOTS=compose.yaml; else
    echo "Copy the release's deploy/server/compose.yaml here as $SLOTS first, then run this again." >&2
    echo "Keep this host's current compose.yaml untouched until this script has moved the traffic." >&2
    exit 1
  fi
fi
if ! has_edge "$SLOTS"; then
  echo "$SLOTS has no edge service: that is not the two-slot file." >&2
  exit 1
fi
if [ ! -f "$LEGACY" ]; then
  if has_edge compose.yaml; then
    echo "compose.yaml already has the edge and there is no $LEGACY: this host is half cut over." >&2
    echo "Restore the single-slot compose.yaml from the release tag that is running, save it as" >&2
    echo "$LEGACY, and run this again." >&2
    exit 1
  fi
  cp compose.yaml "$LEGACY"
  echo "Kept the single-slot file as $LEGACY."
fi
TAG=$(sed -n 's/^MIZAN_TAG=//p' .env)
[ -n "$TAG" ] || { echo "no MIZAN_TAG in $ROOT/.env" >&2; exit 1; }

# A release landing in the middle of this run would fight it for the ports. A release holds
# this lock (deploy.sh), so take it for the whole cutover.
exec 8>"$ROOT/deploy.lock"
if ! flock -n 8; then
  echo "a release is running right now: wait for it to finish and run this again." >&2
  exit 1
fi

# The script that is live goes with the layout that is live.
if [ ! -f deploy.legacy.sh ]; then cp deploy.sh deploy.legacy.sh; echo "Kept the single-slot release script as deploy.legacy.sh."; fi

echo
echo "Putting the box back exactly as it is today, if this needs undoing:"
echo "  docker rm -f mizan-edge-1 mizan-api-a-1 mizan-api-b-1 mizan-web-a-1 mizan-web-b-1 \\"
echo "    && cd $ROOT && cp deploy.legacy.sh deploy.sh && docker compose -f $LEGACY up -d --remove-orphans"
echo

# Memory first. homie has 2 GB and runs close to it: the cutover briefly holds the legacy
# containers, both slots and the edge at the same time. The threshold is not a guess - the edge
# is started once here (no network, nothing published) and measured, and one slot is measured
# from the API container that is running now.
#
# The decision is made on MemAvailable, never on `free`. `free` leaves out the page cache, and on
# this box the cache is most of the memory (107 MB free against 648 MB available), so `free` says
# "out of memory" while the kernel has plenty it can hand over. All three numbers are printed
# together and the deciding one is named, so nobody reads `free` and thinks the cutover refused
# for the wrong reason.
#
# Swap is a second, separate gate, and the level alone is not the signal: a box can sit on old swap
# for hours and be fine, while a storm is a rate - pages going out right now. So the preflight also
# samples /proc/vmstat for ten seconds and reads pswpin/pswpout. Either one - level over the line,
# or any page going out during the sample - is pressure. That one is not refused outright: it needs
# --allow-swap-pressure, so the person running the cutover makes that call knowing the box is
# swapping.
MEMINFO=${MEMINFO:-/proc/meminfo}
VMSTAT=${VMSTAT:-/proc/vmstat}
SWAP_SAMPLE_SECONDS=${SWAP_SAMPLE_SECONDS:-10}
mem_mb() { sed -n 's/^\([0-9.]*\)\(MiB\|GiB\|KiB\).*/\1 \2/p' | awk '{u=$2; v=$1; if (u=="GiB") v*=1024; else if (u=="KiB") v/=1024; printf "%d\n", v}'; }
meminfo_mb() { awk -v key="$1" '$1==key":" {printf "%d\n", $2/1024}' "$MEMINFO"; }
echo "== checking memory"
avail_mb=$(meminfo_mb MemAvailable)
free_mb=$(meminfo_mb MemFree)
swap_total_mb=$(meminfo_mb SwapTotal)
swap_free_mb=$(meminfo_mb SwapFree)
swap_mb=$((swap_total_mb - swap_free_mb))
vmstat_pages() { awk -v k="$1" '$1==k {print $2}' "$VMSTAT" 2>/dev/null || true; }
swapin_before=$(vmstat_pages pswpin)
swapout_before=$(vmstat_pages pswpout)
sleep "$SWAP_SAMPLE_SECONDS"
swapin_pages=$(( $(vmstat_pages pswpin) - ${swapin_before:-0} ))
swapout_pages=$(( $(vmstat_pages pswpout) - ${swapout_before:-0} ))
printf 'upstream mizan_api { server 127.0.0.1:9; }\nupstream mizan_web { server 127.0.0.1:9; }\n' > edge/active.conf.preflight
docker rm -f mizan-edge-preflight >/dev/null 2>&1 || true
docker run -d --rm --name mizan-edge-preflight --network none \
  -v "$ROOT/edge/nginx.conf:/etc/nginx/nginx.conf:ro" \
  -v "$ROOT/edge/active.conf.preflight:/etc/nginx/active.conf:ro" \
  nginx:1.27-alpine >/dev/null
sleep 3
edge_mb=$(docker stats --no-stream --format '{{.MemUsage}}' mizan-edge-preflight 2>/dev/null | mem_mb)
if [ -z "${edge_mb:-}" ] || [ "$edge_mb" -lt 1 ]; then
  echo "could not measure the edge: it did not stay up. Its log:" >&2
  docker logs mizan-edge-preflight >&2 2>&1 || true
  docker rm -f mizan-edge-preflight >/dev/null 2>&1 || true
  exit 1
fi
docker stop mizan-edge-preflight >/dev/null 2>&1 || true
rm -f edge/active.conf.preflight
api_mb=$(docker stats --no-stream --format '{{.MemUsage}}' mizan-api-1 2>/dev/null | mem_mb)
[ -n "${api_mb:-}" ] && [ "$api_mb" -ge 1 ] || api_mb=256   # no legacy container to measure
required_mb=$((api_mb + edge_mb + 64))
swap_limit_mb=${SWAP_LIMIT_MB:-$((swap_total_mb / 4))}
[ "$swap_limit_mb" -ge 512 ] || swap_limit_mb=512
echo "   free ${free_mb} MB, available ${avail_mb} MB, swap in use ${swap_mb} MB of ${swap_total_mb} MB"
echo "   swap activity over the ${SWAP_SAMPLE_SECONDS} s sample: ${swapin_pages} pages in, ${swapout_pages} pages out"
echo "   one API slot ${api_mb} MB (measured on the running container), the edge ${edge_mb} MB (measured just now), 64 MB margin"
echo "   the cutover needs ${required_mb} MB available at its peak, and decides on available, not on free"
if [ "$avail_mb" -lt "$required_mb" ]; then
  echo >&2
  echo "Not enough memory to cut over safely: ${avail_mb} MB available, ${required_mb} MB needed." >&2
  echo "Nothing has been changed. Free memory on homie first (check what is holding it: docker stats)," >&2
  echo "or run this again when the box is quieter." >&2
  exit 1
fi
swap_pressure=0
[ "$swap_mb" -gt "$swap_limit_mb" ] && swap_pressure=1
[ "$swapout_pages" -gt 0 ] && swap_pressure=1
if [ "$swap_pressure" = 1 ]; then
  if [ "$ALLOW_SWAP_PRESSURE" != 1 ]; then
    echo >&2
    if [ "$swap_mb" -gt "$swap_limit_mb" ]; then
      echo "The box is sitting on ${swap_mb} MB of swap of ${swap_total_mb} MB, over the ${swap_limit_mb} MB this script accepts." >&2
    fi
    if [ "$swapout_pages" -gt 0 ]; then
      echo "The box is swapping right now: ${swapout_pages} pages out and ${swapin_pages} pages in over ${SWAP_SAMPLE_SECONDS} s." >&2
    fi
    echo "There is enough available memory, but reclaim under swap pressure is slow and the cutover has a dark window." >&2
    echo "Nothing has been changed. Either wait for the box to settle, or run it again with --allow-swap-pressure" >&2
    echo "once you have looked at what is swapping and decided the box can take it." >&2
    exit 1
  fi
  echo "   swap pressure seen; --allow-swap-pressure was given, continuing."
fi

# The edge config is checked in two places, because the two checks prove different things.
#
# First, that the file parses, with the upstreams stubbed. nginx resolves an upstream name when it
# loads the config, so checking the real active.conf here would fail on a slot container that does
# not exist yet - which is exactly the state this script runs in. A syntax error still shows up.
echo "== checking the edge config (upstreams stubbed)"
printf 'upstream mizan_api { server 127.0.0.1:9; }\nupstream mizan_web { server 127.0.0.1:9; }\n' > edge/active.conf.syntax
docker run --rm --network none \
  -v "$ROOT/edge/nginx.conf:/etc/nginx/nginx.conf:ro" \
  -v "$ROOT/edge/active.conf.syntax:/etc/nginx/active.conf:ro" nginx:1.27-alpine nginx -t
rm -f edge/active.conf.syntax

# Both slots, on the release that is already running, on their own loopback ports. `up -d` is
# idempotent, so a second run leaves running containers alone.
echo "== starting both slots on $TAG"
docker compose -f "$SLOTS" up -d --no-deps api-a api-b web-a web-b

echo "== waiting for the slots on their own ports"
wait_for "$API_A" api.allmizan.live /api/health 60 || { echo "api-a never answered on $API_A: nothing changed, the legacy containers still serve." >&2; exit 1; }
wait_for "$API_B" api.allmizan.live /api/health 60 || { echo "api-b never answered on $API_B: nothing changed, the legacy containers still serve." >&2; exit 1; }
wait_for "$WEB_A" allmizan.live / 30 || { echo "web-a never answered on $WEB_A: nothing changed, the legacy containers still serve." >&2; exit 1; }
wait_for "$WEB_B" allmizan.live / 30 || { echo "web-b never answered on $WEB_B: nothing changed, the legacy containers still serve." >&2; exit 1; }
# Second, the real file against the slot containers that are running now: this is the check that
# proves the names in active.conf resolve, and it can only run once they exist. Same network as the
# edge, so a name that resolves here is the name the edge itself will use.
echo "== checking the edge config against the running slots"
if ! docker run --rm --network "$NET" \
  -v "$ROOT/edge/nginx.conf:/etc/nginx/nginx.conf:ro" \
  -v "$ROOT/edge/active.conf:/etc/nginx/active.conf:ro" nginx:1.27-alpine nginx -t; then
  docker compose -f "$SLOTS" stop api-a api-b web-a web-b >/dev/null 2>&1 || true
  echo >&2
  echo "The edge config does not resolve against the slots, so the edge would not start on the" >&2
  echo "public ports. The slots are stopped again and the legacy containers still serve: nothing" >&2
  echo "else has been changed. The upstreams in edge/active.conf must be the compose service" >&2
  echo "names (api-a, web-a), which every slot container answers to on $NET." >&2
  exit 1
fi

# api-b was only started to prove the second slot works; a stays the serving one.
docker compose -f "$SLOTS" stop api-b web-b >/dev/null

# The legacy pair holds 18000 and 18080, which the edge needs. They come off last.
echo "== releasing 18000 and 18080 from the legacy containers"
for c in mizan-api-1 mizan-web-1; do
  if docker inspect "$c" >/dev/null 2>&1; then docker stop "$c" >/dev/null; docker rm "$c" >/dev/null; echo "removed $c"; fi
done

echo "== starting the edge"
docker compose -f "$SLOTS" up -d --no-deps edge
sleep 2

# A real request through the edge, on the release that was already running, before the new
# compose.yaml becomes the one this host uses.
echo "== proving the edge serves $TAG"
for i in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS -m 10 -H "Host: api.allmizan.live" "http://127.0.0.1:18000/api/version" | grep -q "$TAG"; then break; fi
  [ "$i" -lt 10 ] || {
    echo "The edge did not answer $TAG on 18000. The legacy containers are gone; the slots are up on $API_A/$WEB_A." >&2
    echo "Either point the edge at them by hand, or put the box back with the command above." >&2
    exit 1
  }
  sleep 3
done
curl -fsS -m 10 -H "Host: allmizan.live" "http://127.0.0.1:18080/" >/dev/null || {
  echo "The edge does not answer the website on 18080. Put the box back with the command above." >&2
  exit 1
}

# Traefik (stack-traefik-1, file provider /srv/stack/traefik/routes.yaml) serves the public hosts
# and its services are http://api:8000 and http://web:8080 on mizan_default, so on this network
# those names have to be the edge. Checked from a container on the same network, against the edge's
# own address: this is the one thing that, if wrong, leaves the site dark.
echo "== proving api and web resolve to the edge on $NET"
edge_ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' mizan-edge-1 | awk '{print $1}')
for name in api web; do
  resolved=$(docker run --rm --network "$NET" nginx:1.27-alpine getent hosts "$name" 2>/dev/null | awk '{print $1}' | head -1)
  if [ -z "$resolved" ]; then
    echo "$name does not resolve on $NET: the public host would reach nothing." >&2
    echo "Put the box back with the command above, then check the edge's network aliases." >&2
    exit 1
  fi
  if [ "$resolved" != "$edge_ip" ]; then
    echo "$name resolves to $resolved, not to the edge ($edge_ip): the public host would reach the wrong container." >&2
    echo "Put the box back with the command above, then check the edge's network aliases." >&2
    exit 1
  fi
  echo "$name -> $resolved (the edge)"
done

# And once over the public path itself - Cloudflare, Traefik, the edge, the API - which is what a
# visitor's request does. This is the gate: it fails the cutover, it is not a smoke test.
echo "== proving the public host reaches the edge"
ok=0
for i in 1 2 3 4 5 6; do
  if curl -fsS -m 15 "https://api.allmizan.live/api/version" | grep -q "$TAG"; then ok=1; break; fi
  sleep 5
done
[ "$ok" = 1 ] || {
  echo "https://api.allmizan.live/api/version does not answer $TAG over the public path." >&2
  echo "The edge is up locally; check Traefik's routes for api.allmizan.live before calling this done." >&2
  exit 1
}

[ -f active-slot ] || if [ ! -f active-slot ]; then echo a > active-slot; fi
if [ "$SLOTS" != compose.yaml ]; then
  cp "$SLOTS" compose.yaml
fi
# Last: the release script that matches the layout that is now live.
if [ -f deploy.slots.sh ]; then
  cp deploy.slots.sh deploy.sh && chmod 755 deploy.sh
  echo "Installed deploy.slots.sh as deploy.sh."
else
  echo "deploy.slots.sh is not here: copy it and run this again, or the next release will still" >&2
  echo "use the single-slot script against the slots layout." >&2
  exit 1
fi
echo
echo "Cut over. The edge holds 18000 and 18080, api-a and web-a serve $TAG, api-b and web-b are stopped."
echo "Releases from here on move between the slots (deploy.sh). The single-slot file stays as $LEGACY,"
echo "and its release script as deploy.legacy.sh. Restart the guard only now:"
echo "  sudo install -m 755 mizan-guard.sh /usr/local/sbin/ && sudo systemctl restart mizan-guard" 
