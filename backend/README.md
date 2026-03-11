# Backend Scraper

FastAPI service that scrapes Google Play reviews with resumable checkpointing.
The API is versioned under `/v1`.

Default storage mode is Postgres (Supabase-compatible):
- checkpoint state -> `public.google_play_scrape_checkpoints`
- raw review sink -> `public.google_play_reviews_raw`

Fallback file mode is still supported through `GOOGLE_PLAY_STATE_BACKEND=file`.

## Setup

```bash
cd backend
UV_CACHE_DIR=.uv-cache /Users/johnwee/.local/bin/uv venv .venv
UV_CACHE_DIR=.uv-cache /Users/johnwee/.local/bin/uv pip install --python .venv/bin/python fastapi uvicorn google-play-scraper apscheduler sqlalchemy "psycopg[binary]"
```

## Required env (Postgres mode)

```bash
GOOGLE_PLAY_STATE_BACKEND=postgres
GOOGLE_PLAY_POSTGRES_DSN=postgresql://postgres:postgres@localhost:54322/appintelligence
GOOGLE_PLAY_CHECKPOINT_KEY=default
```

## Optional scheduler env

```bash
GOOGLE_PLAY_SCHEDULER_ENABLED=false
GOOGLE_PLAY_SCHEDULER_INTERVAL_SECONDS=300
```

## Run API

```bash
cd backend
.venv/bin/python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Example scrape call

```bash
curl -X POST http://127.0.0.1:8000/v1/scrape-google-app-store \
  -H "Content-Type: application/json" \
  -d '{
    "country": "us",
    "lang": "en",
    "scan_terms_per_run": 3,
    "apps_per_term": 25,
    "review_batch_size": 100,
    "review_pages_per_app": 1,
    "max_concurrency": 5,
    "sort": "NEWEST",
    "target_reviews_count": 500,
    "max_run_cycles": 80
  }'
```

## Checkpoint status

```bash
curl http://127.0.0.1:8000/v1/scrape-google-app-store/checkpoint
```

## Reset checkpoint

```bash
curl -X POST http://127.0.0.1:8000/v1/scrape-google-app-store/checkpoint/reset
```

## Scheduler controls

```bash
curl http://127.0.0.1:8000/v1/scrape-google-app-store/scheduler

curl -X POST http://127.0.0.1:8000/v1/scrape-google-app-store/scheduler/start \
  -H "Content-Type: application/json" \
  -d '{
    "interval_seconds": 300,
    "scrape": {
      "country": "us",
      "lang": "en",
      "scan_terms_per_run": 3,
      "apps_per_term": 25,
      "review_batch_size": 100,
      "review_pages_per_app": 1,
      "max_concurrency": 5,
      "sort": "NEWEST"
    }
  }'

curl -X POST http://127.0.0.1:8000/v1/scrape-google-app-store/scheduler/stop
```
