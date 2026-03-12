"""Unit tests for enrichment payload parsing and validation."""

from app.dataClasses.enrichment import SourceRecord
from app.etl.validation import (
    parse_json_or_null,
    validate_enrichment_payload,
)


def test_parse_json_or_null_accepts_literal_null() -> None:
    assert parse_json_or_null("null") is None


def test_parse_json_or_null_accepts_json_object() -> None:
    payload = parse_json_or_null('{"source_type":"reddit","raw_text":"hello"}')
    assert payload is not None
    assert payload["source_type"] == "reddit"


def test_parse_json_or_null_strips_markdown_fence() -> None:
    payload = parse_json_or_null('```json\n{"source_type":"reddit","raw_text":"hello"}\n```')
    assert payload is not None
    assert payload["raw_text"] == "hello"


def test_validate_enrichment_payload_rejects_invalid_source_type() -> None:
    source = SourceRecord(
        source_type="reddit",
        source_name="r/test",
        url="https://example.com",
        title="hello",
        raw_text="this is good feedback",
    )
    payload = {
        "source_type": "forum",
        "raw_text": "this is good feedback",
        "topics": [],
        "intent_types": [],
        "intent_data": {},
        "sentiment_label": "neutral",
    }
    assert validate_enrichment_payload(payload, source) is None


def test_validate_enrichment_payload_accepts_minimal_valid_payload() -> None:
    source = SourceRecord(
        source_type="reddit",
        source_name="r/test",
        url="https://example.com",
        title="hello",
        raw_text="this is good feedback",
    )
    payload = {
        "source_type": "reddit",
        "source_name": "r/test",
        "url": "https://example.com",
        "title": "hello",
        "raw_text": "this is good feedback",
        "summary": "short summary",
        "product_name": "Notion",
        "category": "productivity",
        "topics": ["slow_performance"],
        "intent_types": ["complaint"],
        "intent_data": {"severity": "medium"},
        "sentiment_label": "negative",
        "occurred_at": None,
    }
    result = validate_enrichment_payload(payload, source)
    assert result is not None
    assert result.source_type == "reddit"
    assert result.product_name == "Notion"
