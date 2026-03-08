#!/bin/sh
set -eu

export OLLAMA_HOST="${OLLAMA_HOST:-http://ollama:11434}"
MODEL="${OLLAMA_EMBEDDING_MODEL:-embeddinggemma}"

echo "Waiting for Ollama at ${OLLAMA_HOST}..."
until ollama list >/dev/null 2>&1; do
  sleep 2
done

echo "Pulling model: ${MODEL}"
ollama pull "${MODEL}"

echo "Installed models:"
ollama list
