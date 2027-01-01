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
# The guard also owns the API's *health*, not just its container. Docker's healthcheck is /healthz
# (liveness: the process answers), so a container that is up but cannot serve - an exhausted
# connection pool after the disk held up every query, 2026-12-30 - stays "running" and takes 503s
# from the edge until a person notices. So the guard polls readiness (/api/health, which needs the
# database, this release's migrations and the workspace role; deploy/server/README.md):
#   - a container younger than BOOT_GRACE is booting, not wedged (the API needs about 2.5 minutes to
#     bind its port on this box), and is left alone;
#   - HEALTH_FAILS checks in a row without a 200: restart the container once;
#   - a check missed while the whole machine waits for its disk or its memory (/proc/pressure, STARVED_AT) is not
#     one of those: a restart reads the whole API again from the same disk (2027-01-01: it added 99 s to an
#     outage of 200 s). It waits for the disk, and restarts only after STARVED_FAILS of them;
#   - still not ready a BOOT_GRACE after that restart: alarm (journald and the owner's mailbox, at
#     most once per ALERT_EVERY) and restart nothing more. A restart loop would take the site down
#     for good; past this point the decision is a person's.
#   - the API ready but the edge answering 502 or 504 for it (nginx still holds the address the
#     container had before a restart): reload nginx, and alarm when three reloads didn't help;
#   - a day on which checks were missed: one line about it to the owner's mailbox the morning after.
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

# The API's health (see the header). The defaults are for this box: 5 minutes covers a slow boot,
# three checks 45 s apart is long enough that a single slow probe is not an incident, and 10 s is
# the answer time a wedged API does not have.
BOOT_GRACE=${BOOT_GRACE:-300}
HEALTH_FAILS=${HEALTH_FAILS:-3}
# Starved: every task waited for the disk (or for memory) this many % of the last 10 s. homie's own day stays
# under 21, the storm of 2027-01-01 was 39 to 58. That storm lasted 12 minutes; 30 checks are about 13.
STARVED_AT=${STARVED_AT:-25}
STARVED_FAILS=${STARVED_FAILS:-30}
HEALTH_TIMEOUT=${HEALTH_TIMEOUT:-10}
PRESSURE_DIR=${PRESSURE_DIR:-/proc/pressure}
MEMINFO=${MEMINFO:-/proc/meminfo}
# The edge (nginx) and the loopback port it publishes for the API (deploy/server/compose.yaml).
EDGE=${EDGE:-mizan-edge-1}
EDGE_PORT=${EDGE_PORT:-18000}
# The alarm email reads the SMTP settings mizan-cron.sh already uses (mizan.env).
MAIL_ENV=${MAIL_ENV:-$ROOT/mizan.env}
ALERT_TO=${ALERT_TO:-ammar0xf@gmail.com}
ALERT_EVERY=${ALERT_EVERY:-21600}
RESTARTED="$STATE_DIR/health-restarted"   # "<container> <epoch>": the restart of the open incident
ALERTED="$STATE_DIR/health-alerted"       # when the alarm last went out
MISSED="$STATE_DIR/missed"                # missed-<day>: that day's missed checks and restarts, for the line of the morning after
DAY_LINE_HOUR=${DAY_LINE_HOUR:-8}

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

# The loopback port the serving slot publishes (deploy/server/compose.yaml); empty on a host that
# has not been cut over to slots, which publishes none.
api_port() {
  case "$(cat "$SLOT_FILE" 2>/dev/null || true)" in
    a) echo 18010 ;;
    b) echo 18011 ;;
    *) echo "" ;;
  esac
}

# How short of memory and disk the machine is now: the share of the last 10 s and 60 s in which every task
# waited (PSI, "full"), and what is free. It is written beside every missed check, so the log can say whether
# the API was stuck or only waiting for the disk; starved() decides by the same numbers.
pressure() {
  local what line out=
  for what in memory io; do
    line=$(grep '^full' "$PRESSURE_DIR/$what" 2>/dev/null) || continue
    out+="$what $(sed -E 's/^full avg10=([0-9.]+) avg60=([0-9.]+).*/\1%\/\2%/' <<<"$line"), "
  done
  echo "waiting in 10 s/60 s: ${out:-not known, }$(awk '/^MemAvailable/ {a=$2} /^SwapFree/ {s=$2} END {printf "%d MB free, %d MB of swap left", a/1024, s/1024}' "$MEMINFO" 2>/dev/null)"
}

starved() {  # 0 when the machine waits for its disk or its memory; a kernel that doesn't say is not starved
  local what now
  for what in memory io; do
    now=$(sed -nE 's/^full avg10=([0-9]+).*/\1/p' "$PRESSURE_DIR/$what" 2>/dev/null)
    [ "${now:-0}" -lt "$STARVED_AT" ] || return 0
  done
  return 1
}

api_answer() {  # the body of /api/health, short: what the alarm email quotes
  local port
  port=$(api_port)
  if [ -n "$port" ]; then
    curl -sS -m "$HEALTH_TIMEOUT" -H "Host: api.allmizan.live" "http://127.0.0.1:$port/api/health" 2>&1 | head -c 400
  else
    echo "(no slot port: asked from inside the container only)"
  fi
}

api_health() {  # 0 when the container that serves answers /api/health with 200
  local app=$1 port
  port=$(api_port)
  if [ -n "$port" ]; then
    curl -fsS -m "$HEALTH_TIMEOUT" -H "Host: api.allmizan.live" "http://127.0.0.1:$port/api/health" >/dev/null 2>&1 && return 0
    return 1
  fi
  # No slot port to knock on: ask from inside the container, at the address its own healthcheck uses.
  timeout "$HEALTH_TIMEOUT" docker exec "$app" python -c '
import urllib.request
request = urllib.request.Request("http://127.0.0.1:8000/api/health", headers={"Host": "api.allmizan.live"})
urllib.request.urlopen(request, timeout=5)' >/dev/null 2>&1
}

api_age() {  # seconds since the container started; fails when docker cannot say
  local started epoch
  started=$(docker inspect -f '{{.State.StartedAt}}' "$1" 2>/dev/null) || return 1
  [ -n "$started" ] || return 1
  epoch=$(date -d "${started%%.*}Z" +%s 2>/dev/null) || return 1
  echo $(( $(date +%s) - epoch ))
}

alarm() {  # journald, and the owner's mailbox at most once per ALERT_EVERY (mizan-cron.sh's rule)
  local why=$1 minutes
  log "ALARM: $why"
  minutes=$(( ALERT_EVERY / 60 )); [ "$minutes" -ge 1 ] || minutes=1
  if [ -f "$ALERTED" ] && [ -z "$(find "$ALERTED" -mmin +"$minutes" 2>/dev/null)" ]; then
    log "an alarm already went out within ${ALERT_EVERY}s: not emailing again"
    return 0
  fi
  mkdir -p "$STATE_DIR"; touch "$ALERTED"
  email "Mizan: the API is running but not ready" "$why

Last /api/health answer: $(api_answer)

The guard restarted the API once and it did not come back, so it stopped restarting it.
On homie: journalctl -u mizan-guard, docker logs <slot>, /srv/mizan/edge/active.conf.
This email is sent at most once per 6 hours; see deploy/failover/README.md." || log "alarm email could not be sent"
}

email() {  # email <subject> <text>, to ALERT_TO with the settings mizan-cron.sh uses
  MAIL_ENV="$MAIL_ENV" ALERT_TO="$ALERT_TO" SUBJECT="$1" TEXT="$2" python3 - <<'PY'
import os, smtplib, ssl
from email.message import EmailMessage
env = {}
for line in open(os.environ["MAIL_ENV"]):
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.rstrip("\n").split("=", 1)
        env[k] = v.strip().strip("\"'")
m = EmailMessage()
m["Subject"] = os.environ["SUBJECT"]
m["From"] = env["EMAIL_FROM"]; m["To"] = os.environ["ALERT_TO"]
m.set_content(os.environ["TEXT"])
port = int(env.get("EMAIL_SMTP_PORT", "587"))
if port == 465:
    s = smtplib.SMTP_SSL(env["EMAIL_SMTP_HOST"], port, timeout=20, context=ssl.create_default_context())
else:
    s = smtplib.SMTP(env["EMAIL_SMTP_HOST"], port, timeout=20); s.starttls(context=ssl.create_default_context())
s.login(env["EMAIL_SMTP_USER"], env["EMAIL_SMTP_PASSWORD"]); s.send_message(m); s.quit()
PY
}

remember() {  # remember waiting|stuck|restart: one line in today's file
  mkdir -p "$STATE_DIR"
  echo "$(date +%H:%M) $1 $(sed -nE 's/^full avg10=([0-9]+).*/\1/p' "$PRESSURE_DIR/io" 2>/dev/null)" >> "$MISSED-$(date +%F)"
}

# A day on which checks were missed is told once, in one line, the morning after. A quiet day says nothing.
tell_the_day() {
  local file day line
  [ "$(date +%-H)" -ge "$DAY_LINE_HOUR" ] || return 0
  for file in "$MISSED"-*; do
    day=${file##*missed-}
    [ -f "$file" ] && [ "$day" != "$(date +%F)" ] || continue
    line=$(awk -v day="$day" '
      $2 == "restart" { at = at (at ? ", " : "") $1; next }
      { n++; if (n == 1) from = $1; to = $1; if ($2 == "waiting") w++; if ($3 + 0 > io) io = $3 + 0 }
      END { printf "%s: the site missed %d checks of its health, %s to %s, %d of them while the machine waited for its disk (at worst %d%% of the time). ", day, n, from, to, w, io
            print at ? "The guard restarted the API at " at "." : "The guard restarted nothing." }' "$file")
    rm -f "$file"
    log "$line"
    email "Mizan: homie on $day" "$line" || log "the day's email could not be sent"
  done
}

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

# A restarted container can come back at another address, and nginx keeps the one it looked up when it
# last loaded: the API is ready and the public path answers 502 until nginx loads again (14:31 on
# 2026-12-30). Called only when the serving slot itself is ready, whoever restarted it.
edge_follows() {
  local code
  [ -n "$(api_port)" ] || return 0
  code=$(curl -s -o /dev/null -m "$HEALTH_TIMEOUT" -w '%{http_code}' -H "Host: api.allmizan.live" "http://127.0.0.1:$EDGE_PORT/api/version" 2>/dev/null)
  case "$code" in 502|504) ;; *) EDGE_FAILS_N=0; return 0 ;; esac
  EDGE_FAILS_N=$(( EDGE_FAILS_N + 1 ))
  if docker exec "$EDGE" nginx -t >/dev/null 2>&1 && docker exec "$EDGE" nginx -s reload >/dev/null 2>&1; then
    log "the API is ready but the edge answered $code: nginx reloaded"
  else
    log "the API is ready but the edge answered $code, and nginx could not be reloaded"
  fi
  [ "$EDGE_FAILS_N" -lt 3 ] || alarm "the API is ready but the edge ($EDGE) still answers $code after nginx was reloaded."
}

# One health check of the serving container. Called only when it is running and no release holds
# the lock; may restart it once per incident, then alarm (see the header).
watch_health() {
  local app=$1 age restarted_app restarted_at misses
  age=$(api_age "$app") || age=
  if [ -n "$age" ] && [ "$age" -lt "$BOOT_GRACE" ]; then
    HEALTH_FAILS_N=0; STARVED_N=0
    [ "$BOOTED" = "$app" ] || { BOOTED=$app; READY_SAID=; log "API ($app) started ${age}s ago: health is not judged for ${BOOT_GRACE}s"; }
    if api_health "$app"; then
      [ "$READY_SAID" = "$app" ] || { READY_SAID=$app; log "API ($app) answers, ${age}s after it started"; }
      edge_follows
    fi
    return 0
  fi
  if api_health "$app"; then
    BOOTED=
    HEALTH_FAILS_N=0; STARVED_N=0
    if [ -f "$RESTARTED" ]; then
      rm -f "$RESTARTED" "$ALERTED"
      log "API ($app) is ready again after the guard restarted it; $(pressure)"
    fi
    edge_follows
    return 0
  fi
  BOOTED=
  if starved; then
    STARVED_N=$(( STARVED_N + 1 )); remember waiting
    log "API ($app) is not ready while the machine waits for its disk: left alone ($STARVED_N of $STARVED_FAILS); $(pressure)"
  else
    HEALTH_FAILS_N=$(( HEALTH_FAILS_N + 1 )); remember stuck
    log "API ($app) is running but /api/health is not ready ($HEALTH_FAILS_N of $HEALTH_FAILS); $(pressure)"
  fi
  [ "$HEALTH_FAILS_N" -ge "$HEALTH_FAILS" ] || [ "$STARVED_N" -ge "$STARVED_FAILS" ] || return 0
  if [ ! -f "$RESTARTED" ]; then
    mkdir -p "$STATE_DIR"
    echo "$app $(date +%s)" > "$RESTARTED"
    misses=$(( HEALTH_FAILS_N + STARVED_N )); HEALTH_FAILS_N=0; STARVED_N=0
    if docker restart "$app" >/dev/null 2>&1; then
      log "restarted $app: running but not ready for $misses checks"; remember restart
    else
      log "could not restart $app"
    fi
    return 0
  fi
  read -r restarted_app restarted_at < "$RESTARTED" || return 0
  [ $(( $(date +%s) - restarted_at )) -ge "$BOOT_GRACE" ] || return 0
  alarm "API ($app) is running but /api/health has not answered 200 since the guard restarted it at $(date -d "@$restarted_at" -Is 2>/dev/null || echo "$restarted_at")."
}

if [ "${1:-}" = --status ]; then
  app=$(app_container)
  echo "flag: $(flag); latitude streaming: $(latitude_streaming && echo yes || echo no); tunnel running: $(running "$TUNNEL" && echo yes || echo no); api $app running: $(running "$app" && echo yes || echo no); api health: $(api_health "$app" && echo ready || echo 'not ready'); release running: $(release_running && echo yes || echo no); fenced: $([ -f "$FENCED" ] && cat "$FENCED" || echo no)"
  exit 0
fi

LOST_SINCE=; CONFIRM_SINCE=; NEED_CONFIRM=1   # a fresh start (boot) proves nothing yet
START_FAILED=   # the slot we could not start, so the log says it once and not every 15 s
HEALTH_FAILS_N=0   # failed health checks of the serving slot since it last answered
STARVED_N=0        # and those missed while the machine waited for its disk
EDGE_FAILS_N=0     # consecutive times the edge had no way to a ready API
BOOTED=            # the container whose boot window was already reported
READY_SAID=        # and whose first answer in it was
log "guard started"
while true; do
  tell_the_day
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
          watch_health "$app"
        elif docker start "$app" >/dev/null 2>&1; then
          START_FAILED=
          HEALTH_FAILS_N=0; STARVED_N=0; BOOTED=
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
        (cd "$ROOT" && docker compose --profile tunnel up -d --no-deps tunnel >/dev/null 2>&1); } && log "tunnel started"; }
    fi
  fi
  sleep "$INTERVAL"
done
