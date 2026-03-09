# Backend Scraper

FastAPI service that scrapes Google Play reviews with checkpointing.
The API is versioned under `/v1`.

## Files

- `data/checkpoint.json`: seen apps, seen reviews, query cursor, and per-app review pagination state.
- `data/reviews.jsonl`: unique scraped reviews appended as JSON lines.

## Setup

```bash
cd backend
UV_CACHE_DIR=.uv-cache /Users/johnwee/.local/bin/uv venv .venv
UV_CACHE_DIR=.uv-cache /Users/johnwee/.local/bin/uv pip install --python .venv/bin/python fastapi uvicorn google-play-scraper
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
    "sort": "NEWEST"
  }'
```

## Checkpoint status

```bash
curl http://127.0.0.1:8000/v1/scrape-google-app-store/checkpoint
```
