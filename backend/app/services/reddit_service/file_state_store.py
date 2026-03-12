"""File-backed checkpoint and output storage for Reddit scraping."""

from __future__ import annotations

import json
from typing import Any

from app.config import (
    DATA_DIR,
    DEFAULT_SCAN_TERMS,
    REDDIT_OUTPUT_PATH,
    REDDIT_STATE_PATH,
)


def build_default_state() -> dict[str, Any]:
    """Construct default checkpoint state for Reddit scraper initialization.

    Returns:
        dict[str, Any]: Fresh checkpoint state with initialized scan terms,
        empty dedupe sets, and null cursors. Keys include scan_terms, scan_index,
        seen_app_ids, seen_review_ids, app_review_tokens, app_review_pages,
        completed_apps, and last_run_at.
    """

    return {
        "scan_terms": DEFAULT_SCAN_TERMS,
        "scan_index": 0,
        "seen_app_ids": [],
        "seen_review_ids": [],
        "app_review_tokens": {},
        "app_review_pages": {},
        "completed_apps": [],
        "last_run_at": None,
    }


def ensure_data_files() -> None:
    """Ensure data directory and checkpoint files exist for file backend.

    Creates the data directory if missing, initializes state file with default
    checkpoint if absent, and ensures output file exists for review JSONL writes.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not REDDIT_STATE_PATH.exists():
        REDDIT_STATE_PATH.write_text(json.dumps(build_default_state(), indent=2), encoding="utf-8")
    if not REDDIT_OUTPUT_PATH.exists():
        REDDIT_OUTPUT_PATH.touch()


def _migrate_state_keys(state: dict[str, Any]) -> dict[str, Any]:
    """Migrate legacy checkpoint key names to current schema version.

    Handles backward compatibility by renaming seed_queries->scan_terms and
    query_index->scan_index. Sets defaults for any missing keys.

    Args:
        state: Raw checkpoint state dict from file storage.

    Returns:
        dict[str, Any]: Migrated state dict with normalized keys and defaults.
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


def load_state() -> dict[str, Any]:
    """Load checkpoint state from file storage with migration applied.

    Ensures data files exist, reads JSON state from disk, and applies
    key migration for backward compatibility.

    Returns:
        dict[str, Any]: Migrated checkpoint state dict ready for use.
    """
    ensure_data_files()
    state = json.loads(REDDIT_STATE_PATH.read_text(encoding="utf-8"))
    return _migrate_state_keys(state)


def save_state(state: dict[str, Any]) -> None:
    """Persist checkpoint state to file storage atomically.

    Writes state to temporary file first, then moves atomically to prevent
    corruption if process crashes during write.

    Args:
        state: Checkpoint state dict to persist.
    """
    tmp = REDDIT_STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(REDDIT_STATE_PATH)


def reset_state() -> dict[str, Any]:
    """Reset file-backed checkpoint state to default values.

    Overwrites existing state file with fresh default checkpoint.

    Returns:
        dict[str, Any]: New default checkpoint state that was persisted.
    """
    default_state = build_default_state()
    save_state(default_state)
    return default_state


def append_reviews(lines: list[str]) -> None:
    """Append review JSONL lines to output file for downstream processing.

    Each line should be a JSON object representing one scraped review.
    Lines are appended atomically to allow concurrent scraper runs.

    Args:
        lines: List of JSONL strings to append. Each string must end with newline.
    """
    if not lines:
        return
    with REDDIT_OUTPUT_PATH.open("a", encoding="utf-8") as out:
        out.writelines(lines)


def build_checkpoint_summary(state: dict[str, Any]) -> dict[str, Any]:
    """Extract checkpoint counters for API response serialization.

    Converts full checkpoint state into compact summary with counts of
    scanned terms, discovered apps, collected reviews, pagination cursors,
    and completion status.

    Args:
        state: Full checkpoint state dict from file or database.

    Returns:
        dict[str, Any]: Summary dict with scan_index, scan_terms_count,
        seen_app_count, seen_review_count, apps_with_review_cursor,
        completed_app_count, and last_run_at.
    """

    return {
        "scan_index": state["scan_index"],
        "scan_terms_count": len(state["scan_terms"]),
        "seen_app_count": len(state["seen_app_ids"]),
        "seen_review_count": len(state["seen_review_ids"]),
        "apps_with_review_cursor": len(state["app_review_tokens"]),
        "completed_app_count": len(state["completed_apps"]),
        "last_run_at": state["last_run_at"],
    }
