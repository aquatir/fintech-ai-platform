#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Keep the same Compose project/volumes regardless of the caller's directory.
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-fintech-ai-platform}"

export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://localhost:${OLLAMA_PORT:-11434}}"

echo "Starting Postgres (pgvector) and Ollama with docker compose..."
docker compose up -d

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

wait_for_completion() {
  local service="$1"
  local timeout_seconds="${2:-600}"
  local elapsed=0
  local container_id status exit_code

  while true; do
    container_id="$(docker compose ps -a -q "$service" 2>/dev/null || true)"
    if [ -n "$container_id" ]; then
      status="$(docker inspect -f '{{.State.Status}}' "$container_id" 2>/dev/null || echo unknown)"
      exit_code="$(docker inspect -f '{{.State.ExitCode}}' "$container_id" 2>/dev/null || echo 1)"
      if [ "$status" = "exited" ] && [ "$exit_code" = "0" ]; then
        echo "Service '$service' completed successfully."
        return 0
      fi
      if [ "$status" = "exited" ]; then
        echo "Service '$service' failed with exit code $exit_code." >&2
        docker compose logs --tail=50 "$service" >&2 || true
        exit 1
      fi
    fi

    if [ "$elapsed" -ge "$timeout_seconds" ]; then
      echo "Timed out waiting for service '$service' to complete." >&2
      docker compose logs --tail=50 "$service" >&2 || true
      exit 1
    fi

    sleep 2
    elapsed=$((elapsed + 2))
  done
}

wait_for_healthy postgres 60
wait_for_healthy ollama 120
wait_for_completion ollama-pull 600

if ! curl -fsS --max-time 3 "$OLLAMA_BASE_URL/api/tags" >/dev/null 2>&1; then
  echo "Ollama is not reachable at $OLLAMA_BASE_URL." >&2
  exit 1
fi
echo "Ollama is reachable at $OLLAMA_BASE_URL with nomic-embed-text available."

echo "Starting rag-service..."
cd "$SCRIPT_DIR/rag-service"
exec mvn spring-boot:run
