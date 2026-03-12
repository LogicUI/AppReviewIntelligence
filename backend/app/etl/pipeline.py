"""Async orchestration pipeline for Supabase enrichment ETL."""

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
    parse_json_or_null,
    to_persistable,
    validate_enrichment_payload,
)
from app.services.shared.logger import get_logger

logger = get_logger(__name__)


class EnrichmentPipeline:
    """End-to-end enrichment ETL runner with async worker pool."""

    def __init__(self, *, engine, providers: ProviderBundle, config: EnrichmentPipelineConfig) -> None:
        self._engine = engine
        self._providers = providers
        self._config = config
        self._semaphore = asyncio.Semaphore(config.max_concurrency)

    async def run(self) -> EnrichmentRunStats:
        """Run full ETL flow across all configured source tables."""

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
        if not self._is_candidate_text(record.raw_text):
            stats.prefiltered += 1
            return

        async with self._semaphore:
            try:
                raw_llm = await self._providers.llm.enrich(record)
                payload = parse_json_or_null(raw_llm)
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
