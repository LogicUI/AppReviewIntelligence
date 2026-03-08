#!/usr/bin/env bash
set -euo pipefail

DUMP_PATH="${1:-supabase_backup/supabase_backup.dump}"
TARGET_DB="${2:-}"
DUMP_NAME="$(basename "$DUMP_PATH")"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml}"
RESTORE_IMAGE="${RESTORE_IMAGE:-postgres:17}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ ! -f "$REPO_ROOT/$DUMP_PATH" ]]; then
  echo "Backup not found: $DUMP_PATH"
  exit 1
fi

if [[ "$(dirname "$DUMP_PATH")" != "supabase_backup" ]]; then
  echo "For this setup, place the dump inside ./supabase_backup/ and retry."
  exit 1
fi

if [[ -f "$REPO_ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$REPO_ROOT/.env"
  set +a
fi

: "${POSTGRES_USER:?POSTGRES_USER is required in .env}"
: "${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is required in .env}"
: "${POSTGRES_DB:?POSTGRES_DB is required in .env}"
RESTORE_USER="${RESTORE_USER:-$POSTGRES_USER}"
RESTORE_PASSWORD="${RESTORE_PASSWORD:-$POSTGRES_PASSWORD}"

if [[ -z "$TARGET_DB" ]]; then
  TARGET_DB="$POSTGRES_DB"
fi

echo "Starting postgres service..."
docker compose -f "$COMPOSE_FILE" up -d postgres

echo "Waiting for postgres to become ready..."
until docker compose -f "$COMPOSE_FILE" exec -T postgres sh -lc 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null 2>&1'; do
  sleep 2
done

echo "Ensuring target database '${TARGET_DB}' exists..."
docker compose -f "$COMPOSE_FILE" exec -T -e TARGET_DB="$TARGET_DB" postgres sh -lc '
set -e
if ! psql -U "$POSTGRES_USER" -d postgres -Atqc "SELECT 1 FROM pg_database WHERE datname = '\''$TARGET_DB'\''" | grep -q 1; then
  psql -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE \"$TARGET_DB\""
fi
'

POSTGRES_CID="$(docker compose -f "$COMPOSE_FILE" ps -q postgres)"
if [[ -z "$POSTGRES_CID" ]]; then
  echo "Could not find running postgres container."
  exit 1
fi

NETWORK_NAME="$(docker inspect "$POSTGRES_CID" --format '{{range $k, $_ := .NetworkSettings.Networks}}{{println $k}}{{end}}' | head -n1 | tr -d '[:space:]')"
if [[ -z "$NETWORK_NAME" ]]; then
  echo "Could not determine postgres network."
  exit 1
fi

echo "Restoring ${DUMP_NAME} into '${TARGET_DB}'..."
if docker run --rm -v "$REPO_ROOT/supabase_backup:/backups:ro" "$RESTORE_IMAGE" pg_restore -l "/backups/$DUMP_NAME" >/dev/null 2>&1; then
  RESTORE_LOG="$(mktemp)"
  set +e
  docker run --rm \
    --network "$NETWORK_NAME" \
    -v "$REPO_ROOT/supabase_backup:/backups:ro" \
    -e PGPASSWORD="$RESTORE_PASSWORD" \
    "$RESTORE_IMAGE" \
    pg_restore --no-owner --no-privileges \
      -h postgres \
      -U "$RESTORE_USER" \
      -d "$TARGET_DB" \
      "/backups/$DUMP_NAME" \
    2>"$RESTORE_LOG"
  RESTORE_RC=$?
  set -e
  if [[ "$RESTORE_RC" -ne 0 ]]; then
    # PG17 dump into PG15 may emit only this harmless GUC warning.
    FILTERED_LOG="$(grep -Ev \
      '^(pg_restore: error: could not execute query: ERROR:  unrecognized configuration parameter "transaction_timeout"|Command was: SET transaction_timeout = 0;|pg_restore: warning: errors ignored on restore: 1)$' \
      "$RESTORE_LOG" || true)"
    if [[ -n "$FILTERED_LOG" ]]; then
      cat "$RESTORE_LOG"
      rm -f "$RESTORE_LOG"
      exit "$RESTORE_RC"
    fi
    echo "Ignoring pg_restore warning: unsupported transaction_timeout on target server."
  fi
  rm -f "$RESTORE_LOG"
else
  docker compose -f "$COMPOSE_FILE" exec -T -e DUMP_NAME="$DUMP_NAME" -e TARGET_DB="$TARGET_DB" postgres sh -lc '
set -e
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$TARGET_DB" < "/backups/$DUMP_NAME"
'
fi

echo "Postgres restore completed."
