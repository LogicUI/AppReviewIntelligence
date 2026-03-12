"""Environment-backed settings loader for enrichment ETL runtime.

This module maps environment variables into the typed `EnrichmentSettings`
dataclass so both CLI and Prefect entrypoints share one configuration source.
"""

from __future__ import annotations

import os

from app.config import POSTGRES_DSN
from app.dataClasses.enrichment import EnrichmentSettings


def load_enrichment_settings() -> EnrichmentSettings:
    """Load ETL settings from environment with safe defaults.

    Returns:
        EnrichmentSettings: Fully populated runtime configuration object.

    Raises:
        RuntimeError: When required DSN or LLM credentials are missing.
    """

    supabase_dsn = os.getenv("SUPABASE_DSN", "").strip() or POSTGRES_DSN
    if not supabase_dsn:
        raise RuntimeError("SUPABASE_DSN or GOOGLE_PLAY_POSTGRES_DSN is required")

    llm_provider = os.getenv("LLM_PROVIDER", "deepseek").strip().lower()
    llm_model = os.getenv("LLM_MODEL", "deepseek-chat").strip()
    deepseek_api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    deepseek_base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").strip()

    if llm_provider == "deepseek" and not deepseek_api_key:
        raise RuntimeError("DEEPSEEK_API_KEY is required when LLM_PROVIDER=deepseek")

    max_batches_raw = os.getenv("ETL_MAX_BATCHES_PER_SOURCE", "").strip()
    max_batches_per_source = int(max_batches_raw) if max_batches_raw else None

    return EnrichmentSettings(
        supabase_dsn=supabase_dsn,
        batch_size=int(os.getenv("ETL_BATCH_SIZE", "100")),
        max_concurrency=int(os.getenv("ETL_MAX_CONCURRENCY", "20")),
        max_batches_per_source=max_batches_per_source,
        llm_provider=llm_provider,
        llm_model=llm_model,
        deepseek_api_key=deepseek_api_key,
        deepseek_base_url=deepseek_base_url,
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip(),
        ollama_model=os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text").strip(),
        ollama_timeout_seconds=int(os.getenv("OLLAMA_EMBED_TIMEOUT_SECONDS", "20")),
    )
