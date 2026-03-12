"""Deterministic quality scoring shared by store scraper services."""

from __future__ import annotations

import re

from app.dataClasses.shared import QualityDecision
from app.services.shared.logger import get_logger

logger = get_logger(__name__)

TOKEN_RE = re.compile(r"[a-z0-9']+")
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]")

GENERIC_DENYLIST = {
    "good",
    "wow",
    "nice",
    "great",
    "best",
    "excellent",
    "super",
    "love it",
    "good app",
    "nice app",
    "very good",
    "perfect",
}

USAGE_SIGNALS = {
    "when i",
    "after update",
    "i use",
    "for work",
    "daily",
    "feature",
    "sync",
    "backup",
    "widget",
    "reminder",
    "track",
    "sleep",
    "habit",
    "notes",
    "calendar",
    "notification",
    "crash",
    "bug",
    "slow",
    "lag",
    "ads",
}

ISSUE_KEYWORDS = {"crash", "bug", "lag", "slow", "freeze", "error", "issue", "problem", "ads"}


def _normalize(text: str) -> str:
    """Normalize text by trimming whitespace and converting to lowercase.

    Args:
        text: Raw input text to normalize.

    Returns:
        str: Normalized text with single spaces and lowercase characters.
    """

    return " ".join(text.strip().lower().split())


def _tokens(text: str) -> list[str]:
    """Extract alphanumeric tokens from normalized text.

    Args:
        text: Normalized text to tokenize.

    Returns:
        list[str]: List of lowercase alphanumeric tokens and apostrophes.
    """

    return TOKEN_RE.findall(text)


def evaluate_review_quality(raw_text: str, thumbs_up_count: int | None) -> QualityDecision:
    """Evaluate review quality using deterministic balanced heuristics.

    The quality filter combines multiple signals:
        - Hard rejects: Generic denylist phrases, very short text, low token count,
          low alphanumeric ratio (suggests gibberish or spam).
        - Positive signals: Length buckets, lexical diversity, usage context words,
          numeric specificity, time references, helpful votes.
        - Penalties: Generic praise phrases, short without usage signals, repeated tokens.
        - Override: Issue reports (`crash`, `bug`, etc.) pass even with low scores.

    Args:
        raw_text: Full review text content to evaluate.
        thumbs_up_count: Number of helpful votes/upvotes when available.

    Returns:
        QualityDecision: Quality score (0-100), pass/fail boolean, and detailed
        reasons list for debugging.
    """
    # Log edge cases for empty or very short reviews
    if not raw_text or not raw_text.strip():
        logger.debug("Quality evaluation skipped for empty review")
        return QualityDecision(score=0, passed=False, reasons=["empty_review"])

    text = _normalize(raw_text)
    tokens = _tokens(text)
    token_count = len(tokens)
    char_len = len(text)
    unique_ratio = (len(set(tokens)) / token_count) if token_count else 0.0
    reasons: list[str] = []

    if text in GENERIC_DENYLIST:
        logger.debug("Quality hard reject", reason="generic_denylist", text_preview=raw_text[:50])
        return QualityDecision(score=0, passed=False, reasons=["hard_reject_generic_denylist"])
    if char_len < 12:
        logger.debug("Quality hard reject", reason="too_short", char_length=char_len)
        return QualityDecision(score=0, passed=False, reasons=["hard_reject_short"])
    if token_count < 3:
        logger.debug("Quality hard reject", reason="low_token_count", token_count=token_count)
        return QualityDecision(score=0, passed=False, reasons=["hard_reject_low_token_count"])

    alnum_ratio = 1.0
    if char_len:
        alnum_ratio = 1.0 - (len(NON_ALNUM_RE.findall(text)) / char_len)
    if alnum_ratio < 0.45:
        logger.debug(
            "Quality hard reject",
            reason="low_alnum_ratio",
            alnum_ratio=round(alnum_ratio, 2),
        )
        return QualityDecision(score=0, passed=False, reasons=["hard_reject_low_alnum_ratio"])

    score = 0

    if 12 <= char_len <= 20:
        score += 5
        reasons.append("length_short")
    elif 21 <= char_len <= 40:
        score += 15
        reasons.append("length_medium")
    elif 41 <= char_len <= 80:
        score += 25
        reasons.append("length_strong")
    elif char_len > 80:
        score += 30
        reasons.append("length_very_strong")

    if unique_ratio >= 0.75:
        score += 15
        reasons.append("lexical_diversity_high")
    elif unique_ratio >= 0.55:
        score += 10
        reasons.append("lexical_diversity_medium")
    elif unique_ratio >= 0.45:
        score += 5
        reasons.append("lexical_diversity_low")

    usage_hits = sum(1 for signal in USAGE_SIGNALS if signal in text)
    if usage_hits:
        usage_points = min(usage_hits, 3) * 8
        score += usage_points
        reasons.append("usage_signal_present")

    if re.search(r"\b\d+\b", text):
        score += 5
        reasons.append("numeric_specificity")
    if any(phrase in text for phrase in ("every day", "daily", "week", "month", "hours")):
        score += 5
        reasons.append("time_specificity")

    votes = int(thumbs_up_count or 0)
    if votes >= 10:
        score += 10
        reasons.append("metadata_helpful_votes_high")
    elif votes >= 2:
        score += 5
        reasons.append("metadata_helpful_votes")

    if text in {"good app", "nice app", "great app", "best app"}:
        score -= 20
        reasons.append("penalty_generic_praise")
    if char_len <= 28 and usage_hits == 0:
        score -= 15
        reasons.append("penalty_short_without_usage")
    if token_count >= 3 and len(set(tokens)) <= 2:
        score -= 10
        reasons.append("penalty_repeated_tokens")

    score = max(0, min(100, score))
    passed = score >= 45

    if not passed and char_len >= 20 and any(word in text for word in ISSUE_KEYWORDS):
        passed = True
        reasons.append("override_issue_report")

    if passed:
        reasons.append("quality_pass")
    else:
        reasons.append("quality_fail")

    # Log quality evaluation result with key metrics
    logger.debug(
        "Quality evaluation complete",
        score=score,
        passed=passed,
        char_length=char_len,
        token_count=token_count,
        key_reasons=[r for r in reasons if not r.startswith(("penalty_", "override_"))],
    )

    return QualityDecision(score=score, passed=passed, reasons=reasons)
