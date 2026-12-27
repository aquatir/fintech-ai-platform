#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Keep the same Compose project/volumes regardless of the caller's directory.
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-fintech-ai-platform}"

EMBEDDING_MODEL="${OLLAMA_EMBEDDING_MODEL:-nomic-embed-text}"
CHAT_MODEL="${OLLAMA_CHAT_MODEL:-qwen3:1.7b}"

echo "Starting Ollama..."
docker compose up -d ollama

echo "Waiting for Ollama to become healthy..."
healthy=""
for _ in $(seq 1 60); do
  status="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' fintech-ollama 2>/dev/null || true)"
  if [ "$status" = "healthy" ]; then
    healthy="yes"
    break
  fi
  sleep 2
done
if [ -z "$healthy" ]; then
  echo "Ollama did not become healthy." >&2
  docker compose logs --tail=50 ollama >&2 || true
  exit 1
fi

echo "Pulling embedding model '$EMBEDDING_MODEL'..."
docker exec -i fintech-ollama ollama pull "$EMBEDDING_MODEL"

echo "Pulling chat model '$CHAT_MODEL'..."
docker exec -i fintech-ollama ollama pull "$CHAT_MODEL"

echo "Available models:"
docker exec -i fintech-ollama ollama list
