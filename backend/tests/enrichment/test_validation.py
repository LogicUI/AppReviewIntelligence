"""Unit tests for enrichment payload validation and normalization."""

from app.dataClasses.enrichment import SourceRecord
from app.etl.validation import validate_enrichment_payload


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
