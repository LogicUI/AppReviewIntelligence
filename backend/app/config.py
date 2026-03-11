"""Application-wide constants for data paths, defaults, and runtime flags."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
STATE_PATH = DATA_DIR / "checkpoint.json"
OUTPUT_PATH = DATA_DIR / "reviews.jsonl"

_ALNUM = "abcdefghijklmnopqrstuvwxyz0123456789"


def build_default_scan_terms() -> list[str]:
    """Build deterministic store scan terms used for app discovery.

    The Google Play scraper library does not expose a full-store iterator.
    We approximate broad coverage by cycling through one-character and
    two-character alphanumeric terms.
    """

    one_char = list(_ALNUM)
    two_char = [f"{a}{b}" for a in _ALNUM for b in _ALNUM]
    return one_char + two_char


DEFAULT_SCAN_TERMS = build_default_scan_terms()

# Common high-traffic social/media apps that can be excluded for niche research runs.
DEFAULT_EXCLUDED_APP_IDS = {
    "com.zhiliaoapp.musically",  # TikTok
    "com.instagram.android",  # Instagram
    "com.snapchat.android",  # Snapchat
    "com.apple.atve.androidtv.appletv",  # Apple TV
}


def _is_truthy(value: str | None, default: bool = False) -> bool:
    """Parse common truthy environment string values."""

    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


POSTGRES_DSN = os.getenv("GOOGLE_PLAY_POSTGRES_DSN", "").strip()
STATE_BACKEND = os.getenv("GOOGLE_PLAY_STATE_BACKEND", "postgres").strip().lower()
CHECKPOINT_KEY = os.getenv("GOOGLE_PLAY_CHECKPOINT_KEY", "default").strip() or "default"
SCHEDULER_ENABLED_ON_STARTUP = _is_truthy(os.getenv("GOOGLE_PLAY_SCHEDULER_ENABLED"), default=False)
SCHEDULER_INTERVAL_SECONDS = int(os.getenv("GOOGLE_PLAY_SCHEDULER_INTERVAL_SECONDS", "300"))
