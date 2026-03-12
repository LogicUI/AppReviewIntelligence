"""Backward-compatible Google Play quality filter facade."""

from app.services.shared.quality_filter_service import evaluate_review_quality

__all__ = ["evaluate_review_quality"]
