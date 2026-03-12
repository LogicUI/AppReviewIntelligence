"""Application-wide constants for data paths, defaults, and runtime flags."""

import os
from pathlib import Path

# Logging configuration
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()
LOG_FORMAT = os.getenv("LOG_FORMAT", "json").strip().lower()

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
STATE_PATH = DATA_DIR / "checkpoint.json"
OUTPUT_PATH = DATA_DIR / "reviews.jsonl"
APPLE_STATE_PATH = DATA_DIR / "apple_checkpoint.json"
APPLE_OUTPUT_PATH = DATA_DIR / "apple_reviews.jsonl"
REDDIT_STATE_PATH = DATA_DIR / "reddit_checkpoint.json"
REDDIT_OUTPUT_PATH = DATA_DIR / "reddit_reviews.jsonl"

_ALNUM = "abcdefghijklmnopqrstuvwxyz0123456789"


def build_default_scan_terms() -> list[str]:
    """Build deterministic store scan terms used for app discovery.

    The Google Play scraper library does not expose a full-store iterator.
    We approximate broad coverage by cycling through one-character and
    two-character alphanumeric terms.

    Returns:
        list[str]: Ordered list of alphanumeric terms for systematic app
        discovery, including all single-character and two-character
        combinations.
    """

    one_char = list(_ALNUM)
    two_char = [f"{a}{b}" for a in _ALNUM for b in _ALNUM]
    return one_char + two_char


DEFAULT_SCAN_TERMS = [
    "productivity",
    "notetaking",
    "todo",
    "taskmanagement",
    "journaling",
    "selfimprovement",
    "focus",
    "pomodoro",
    "habits",
    "organization",
]

# Retained as optional fallback for broad alphanumeric crawling mode.
LEGACY_ALNUM_SCAN_TERMS = build_default_scan_terms()

# Common high-traffic social/media apps that can be excluded for niche research runs.
DEFAULT_EXCLUDED_APP_IDS = {
    "com.zhiliaoapp.musically",  # TikTok
    "com.instagram.android",  # Instagram
    "com.snapchat.android",  # Snapchat
    "com.apple.atve.androidtv.appletv",  # Apple TV
}


def _is_truthy(value: str | None, default: bool = False) -> bool:
    """Parse common truthy environment string values.

    Args:
        value: Environment variable string to evaluate.
        default: Value to return when `value` is `None`.

    Returns:
        bool: `True` when value is in the truthy set, `False` otherwise.
    """

    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


POSTGRES_DSN = os.getenv("GOOGLE_PLAY_POSTGRES_DSN", "").strip()
APPLE_POSTGRES_DSN = os.getenv("APPLE_APP_STORE_POSTGRES_DSN", POSTGRES_DSN).strip()
REDDIT_POSTGRES_DSN = os.getenv("REDDIT_POSTGRES_DSN", POSTGRES_DSN).strip()
STATE_BACKEND = os.getenv("GOOGLE_PLAY_STATE_BACKEND", "postgres").strip().lower()
APPLE_STATE_BACKEND = os.getenv("APPLE_APP_STORE_STATE_BACKEND", STATE_BACKEND).strip().lower()
REDDIT_STATE_BACKEND = os.getenv("REDDIT_STATE_BACKEND", STATE_BACKEND).strip().lower()
CHECKPOINT_KEY = os.getenv("GOOGLE_PLAY_CHECKPOINT_KEY", "default").strip() or "default"
APPLE_CHECKPOINT_KEY = (
    os.getenv("APPLE_APP_STORE_CHECKPOINT_KEY", "default").strip() or "default"
)
REDDIT_CHECKPOINT_KEY = os.getenv("REDDIT_CHECKPOINT_KEY", "default").strip() or "default"
SCHEDULER_ENABLED_ON_STARTUP = _is_truthy(os.getenv("GOOGLE_PLAY_SCHEDULER_ENABLED"), default=False)
SCHEDULER_INTERVAL_SECONDS = int(os.getenv("GOOGLE_PLAY_SCHEDULER_INTERVAL_SECONDS", "300"))
APPLE_SCHEDULER_ENABLED_ON_STARTUP = _is_truthy(
    os.getenv("APPLE_APP_STORE_SCHEDULER_ENABLED"),
    default=False,
)
APPLE_SCHEDULER_INTERVAL_SECONDS = int(
    os.getenv("APPLE_APP_STORE_SCHEDULER_INTERVAL_SECONDS", "300")
)
REDDIT_SCHEDULER_ENABLED_ON_STARTUP = _is_truthy(
    os.getenv("REDDIT_SCHEDULER_ENABLED"),
    default=False,
)
REDDIT_SCHEDULER_INTERVAL_SECONDS = int(
    os.getenv("REDDIT_SCHEDULER_INTERVAL_SECONDS", "300")
)
