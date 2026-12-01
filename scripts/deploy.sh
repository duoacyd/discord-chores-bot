#!/bin/bash
# Builds the new image while the old container keeps running, swaps it in, waits for the
# healthcheck and rolls back to the previous image if the new one does not come up healthy.
# Usage: scripts/deploy.sh [--no-cache] [--no-pull] [--force]
#   --no-pull  deploy the current checkout without git pull
#   --force    deploy even right before a scheduled post or reminder
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER="discord-chores-bot"
IMAGE="discord-chores-bot:latest"
HEALTH_TIMEOUT_SECONDS="${HEALTH_TIMEOUT_SECONDS:-180}"
EXIT_TOO_CLOSE_TO_POST=75

NO_CACHE=""
PULL=true
FORCE=false
for arg in "$@"; do
    case $arg in
        --no-cache) NO_CACHE="--no-cache" ;;
        --no-pull) PULL=false ;;
        --force) FORCE=true ;;
        *) echo "unknown argument: $arg"; exit 2 ;;
    esac
done

cd "$APP_DIR"

if [[ "$FORCE" != true ]] && ! python3 scripts/posting_window.py; then
    echo "deploy postponed, a restart now would skip a scheduled message (use --force to override)"
    exit "$EXIT_TOO_CLOSE_TO_POST"
fi

previous_image=$(docker image inspect --format '{{.Id}}' "$IMAGE" 2>/dev/null || true)

if [[ "$PULL" == true ]]; then
    echo "pulling latest code"
    git pull --ff-only
fi
echo "deploying commit $(git rev-parse --short HEAD)"

# the old container keeps serving discord while this runs
echo "building image"
DOCKER_BUILDKIT=1 docker compose build $NO_CACHE

echo "swapping container"
docker compose up -d --no-build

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
    if [[ -z "$previous_image" ]]; then
        echo "no previous image to roll back to"
        return
    fi
    echo "rolling back to previous image ${previous_image#sha256:}"
    docker tag "$previous_image" "$IMAGE"
    docker compose up -d --no-build --force-recreate
}

deadline=$((SECONDS + HEALTH_TIMEOUT_SECONDS))
until container_is_healthy; do
    if (( SECONDS >= deadline )); then
        echo "container did not become healthy within ${HEALTH_TIMEOUT_SECONDS}s"
        roll_back
        exit 1
    fi
    sleep 3
done

if ! all_cogs_loaded; then
    echo "container is healthy but not every cog loaded"
    roll_back
    exit 1
fi

echo "deploy ok, removing dangling images"
docker image prune -f >/dev/null
docker ps --filter "name=$CONTAINER" --format 'running: {{.Names}} ({{.Status}})'
