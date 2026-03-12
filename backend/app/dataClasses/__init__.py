"""Dataclass models used by scraper services."""

from app.dataClasses.shared import (
    CheckpointModuleApi,
    CheckpointProviderConfig,
    QualityDecision,
    SchedulerModuleApi,
    SchedulerProviderAdapter,
    SchedulerProviderConfig,
)
from app.dataClasses.enrichment import (
    EnrichmentPipelineConfig,
    EnrichmentResult,
    EnrichmentRunStats,
    EnrichmentSettings,
    PersistableRecord,
    ProviderBundle,
    SourceRecord,
)

__all__ = [
    "QualityDecision",
    "CheckpointModuleApi",
    "SchedulerModuleApi",
    "CheckpointProviderConfig",
    "SchedulerProviderConfig",
    "SchedulerProviderAdapter",
    "SourceRecord",
    "EnrichmentResult",
    "PersistableRecord",
    "EnrichmentRunStats",
    "EnrichmentPipelineConfig",
    "EnrichmentSettings",
    "ProviderBundle",
]
