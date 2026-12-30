#!/usr/bin/env bash
# The tests' database on a throw-away runner: docker-compose.yml's limits (one processor, 512 MB) are for a
# developer's laptop, and what makes a database survive a power cut only costs time here.
set -euo pipefail
docker compose up -d --wait db
docker update --cpus "$(nproc)" $(docker compose ps -q) >/dev/null
docker update --memory 4g --memory-swap 4g "$(docker compose ps -q db)" >/dev/null
for setting in fsync synchronous_commit full_page_writes; do
  docker compose exec -T db psql -qU postgres -c "ALTER SYSTEM SET $setting = off"
done
docker compose exec -T db psql -qAtU postgres -c "SELECT pg_reload_conf()" >/dev/null
sleep 1
[ "$(docker compose exec -T db psql -qAtU postgres -c 'SHOW fsync' | tr -d '\r')" = off ]
