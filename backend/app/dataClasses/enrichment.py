"""Dataclasses for enrichment ETL pipeline payloads and runtime metrics."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SourceRecord:
    """Canonical source payload normalized from quality-ready source rows."""

    source_type: str
    source_name: str | None
    url: str | None
    title: str | None
    raw_text: str
    occurred_at: str | None = None


@dataclass(frozen=True)
class EnrichmentResult:
    """Structured LLM extraction output for one source record."""

    source_type: str
    source_name: str | None
    url: str | None
    title: str | None
    raw_text: str
    summary: str | None
    product_name: str | None
    category: str | None
    topics: list[str]
    intent_types: list[str]
    intent_data: dict[str, Any]
    sentiment_label: str | None
    occurred_at: str | None


@dataclass(frozen=True)
class PersistableRecord:
    """Database row payload written to `public.scraped_text`."""

    source_type: str
    source_name: str | None
    url: str | None
    title: str | None
    raw_text: str
    summary: str | None
    product_name: str | None
    category: str | None
    topics: list[str]
    intent_types: list[str]
    intent_data: dict[str, Any]
    sentiment_label: str | None
    occurred_at: str | None
    embedding: list[float] | None


@dataclass
class EnrichmentRunStats:
    """Mutable counters summarizing one ETL run."""

    fetched: int = 0
    prefiltered: int = 0
    llm_null: int = 0
    llm_valid: int = 0
    embedded: int = 0
    inserted: int = 0
    failed: int = 0
    per_source_fetched: dict[str, int] = field(default_factory=dict)

    def mark_source_fetch(self, source_type: str, count: int) -> None:
        """Accumulate fetched-row count for one provider source type."""

        self.per_source_fetched[source_type] = self.per_source_fetched.get(source_type, 0) + count


@dataclass(frozen=True)
class EnrichmentPipelineConfig:
    """Runtime controls for one enrichment ETL execution."""

    batch_size: int
    max_concurrency: int
    max_batches_per_source: int | None = None


@dataclass(frozen=True)
class EnrichmentSettings:
    """Resolved environment settings for enrichment ETL job."""

    supabase_dsn: str
    batch_size: int
    max_concurrency: int
    max_batches_per_source: int | None
    llm_provider: str
    llm_model: str
    deepseek_api_key: str
    deepseek_base_url: str
    ollama_base_url: str
    ollama_model: str
    ollama_timeout_seconds: int


@dataclass(frozen=True)
class ProviderBundle:
    """Selected LLM and embedding adapters for one ETL run."""

    llm: Any
    embedding: Any
