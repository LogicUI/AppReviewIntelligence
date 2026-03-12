"""Periodic scheduler controls for running Apple App Store scraping continuously."""

from __future__ import annotations

from app.services.shared.provider_runtime_registry import build_scheduler_runtime

_runtime = build_scheduler_runtime("apple")
_runtime.bind_module_api(globals())
