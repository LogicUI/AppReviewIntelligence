"""Checkpoint and output persistence helpers.

This module keeps state in JSON files so each scrape run can resume from prior cursors.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from app.config import DATA_DIR, DEFAULT_SCAN_TERMS, OUTPUT_PATH, STATE_PATH


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format.

    Returns:
        str: Time string like `2026-03-08T15:04:05.123456+00:00`.
    """

    return datetime.now(UTC).isoformat()


def ensure_data_files() -> None:
    """Create data folder and initialize checkpoint/output files when missing.

    This function guarantees that the scraper can persist state and results
    before any read/write operations happen.

    Side Effects:
        - Creates `DATA_DIR` if it does not exist.
        - Creates `STATE_PATH` with default checkpoint structure when absent.
        - Creates `OUTPUT_PATH` as an empty JSONL file when absent.
    """

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not STATE_PATH.exists():
        initial_state = {
            "scan_terms": DEFAULT_SCAN_TERMS,
            "scan_index": 0,
            "seen_app_ids": [],
            "seen_review_ids": [],
            "app_review_tokens": {},
            "app_review_pages": {},
            "completed_apps": [],
            "last_run_at": None,
        }
        STATE_PATH.write_text(json.dumps(initial_state, indent=2), encoding="utf-8")
    if not OUTPUT_PATH.exists():
        OUTPUT_PATH.touch()


def _migrate_state_keys(state: dict[str, Any]) -> dict[str, Any]:
    """Migrate old checkpoint keys to the current schema in-memory.

    Args:
        state: Raw checkpoint dictionary loaded from disk.

    Returns:
        dict[str, Any]: State dictionary normalized to current key names.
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
    """Load checkpoint JSON from disk.

    Returns:
        dict[str, Any]: Parsed checkpoint object containing seed queries,
        discovery cursor, dedupe sets, pagination cursors, and run metadata.
    """

    ensure_data_files()
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    return _migrate_state_keys(state)


def save_state(state: dict[str, Any]) -> None:
    """Persist checkpoint state atomically.

    The write is performed through a temporary file and then renamed so
    interrupted writes do not leave a partially written checkpoint.

    Args:
        state: Full checkpoint dictionary to store.
    """

    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(STATE_PATH)


def append_reviews(lines: list[str]) -> None:
    """Append encoded review lines to output JSONL storage.

    Args:
        lines: List of newline-terminated JSON strings; each line is one
            review envelope containing app metadata and review payload.
    """

    if not lines:
        return
    with OUTPUT_PATH.open("a", encoding="utf-8") as out:
        out.writelines(lines)


def build_checkpoint_summary(state: dict[str, Any]) -> dict[str, Any]:
    """Build lightweight checkpoint counters for API responses.

    Args:
        state: Full checkpoint dictionary loaded from storage.

    Returns:
        dict[str, Any]: Reduced status object with counts and the last run time.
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
