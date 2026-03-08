#!/usr/bin/env bash
set -euo pipefail

echo "Running n8n backup import with overwrite intent..."
docker compose run --rm -e N8N_IMPORT_FORCE=1 n8n-import

echo "n8n backup import completed."
