"""ORM table models and DB session wiring for Apple App Store persistence."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from sqlalchemy import DateTime, Index, Integer, Text, create_engine, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import APPLE_POSTGRES_DSN


class Base(DeclarativeBase):
    """Declarative metadata base for Apple App Store persistence entities."""


class AppleAppStoreScrapeCheckpoint(Base):
    """Mutable checkpoint row storing crawler state JSON for one checkpoint key.

    Attributes:
        checkpoint_key: Unique identifier for this checkpoint (for example 'default').
        state: JSONB-encoded scraper state including cursors, dedupe sets, and metadata.
        updated_at: Timestamp of last checkpoint update.
    """

    __tablename__ = "apple_app_store_scrape_checkpoints"
    __table_args__ = {"schema": "public"}

    checkpoint_key: Mapped[str] = mapped_column(Text, primary_key=True)
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[Any] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AppleAppStoreReviewRaw(Base):
    """Raw Apple App Store review rows used as source of truth for enrichment flows.

    Attributes:
        id: UUID primary key for database record.
        review_id: Unique review identifier from Apple App Store.
        app_id: App Store app identifier (numeric track ID as string).
        app_name: Human-readable app name from discovery results.
        scan_term: Internal scan term that discovered the app.
        source_type: Source platform (fixed to 'apple_app_store').
        source_name: App name for source tracking.
        url: Direct URL to the review on Apple App Store.
        title: Review title (optional, may be null).
        raw_text: Full review text content.
        rating: Star rating (1-5) if available.
        reviewed_at: Timestamp when the review was posted.
        review_payload: Complete raw review payload from the scraper.
        scraped_at: Timestamp when this review was scraped.
        enrichment_status: Current enrichment status ('pending', 'completed', 'failed').
        enrichment_error: Error message if enrichment failed.
        enriched_at: Timestamp when enrichment was completed.
        quality_score: Numeric quality score (higher is better).
        quality_pass: Whether review meets quality thresholds.
        quality_reasons: Human-readable quality evaluation criteria results.
        quality_version: Quality filter implementation version.
    """

    __tablename__ = "apple_app_store_reviews_raw"
    __table_args__ = (
        Index(
            "idx_apple_app_store_reviews_raw_enrichment_status",
            "enrichment_status",
            "scraped_at",
        ),
        {"schema": "public"},
    )

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=func.gen_random_uuid()
    )
    review_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    app_id: Mapped[str] = mapped_column(Text, nullable=False)
    app_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    scan_term: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="apple_app_store"
    )
    source_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_at: Mapped[Any | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    scraped_at: Mapped[Any] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    enrichment_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="pending"
    )
    enrichment_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    enriched_at: Mapped[Any | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quality_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quality_pass: Mapped[bool | None] = mapped_column(
        nullable=True, server_default=text("false")
    )
    quality_reasons: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    quality_version: Mapped[str | None] = mapped_column(
        Text, nullable=True, server_default=text("'v1'")
    )


def _require_dsn() -> str:
    """Return configured Postgres DSN or raise a clear runtime error.

    Returns:
        str: Valid PostgreSQL connection string.

    Raises:
        RuntimeError: If `APPLE_APP_STORE_POSTGRES_DSN` environment variable
        is not set or empty.
    """

    if not APPLE_POSTGRES_DSN:
        raise RuntimeError(
            "APPLE_APP_STORE_POSTGRES_DSN (or GOOGLE_PLAY_POSTGRES_DSN fallback) is required for postgres state backend."
        )
    return APPLE_POSTGRES_DSN


def _sqlalchemy_dsn(raw_dsn: str) -> str:
    """Normalize DSN so SQLAlchemy uses psycopg driver explicitly.

    Args:
        raw_dsn: Original PostgreSQL connection string.

    Returns:
        str: Connection string with `postgresql+psycopg://` prefix.
    """

    if raw_dsn.startswith("postgresql+psycopg://"):
        return raw_dsn
    if raw_dsn.startswith("postgresql://"):
        return raw_dsn.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw_dsn


@lru_cache(maxsize=1)
def get_engine():
    """Create and cache SQLAlchemy engine for the process lifetime.

    Returns:
        Engine: SQLAlchemy engine with connection pooling and psycopg driver.
    """

    return create_engine(_sqlalchemy_dsn(_require_dsn()), pool_pre_ping=True, future=True)


@lru_cache(maxsize=1)
def session_factory() -> sessionmaker:
    """Return cached SQLAlchemy session factory.

    Returns:
        sessionmaker: Factory for creating database sessions with optimized
        settings for long-running scrape operations.
    """

    return sessionmaker(bind=get_engine(), expire_on_commit=False, autoflush=False, future=True)
