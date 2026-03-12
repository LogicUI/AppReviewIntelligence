"""CLI entrypoint for Supabase quality-ready enrichment ETL job."""

from __future__ import annotations

import argparse
import asyncio

from app.etl.db_io import build_engine
from app.etl.pipeline import EnrichmentPipeline, EnrichmentPipelineConfig
from app.etl.provider_factory import build_provider_bundle
from app.etl.settings import load_enrichment_settings
from app.services.shared.logger import configure_logging, get_logger

logger = get_logger(__name__)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run async enrichment ETL from quality-ready views")
    parser.add_argument("--batch-size", type=int, default=None, help="Rows per source batch")
    parser.add_argument("--max-concurrency", type=int, default=None, help="Concurrent LLM workers")
    parser.add_argument(
        "--max-batches-per-source",
        type=int,
        default=None,
        help="Optional cap on batches per source table",
    )
    return parser.parse_args()


async def _run() -> int:
    args = _parse_args()
    settings = load_enrichment_settings()

    batch_size = args.batch_size if args.batch_size is not None else settings.batch_size
    max_concurrency = args.max_concurrency if args.max_concurrency is not None else settings.max_concurrency
    max_batches = (
        args.max_batches_per_source
        if args.max_batches_per_source is not None
        else settings.max_batches_per_source
    )

    engine = build_engine(settings.supabase_dsn)
    providers = build_provider_bundle(
        llm_provider=settings.llm_provider,
        deepseek_api_key=settings.deepseek_api_key,
        deepseek_base_url=settings.deepseek_base_url,
        llm_model=settings.llm_model,
        ollama_base_url=settings.ollama_base_url,
        ollama_model=settings.ollama_model,
    )
    pipeline = EnrichmentPipeline(
        engine=engine,
        providers=providers,
        config=EnrichmentPipelineConfig(
            batch_size=batch_size,
            max_concurrency=max_concurrency,
            max_batches_per_source=max_batches,
        ),
    )

    stats = await pipeline.run()
    logger.info("ETL summary", stats=stats.__dict__)
    return 0 if stats.failed == 0 else 1


def main() -> None:
    """Run enrichment ETL CLI with initialized logging."""

    configure_logging()
    raise SystemExit(asyncio.run(_run()))


if __name__ == "__main__":
    main()
