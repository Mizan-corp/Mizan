#!/bin/sh
# green-tree.sh <commit>: has a CI full already passed on exactly the files of this commit? A release is one pull
# request: its branch and the merge that brings it to master hold the same tree, and testing it twice proves nothing new.
# Read by the release guard (verify-release.sh) and by whoever waits to start a deploy.
#
# Exit 0: yes. The first line is `run <id> <commit> <branch>`, then its jobs: name, status, conclusion (tabs between).
# Exit 1: no, and why each run with these files wasn't taken is on stderr. Nothing here says a commit is bad: without
# an answer the commit's own checks are waited for, as ever.
#
# A run counts when all of this is so, as GitHub tells it:
#   - it is this repository's own, on a commit of its own (no fork, no pull request event);
#   - its commit's tree is this commit's, to the byte;
#   - its commit holds this commit's parent. Two rules (the migrations' history, the structure list) compare with the
#     master of the moment, so the run has to have been compared with the master this commit was added to;
#   - it has finished and is green, and each of its jobs is green or skipped.
set -eu

: "${GITHUB_REPOSITORY:?GITHUB_REPOSITORY is required}"
sha=${1:?green-tree.sh <commit>}
api="repos/$GITHUB_REPOSITORY"
tab=$(printf '\t')
runs=$(mktemp); jobs=$(mktemp)
trap 'rm -f "$runs" "$jobs"' EXIT
no() { echo "CI full $id ($branch) isn't taken: $1" >&2; }

row=$(gh api "$api/git/commits/$sha" --jq '[.tree.sha, (.parents[0].sha // "none")] | @tsv')
tree=${row%%"$tab"*}; parent=${row#*"$tab"}
[ ${#tree} = 40 ] && [ ${#parent} = 40 ] || { echo "the tree and the parent of $sha couldn't be read" >&2; exit 1; }

gh api "$api/actions/workflows/ci-full.yml/runs?per_page=100" --jq '.workflow_runs[] | [.id, .head_sha,
  (.head_commit.tree_id // "none"), .event, .status, (.conclusion // "none"), (.head_repository.full_name // "none"),
  (.head_branch // "none")] | @tsv' > "$runs"

while IFS=$tab read -r id head its_tree event status conclusion from branch; do
  [ "$its_tree" = "$tree" ] && [ "$head" != "$sha" ] || continue
  [ "$from" = "$GITHUB_REPOSITORY" ] || { no "it is from $from"; continue; }
  case $event in workflow_dispatch|push|schedule) ;; *) no "its event is $event"; continue;; esac
  [ "$status" = completed ] && [ "$conclusion" = success ] || { no "it is $status/$conclusion"; continue; }
  held=$(gh api "$api/compare/$parent...$head" --jq .status) || held=unknown
  case $held in ahead|identical) ;; *) no "its commit doesn't hold $parent, which this one was added to ($held)"; continue;; esac
  gh api --paginate "$api/actions/runs/$id/jobs?per_page=100" --jq '.jobs[] | [.name, .status, (.conclusion // "none")] | @tsv' > "$jobs" \
    || { no "its jobs couldn't be read"; continue; }
  [ -s "$jobs" ] || { no "it has no jobs"; continue; }
  bad=$(awk -F'\t' '$2 != "completed" || ($3 != "success" && $3 != "skipped") {printf "%s%s is %s/%s", s, $1, $2, $3; s = ", "}' "$jobs")
  [ -z "$bad" ] || { no "$bad"; continue; }
  printf 'run\t%s\t%s\t%s\n' "$id" "$head" "$branch"; cat "$jobs"
  exit 0
done < "$runs"
echo "no CI full has passed on the tree $tree but this commit's own, if it has one" >&2
exit 1
