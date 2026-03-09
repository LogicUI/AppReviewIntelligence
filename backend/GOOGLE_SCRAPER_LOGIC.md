# Google Scraper Logic Walkthrough

This document explains how the current Google Play scraper backend works, with line references for each file.

## 1) High-Level Flow

1. API receives `POST /v1/scrape-google-app-store`.
2. Request body is validated by `ScrapeGoogleAppStoreRequest`.
3. `run_scrape(...)` orchestrates:
   1. load checkpoint state,
   2. discover apps via seed queries,
   3. fetch reviews concurrently,
   4. deduplicate and persist,
   5. return typed response.
4. Next call resumes from checkpoint (query index + app review cursor state).

## 2) Entry Point

### File: `backend/app/main.py`

- `1`: module docstring.
- `3`: imports `FastAPI`.
- `5`: imports versioned Google Play router.
- `7`: constructs FastAPI app metadata.
- `8`: mounts router so `/v1/*` routes become active.

## 3) API Routes

### File: `backend/app/api/v1/google_play.py`

- `1`: module docstring.
- `3`: imports `APIRouter`.
- `5`: imports request schema.
- `6-9`: imports response schemas.
- `10`: imports service functions `get_checkpoint` and `run_scrape`.
- `11`: imports `utc_now_iso` helper.
- `13`: defines router with prefix `/v1`.
- `16-24`: `GET /v1/health` returns status + UTC time.
- `27-36`: `GET /v1/scrape-google-app-store/checkpoint` returns checkpoint response object.
- `39-52`: `POST /v1/scrape-google-app-store` accepts request schema and awaits `run_scrape`.

## 4) Config Constants

### File: `backend/app/config.py`

- `1`: module docstring.
- `3`: imports `Path`.
- `5`: computes backend base directory.
- `6`: data directory location.
- `7`: checkpoint JSON path.
- `8`: review output JSONL path.
- `10`: default seed query space (`a-z0-9`).

## 5) Dataclass Result Container

### File: `backend/app/dataClasses/google_play.py`

- `1-3`: module docstring + future annotations.
- `5-6`: imports dataclass and typing.
- `8`: imports google-play-scraper continuation token type.
- `11`: declares dataclass decorator.
- `12-23`: class docstring for what one app fetch task returns.
- `25-31`: fields:
  - `app_id`, `query`: source identity.
  - `pages_done`: pagination progress in this run.
  - `rows`: collected review rows.
  - `next_cursor`: resume token for next run.
  - `completed`: no further pages.
  - `errors`: non-fatal errors.

## 6) Request Schema

### File: `backend/app/schemas/google_play/request/scrape_google_app_store_request.py`

- `1`: module docstring.
- `3`: imports `BaseModel`, `Field`.
- `6`: defines request model class.
- `7-19`: explains each input attribute.
- `21`: `country` default `us`.
- `22`: `lang` default `en`.
- `23`: `queries_per_run` controls number of seed queries processed.
- `24`: `apps_per_query` controls discovery breadth per query.
- `25`: `review_batch_size` controls reviews per page call.
- `26`: `review_pages_per_app` controls page depth per app in one run.
- `27`: `max_concurrency` controls parallel app review fetch tasks.
- `28`: `sort` used by Google Play review endpoint.
- `29`: optional seed query override.

## 7) Response + Exception Schemas

### File: `backend/app/schemas/google_play/exception/scrape_google_app_store_exception.py`

- `6-19`: schema for non-fatal pipeline errors. It standardizes `stage/query/appId/error`.

### File: `backend/app/schemas/google_play/response/scrape_google_app_store_response.py`

- `8-27`: checkpoint response schema.
- `30-39`: file path response schema.
- `42-51`: run details response schema.
- `54-77`: top-level scrape response schema aggregating all pieces.

## 8) State Store (Why it exists)

### File: `backend/app/services/state_store.py`

#### Purpose
The state store is the persistence layer for incremental scraping. Without it, each call would re-scan from scratch and produce duplicates.

#### Line walkthrough

- `1-4`: module docstring explains resume behavior.
- `8-10`: imports JSON/time utilities.
- `12`: imports file paths + defaults.
- `15-23`: `utc_now_iso()` for consistent UTC timestamps.
- `25-51`: `ensure_data_files()` creates:
  - checkpoint file with initial fields,
  - output jsonl file.
- `39-48`: default checkpoint keys:
  - `seed_queries`: active discovery terms.
  - `query_index`: round-robin pointer into seed list.
  - `seen_app_ids`: global app dedupe set.
  - `seen_review_ids`: global review dedupe set.
  - `app_review_tokens`: continuation token per app.
  - `app_review_pages`: page count progressed per app.
  - `completed_apps`: apps with exhausted pagination.
  - `last_run_at`: last successful run time.
- `54-63`: `load_state()` ensures files then parses checkpoint JSON.
- `66-78`: `save_state()` writes atomically using temp file + replace.
- `81-92`: `append_reviews()` appends JSONL records efficiently.
- `95-113`: `build_checkpoint_summary()` builds small API-facing status payload.

## 9) Core Scrape Service

### File: `backend/app/services/google_play_service.py`

#### Imports and wiring

- `5-7`: async/json/typing utilities.
- `9`: `HTTPException` for request validation errors.
- `10-11`: google-play-scraper API and token type.
- `13`: config paths/default queries.
- `14`: result dataclass import.
- `15-22`: schema imports for typed response construction.
- `23`: state store helpers.

#### Token serialization helpers

- `26-48`: `token_to_json(...)` converts non-JSON token objects into dict form for checkpoint storage.
- `50-71`: `token_from_json(...)` reconstructs `_ContinuationToken` from checkpoint dict.

#### Seed query and sort helpers

- `74-90`: `_apply_seed_query_override(...)`
  - sanitizes incoming `seed_queries`.
  - resets `query_index` to `0` if query set changed.
  - falls back to `DEFAULT_QUERIES`.
- `93-113`: `_parse_sort_or_400(...)`
  - validates `sort` against `Sort` enum,
  - raises HTTP 400 on invalid value.

#### App discovery phase

- `115-177`: `_discover_apps(...)`
  - loops `queries_per_run` times.
  - uses `query_index` to pick the next seed query.
  - advances and wraps `query_index` with modulo.
  - performs Play Store `search(...)` via `asyncio.to_thread` (because library is sync).
  - collects app IDs.
  - updates `seen_app_ids` + `new_apps` count.
  - skips `completed_apps`.
  - attaches per-app cursor from checkpoint and queues fetch task tuples.
  - returns:
    - app task queue,
    - touched queries,
    - new app count,
    - discovery errors.

#### Review fetch for one app

- `180-237`: `fetch_reviews_for_app(...)`
  - loops `review_pages_per_app` times.
  - calls blocking `reviews(...)` in thread via `to_thread`.
  - accumulates rows and page count.
  - updates cursor each page.
  - stops early if cursor becomes `None` (app completed).
  - returns dataclass result.

#### Concurrent review fetch for all apps

- `240-270`: `_fetch_all_reviews(...)`
  - validates `max_concurrency >= 1`.
  - creates semaphore of that size.
  - wraps each task with semaphore guard.
  - runs all tasks through `asyncio.gather(...)`.

#### Applying fetch results and dedupe

- `272-333`: `_apply_fetch_results(...)`
  - iterates each `AppReviewFetchResult`.
  - increments processed count.
  - merges fetch errors.
  - updates `app_review_pages`.
  - updates/removes `app_review_tokens`.
  - marks app completed if no next cursor.
  - review dedupe:
    - skip if missing `reviewId` or already in `seen_review_ids`.
    - otherwise add to seen set and write JSONL line payload.
  - returns processed count, new review count, output lines, errors.

#### Finalizing persisted state

- `335-354`: `_finalize_state(...)`
  - writes sorted dedupe sets into checkpoint.
  - updates `last_run_at`.

#### Main orchestrator

- `356-424`: `run_scrape(...)`
  - loads checkpoint.
  - resolves seed query set.
  - validates/gets sort.
  - materializes `seen_app_ids`, `seen_review_ids`, `completed_apps` sets.
  - runs discovery.
  - runs concurrent fetch.
  - applies dedupe + cursor updates.
  - appends jsonl output.
  - finalizes and saves checkpoint.
  - truncates error list to max 50.
  - returns fully typed `ScrapeGoogleAppStoreResponse`.

#### Checkpoint endpoint helper

- `427-434`: `get_checkpoint()` returns typed checkpoint response from persisted state.

## 10) Why Concurrency Is Used

Concurrency here is specifically for **per-app review pagination tasks**:

- Google Play scraper functions are blocking/synchronous.
- `asyncio.to_thread(...)` lets each blocking call run in a worker thread.
- `asyncio.gather(...)` executes many app tasks at once.
- `asyncio.Semaphore(max_concurrency)` prevents unbounded parallelism.

Practical effect:
- Better throughput when many app IDs are queued.
- Controlled resource usage through `max_concurrency`.

## 11) What Seed Queries Are

`seed_queries` are search terms used to discover apps (`search(query=...)`).

- Default: `a-z0-9` from `DEFAULT_QUERIES`.
- State keeps a rotating `query_index` so runs continue from where last run ended.
- You can override seed queries in request to focus discovery.
- If seed list changes, query index resets to `0`.

This is an approximation strategy because the scraper library does not expose a true “iterate entire Play Store” endpoint.

## 12) What Checkpoint State Enables

Checkpoint state makes scraping incremental and unique across runs:

- Avoid re-discovering/re-counting already seen apps (`seen_app_ids`).
- Avoid writing duplicate reviews (`seen_review_ids`).
- Resume each app’s review pagination (`app_review_tokens`).
- Track page progress (`app_review_pages`).
- Skip apps already fully drained (`completed_apps`).
- Continue discovery from prior query pointer (`query_index`).

## 13) Current Data Files

- `backend/data/checkpoint.json`: resumable state.
- `backend/data/reviews.jsonl`: unique review records appended over time.

## 14) Notes and Observations

- The dataclass folder is currently named `dataClasses` (camelCase), while most other folders are snake_case.
- `run_scrape` returns typed Pydantic objects, not raw dicts.
- Error handling is non-fatal for scrape-stage failures; failed items are reported in `errors`.
