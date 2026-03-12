"""Database I/O utilities for ETL extraction and load phases.

This module contains pure persistence helpers:
1. SQLAlchemy engine construction
2. source-row reads from quality-ready tables
3. upsert writes into `public.scraped_text`
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.dataClasses.enrichment import PersistableRecord, SourceRecord

SOURCE_TABLES = (
    ("google_play_reviews_quality_ready", "playstore"),
    ("apple_app_store_reviews_quality_ready", "appstore"),
    ("reddit_reviews_quality_ready", "reddit"),
)


def build_engine(dsn: str) -> Engine:
    """Build a SQLAlchemy engine for Supabase/Postgres operations.

    The function normalizes `postgresql://` DSNs to SQLAlchemy's
    `postgresql+psycopg://` dialect form when needed.
    """

    normalized = dsn
    if dsn.startswith("postgresql://"):
        normalized = dsn.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_engine(normalized, pool_pre_ping=True, future=True)


def fetch_source_batch(
    engine: Engine,
    *,
    table_name: str,
    source_type: str,
    limit: int,
    offset: int,
) -> list[SourceRecord]:
    """Fetch one source batch and normalize rows into `SourceRecord` values.

    Args:
        engine: Active SQLAlchemy engine.
        table_name: Source table name under the `public` schema.
        source_type: Canonical source tag to attach to each normalized row.
        limit: Batch size.
        offset: Offset used for pagination.

    Returns:
        list[SourceRecord]: Filtered and normalized records with non-empty text.
    """

    stmt = text(f"select * from public.{table_name} limit :limit offset :offset")
    with engine.begin() as conn:
        rows = conn.execute(stmt, {"limit": limit, "offset": offset}).mappings().all()

    normalized: list[SourceRecord] = []
    for row in rows:
        raw_text = _first_non_empty_str(row, ["raw_text", "content", "text", "body"])
        if not raw_text:
            continue

        source_name = _first_non_empty_str(
            row,
            ["source_name", "app_name", "subreddit", "app_id", "appId"],
        )
        url = _first_non_empty_str(row, ["url", "permalink", "link"]) or None
        title = _first_non_empty_str(row, ["title", "review_title", "headline"]) or None
        occurred_at = _first_non_empty_str(row, ["reviewed_at", "occurred_at", "created_at", "at"])

        normalized.append(
            SourceRecord(
                source_type=source_type,
                source_name=source_name,
                url=url,
                title=title,
                raw_text=raw_text,
                occurred_at=occurred_at,
            )
        )

    return normalized


def upsert_scraped_text(engine: Engine, row: PersistableRecord) -> int:
    """Upsert one enrichment row into `public.scraped_text`.

    Conflict resolution is keyed on `(source_type, url, raw_text_hash)` so app-store
    sources can persist multiple distinct reviews for the same app URL.
    Existing rows are updated with the latest enrichment payload, including
    vector embedding when available.
    """

    stmt = text(
        """
        insert into public.scraped_text (
            source_type,
            source_name,
            url,
            title,
            raw_text,
            summary,
            product_name,
            category,
            topics,
            intent_types,
            intent_data,
            sentiment_label,
            occurred_at,
            embedding
        ) values (
            :source_type,
            :source_name,
            :url,
            :title,
            :raw_text,
            :summary,
            :product_name,
            :category,
            :topics,
            :intent_types,
            cast(:intent_data as jsonb),
            :sentiment_label,
            :occurred_at,
            cast(:embedding as vector)
        )
        on conflict (source_type, url, raw_text_hash) do update
        set
            source_type = excluded.source_type,
            source_name = excluded.source_name,
            title = excluded.title,
            raw_text = excluded.raw_text,
            summary = excluded.summary,
            product_name = excluded.product_name,
            category = excluded.category,
            topics = excluded.topics,
            intent_types = excluded.intent_types,
            intent_data = excluded.intent_data,
            sentiment_label = excluded.sentiment_label,
            occurred_at = excluded.occurred_at,
            embedding = excluded.embedding
        """
    )

    params = {
        "source_type": row.source_type,
        "source_name": row.source_name,
        "url": row.url,
        "title": row.title,
        "raw_text": row.raw_text,
        "summary": row.summary,
        "product_name": row.product_name,
        "category": row.category,
        "topics": row.topics,
        "intent_types": row.intent_types,
        "intent_data": _json_dumps(row.intent_data),
        "sentiment_label": row.sentiment_label,
        "occurred_at": row.occurred_at,
        "embedding": _vector_literal(row.embedding),
    }

    with engine.begin() as conn:
        result = conn.execute(stmt, params)
    return int(result.rowcount or 0)


def _first_non_empty_str(row: Any, keys: list[str]) -> str | None:
    """Extract the first non-empty string value from a row mapping.

    Args:
        row: Mapping-like SQLAlchemy row payload.
        keys: Candidate column names ordered by priority.

    Returns:
        str | None: First stripped non-empty value, otherwise `None`.
    """
    getter = getattr(row, "get", None)
    for key in keys:
        value = getter(key) if callable(getter) else None
        if value is None:
            continue
        text_value = str(value).strip()
        if text_value:
            return text_value
    return None


def _json_dumps(value: dict[str, Any]) -> str:
    """Serialize JSON payload for SQL parameter binding.

    Args:
        value: Dictionary payload to serialize.

    Returns:
        str: JSON string with ASCII-safe escaping for DB writes.
    """
    import json

    return json.dumps(value, ensure_ascii=True)


def _vector_literal(values: list[float] | None) -> str | None:
    """Convert embedding values into pgvector literal text.

    Args:
        values: Optional embedding vector values.

    Returns:
        str | None: Postgres vector literal like `[0.1,0.2,...]`, or `None`
        when no embedding is available.
    """
    if not values:
        return None
    return "[" + ",".join(f"{x:.10f}" for x in values) + "]"
