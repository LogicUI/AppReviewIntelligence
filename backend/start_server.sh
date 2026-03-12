#!/bin/bash
export GOOGLE_PLAY_POSTGRES_DSN="postgresql://postgres:postgres@localhost:54322/appintelligence"
export PRODUCT_HUNT_POSTGRES_DSN="postgresql://postgres:postgres@localhost:54322/appintelligence"
export PRODUCT_HUNT_STATE_BACKEND="postgres"
cd "$(dirname "$0")"
poetry run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
