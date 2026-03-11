"""Unit tests for deterministic Google Play raw-review quality scoring.

The tests in this module validate the scoring contract used to decide whether
raw reviews are eligible for downstream enrichment. Each test targets a
specific branch in the heuristic evaluator so failures clearly identify which
quality rule changed.
"""

from __future__ import annotations

from app.services.google_play_service.quality_filter_service import evaluate_review_quality


def test_quality_hard_rejects_too_short_review() -> None:
    """Reject reviews that are too short to carry meaningful product signal.

    This test verifies the strict minimum-length guard:
    - score is forced to zero,
    - pass/fail status is false,
    - reason list includes the short-text hard-reject marker.
    """

    result = evaluate_review_quality("ok", thumbs_up_count=3)

    assert result.score == 0
    assert result.passed is False
    assert "hard_reject_short" in result.reasons


def test_quality_hard_rejects_generic_denylist_phrase() -> None:
    """Reject exact generic praise phrases even when length threshold is met.

    This test ensures denylisted phrases (for example "good app") are filtered
    before weighted scoring so generic low-signal feedback does not leak
    downstream.
    """

    result = evaluate_review_quality("good app", thumbs_up_count=10)

    assert result.score == 0
    assert result.passed is False
    assert "hard_reject_generic_denylist" in result.reasons


def test_quality_passes_actionable_usage_feedback() -> None:
    """Pass a detailed review with usage context and issue specificity.

    This test validates the normal success path where a review contains:
    - concrete usage behavior,
    - product-feature keywords,
    - issue-specific language.

    The expected behavior is a passing score and explicit `quality_pass`.
    """

    text = "I use this notes app daily for work and after update sync gets slow with widget refresh."
    result = evaluate_review_quality(text, thumbs_up_count=4)

    assert result.passed is True
    assert result.score >= 45
    assert "usage_signal_present" in result.reasons
    assert "quality_pass" in result.reasons


def test_quality_issue_override_keeps_valuable_bug_reports() -> None:
    """Allow certain issue reports to pass via override below score threshold.

    This test covers the business rule that preserves potentially valuable bug
    reports: if the review has enough text length and includes issue keywords,
    it can still pass even when weighted score is below the default threshold.
    """

    text = "Login error problem persists often."
    result = evaluate_review_quality(text, thumbs_up_count=0)

    assert result.passed is True
    assert "override_issue_report" in result.reasons
    assert "quality_pass" in result.reasons
