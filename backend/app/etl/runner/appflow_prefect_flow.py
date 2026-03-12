"""Prefect flow runner for manual enrichment ETL execution.

This flow orchestrates an explicit Extract -> Enrich -> Load pipeline per
source table and produces a run summary with per-source statistics.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from typing import Any

from prefect import flow, get_run_logger, task

from app.dataClasses.enrichment import (
    EnrichmentPipelineConfig,
    EnrichmentRunStats,
    PersistableRecord,
    SourceRecord,
)
from app.etl.db_io import SOURCE_TABLES, build_engine, fetch_source_batch, upsert_scraped_text
from app.etl.provider_factory import build_provider_bundle
from app.etl.settings import load_enrichment_settings
from app.etl.validation import compose_embedding_text, to_persistable, validate_enrichment_payload
from app.services.shared.logger import configure_logging, get_logger

logger = get_logger(__name__)


@task
def extract(table_name: str, source_type: str) -> list[dict[str, Any]]:
    """Extract and normalize source records for one upstream table.

    Args:
        table_name: Quality-ready source table name in `public`.
        source_type: Canonical source tag (`playstore`, `appstore`, `reddit`).

    Returns:
        list[dict[str, Any]]: Serialized `SourceRecord` rows for task handoff.
    """
    configure_logging()
    prefect_logger = get_run_logger()
    logger.info("Extract task started", table_name=table_name, source_type=source_type)
    prefect_logger.info("Extract started: table=%s source_type=%s", table_name, source_type)
    settings = load_enrichment_settings()
    config = EnrichmentPipelineConfig(
        batch_size=settings.batch_size,
        max_concurrency=settings.max_concurrency,
        max_batches_per_source=settings.max_batches_per_source,
    )
    engine = build_engine(settings.supabase_dsn)

    offset = 0
    batch_index = 0
    all_records: list[SourceRecord] = []

    while True:
        if config.max_batches_per_source is not None and batch_index >= config.max_batches_per_source:
            prefect_logger.info(
                "Extract batch limit reached: source_type=%s max_batches=%s",
                source_type,
                config.max_batches_per_source,
            )
            break

        batch = fetch_source_batch(
            engine,
            table_name=table_name,
            source_type=source_type,
            limit=config.batch_size,
            offset=offset,
        )
        if not batch:
            prefect_logger.info("Extract reached end of table: source_type=%s offset=%s", source_type, offset)
            break

        all_records.extend(batch)
        prefect_logger.info(
            "Extract batch read: source_type=%s batch_index=%s batch_size=%s",
            source_type,
            batch_index,
            len(batch),
        )
        offset += config.batch_size
        batch_index += 1

    serialized = [asdict(record) for record in all_records]
    first_record = serialized[0] if serialized else None
    logger.info(
        "Extract task completed",
        table_name=table_name,
        source_type=source_type,
        batches_read=batch_index,
        records_out=len(serialized),
        sample_source_name=(first_record or {}).get("source_name"),
        sample_url=(first_record or {}).get("url"),
    )
    prefect_logger.info(
        "Extract completed: source_type=%s batches=%s records=%s",
        source_type,
        batch_index,
        len(serialized),
    )
    return serialized


@task
def extract_chunk(table_name: str, source_type: str, limit: int, offset: int) -> list[dict[str, Any]]:
    """Extract a single paged chunk for a source table.

    Args:
        table_name: Quality-ready source table in `public`.
        source_type: Canonical source label.
        limit: Batch size for this chunk.
        offset: Pagination offset for this chunk.

    Returns:
        list[dict[str, Any]]: Serialized `SourceRecord` rows for one chunk.
    """
    configure_logging()
    prefect_logger = get_run_logger()
    settings = load_enrichment_settings()
    engine = build_engine(settings.supabase_dsn)
    rows = fetch_source_batch(
        engine,
        table_name=table_name,
        source_type=source_type,
        limit=limit,
        offset=offset,
    )
    serialized = [asdict(row) for row in rows]
    prefect_logger.info(
        "Extract chunk: source_type=%s limit=%s offset=%s rows=%s",
        source_type,
        limit,
        offset,
        len(serialized),
    )
    return serialized


@task
def enrich(record_dicts: list[dict[str, Any]]) -> dict[str, Any]:
    """Enrich extracted records with LLM and embeddings.

    Args:
        record_dicts: Serialized `SourceRecord` objects from extract task.

    Returns:
        dict[str, Any]: Serialized `PersistableRecord` rows with run stats.
    """
    configure_logging()
    prefect_logger = get_run_logger()
    logger.info("Enrich task started", input_records=len(record_dicts))
    prefect_logger.info("Enrich task started: input_records=%s", len(record_dicts))
    settings = load_enrichment_settings()
    config = EnrichmentPipelineConfig(
        batch_size=settings.batch_size,
        max_concurrency=settings.max_concurrency,
        max_batches_per_source=settings.max_batches_per_source,
    )
    providers = build_provider_bundle(
        llm_provider=settings.llm_provider,
        deepseek_api_key=settings.deepseek_api_key,
        deepseek_base_url=settings.deepseek_base_url,
        llm_model=settings.llm_model,
        ollama_base_url=settings.ollama_base_url,
        ollama_model=settings.ollama_model,
        ollama_timeout_seconds=settings.ollama_timeout_seconds,
    )

    records = [SourceRecord(**record_dict) for record_dict in record_dicts]
    stats = EnrichmentRunStats(fetched=len(records))
    semaphore = asyncio.Semaphore(config.max_concurrency)

    # Track record index for sampling strategy
    record_index = [0]

    async def _process(record: SourceRecord) -> PersistableRecord | None:
        """Process one source row through enrichment and embedding."""
        idx = record_index[0]
        record_index[0] += 1

        if not _is_candidate_text(record.raw_text):
            stats.prefiltered += 1
            # Log filtered records for visibility (first 5 only)
            if idx < 5:
                logger.debug(
                    "Record prefiltered (did not pass candidate text check)",
                    source_type=record.source_type,
                    source_name=record.source_name,
                    raw_text_length=len(record.raw_text),
                )
            return None

        async with semaphore:
            try:
                payload = await providers.llm.enrich(record)
                if payload is None:
                    stats.llm_null += 1
                    # Log LLM rejection (first 5 only)
                    if idx < 5:
                        logger.warning(
                            "LLM returned None (content rejected or not relevant)",
                            source_type=record.source_type,
                            source_name=record.source_name,
                            url=record.url,
                        )
                        prefect_logger.warning(
                            "LLM returned null for record_index=%s source_type=%s source_name=%s",
                            idx,
                            record.source_type,
                            record.source_name,
                        )
                    return None

                validated = validate_enrichment_payload(payload, record)
                if validated is None:
                    stats.llm_null += 1
                    # Log validation failure (first 5 only)
                    if idx < 5:
                        logger.warning(
                            "LLM output failed post-validation",
                            source_type=record.source_type,
                            source_name=record.source_name,
                            llm_product_name=payload.get("product_name"),
                            llm_summary=payload.get("summary"),
                        )
                        prefect_logger.warning(
                            "LLM output failed validation for record_index=%s source_type=%s source_name=%s",
                            idx,
                            record.source_type,
                            record.source_name,
                        )
                    return None

                stats.llm_valid += 1

                # Log successful enrichment with sampling strategy
                # Log first 5 records in detail, then every 10th record
                if idx < 5 or (idx % 10 == 0):
                    logger.info(
                        "Enrichment successful",
                        record_index=idx,
                        source_type=validated.source_type,
                        source_name=validated.source_name,
                        product_name=validated.product_name,
                        category=validated.category,
                        sentiment=validated.sentiment_label,
                        topics_count=len(validated.topics),
                    )
                    prefect_logger.info(
                        "LLM success record_index=%s source_type=%s product_name=%s sentiment=%s topics=%s",
                        idx,
                        validated.source_type,
                        validated.product_name,
                        validated.sentiment_label,
                        len(validated.topics),
                    )

                embedding_text = compose_embedding_text(validated)
                embedding = await providers.embedding.embed(embedding_text)
                if embedding is not None:
                    stats.embedded += 1

                return to_persistable(validated, embedding)
            except Exception as exc:  # noqa: BLE001
                stats.failed += 1
                logger.error(
                    "Failed enriching source record",
                    record_index=idx,
                    source_type=record.source_type,
                    source_name=record.source_name,
                    url=record.url,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                )
                prefect_logger.error(
                    "LLM processing failed for record_index=%s source_type=%s source_name=%s error=%s",
                    idx,
                    record.source_type,
                    record.source_name,
                    str(exc),
                )
                return None

    async def _run() -> list[PersistableRecord]:
        items = await asyncio.gather(*[_process(record) for record in records])
        return [item for item in items if item is not None]

    persistable_rows = asyncio.run(_run())

    # Log enrichment statistics summary
    logger.info(
        "Enrichment statistics summary",
        total_records=len(record_dicts),
        prefiltered=stats.prefiltered,
        llm_null=stats.llm_null,
        llm_valid=stats.llm_valid,
        embedded=stats.embedded,
        failed=stats.failed,
        pass_rate=f"{(stats.llm_valid / len(record_dicts) * 100):.1f}%" if record_dicts else "N/A",
    )
    prefect_logger.info(
        "Enrichment stats: total=%s prefiltered=%s llm_null=%s llm_valid=%s embedded=%s failed=%s",
        len(record_dicts),
        stats.prefiltered,
        stats.llm_null,
        stats.llm_valid,
        stats.embedded,
        stats.failed,
    )

    result = {
        "rows": [asdict(row) for row in persistable_rows],
        "stats": asdict(stats),
    }
    logger.info(
        "Enrich task completed",
        input_records=len(record_dicts),
        output_rows=len(result["rows"]),
        stats=result["stats"],
    )
    prefect_logger.info(
        "Enrich task completed: input_records=%s output_rows=%s",
        len(record_dicts),
        len(result["rows"]),
    )
    return result


@task
def load(enrichment_output: dict[str, Any]) -> dict[str, Any]:
    """Load enriched rows into `public.scraped_text`.

    Args:
        enrichment_output: Serialized persistable rows with enrichment stats.

    Returns:
        dict[str, Any]: Load counters and passthrough enrichment statistics.
    """
    configure_logging()
    prefect_logger = get_run_logger()
    logger.info("Load task started", rows_in=len(enrichment_output.get("rows", [])))
    prefect_logger.info("Load started: rows_in=%s", len(enrichment_output.get("rows", [])))
    settings = load_enrichment_settings()
    engine = build_engine(settings.supabase_dsn)
    row_dicts = enrichment_output.get("rows", [])

    inserted = 0
    for row_dict in row_dicts:
        row = PersistableRecord(**row_dict)
        inserted += upsert_scraped_text(engine, row)

    result = {
        "loaded": inserted,
        "rows_in": len(row_dicts),
        "stats": enrichment_output.get("stats", {}),
    }
    logger.info("Load task completed", loaded=result["loaded"], rows_in=result["rows_in"])
    prefect_logger.info("Load completed: loaded=%s rows_in=%s", result["loaded"], result["rows_in"])
    return result


@task
def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-source load outputs into one flow summary.

    Args:
        results: Branch outputs returned by each source `load` task.

    Returns:
        dict[str, Any]: Global load totals and raw per-source payloads.
    """
    prefect_logger = get_run_logger()
    total_loaded = sum(int(item.get("loaded", 0)) for item in results)
    total_rows_in = sum(int(item.get("rows_in", 0)) for item in results)
    summary = {
        "total_loaded": total_loaded,
        "total_rows_in": total_rows_in,
        "source_results": results,
    }
    logger.info(
        "Summarize task completed",
        total_loaded=total_loaded,
        total_rows_in=total_rows_in,
        branch_count=len(results),
    )
    prefect_logger.info(
        "Summarize completed: total_loaded=%s total_rows_in=%s branch_count=%s",
        total_loaded,
        total_rows_in,
        len(results),
    )
    return summary


@flow(name="appflow_etl_flow")
def appflow_etl_flow() -> dict[str, Any]:
    """Run the full ETL flow for all source tables."""
    configure_logging()
    prefect_logger = get_run_logger()
    logger.info("Starting Prefect ETL flow", source_tables=len(SOURCE_TABLES))
    prefect_logger.info("Flow started: source_tables=%s", len(SOURCE_TABLES))

    results: list[dict[str, Any]] = []
    for table_name, source_type in SOURCE_TABLES:
        logger.info("Flow branch started", table_name=table_name, source_type=source_type)
        prefect_logger.info("Branch started: table=%s source_type=%s", table_name, source_type)
        extracted = extract.submit(table_name=table_name, source_type=source_type)
        enriched = enrich.submit(extracted.result())
        loaded = load.submit(enriched.result())
        branch_result = loaded.result()
        logger.info(
            "Flow branch completed",
            table_name=table_name,
            source_type=source_type,
            loaded=branch_result.get("loaded"),
            rows_in=branch_result.get("rows_in"),
        )
        prefect_logger.info(
            "Branch completed: source_type=%s loaded=%s rows_in=%s",
            source_type,
            branch_result.get("loaded"),
            branch_result.get("rows_in"),
        )
        results.append(branch_result)

    summary = summarize.submit(results).result()
    logger.info(
        "Prefect ETL flow completed",
        total_loaded=summary.get("total_loaded"),
        total_rows_in=summary.get("total_rows_in"),
    )
    prefect_logger.info(
        "Flow completed: total_loaded=%s total_rows_in=%s",
        summary.get("total_loaded"),
        summary.get("total_rows_in"),
    )
    return summary


@flow(name="appflow_mobile_store_300_flow")
def appflow_mobile_store_300_flow(target_per_source: int = 300) -> dict[str, Any]:
    """Run dedicated App Store + Play Store ETL until each reaches target rows.

    This flow excludes reddit and incrementally processes source chunks so each
    mobile store can reach a controlled insertion target in `scraped_text`.
    """

    configure_logging()
    prefect_logger = get_run_logger()
    settings = load_enrichment_settings()
    batch_size = settings.batch_size

    source_targets = (
        ("google_play_reviews_quality_ready", "playstore"),
        ("apple_app_store_reviews_quality_ready", "appstore"),
    )
    max_chunks_per_source = 200

    results: list[dict[str, Any]] = []
    for table_name, source_type in source_targets:
        inserted_total = 0
        offset = 0
        chunk_index = 0
        prefect_logger.info(
            "Mobile source pipeline started: source_type=%s target=%s batch_size=%s",
            source_type,
            target_per_source,
            batch_size,
        )

        while inserted_total < target_per_source and chunk_index < max_chunks_per_source:
            extracted = extract_chunk.submit(
                table_name=table_name,
                source_type=source_type,
                limit=batch_size,
                offset=offset,
            ).result()

            if not extracted:
                prefect_logger.warning(
                    "No more source rows available before reaching target: source_type=%s inserted=%s target=%s",
                    source_type,
                    inserted_total,
                    target_per_source,
                )
                break

            enriched = enrich.submit(extracted).result()
            remaining = target_per_source - inserted_total
            rows = list(enriched.get("rows", []))
            if len(rows) > remaining:
                enriched["rows"] = rows[:remaining]
                prefect_logger.info(
                    "Capped enriched rows to target remainder: source_type=%s original_rows=%s capped_rows=%s",
                    source_type,
                    len(rows),
                    remaining,
                )

            loaded = load.submit(enriched).result()
            inserted_total += int(loaded.get("loaded", 0))
            offset += batch_size
            chunk_index += 1

            prefect_logger.info(
                "Mobile source chunk completed: source_type=%s chunk_index=%s inserted_chunk=%s inserted_total=%s target=%s",
                source_type,
                chunk_index,
                loaded.get("loaded", 0),
                inserted_total,
                target_per_source,
            )

        results.append(
            {
                "source_type": source_type,
                "target": target_per_source,
                "inserted": inserted_total,
                "chunks_processed": chunk_index,
                "offset_reached": offset,
            }
        )
        prefect_logger.info(
            "Mobile source pipeline completed: source_type=%s inserted=%s target=%s chunks=%s",
            source_type,
            inserted_total,
            target_per_source,
            chunk_index,
        )

    total_inserted = sum(int(item["inserted"]) for item in results)
    summary = {
        "flow": "appflow_mobile_store_300_flow",
        "target_per_source": target_per_source,
        "total_inserted": total_inserted,
        "sources": results,
    }
    prefect_logger.info(
        "Mobile store flow completed: total_inserted=%s target_per_source=%s",
        total_inserted,
        target_per_source,
    )
    return summary


def _is_candidate_text(raw_text: str) -> bool:
    """Apply lightweight textual filters before model inference."""
    text = raw_text.strip()
    if not text:
        return False
    if len(text) < 20:
        return False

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


if __name__ == "__main__":
    appflow_etl_flow()
