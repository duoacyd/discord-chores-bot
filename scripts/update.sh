#!/bin/bash
# Runs on the server from cron. Pulls the newest image from ghcr.io (CI publishes it after the
# tests pass), swaps it in, waits for the healthcheck and rolls back to the running image if the
# new one does not come up healthy. Only makes outgoing connections; nothing needs to reach in.
#
# It never runs `git pull`: code from the repo reaches the server only inside the image, so a push
# can't run anything on the host. Update this checkout by hand after reading the diff.
#
# crontab -e:
#   */5 * * * * /home/sysadmin/services/discord-chores-bot/scripts/update.sh >> /home/sysadmin/services/discord-chores-bot/update.log 2>&1
#
# Usage: scripts/update.sh [--force]   (--force deploys even right before a scheduled post)
set -euo pipefail

# cron's PATH is minimal
PATH="/usr/local/bin:/usr/bin:/bin:/snap/bin:$PATH"
IMAGE="ghcr.io/duoacyd/discord-chores-bot:main"
CONTAINER="discord-chores-bot"
HEALTH_TIMEOUT_SECONDS="${HEALTH_TIMEOUT_SECONDS:-180}"

FORCE=false
for arg in "$@"; do
    case $arg in
        --force) FORCE=true ;;
        *) echo "unknown argument: $arg"; exit 2 ;;
    esac
done

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FAILED_IMAGE_FILE="$APP_DIR/.failed-image"
cd "$APP_DIR"

exec 9>/tmp/discord-chores-bot-deploy.lock
flock -n 9 || exit 0

log() { echo "$(date -Is) $*"; }

# quiet when there is nothing to do, so the log only records real events
if ! output=$(docker compose pull --quiet bot 2>&1); then
    log "pull failed:"
    echo "$output"
    exit 1
fi
new_image=$(docker image inspect --format '{{.Id}}' "$IMAGE")
running_image=$(docker inspect --format '{{.Image}}' "$CONTAINER" 2>/dev/null || true)
[[ "$new_image" == "$running_image" ]] && exit 0
# an image that already failed and was rolled back is not retried every 5 minutes
[[ -f "$FAILED_IMAGE_FILE" && "$(cat "$FAILED_IMAGE_FILE")" == "$new_image" ]] && exit 0

if [[ "$FORCE" != true ]] && ! reason=$(python3 scripts/posting_window.py); then
    log "postponed: $reason"
    exit 0
fi

revision=$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$new_image")
log "deploying ${revision:0:7} (image ${new_image#sha256:})"
docker compose up -d --no-build bot

container_is_healthy() {
    local status
    status=$(docker inspect --format '{{if .State.Running}}{{if .State.Health}}{{.State.Health.Status}}{{else}}running{{end}}{{else}}stopped{{end}}' "$CONTAINER" 2>/dev/null || echo missing)
    [[ "$status" == "healthy" ]]
}

all_cogs_loaded() {
    local logs
    logs=$(docker logs "$CONTAINER" 2>&1)
    grep -q "Loaded chores cog" <<<"$logs" \
        && grep -q "Loaded admin cog" <<<"$logs" \
        && grep -q "Loaded help cog" <<<"$logs" \
        && ! grep -q "Failed to load" <<<"$logs"
}

roll_back() {
    echo "new version failed, last logs:"
    docker logs "$CONTAINER" --tail 40 2>&1 || true
    echo "$new_image" > "$FAILED_IMAGE_FILE"
    if [[ -z "$running_image" ]]; then
        echo "no previous image to roll back to"
        return
    fi
    echo "rolling back to previous image ${running_image#sha256:}"
    docker tag "$running_image" "$IMAGE"
    docker compose up -d --no-build --force-recreate bot
}

deadline=$((SECONDS + HEALTH_TIMEOUT_SECONDS))
until container_is_healthy; do
    if (( SECONDS >= deadline )); then
        log "container did not become healthy within ${HEALTH_TIMEOUT_SECONDS}s"
        roll_back
        exit 1
    fi
    sleep 3
done

if ! all_cogs_loaded; then
    log "container is healthy but not every cog loaded"
    roll_back
    exit 1
fi

rm -f "$FAILED_IMAGE_FILE"
# only the image this bot just stopped using, never anything belonging to other projects
if [[ -n "$running_image" ]]; then
    docker image rm "$running_image" >/dev/null 2>&1 || true
fi
log "deployed ${revision:0:7}"
