#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://localhost:${OLLAMA_PORT:-11434}}"
EMBEDDING_MODEL="${OLLAMA_EMBEDDING_MODEL:-nomic-embed-text}"
CHAT_MODEL="${OLLAMA_CHAT_MODEL:-qwen3:0.6b}"

if ! command -v ollama >/dev/null 2>&1; then
  echo "The 'ollama' CLI was not found on PATH." >&2
  echo "Install Ollama from https://ollama.com/download and run 'ollama serve' (or open the Ollama app)." >&2
  exit 1
fi

echo "Waiting for host Ollama at $OLLAMA_BASE_URL..."
reachable=""
for _ in $(seq 1 60); do
  if curl -fsS --max-time 3 "$OLLAMA_BASE_URL/api/tags" >/dev/null 2>&1; then
    reachable="yes"
    break
  fi
  sleep 1
done
if [ -z "$reachable" ]; then
  echo "Ollama is not reachable at $OLLAMA_BASE_URL." >&2
  echo "Start Ollama on this machine (open the Ollama app or run 'ollama serve'), then retry." >&2
  exit 1
fi

export OLLAMA_HOST="$OLLAMA_BASE_URL"

available_models() {
  curl -fsS --max-time 5 "$OLLAMA_BASE_URL/api/tags" | python3 -c '
import json
import sys

for model in json.load(sys.stdin).get("models", []):
    print(model.get("name", ""))
'
}

ensure_model() {
  local model="$1"
  local available
  available="$(available_models)"
  if printf '%s\n' "$available" | grep -qxF "$model" || \
     printf '%s\n' "$available" | grep -qxF "${model}:latest"; then
    echo "Model '$model' is already available in Ollama."
    return 0
  fi
  echo "Pulling model '$model' into host Ollama..."
  ollama pull "$model"
}

ensure_model "$EMBEDDING_MODEL"
ensure_model "$CHAT_MODEL"

echo "Available models:"
ollama list
