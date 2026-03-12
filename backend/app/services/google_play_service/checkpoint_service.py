"""Checkpoint and raw-review persistence service for Google Play scraping."""

from __future__ import annotations

from app.services.shared.provider_runtime_registry import build_checkpoint_runtime

_runtime = build_checkpoint_runtime("google_play")
_runtime.bind_module_api(globals())
