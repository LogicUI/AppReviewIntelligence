"""Checkpoint and raw-review persistence service for Apple App Store scraping."""

from __future__ import annotations

from app.services.apple_app_store_service.file_state_store import (
    append_reviews as append_file_reviews,
)
from app.services.shared.provider_runtime_registry import build_checkpoint_runtime

_runtime = build_checkpoint_runtime("apple")
_runtime.bind_module_api(globals())


def append_reviews(lines: list[str]) -> None:
    """Append plain-text review lines to file-state store output."""

    append_file_reviews(lines)
