#!/usr/bin/env bash
# mizan-tunnel-watch: restart the Cloudflare tunnel when the public path is broken
# but the origin on this host answers. The tunnel's http2 connections to Cloudflare go
# stale on this line; Cloudflare keeps routing to them, so visitors get 502/timeouts until
# cloudflared reconnects (diagnosed 2026-11-28). It never touches anything while the guard
# has fenced this host (mizan-guard owns the tunnel then).
set -uo pipefail
TUNNEL=${TUNNEL:-mizan-tunnel-1}
LOCAL_HOST=${LOCAL_HOST:-allmizan.live}
LOCAL_URL=${LOCAL_URL:-http://127.0.0.1:18080/robots.txt}
PUBLIC_URL=${PUBLIC_URL:-https://allmizan.live/robots.txt}
PROBES=${PROBES:-3}
FAILS_BEFORE_RESTART=${FAILS_BEFORE_RESTART:-2}
COOLDOWN=${COOLDOWN:-600}
STATE_DIR=${STATE_DIR:-/var/lib/mizan}
FENCED="$STATE_DIR/fenced"
STAMP="$STATE_DIR/tunnel-watch.last"

log() { echo "$(date -Is) $*" >&2; }

[ -f "$FENCED" ] && { log "fenced by mizan-guard, leaving the tunnel alone"; exit 0; }

local_ok=0
for _ in 1 2; do
  c=$(curl -s -o /dev/null -w '%{http_code}' -m 5 -H "Host: $LOCAL_HOST" "$LOCAL_URL" 2>/dev/null)
  [ "$c" = 200 ] && local_ok=$((local_ok+1))
done
if [ "$local_ok" = 0 ]; then log "origin not answering locally, not a tunnel problem; nothing done"; exit 0; fi

fails=0
for _ in $(seq 1 "$PROBES"); do
  c=$(curl -4 -s -o /dev/null -w '%{http_code}' -m 8 "$PUBLIC_URL" 2>/dev/null)
  [ "$c" = 200 ] || fails=$((fails+1))
done
if [ "$fails" -lt "$FAILS_BEFORE_RESTART" ]; then log "public path ok ($fails/$PROBES failed)"; exit 0; fi

mkdir -p "$STATE_DIR" 2>/dev/null || true
now=$(date +%s)
if [ -f "$STAMP" ]; then
  last=$(cat "$STAMP" 2>/dev/null || echo 0)
  if [ $((now-last)) -lt "$COOLDOWN" ]; then log "public path failing ($fails/$PROBES) but a restart is in cooldown"; exit 0; fi
fi
echo "$now" > "$STAMP" 2>/dev/null || true
log "public path failing ($fails/$PROBES) while origin answers; restarting $TUNNEL"
if docker restart "$TUNNEL" >/dev/null 2>&1; then log "restarted $TUNNEL"; else log "restart failed"; exit 1; fi
