# Reddit Scrape Runbook

Use this when you want to run a fresh Reddit scrape and load rows into Postgres.

## 1) Activate backend context
```bash
cd /Users/johnwee/Desktop/appIntelligence/backend
```

## 2) Optional: clear old Reddit rows
```bash
.venv/bin/python - <<'PY'
from sqlalchemy import create_engine, text
engine = create_engine('postgresql+psycopg://postgres:postgres@localhost:54322/appintelligence', future=True)
with engine.begin() as conn:
    conn.execute(text('truncate table public.reddit_reviews_raw'))
print('reddit_reviews_raw truncated')
PY
```

## 3) Reset Reddit scrape checkpoint
```bash
REDDIT_STATE_BACKEND=postgres \
REDDIT_POSTGRES_DSN='postgresql://postgres:postgres@localhost:54322/appintelligence' \
.venv/bin/python - <<'PY'
from app.services.reddit_service.checkpoint_service import reset_state
state = reset_state()
print('checkpoint reset:', bool(state))
PY
```

## 4) Run Reddit scrape (comment-based app/SaaS logic)
```bash
REDDIT_STATE_BACKEND=postgres \
REDDIT_POSTGRES_DSN='postgresql://postgres:postgres@localhost:54322/appintelligence' \
.venv/bin/python - <<'PY'
import asyncio
from app.schemas.reddit.request import ScrapeRedditRequest
from app.services.reddit_service.scrapper_service import run_scrape

req = ScrapeRedditRequest(
    scan_terms_per_run=6,
    apps_per_term=35,
    review_batch_size=50,
    review_pages_per_app=1,
    max_concurrency=6,
    sort='NEWEST',
    target_reviews_count=500,
    max_run_cycles=250,
    discovery_terms=[
        'productivity',
        'saas',
        'software',
        'project management',
        'developer tools',
        'crm',
        'workflow',
        'automation',
    ],
)

res = asyncio.run(run_scrape(req))
print('status=', res.status)
print('reviews_count=', res.reviews_count)
print('errors_count=', len(res.errors))
if res.errors:
    print('sample_error=', res.errors[0])
PY
```

## 5) Verify DB counts
```bash
.venv/bin/python - <<'PY'
from sqlalchemy import create_engine, text
engine = create_engine('postgresql+psycopg://postgres:postgres@localhost:54322/appintelligence', future=True)
with engine.begin() as conn:
    total = conn.execute(text('select count(*) from public.reddit_reviews_raw')).scalar_one()
    quality = conn.execute(text('select count(*) from public.reddit_reviews_raw where quality_pass = true')).scalar_one()
    ready = conn.execute(text('select count(*) from public.reddit_reviews_quality_ready')).scalar_one()
print('total=', total)
print('quality=', quality)
print('ready=', ready)
PY
```

## 6) If you hit `HTTP 429 Too Many Requests`
Reddit is rate-limiting anonymous calls from this environment.

Do this:
1. Wait 15-60 minutes and retry.
2. Lower load temporarily:
   - `scan_terms_per_run=2`
   - `apps_per_term=10`
   - `max_concurrency=2`
   - `max_run_cycles=20`
3. Retry again with higher values once requests succeed.

## 7) Low-load fallback command
```bash
REDDIT_STATE_BACKEND=postgres \
REDDIT_POSTGRES_DSN='postgresql://postgres:postgres@localhost:54322/appintelligence' \
.venv/bin/python - <<'PY'
import asyncio
from app.schemas.reddit.request import ScrapeRedditRequest
from app.services.reddit_service.scrapper_service import run_scrape

req = ScrapeRedditRequest(
    scan_terms_per_run=2,
    apps_per_term=10,
    review_batch_size=25,
    review_pages_per_app=1,
    max_concurrency=2,
    sort='NEWEST',
    target_reviews_count=100,
    max_run_cycles=20,
    discovery_terms=['productivity', 'saas', 'software'],
)

res = asyncio.run(run_scrape(req))
print('status=', res.status)
print('reviews_count=', res.reviews_count)
print('errors_count=', len(res.errors))
if res.errors:
    print('sample_error=', res.errors[0])
PY
```
