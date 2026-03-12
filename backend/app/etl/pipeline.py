"""Async orchestration for the Supabase-to-enrichment ETL pipeline.

The pipeline performs batched extraction from quality-ready source tables,
applies LLM enrichment with validation, generates embeddings, and persists
normalized output into `public.scraped_text`.
"""

from __future__ import annotations

import asyncio

from app.dataClasses.enrichment import (
    EnrichmentPipelineConfig,
    EnrichmentRunStats,
    ProviderBundle,
    SourceRecord,
)
from app.etl.db_io import SOURCE_TABLES, fetch_source_batch, upsert_scraped_text
from app.etl.validation import (
    compose_embedding_text,
    to_persistable,
    validate_enrichment_payload,
)
from app.services.shared.logger import get_logger

logger = get_logger(__name__)


class EnrichmentPipeline:
    """End-to-end enrichment runner using bounded asynchronous concurrency.

    The class owns:
    1. source-table iteration
    2. per-record filtering and enrichment
    3. embedding generation
    4. database upsert and run statistics
    """

    def __init__(self, *, engine, providers: ProviderBundle, config: EnrichmentPipelineConfig) -> None:
        """Initialize pipeline dependencies and worker semaphore.

        Args:
            engine: SQLAlchemy engine for reading source rows and writing output.
            providers: LLM + embedding adapters used during enrichment.
            config: Runtime controls for batch size and concurrency.
        """
        self._engine = engine
        self._providers = providers
        self._config = config
        self._semaphore = asyncio.Semaphore(config.max_concurrency)

    async def run(self) -> EnrichmentRunStats:
        """Run ETL flow across all configured source tables.

        Returns:
            EnrichmentRunStats: Aggregated counters for extraction, filtering,
            enrichment validity, embedding coverage, and write outcomes.
        """

        stats = EnrichmentRunStats()

        for table_name, source_type in SOURCE_TABLES:
            await self._process_source_table(table_name, source_type, stats)

        logger.info(
            "Enrichment ETL run complete",
            fetched=stats.fetched,
            prefiltered=stats.prefiltered,
            llm_null=stats.llm_null,
            llm_valid=stats.llm_valid,
            embedded=stats.embedded,
            inserted=stats.inserted,
            failed=stats.failed,
            per_source=stats.per_source_fetched,
        )
        return stats

    async def _process_source_table(self, table_name: str, source_type: str, stats: EnrichmentRunStats) -> None:
        """Process one configured source table in paged batches.

        Args:
            table_name: Physical table name in the `public` schema.
            source_type: Canonical source identifier used downstream.
            stats: Mutable run statistics object updated in place.
        """
        offset = 0
        batch_index = 0

        while True:
            if self._config.max_batches_per_source is not None and batch_index >= self._config.max_batches_per_source:
                break

            records = await asyncio.to_thread(
                fetch_source_batch,
                self._engine,
                table_name=table_name,
                source_type=source_type,
                limit=self._config.batch_size,
                offset=offset,
            )
            if not records:
                break

            stats.fetched += len(records)
            stats.mark_source_fetch(source_type, len(records))

            tasks = [self._process_record(record, stats) for record in records]
            await asyncio.gather(*tasks)

            offset += self._config.batch_size
            batch_index += 1

    async def _process_record(self, record: SourceRecord, stats: EnrichmentRunStats) -> None:
        """Process one source record through filter, enrich, embed, and write.

        Args:
            record: Canonical source record to process.
            stats: Mutable run statistics object updated in place.
        """
        if not self._is_candidate_text(record.raw_text):
            stats.prefiltered += 1
            return

        async with self._semaphore:
            try:
                payload = await self._providers.llm.enrich(record)
                if payload is None:
                    stats.llm_null += 1
                    return

                validated = validate_enrichment_payload(payload, record)
                if validated is None:
                    stats.llm_null += 1
                    return

                stats.llm_valid += 1
                embedding_text = compose_embedding_text(validated)
                embedding = await self._providers.embedding.embed(embedding_text)
                if embedding is not None:
                    stats.embedded += 1

                persistable = to_persistable(validated, embedding)
                written = await asyncio.to_thread(upsert_scraped_text, self._engine, persistable)
                stats.inserted += written
            except Exception as exc:  # noqa: BLE001
                stats.failed += 1
                logger.error(
                    "Failed processing enrichment record",
                    source_type=record.source_type,
                    source_name=record.source_name,
                    url=record.url,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                )

    @staticmethod
    def _is_candidate_text(raw_text: str) -> bool:
        """Run low-cost text screening before invoking the LLM.

        Args:
            raw_text: Source record text candidate.

        Returns:
            bool: `True` when the text passes minimum length/relevance checks.
        """
        text = raw_text.strip()
        if not text:
            return False
        if len(text) < 20:
            return False
        # Cheap guard before LLM call.
        ban_words = (
            "hiring",
            "cofounder",
            "fundraising",
            "looking for developer",
            "join our team",
        )
        lowered = text.lower()
        if any(word in lowered for word in ban_words):
            return False
        return True
