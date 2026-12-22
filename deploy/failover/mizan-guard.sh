#!/usr/bin/env bash
# Mizan failover guard, on homie (deploy/failover/README.md, ADR-011).
#
# homie's tunnel connector is what lets homie take writes from users. The guard owns it (the compose
# service has restart: "no"; this starts and stops it):
#   - Cloudflare unreachable for SELF_FENCE_AFTER seconds (less than latitude's FAIL_AFTER): stop the
#     tunnel. latitude may be about to promote; homie must not be serving when it does.
#   - The KV flag says primary=latitude: homie is fenced for good. Tunnel and API stay stopped, deploys
#     refuse to run (deploy.sh checks $FENCED), until someone follows the runbook and removes it.
#   - A release (deploy/server/deploy.sh) holds $ROOT/deploy.lock while it moves traffic between
#     the two API slots; the guard starts nothing while that lock is held.
#   - After a stop, a reboot or a restart of this guard, the tunnel only comes back once it's certain
#     latitude didn't promote: latitude's standby is streaming from homie again, or the flag is still
#     absent CONFIRM_AFTER seconds after Cloudflare answered again (KV reads can lag ~60 s).
#
# Runs as root under systemd (mizan-guard.service). Settings: /etc/mizan-failover.env.
#   mizan-guard.sh --status   what the guard sees now, changes nothing
set -uo pipefail

ENV_FILE=${ENV_FILE:-/etc/mizan-failover.env}
# shellcheck disable=SC1090
[ -f "$ENV_FILE" ] && . "$ENV_FILE"
: "${CF_TOKEN:?}" "${CF_ACCOUNT:?}" "${CF_TUNNEL:?}" "${CF_KV_NAMESPACE:?}"
TUNNEL=${TUNNEL:-mizan-tunnel-1}
ROOT=${ROOT:-/srv/mizan}
# Which API container serves: the slot the last release left in place (deploy/server/compose.yaml).
# A host that has not been cut over to slots yet has no active-slot file and keeps the old name.
SLOT_FILE=${SLOT_FILE:-$ROOT/active-slot}
DEPLOY_LOCK=${DEPLOY_LOCK:-$ROOT/deploy.lock}
PRIMARY=${PRIMARY:-mizan-postgres-1}
INTERVAL=${INTERVAL:-15}
SELF_FENCE_AFTER=${SELF_FENCE_AFTER:-90}
CONFIRM_AFTER=${CONFIRM_AFTER:-120}
STATE_DIR=${STATE_DIR:-/var/lib/mizan}
FENCED="$STATE_DIR/fenced"
API=https://api.cloudflare.com/client/v4

log() { echo "$(date -Is) $*" >&2; }
running() { [ "$(docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null)" = true ]; }

app_container() {
  local slot
  slot=$(cat "$SLOT_FILE" 2>/dev/null || true)
  case "$slot" in a|b) echo "mizan-api-$slot-1" ;; *) echo "${APP:-mizan-api-1}" ;; esac
}

# A release starts the idle slot and moves traffic between them, so the guard must not start
# anything of its own while one is running: that race is what logged "marked for removal" and
# tried to start a container compose was in the middle of replacing. deploy.sh holds this lock
# for the whole release; flock -n fails while it does.
release_running() { [ -f "$DEPLOY_LOCK" ] && ! flock -n "$DEPLOY_LOCK" true 2>/dev/null; }

# "latitude" / "none" / "unknown"
flag() {
  local out code
  out=$(curl -sS -m 15 -w '\n%{http_code}' -H "Authorization: Bearer $CF_TOKEN" \
    "$API/accounts/$CF_ACCOUNT/storage/kv/namespaces/$CF_KV_NAMESPACE/values/primary" 2>/dev/null) || { echo unknown; return; }
  code=${out##*$'\n'}
  case "$code" in
    200) grep -q '"primary":"latitude"' <<<"${out%$'\n'*}" && echo latitude || echo none ;;
    404) echo none ;;
    *) echo unknown ;;
  esac
}

latitude_streaming() {
  [ "$(docker exec "$PRIMARY" psql -U mizan -d mizan -tAX -c \
    "SELECT count(*) FROM pg_stat_replication WHERE application_name='latitude_standby' AND state='streaming'" 2>/dev/null)" = 1 ]
}

fence_for_good() {
  local c
  [ -f "$FENCED" ] || { mkdir -p "$STATE_DIR"; echo "$(date -Is) $1" > "$FENCED"; log "FENCED: $1"; }
  running "$TUNNEL" && docker stop "$TUNNEL" >/dev/null && log "tunnel stopped"
  # Whichever API container is up: the live slot, the idle one (a release may have left it
  # running), and the single-slot name on a host that has not been cut over.
  for c in "$(app_container)" mizan-api-a-1 mizan-api-b-1 mizan-api-1; do
    running "$c" && docker stop "$c" >/dev/null && log "API stopped ($c)"
  done
}

if [ "${1:-}" = --status ]; then
  echo "flag: $(flag); latitude streaming: $(latitude_streaming && echo yes || echo no); tunnel running: $(running "$TUNNEL" && echo yes || echo no); api $(app_container) running: $(running "$(app_container)" && echo yes || echo no); release running: $(release_running && echo yes || echo no); fenced: $([ -f "$FENCED" ] && cat "$FENCED" || echo no)"
  exit 0
fi

LOST_SINCE=; CONFIRM_SINCE=; NEED_CONFIRM=1   # a fresh start (boot) proves nothing yet
START_FAILED=   # the slot we could not start, so the log says it once and not every 15 s
log "guard started"
while true; do
  f=$(flag)
  if [ "$f" = latitude ]; then
    fence_for_good "Cloudflare flag: latitude is the primary"
  elif [ -f "$FENCED" ]; then
    fence_for_good "still fenced (runbook: deploy/failover/README.md)"
  elif [ "$f" = unknown ]; then
    CONFIRM_SINCE=
    [ -n "$LOST_SINCE" ] || { LOST_SINCE=$(date +%s); log "Cloudflare unreachable"; }
    if [ $(( $(date +%s) - LOST_SINCE )) -ge "$SELF_FENCE_AFTER" ] && running "$TUNNEL"; then
      docker stop "$TUNNEL" >/dev/null && log "self-fence: Cloudflare unreachable for ${SELF_FENCE_AFTER}s, tunnel stopped"
    fi
    [ $(( $(date +%s) - LOST_SINCE )) -ge "$SELF_FENCE_AFTER" ] && NEED_CONFIRM=1
  else  # none: Cloudflare answers and latitude hasn't claimed the primary
    [ -n "$LOST_SINCE" ] && log "Cloudflare reachable again"
    LOST_SINCE=
    if [ "$NEED_CONFIRM" = 1 ]; then
      if latitude_streaming; then
        NEED_CONFIRM=0; log "latitude's standby streams from homie: homie is the primary"
      else
        [ -n "$CONFIRM_SINCE" ] || { CONFIRM_SINCE=$(date +%s); log "waiting ${CONFIRM_AFTER}s for the flag to settle"; }
        if [ $(( $(date +%s) - CONFIRM_SINCE )) -ge "$CONFIRM_AFTER" ]; then
          NEED_CONFIRM=0; log "no primary flag after ${CONFIRM_AFTER}s: homie is the primary"
        fi
      fi
    fi
    if [ "$NEED_CONFIRM" = 0 ]; then
      CONFIRM_SINCE=
      if release_running; then
        log "a release is moving the slots: leaving the API alone"
      else
        app=$(app_container)
        if running "$app"; then
          START_FAILED=
        elif docker start "$app" >/dev/null 2>&1; then
          START_FAILED=
          log "API started ($app)"
        elif [ "$START_FAILED" != "$app" ]; then
          # With slots this means the container the slot file names is gone. Never fall back to
          # starting a legacy container: the guard says so once and leaves the decision to a
          # release, which is the thing that knows which slot exists.
          START_FAILED=$app
          log "cannot start $app: it does not exist. Check $SLOT_FILE; a release moves the slot."
        fi
      fi
      running "$TUNNEL" || { { docker start "$TUNNEL" >/dev/null 2>&1 ||
        (cd "$ROOT" && docker compose --profile tunnel up -d tunnel >/dev/null 2>&1); } && log "tunnel started"; }
    fi
  fi
  sleep "$INTERVAL"
done
