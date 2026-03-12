"""Adapter protocol interfaces for ETL LLM and embedding providers.

This module defines protocol-style interfaces used by the ETL pipeline.
Concrete implementations are provided in sibling modules and can be
swapped without changing orchestration logic.
"""

from __future__ import annotations

from typing import Any, Protocol

from app.dataClasses.enrichment import SourceRecord


class LlmProviderAdapter(Protocol):
    """Protocol for provider-specific LLM enrichment calls.

    Implementations should:
    1. accept a normalized `SourceRecord`
    2. call the underlying model/provider
    3. return a structured payload dictionary or `None` when unusable
    """

    async def enrich(self, record: SourceRecord) -> dict[str, Any] | None:
        """Run enrichment for a single source record.

        Args:
            record: Normalized source payload to enrich.

        Returns:
            dict[str, Any] | None: Structured payload when parseable and valid.
        """


class EmbeddingProviderAdapter(Protocol):
    """Protocol for provider-specific embedding generation.

    Implementations should return `None` on non-fatal embedding failures so
    ingestion can still proceed without vectors when required.
    """

    async def embed(self, text: str) -> list[float] | None:
        """Generate embedding vector for semantic retrieval.

        Args:
            text: Input text used for vectorization.

        Returns:
            list[float] | None: Dense vector or `None` when unavailable.
        """
