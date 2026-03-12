"""Validation and mapping utilities for structured LLM enrichment responses.

Functions in this module enforce schema and relevance constraints on already
structured payloads and map validated objects into persistence dataclasses.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.dataClasses.enrichment import EnrichmentResult, PersistableRecord, SourceRecord
from app.pydanticSchemas.etl.llm_response_schema import EnrichmentLlmResponse

def validate_enrichment_payload(payload: dict[str, Any], source: SourceRecord) -> EnrichmentResult | None:
    """Validate and normalize enrichment object into typed dataclass.

    Returns `None` when payload fails strict relevance/schema checks.
    """
    try:
        parsed = EnrichmentLlmResponse.model_validate(payload)
    except ValidationError:
        return None

    raw_text = parsed.raw_text

    return EnrichmentResult(
        source_type=parsed.source_type,
        source_name=_coerce_optional_str(parsed.source_name, source.source_name),
        url=_coerce_optional_str(parsed.url, source.url),
        title=_coerce_optional_str(parsed.title, source.title),
        raw_text=raw_text,
        summary=_coerce_optional_str(parsed.summary, None),
        product_name=_coerce_optional_str(parsed.product_name, None),
        category=_coerce_optional_str(parsed.category, None),
        topics=parsed.topics,
        intent_types=parsed.intent_types,
        intent_data=parsed.intent_data,
        sentiment_label=parsed.sentiment_label,
        occurred_at=_coerce_optional_str(parsed.occurred_at, source.occurred_at),
    )


def to_persistable(result: EnrichmentResult, embedding: list[float] | None) -> PersistableRecord:
    """Map validated enrichment output to DB persistence payload.

    Args:
        result: Structured and validated enrichment result from the LLM output.
        embedding: Optional embedding vector generated from enriched text.

    Returns:
        PersistableRecord: Row object ready for `scraped_text` upsert.
    """

    return PersistableRecord(
        source_type=result.source_type,
        source_name=result.source_name,
        url=result.url,
        title=result.title,
        raw_text=result.raw_text,
        summary=result.summary,
        product_name=result.product_name,
        category=result.category,
        topics=result.topics,
        intent_types=result.intent_types,
        intent_data=result.intent_data,
        sentiment_label=result.sentiment_label,
        occurred_at=result.occurred_at,
        embedding=embedding,
    )


def compose_embedding_text(result: EnrichmentResult) -> str:
    """Compose canonical text used for embedding generation.

    Args:
        result: Validated enrichment payload.

    Returns:
        str: Concatenated text that captures entity, summary, intent, and raw
        feedback context for semantic retrieval.
    """

    parts = [
        result.product_name,
        result.category,
        result.title,
        result.summary,
        " ".join(result.topics),
        " ".join(result.intent_types),
        result.raw_text,
    ]
    return "\n\n".join(part for part in parts if part)


def _coerce_optional_str(value: Any, fallback: str | None) -> str | None:
    """Normalize optional scalar values into stripped string fields.

    Args:
        value: Raw value from enrichment payload.
        fallback: Fallback value used when `value` is empty or missing.

    Returns:
        str | None: Cleaned string value or fallback when not usable.
    """
    if value is None:
        return fallback
    text = str(value).strip()
    if not text:
        return fallback
    return text
