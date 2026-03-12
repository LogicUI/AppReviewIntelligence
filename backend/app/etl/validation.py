"""Validation and mapping utilities for enrichment payloads."""

from __future__ import annotations

import json
from typing import Any

from app.dataClasses.enrichment import EnrichmentResult, PersistableRecord, SourceRecord

ALLOWED_SOURCE_TYPES = {"reddit", "playstore", "appstore"}
ALLOWED_SENTIMENTS = {"positive", "neutral", "negative", "mixed", None}


def parse_json_or_null(raw: str) -> dict[str, Any] | None:
    """Parse LLM output as a JSON object or `None`.

    Accepts literal `null` and strips markdown code fences when present.
    """

    text = (raw or "").strip()
    if not text:
        return None
    if text.lower() == "null":
        return None

    if text.startswith("```"):
        text = text.strip("`")
        text = text.removeprefix("json").strip()

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None

    if payload is None:
        return None
    if isinstance(payload, dict):
        return payload
    return None


def validate_enrichment_payload(payload: dict[str, Any], source: SourceRecord) -> EnrichmentResult | None:
    """Validate and normalize enrichment object into typed dataclass.

    Returns `None` when payload fails strict relevance/schema checks.
    """

    source_type = payload.get("source_type")
    if source_type not in ALLOWED_SOURCE_TYPES:
        return None

    raw_text = str(payload.get("raw_text") or "").strip()
    if not raw_text:
        return None

    sentiment_label = payload.get("sentiment_label")
    if sentiment_label not in ALLOWED_SENTIMENTS:
        return None

    topics = payload.get("topics")
    intent_types = payload.get("intent_types")
    intent_data = payload.get("intent_data")

    if topics is None:
        topics = []
    if intent_types is None:
        intent_types = []
    if intent_data is None:
        intent_data = {}

    if not isinstance(topics, list) or not all(isinstance(x, str) for x in topics):
        return None
    if not isinstance(intent_types, list) or not all(isinstance(x, str) for x in intent_types):
        return None
    if not isinstance(intent_data, dict):
        return None

    return EnrichmentResult(
        source_type=source_type,
        source_name=_coerce_optional_str(payload.get("source_name"), source.source_name),
        url=_coerce_optional_str(payload.get("url"), source.url),
        title=_coerce_optional_str(payload.get("title"), source.title),
        raw_text=raw_text,
        summary=_coerce_optional_str(payload.get("summary"), None),
        product_name=_coerce_optional_str(payload.get("product_name"), None),
        category=_coerce_optional_str(payload.get("category"), None),
        topics=[x.strip().lower() for x in topics if x.strip()],
        intent_types=[x.strip().lower() for x in intent_types if x.strip()],
        intent_data=intent_data,
        sentiment_label=sentiment_label,
        occurred_at=_coerce_optional_str(payload.get("occurred_at"), source.occurred_at),
    )


def to_persistable(result: EnrichmentResult, embedding: list[float] | None) -> PersistableRecord:
    """Map typed enrichment result plus embedding to DB write payload."""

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
    """Build semantic embedding input text from enriched fields."""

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
    if value is None:
        return fallback
    text = str(value).strip()
    if not text:
        return fallback
    return text
