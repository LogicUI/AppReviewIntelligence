# Master Prompt: Build Supabase -> DeepSeek -> Ollama Enrichment ETL

You are a senior backend engineer. Build a production-ready async ETL pipeline.

## Objective

Build an ETL pipeline that:
1. Reads quality-ready rows from Supabase views.
2. Normalizes rows into a common schema.
3. Sends each row to an LLM enrichment process.
4. Writes structured results into `public.scraped_text`.
5. Generates embeddings with Ollama and stores them in `embedding`.
6. Supports full-text search via `search_vector`.

## Data Sources

Do NOT scrape directly.

Read from these Supabase views only:
1. `public.google_play_reviews_quality_ready`
2. `public.apple_app_store_reviews_quality_ready`
3. `public.reddit_reviews_quality_ready`

## Source Mapping

Map source table -> `source_type`:
1. Google Play view -> `playstore`
2. Apple App Store view -> `appstore`
3. Reddit view -> `reddit`

## Required Normalized Input

Each row passed to enrichment must contain:
1. `source_type`
2. `source_name`
3. `url`
4. `title`
5. `raw_text`

## Target Table

Write to `public.scraped_text` with URL-based dedupe.

Use upsert semantics:
1. `ON CONFLICT (url)`
2. Update enrichment fields when row already exists.

## LLM Requirements

Use DeepSeek as the default model.

Important architecture requirement:
1. Use `llmflows` as the LLM orchestration layer where possible.
2. Add your own app-level provider abstraction layer so provider/model can be swapped later.
3. Implement provider interfaces/adapters such as:
   - `LlmProviderAdapter`
   - `EmbeddingProviderAdapter`
   - `ProviderFactory`
4. `LLM_PROVIDER=deepseek` should be default.

## Embeddings

Generate embeddings after successful enrichment using Ollama in Docker.

Defaults:
1. Endpoint: `http://localhost:11434/api/embed`
2. Model: `nomic-embed-text`

Store resulting vector in `scraped_text.embedding`.

## Relevance and Filtering

If content is not meaningful software/app/SaaS/digital-product feedback, return `null`.

Return `null` when content is mainly about:
1. Hiring/recruiting
2. Cofounder search
3. Fundraising/startup formation
4. Career discussion
5. Generic entrepreneurship without product usage feedback
6. Promotional posts without user feedback

## Extraction Output Contract

Return raw JSON only. No markdown, no explanations.

Return exactly one of:
1. JSON object matching schema below
2. Literal `null`

Schema:

```json
{
  "source_type": "reddit | playstore | appstore",
  "source_name": "string | null",
  "url": "string | null",
  "title": "string | null",
  "raw_text": "string",
  "summary": "string | null",
  "product_name": "string | null",
  "category": "string | null",
  "topics": ["string"],
  "intent_types": ["string"],
  "intent_data": {},
  "sentiment_label": "positive | neutral | negative | mixed | null",
  "occurred_at": "ISO 8601 timestamp | null"
}
```

## Pipeline Behavior

Implement:
1. Async batch worker pool.
2. Bounded concurrency.
3. Retry with exponential backoff + jitter for LLM and embedding calls.
4. Row-level failure isolation.
5. Metrics logging for fetched, skipped, null, valid, embedded, inserted, failed.

## Throughput Defaults

Use defaults:
1. Batch size: `100`
2. Max concurrency: `20`

## Config Contract

Include env settings:
1. `SUPABASE_DSN`
2. `ETL_BATCH_SIZE`
3. `ETL_MAX_CONCURRENCY`
4. `LLM_PROVIDER`
5. `LLM_MODEL`
6. `DEEPSEEK_API_KEY`
7. `DEEPSEEK_BASE_URL`
8. `OLLAMA_BASE_URL`
9. `OLLAMA_EMBED_MODEL`

## Quality Constraints

1. Never hallucinate missing fields.
2. If uncertain, return `null`.
3. Keep summary neutral and concise.
4. Ensure valid JSON output.

## Deliverables

Generate complete code for:
1. ETL modules and async workers.
2. Provider abstraction layer and DeepSeek default adapter.
3. Supabase read + `scraped_text` upsert writer.
4. Ollama embedding integration.
5. Tests (unit + integration mocks).
6. CLI job entrypoint and runbook commands.
