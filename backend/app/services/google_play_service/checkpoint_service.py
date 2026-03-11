"""Checkpoint and raw-review persistence service for Google Play scraping."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.config import CHECKPOINT_KEY, DEFAULT_SCAN_TERMS, STATE_BACKEND
from app.repository.googleplayreviewstore import (
    GooglePlayReviewRaw,
    GooglePlayScrapeCheckpoint,
    session_factory,
)
from app.schemas.google_play.response import ScrapeGoogleAppStoreCheckpointResponse
from app.services.google_play_service.file_state_store import (
    build_default_state,
    build_checkpoint_summary,
    load_state as load_file_state,
    reset_state as reset_file_state,
    save_state as save_file_state,
)
from app.services.google_play_service.quality_filter_service import evaluate_review_quality


def _migrate_checkpoint_state(state: dict[str, Any]) -> dict[str, Any]:
    """Normalize checkpoint keys and defaults across storage backends.

    Args:
        state: Raw checkpoint dictionary loaded from active storage.

    Returns:
        dict[str, Any]: Normalized checkpoint dictionary with current key names
        and required default fields populated.
    """

    if "scan_terms" not in state and "seed_queries" in state:
        state["scan_terms"] = state["seed_queries"]
    if "scan_index" not in state and "query_index" in state:
        state["scan_index"] = state["query_index"]
    state.pop("seed_queries", None)
    state.pop("query_index", None)
    state.setdefault("scan_terms", DEFAULT_SCAN_TERMS)
    state.setdefault("scan_index", 0)
    state.setdefault("seen_app_ids", [])
    state.setdefault("seen_review_ids", [])
    state.setdefault("app_review_tokens", {})
    state.setdefault("app_review_pages", {})
    state.setdefault("completed_apps", [])
    state.setdefault("last_run_at", None)
    return state


def load_checkpoint(default_state: dict[str, Any]) -> dict[str, Any]:
    """Load checkpoint state from Postgres or initialize with defaults.

    Args:
        default_state: Fallback state inserted when checkpoint row is missing.

    Returns:
        dict[str, Any]: Existing checkpoint state or newly inserted default
        state for the configured checkpoint key.
    """

    session_local = session_factory()
    with session_local() as session:
        row = session.get(GooglePlayScrapeCheckpoint, CHECKPOINT_KEY)
        if row is None:
            row = GooglePlayScrapeCheckpoint(checkpoint_key=CHECKPOINT_KEY, state=default_state)
            session.add(row)
            session.commit()
            return default_state
        return dict(row.state)


def save_checkpoint(state: dict[str, Any]) -> None:
    """Persist checkpoint state using Postgres upsert semantics.

    Args:
        state: Full checkpoint payload to persist for active checkpoint key.
    """

    session_local = session_factory()
    with session_local() as session:
        stmt = insert(GooglePlayScrapeCheckpoint).values(
            checkpoint_key=CHECKPOINT_KEY,
            state=state,
            updated_at=func.now(),
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[GooglePlayScrapeCheckpoint.checkpoint_key],
            set_={"state": state, "updated_at": func.now()},
        )
        session.execute(stmt)
        session.commit()


def reset_checkpoint(default_state: dict[str, Any]) -> dict[str, Any]:
    """Reset crawler checkpoint to defaults and return the saved state.

    Args:
        default_state: State payload to write as reset baseline.

    Returns:
        dict[str, Any]: State payload saved into checkpoint storage.
    """

    save_checkpoint(default_state)
    return default_state


def append_raw_reviews(records: list[dict[str, Any]]) -> int:
    """Insert raw review records and ignore duplicates by `review_id`.

    Args:
        records: Normalized raw review records prepared by scraper service.

    Returns:
        int: Number of records inserted after duplicate filtering.
    """

    if not records:
        return 0

    session_local = session_factory()
    inserted = 0

    def _normalize_reviewed_at(value: Any) -> datetime | None:
        """Normalize optional review timestamp to UTC timezone-aware datetime.

        Args:
            value: Raw timestamp candidate from normalized review record.

        Returns:
            datetime | None: UTC datetime when `value` is a datetime instance,
            otherwise `None`.
        """

        if isinstance(value, datetime):
            return value.astimezone(UTC)
        return None

    def _safe_json_payload(value: Any) -> dict[str, Any]:
        """Convert payload into JSON-safe dictionary for JSONB insertion.

        Args:
            value: Raw payload object associated with a scraped review.

        Returns:
            dict[str, Any]: JSON-serializable dictionary with unsupported types
            stringified.
        """

        payload = value if isinstance(value, dict) else {}
        return json.loads(json.dumps(payload, default=str))

    def _extract_helpful_votes(payload: dict[str, Any]) -> int | None:
        """Extract helpful-vote count from common Google Play payload keys.

        Args:
            payload: JSON-safe review payload dictionary.

        Returns:
            int | None: Parsed helpful-vote count when available; otherwise
            `None`.
        """

        for key in ("thumbsUpCount", "thumbs_up_count", "helpfulCount"):
            raw_value = payload.get(key)
            if raw_value is None:
                continue
            try:
                return int(raw_value)
            except (TypeError, ValueError):
                continue
        return None

    with session_local() as session:
        for rec in records:
            reviewed_at = _normalize_reviewed_at(rec.get("reviewed_at"))
            payload = _safe_json_payload(rec.get("review_payload", {}))
            if "quality_pass" in rec:
                quality_score = int(rec.get("quality_score") or 0)
                quality_pass = bool(rec.get("quality_pass"))
                quality_reasons = list(rec.get("quality_reasons") or [])
                quality_version = str(rec.get("quality_version") or "v1")
            else:
                quality = evaluate_review_quality(
                    raw_text=str(rec.get("raw_text", "")),
                    thumbs_up_count=_extract_helpful_votes(payload),
                )
                quality_score = quality.score
                quality_pass = quality.passed
                quality_reasons = quality.reasons
                quality_version = quality.version

            stmt = insert(GooglePlayReviewRaw).values(
                review_id=rec["review_id"],
                app_id=rec["app_id"],
                app_name=rec.get("app_name"),
                scan_term=rec.get("scan_term"),
                source_type=rec.get("source_type", "playstore"),
                source_name=rec.get("source_name"),
                url=rec.get("url"),
                title=rec.get("title"),
                raw_text=rec.get("raw_text", ""),
                rating=rec.get("rating"),
                reviewed_at=reviewed_at,
                review_payload=payload,
                quality_score=quality_score,
                quality_pass=quality_pass,
                quality_reasons=quality_reasons,
                quality_version=quality_version,
            )
            stmt = stmt.on_conflict_do_nothing(index_elements=[GooglePlayReviewRaw.review_id])
            result = session.execute(stmt)
            inserted += int(result.rowcount or 0)
        session.commit()

    return inserted


def pending_raw_count() -> int:
    """Return count of raw rows still waiting for enrichment.

    Returns:
        int: Number of `google_play_reviews_raw` rows with
        `enrichment_status='pending'`.
    """

    session_local = session_factory()
    with session_local() as session:
        stmt = select(func.count()).select_from(GooglePlayReviewRaw).where(
            GooglePlayReviewRaw.enrichment_status == "pending"
        )
        return int(session.scalar(stmt) or 0)


def load_state() -> dict[str, Any]:
    """Load active checkpoint state from configured backend.

    Returns:
        dict[str, Any]: Normalized checkpoint state sourced from Postgres or
        file storage depending on `GOOGLE_PLAY_STATE_BACKEND`.
    """

    if STATE_BACKEND == "postgres":
        return _migrate_checkpoint_state(load_checkpoint(build_default_state()))
    return load_file_state()


def save_state(state: dict[str, Any]) -> None:
    """Save active checkpoint state to configured backend.

    Args:
        state: Checkpoint payload to persist.
    """

    if STATE_BACKEND == "postgres":
        save_checkpoint(state)
        return
    save_file_state(state)


def reset_state() -> dict[str, Any]:
    """Reset active checkpoint state for configured backend.

    Returns:
        dict[str, Any]: Reset state payload written to active storage backend.
    """

    default_state = build_default_state()
    if STATE_BACKEND == "postgres":
        return reset_checkpoint(default_state)
    return reset_file_state()


def append_raw_records(records: list[dict[str, Any]]) -> int:
    """Persist raw review records when Postgres backend is active.

    Args:
        records: Normalized raw review records prepared by scrape pipeline.

    Returns:
        int: Inserted row count. Returns zero when backend is file-based.
    """

    if STATE_BACKEND != "postgres":
        return 0
    return append_raw_reviews(records)


def get_checkpoint() -> ScrapeGoogleAppStoreCheckpointResponse:
    """Read and summarize current checkpoint state for API consumers.

    Returns:
        ScrapeGoogleAppStoreCheckpointResponse: Checkpoint counters and
        last-run timestamp derived from active state backend.
    """

    return ScrapeGoogleAppStoreCheckpointResponse(**build_checkpoint_summary(load_state()))


def reset_checkpoint_summary() -> ScrapeGoogleAppStoreCheckpointResponse:
    """Reset checkpoint state and return post-reset summary response.

    Returns:
        ScrapeGoogleAppStoreCheckpointResponse: Fresh checkpoint counters after
        reset operation completes.
    """

    state = reset_state()
    return ScrapeGoogleAppStoreCheckpointResponse(**build_checkpoint_summary(state))
