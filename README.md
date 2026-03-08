# App Intelligence

App Intelligence is a smart insights and media-mining tool for founders looking to discover SaaS opportunities. Unlike most tools, it combines semantic search, full-text search, and an insights dashboard to uncover real user pain points from across the internet.

## Sources scraped

The pipeline is designed to ingest pain-point signals from:
- Reddit
- Play Store
- App Store
- Forums

Each source item is normalized into a common schema in `public.scraped_text`.

## n8n + Supabase architecture

- `n8n` handles ingestion, scraping, enrichment, and upsert workflows.
- `Supabase Postgres` stores all normalized records in `public.scraped_text`.
- `Supabase Studio` is used to inspect and manage data locally.
- `Ollama` generates embeddings used for semantic search.

Current local services:
- n8n: `http://localhost:${N8N_PORT:-5678}`
- Supabase Studio: `http://localhost:${SUPABASE_STUDIO_PORT:-54323}`
- Postgres: `localhost:${POSTGRES_PORT:-54322}`
- Ollama: `http://localhost:${OLLAMA_PORT:-11434}`

## Search model

App Intelligence combines two search strategies:
- Full-text search using generated `search_vector` (`tsvector`) from title/body/summary text.
- Semantic search using vector embeddings in `embedding` (`public.vector`).

This allows both exact keyword retrieval and meaning-based retrieval.

## How topics become insights

1. n8n ingests raw posts/reviews/discussions from source connectors.
2. n8n enriches each item and assigns structured fields such as `topics`.
3. The normalized row is written into `public.scraped_text`.
4. Insights are created by grouping records by recurring topics and measuring frequency/trends over time.
5. The dashboard surfaces the strongest clusters as founder-ready opportunity signals.

In short: many raw mentions -> normalized topics -> grouped clusters -> actionable insights.

## Local run

```bash
cp .env.example .env
docker compose up -d
```

Optional helper commands:

```bash
# Restore DB from backup dump
./scripts/restore_postgres.sh

# Re-import n8n workflow + credentials
./scripts/import_n8n_backup.sh

# Pull embedding model manually
./scripts/pull_ollama_model.sh
```

## Useful commands

```bash
docker compose ps
docker compose logs -f n8n
docker compose logs -f postgres
docker compose logs -f supabase-studio
docker compose down
```
