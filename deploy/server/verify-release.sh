#!/bin/sh
# Release guard for "Deploy (homie)". Runs as its own job before the deploy job, so the
# SSH key is never even asked for on a commit that is not the current master head or that
# does not carry green CI. A stray dispatch - or an approval clicked out of habit - then
# costs nothing: the release is refused before the production environment is requested.
#
# The failure this exists for: deploy.sh migrates the database and the database is not
# rolled back, so shipping an older commit against a newer schema is a one-way step
# nobody notices until it is expensive. Images for older commits stay in GHCR, so an
# old SHA is deployable unless something refuses it.
#
# The commit's checks may still be running when another CI full has passed on exactly its
# files (green-tree.sh): that run's jobs then stand for the ones of the same name that have
# not finished or not started here. One that finished here and isn't green always refuses.
#
# Inputs (environment): GH_TOKEN, GITHUB_REPOSITORY, SHA, REQUIRED_CHECKS (one check
# name per line). Exit 0 means the release may proceed.
set -eu

: "${GH_TOKEN:?GH_TOKEN is required}"
: "${GITHUB_REPOSITORY:?GITHUB_REPOSITORY is required}"
: "${SHA:?SHA is required}"
: "${REQUIRED_CHECKS:?REQUIRED_CHECKS is required}"

# This workflow's own check-runs land on the same commit and are in flight while the
# guard runs, so they are never read as failing checks.
SELF='Image (api)
Image (web)
Release on homie
Refuse anything but green master'

head=$(gh api "repos/$GITHUB_REPOSITORY/commits/master" --jq .sha)
if [ "$head" != "$SHA" ]; then
  echo "refusing: $SHA is not the current master head ($head)" >&2
  exit 1
fi

checks=$(mktemp)
problems=$(mktemp)
proof=$(mktemp)
trap 'rm -f "$checks" "$problems" "$proof" "$proof.jobs"' EXIT

gh api --paginate "repos/$GITHUB_REPOSITORY/commits/$SHA/check-runs?per_page=100" \
  --jq '.check_runs[] | [.name, .status, (.conclusion // "")] | @tsv' > "$checks"

if sh "$(dirname "$0")/green-tree.sh" "$SHA" > "$proof"; then
  head -1 "$proof" | awk -F'\t' '{print "CI full " $2 " passed on the same files: commit " $3 ", " $4}'
  sed 1d "$proof" > "$proof.jobs"
  awk -F'\t' '
    NR == FNR { passed[$1] = $0; next }
    $2 != "completed" && ($1 in passed) { next }
    { here[$1] = 1; print }
    END { for (n in passed) if (!(n in here)) print passed[n] }
  ' "$proof.jobs" "$checks" > "$proof"
  cat "$proof" > "$checks"
fi

# Every required check must exist on this commit, completed and successful.
#
# The same check is named two ways depending on who ran it: a pull request run gives the
# bare name ("Unit tests (backends · installer · sdk)"), while the master run wraps it in
# the reusable workflow that produced it ("Fast tiers (frontend · backend · unit · manage)
# / Unit tests (backends · installer · sdk)"). So a required name matches a check-run whose
# name equals it or ends with " / " and it - never by pasting today's prefix, which would
# bind the guard to the current workflow layout and break the day it is renamed.
printf '%s\n' "$REQUIRED_CHECKS" | while IFS= read -r name; do
  [ -z "$name" ] && continue
  row=$(awk -F'\t' -v n="$name" '
    function endsWith(s, suffix) {
      return length(s) >= length(suffix) && substr(s, length(s) - length(suffix) + 1) == suffix
    }
    $1 == n { print; exit }
    endsWith($1, " / " n) { print; exit }
  ' "$checks")
  if [ -z "$row" ]; then
    echo "required check '$name' has not run on $SHA" >> "$problems"
    continue
  fi
  status=$(printf '%s' "$row" | cut -f2)
  conclusion=$(printf '%s' "$row" | cut -f3)
  if [ "$status" != "completed" ] || [ "$conclusion" != "success" ]; then
    echo "required check '$name' is $status/${conclusion:-none}" >> "$problems"
  fi
done

# Any other check-run that did not pass also refuses the release: a commit whose suite is
# red is not a release, whatever the required list happens to say today.
awk -F'\t' -v self="$SELF" '
  BEGIN { n = split(self, names, "\n"); for (i = 1; i <= n; i++) own[names[i]] = 1 }
  ($1 in own) { next }
  { if ($2 != "completed" || ($3 != "success" && $3 != "skipped" && $3 != "neutral"))
      print "check " $1 " is " $2 "/" ($3 == "" ? "none" : $3) }
' "$checks" >> "$problems"

if [ -s "$problems" ]; then
  sed 's/^/refusing: /' "$problems" >&2
  # The whole truth in one place: what the commit actually carries, so a name that has
  # changed shape is visible in the refusal instead of needing a second trip to the API.
  echo "checks on $SHA:" >&2
  cut -f1,2,3 "$checks" | sed 's/^/  /; s/\t/ = /g' >&2
  exit 1
fi

echo "release guard passed: $SHA is the master head with green checks"
