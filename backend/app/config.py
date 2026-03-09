"""Application-wide constants for data paths and defaults."""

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
