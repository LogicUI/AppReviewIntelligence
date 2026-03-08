#!/bin/sh
set -eu

MARKER_FILE="/home/node/.n8n/.bootstrap/import.done"
IMPORT_FORCE="${N8N_IMPORT_FORCE:-0}"

mkdir -p "$(dirname "$MARKER_FILE")"

if [ "$IMPORT_FORCE" != "1" ] && [ -f "$MARKER_FILE" ]; then
  echo "n8n import already completed. Skipping."
  exit 0
fi

if [ -s /backups/workflows.json ]; then
  echo "Importing n8n workflows from /backups/workflows.json"
  n8n import:workflow --input=/backups/workflows.json
else
  echo "No workflows backup found at /backups/workflows.json"
fi

if [ -s /backups/credentials.json ]; then
  echo "Importing n8n credentials from /backups/credentials.json"
  if ! n8n import:credentials --input=/backups/credentials.json; then
    echo "Credential import failed. This usually means the export key differs from N8N_ENCRYPTION_KEY."
    echo "Workflows were still imported."
  fi
else
  echo "No credentials backup found at /backups/credentials.json"
fi

date -u +"%Y-%m-%dT%H:%M:%SZ" > "$MARKER_FILE"
echo "n8n bootstrap import done."
