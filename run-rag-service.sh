#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Keep the same Compose project/volumes regardless of the caller's directory.
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-fintech-ai-platform}"

export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://localhost:${OLLAMA_PORT:-11434}}"

echo "Starting Postgres (pgvector) with docker compose..."
docker compose up -d --remove-orphans postgres

wait_for_healthy() {
  local service="$1"
  local timeout_seconds="${2:-180}"
  local elapsed=0
  local container_id status

  while true; do
    container_id="$(docker compose ps -q "$service" 2>/dev/null || true)"
    if [ -n "$container_id" ]; then
      status="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container_id" 2>/dev/null || echo starting)"
      if [ "$status" = "healthy" ]; then
        echo "Service '$service' is healthy."
        return 0
      fi
    fi

    if [ "$elapsed" -ge "$timeout_seconds" ]; then
      echo "Timed out waiting for service '$service' to become healthy." >&2
      docker compose logs --tail=50 "$service" >&2 || true
      exit 1
    fi

    sleep 2
    elapsed=$((elapsed + 2))
  done
}

wait_for_healthy postgres 60

"$SCRIPT_DIR/pull-ollama-models.sh"

echo "Starting rag-service..."
cd "$SCRIPT_DIR/rag-service"
exec mvn spring-boot:run
