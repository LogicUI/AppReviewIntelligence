"""File-backed checkpoint and output storage for Google Play scraping."""

from __future__ import annotations

import json
from typing import Any

from app.config import DATA_DIR, DEFAULT_SCAN_TERMS, OUTPUT_PATH, STATE_PATH


def build_default_state() -> dict[str, Any]:
    """Return default checkpoint payload for a fresh scraper state.

    Returns:
        dict[str, Any]: Default checkpoint state with empty dedupe sets,
        default scan terms, and zero-initialized counters.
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
    """Create local data files used by file-backed checkpoint mode.

    Ensures the data directory exists, initializes checkpoint file with default
    state if missing, and creates an empty output file if missing.
    """

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not STATE_PATH.exists():
        STATE_PATH.write_text(json.dumps(build_default_state(), indent=2), encoding="utf-8")
    if not OUTPUT_PATH.exists():
        OUTPUT_PATH.touch()


def _migrate_state_keys(state: dict[str, Any]) -> dict[str, Any]:
    """Normalize legacy checkpoint keys to current schema names.

    Args:
        state: Raw checkpoint dictionary that may contain legacy key names.

    Returns:
        dict[str, Any]: Checkpoint dictionary with normalized keys and
        populated defaults for any missing fields.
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
    """Load checkpoint state from file storage.

    Returns:
        dict[str, Any]: Migrated checkpoint state with all required keys.
    """

    ensure_data_files()
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    return _migrate_state_keys(state)


def save_state(state: dict[str, Any]) -> None:
    """Persist checkpoint state atomically to local file storage.

    Uses write-and-rename pattern to avoid partial writes.

    Args:
        state: Complete checkpoint payload to persist.
    """

    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(STATE_PATH)


def reset_state() -> dict[str, Any]:
    """Reset file-backed checkpoint state to defaults.

    Returns:
        dict[str, Any]: Fresh default state after reset completes.
    """

    default_state = build_default_state()
    save_state(default_state)
    return default_state


def append_reviews(lines: list[str]) -> None:
    """Append review JSONL lines to local output file.

    Args:
        lines: List of JSONL-formatted review strings to append.
    """

    if not lines:
        return
    with OUTPUT_PATH.open("a", encoding="utf-8") as out:
        out.writelines(lines)


def build_checkpoint_summary(state: dict[str, Any]) -> dict[str, Any]:
    """Build compact checkpoint counters for API response payloads.

    Args:
        state: Full checkpoint state dictionary.

    Returns:
        dict[str, Any]: Summary dictionary with counts and metadata for
        checkpoint status responses.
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

