#!/bin/bash
# Runs on the server from cron. Deploys origin/main when it has new commits and GitHub CI
# passed for that exact commit. Only makes outgoing connections, nothing needs to reach in.
#
# crontab -e:
#   */5 * * * * /home/sysadmin/services/discord-chores-bot/scripts/auto-deploy.sh >> /home/sysadmin/services/discord-chores-bot/auto-deploy.log 2>&1
set -euo pipefail

# cron's PATH is minimal
PATH="/usr/local/bin:/usr/bin:/bin:/snap/bin:$PATH"
REPOSITORY="duoacyd/discord-chores-bot"
BRANCH="main"
EXIT_TOO_CLOSE_TO_POST=75

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"

# a slow build must not overlap with the next cron tick
exec 9>/tmp/discord-chores-bot-deploy.lock
flock -n 9 || exit 0

log() { echo "$(date -Is) $*"; }

# quiet when there is nothing to do, so the log only records real events
git fetch --quiet origin "$BRANCH"
local_commit=$(git rev-parse HEAD)
remote_commit=$(git rev-parse "origin/$BRANCH")
[[ "$local_commit" == "$remote_commit" ]] && exit 0

if [[ "$(git rev-parse --abbrev-ref HEAD)" != "$BRANCH" ]]; then
    log "checkout is not on $BRANCH, not deploying"
    exit 1
fi
if ! git merge-base --is-ancestor "$local_commit" "$remote_commit"; then
    log "local commits are not in origin/$BRANCH, refusing to deploy over them"
    exit 1
fi

ci_state=$(curl -fsS --max-time 20 \
    "https://api.github.com/repos/$REPOSITORY/commits/$remote_commit/check-runs" 2>/dev/null \
    | python3 -c '
import json, sys
runs = json.load(sys.stdin)["check_runs"]
if not runs:
    print("pending")
elif any(run["status"] != "completed" for run in runs):
    print("pending")
elif all(run["conclusion"] in ("success", "skipped", "neutral") for run in runs):
    print("success")
else:
    print("failure")
' || echo "unknown")

case "$ci_state" in
    success) ;;
    pending|unknown) exit 0 ;;
    *) log "CI failed for ${remote_commit:0:7}, not deploying"; exit 1 ;;
esac

# commits that cannot change the running bot only move the checkout forward, no restart
changed_files=$(git diff --name-only "$local_commit" "$remote_commit")
if ! grep -qvE '^(\.github/|README\.md$|tests/|ruff\.toml$|\.dockerignore$)' <<<"$changed_files"; then
    git merge --ff-only --quiet "$remote_commit"
    log "fast-forwarded to ${remote_commit:0:7}, only ci, docs or tests changed"
    exit 0
fi

log "deploying ${remote_commit:0:7} (was ${local_commit:0:7})"
status=0
"$APP_DIR/scripts/deploy.sh" || status=$?
if [[ $status -eq $EXIT_TOO_CLOSE_TO_POST ]]; then
    log "postponed, too close to a scheduled message"
    exit 0
fi
if [[ $status -ne 0 ]]; then
    log "deploy failed (exit $status)"
    exit "$status"
fi
log "deployed ${remote_commit:0:7}"
