#!/usr/bin/env bash
set -euo pipefail

MODEL="${1:-embeddinggemma}"

echo "Starting Ollama service..."
docker compose up -d ollama

echo "Pulling model via bootstrap service: ${MODEL}"
docker compose run --rm -e OLLAMA_EMBEDDING_MODEL="$MODEL" ollama-init

echo "Verifying installed models..."
docker compose exec ollama ollama list
