# Google Play Service Unit Tests

This folder contains unit tests for core logic in:
- `app/services/google_play_service/play_scrapper_service.py`
- `app/services/google_play_service/checkpoint_service.py`

## Scope

The suite covers:
- continuation token serialization/deserialization,
- sort validation behavior,
- scan-term state behavior,
- app discovery queue generation,
- per-app review pagination,
- bounded concurrency validation,
- dedupe and checkpoint update logic,
- orchestrator behavior for `run_scrape`,
- typed response model output for `get_checkpoint`.

## Test Philosophy

- Tests isolate business logic and mock network/filesystem boundaries.
- No real Google Play requests are required for unit tests.
- Core service functions (including private helpers) are tested directly.
- Each test has a descriptive docstring explaining intent.

## Run

From `backend/`:

```bash
.venv/bin/python -m pytest tests/google_play_services -q
```
