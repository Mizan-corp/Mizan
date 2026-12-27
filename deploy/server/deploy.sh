#!/bin/sh
# Release a commit on the self-hosted server without taking the site down.
#   deploy.sh <tag>   (images ghcr.io/mizan-corp/mizan-{api,web}:<tag>; pulled if not here,
#                      which needs `docker login ghcr.io`; or load them first with docker load)
# Run via the forced command mizan-deploy-run (deploy-server.yml, manual + approval); also by hand. See docs/deploy-homie.md.
#
# The site answers all the way through a release (deploy/server/compose.yaml):
#   1. the new API is migrated first; a failed migration stops here, the running code keeps
#      the schema it works with and the old slot keeps serving;
#   2. the idle slot comes up on the new tag on its own loopback port and /api/health has to
#      answer 200 (ready: database, migrations, workspace role) before any traffic moves;
#   3. the edge (what the public hosts resolve to) is pointed at the new slot with a
#      graceful nginx reload, and /api/version through the edge has to report the new commit;
#   4. only then is the old slot stopped.
# Anything that fails leaves the slot that was serving in place and exits non-zero: a failed
# release that keeps the shop up beats a successful one that took it down.
#
# MIZAN_HOME exists for the tests in system/core/backend/tests/test_deploy_zero_downtime.py,
# which run this script against stub docker/curl binaries in a temp directory.
set -eu
TAG="$1"
ROOT=${MIZAN_HOME:-/srv/mizan}
FENCED=${MIZAN_FENCED:-/var/lib/mizan/fenced}
API_PORT_A=18010 API_PORT_B=18011
WEB_PORT_A=18081 WEB_PORT_B=18082
EDGE_API=18000
# How long the edge gets to answer with the new tag before the release calls it a fault. A reload
# is graceful and the old workers keep serving until their connections drain, so one attempt
# cannot tell a race from a routing fault. The tests set the sleep to 0.
EDGE_VERIFY_TRIES=${EDGE_VERIFY_TRIES:-15}
EDGE_VERIFY_SLEEP=${EDGE_VERIFY_SLEEP:-2}
HOST_FILES_TIMEOUT=${HOST_FILES_TIMEOUT:-60}   # seconds the comparison of the host's files may take
cd "$ROOT"
if [ -f "$FENCED" ]; then
  # latitude took over the database (deploy/failover): this copy is stale; never migrate or serve it.
  echo "homie is fenced ($(cat "$FENCED")): not releasing. See deploy/failover/README.md." >&2
  exit 1
fi
if ! docker inspect mizan-edge-1 >/dev/null 2>&1; then
  echo "the edge container is missing: this host is still on the single-slot layout." >&2
  echo "Run /srv/mizan/cutover-to-slots.sh once (docs/deploy-homie.md), then release again." >&2
  exit 1
fi

# The guard starts the API when it is down (deploy/failover/mizan-guard.sh). While this
# release moves traffic between slots that would race compose - it is what produced the
# "marked for removal" errors. The lock is held for the whole run; the guard skips while it
# cannot take it.
exec 9>"$ROOT/deploy.lock"
if ! flock -n 9; then
  echo "another release holds $ROOT/deploy.lock" >&2
  exit 1
fi

for repo in mizan-api mizan-web; do
  docker image inspect "ghcr.io/mizan-corp/$repo:$TAG" >/dev/null 2>&1 || docker pull -q "ghcr.io/mizan-corp/$repo:$TAG"
done

# This host runs its own copies of this script, compose.yaml, the job scripts and the units, and no
# release installs them: say which ones differ from this release's. Warn only: refusing would block a
# rollback, whose copies are older than the host's, and a change to this script could never ship.
# Bounded, and without the release's lock, so a docker that hangs here costs a minute and no more.
echo "== host files against $TAG"
if [ -r "$ROOT/host-drift.sh" ]; then
  timeout -k 5 "$HOST_FILES_TIMEOUT" sh "$ROOT/host-drift.sh" "$TAG" 9>&- || echo "host files not fully compared: stopped or failed"
else
  echo "host files not compared: $ROOT/host-drift.sh is not installed"
fi

echo "== backup"
"$ROOT/backup.sh"

ACTIVE=$(cat "$ROOT/active-slot" 2>/dev/null || echo a)
case "$ACTIVE" in
  a) NEXT=b; API_PORT=$API_PORT_B; WEB_PORT=$WEB_PORT_B ;;
  b) NEXT=a; API_PORT=$API_PORT_A; WEB_PORT=$WEB_PORT_A ;;
  *) echo "bad $ROOT/active-slot: $ACTIVE" >&2; exit 1 ;;
esac
PREV=$(sed -n 's/^MIZAN_TAG=//p' .env 2>/dev/null || true)

# The candidate's tag travels in its own env file: compose interpolates MIZAN_TAG from the
# file it is given, so the idle slot comes up on the new commit while the active one keeps
# the old one running untouched.
if grep -q '^MIZAN_TAG=' .env 2>/dev/null; then
  sed "s/^MIZAN_TAG=.*/MIZAN_TAG=$TAG/" .env > .env.next
else
  { cat .env 2>/dev/null || true; echo "MIZAN_TAG=$TAG"; } > .env.next
fi

release_manage() {   # release_manage <args>: manage.py of this release against production, in its own container
  docker compose --env-file .env.next run --rm --no-deps -T \
    -e MIZAN_PROD_DATABASE_URL="postgresql://mizan:$(sed -n 's/^POSTGRES_PASSWORD=//p' mizan.env)@postgres:5432/mizan" \
    "api-$NEXT" python manage.py "$@"
}

echo "== migrate $TAG"
release_manage db migrate --production --yes --no-backup

# Section versions (ADR-021 D5): every stored section's chain to this release's types runs in
# memory and the result must pass the save checks, or the release stops here like a failed
# migration. Nothing is written yet: the slot still serving cannot read a newer section version
# and would drop those sections. The census lists the types, versions and variants in use.
echo "== check the site documents against $TAG"
release_manage site upgrade-documents --production --dry-run
release_manage site census --production

# An earlier attempt that was cut off - an SSH session closing takes this script with it, and
# abandon() never runs - can leave the idle slot running mid-boot. The next attempt would then
# "start" a container that is already up, wait for a health check it may have missed, and move
# the edge onto an API that is still importing. Every release begins from a slot that is either
# absent or the one it is about to create, never from whatever a dead run left behind.
echo "== clear the idle slot ($NEXT) if an earlier run left it running"
docker compose --env-file .env.next stop "api-$NEXT" "web-$NEXT" >/dev/null 2>&1 || true

echo "== start the idle slot ($NEXT) on $TAG"
docker compose --env-file .env.next up -d --no-deps "api-$NEXT" "web-$NEXT"

abandon() {   # the slot that was serving stays; the new one goes away
  echo "$1" >&2
  docker compose --env-file .env.next logs --tail=40 "api-$NEXT" >&2 2>/dev/null || true
  docker compose --env-file .env.next stop "api-$NEXT" "web-$NEXT" >/dev/null 2>&1 || true
  echo "Nothing moved: $ACTIVE is still serving ${PREV:-the previous release}." >&2
  exit 1
}

# The edge is the one part whose failure is invisible from outside: the job log shows the version
# check failing and nothing about why. Dump what it knows before abandoning, so the next failure
# is read from the job log instead of guessed at afterwards.
dump_edge() {   # dump_edge "<why>": print the edge's state, then abandon with the same message
  echo "== edge diagnostics" >&2
  docker compose --env-file .env.next ps edge >&2 2>&1 || true
  echo "-- docker logs mizan-edge-1 (the entrypoint's own lines; nginx logs its http errors to a file)" >&2
  docker logs --tail 120 mizan-edge-1 >&2 2>&1 || true
  echo "-- /var/log/nginx/edge-error.log inside the edge, notice level, which is where a reload and a" >&2
  echo "   refused upstream are written" >&2
  docker compose --env-file .env.next exec -T edge tail -n 200 /var/log/nginx/edge-error.log >&2 2>&1 || true
  echo "-- edge/active.conf as the edge last loaded it" >&2
  cat edge/active.conf >&2 2>&1 || true
  abandon "$1"
}

# 2. The new API has to be ready on its own port before any traffic moves. 60 x 5 s. /api/health
# answers 200 only once the database answers, has every migration of this release and the
# workspace role is usable; otherwise 503 with what is not ready (app/db/readiness.py).
tries=0
while :; do
  if curl -fsS -m 5 -H "Host: api.allmizan.live" "http://127.0.0.1:$API_PORT/api/health" >/dev/null 2>&1; then break; fi
  tries=$((tries + 1))
  [ "$tries" -lt 60 ] || abandon "The new API ($NEXT, $TAG) never answered /api/health with 200 on $API_PORT in 300 s. Last answer: $(curl -sS -m 5 -H "Host: api.allmizan.live" "http://127.0.0.1:$API_PORT/api/health" 2>&1 | head -c 400)"
  sleep 5
done
tries=0
while :; do
  if curl -fsS -m 5 -H "Host: allmizan.live" "http://127.0.0.1:$WEB_PORT/" >/dev/null 2>&1; then break; fi
  tries=$((tries + 1))
  [ "$tries" -lt 30 ] || abandon "The new web slot ($NEXT, $TAG) never answered on $WEB_PORT in 150 s."
  sleep 5
done

# 3. Move the edge. The file is rewritten in place: it is a single-file bind mount, so a new
# file would leave the container reading the old one and this would report a switch that
# never happened.
echo "== move the edge to $NEXT"
cp edge/active.conf edge/active.conf.before
{
  echo "# Written by deploy.sh on $(date -Is). Which slot serves; do not edit by hand."
  echo "upstream mizan_api { server api-$NEXT:8000; }"
  echo "upstream mizan_web { server web-$NEXT:8080; }"
} > edge/active.conf
if ! docker compose exec -T edge nginx -t; then   # let nginx say why, in the job log
  cat edge/active.conf.before > edge/active.conf
  abandon "The edge refused the new upstreams (nginx -t)."
fi
docker compose exec -T edge nginx -s reload

# 4. Prove it through the edge before the old slot is stopped. The version endpoint reads
# MIZAN_COMMIT, which is the image tag, so it cannot answer this by accident.
#
# Retried, because one attempt cannot tell a race from a fault: the reload is graceful, the old
# workers keep serving until their connections drain, and a single request can land on the worker
# that still holds the previous upstream. On 2026-12-10 that race failed a release at this step
# with the new slot already healthy. A real routing fault still fails, 30 s later.
echo "== proving $TAG through the edge"
tries=0
while :; do
  if curl -fsS -m 10 -H "Host: api.allmizan.live" "http://127.0.0.1:$EDGE_API/api/version" | grep -q "$TAG"; then break; fi
  tries=$((tries + 1))
  if [ "$tries" -ge "$EDGE_VERIFY_TRIES" ]; then
    cat edge/active.conf.before > edge/active.conf
    docker compose exec -T edge nginx -s reload >/dev/null 2>&1 || true
    dump_edge "The edge did not answer $TAG on /api/version in $((EDGE_VERIFY_TRIES * EDGE_VERIFY_SLEEP)) s; it is back on $ACTIVE."
  fi
  sleep "$EDGE_VERIFY_SLEEP"
done
tries=0
while :; do
  if curl -fsS -m 10 -H "Host: allmizan.live" "http://127.0.0.1:18080/" >/dev/null 2>&1; then break; fi
  tries=$((tries + 1))
  if [ "$tries" -ge "$EDGE_VERIFY_TRIES" ]; then
    cat edge/active.conf.before > edge/active.conf
    docker compose exec -T edge nginx -s reload >/dev/null 2>&1 || true
    dump_edge "The edge did not answer the website through $NEXT in $((EDGE_VERIFY_TRIES * EDGE_VERIFY_SLEEP)) s; it is back on $ACTIVE."
  fi
  sleep "$EDGE_VERIFY_SLEEP"
done

echo "== stop the previous slot ($ACTIVE)"
docker compose stop "api-$ACTIVE" "web-$ACTIVE" >/dev/null 2>&1 || true
echo "$NEXT" > active-slot
if grep -q '^MIZAN_TAG=' .env 2>/dev/null; then
  sed "s/^MIZAN_TAG=.*/MIZAN_TAG=$TAG/" .env > .env.tmp && mv .env.tmp .env
else
  echo "MIZAN_TAG=$TAG" >> .env
fi
if [ -n "$PREV" ]; then echo "$PREV" > prev-tag; fi

# Keep this release and the previous one; the API image is ~1 GB.
for repo in mizan-api mizan-web; do
  docker images "ghcr.io/mizan-corp/$repo" --format '{{.Tag}}' | grep -vxF -e "$TAG" -e "${PREV:-$TAG}" |
    while read -r old; do docker rmi "ghcr.io/mizan-corp/$repo:$old" >/dev/null || true; done
done
docker image prune -f >/dev/null

# The documents move to this release's section versions now that it serves; until they do it
# upgrades older sections in memory. A failure here leaves the site serving this release as it is,
# and the command is safe to run again.
echo "== upgrade the site documents to $TAG"
if ! release_manage site upgrade-documents --production; then
  echo "Deployed $TAG, but the site documents were not upgraded (above): pages are upgraded in memory meanwhile." >&2
  echo "Run it again with MIZAN_PROD_DATABASE_URL set: docker compose run --rm --no-deps -T -e MIZAN_PROD_DATABASE_URL api-$NEXT python manage.py site upgrade-documents --production" >&2
  exit 1
fi

echo "Deployed $TAG (rollback: deploy.sh ${PREV:-none})"
