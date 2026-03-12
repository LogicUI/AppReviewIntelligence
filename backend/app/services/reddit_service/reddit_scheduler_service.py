"""Periodic scheduler controls for running Reddit scraping continuously."""

from __future__ import annotations

from app.services.shared.provider_runtime_registry import build_scheduler_runtime

_runtime = build_scheduler_runtime("reddit")
_runtime.bind_module_api(globals())
