"""Adapter package for ETL LLM and embedding providers.

Each concrete adapter is isolated in its own module to keep provider-specific
integration details decoupled from ETL orchestration and factory wiring.
"""

from app.etl.adapters.base import EmbeddingProviderAdapter, LlmProviderAdapter
from app.etl.adapters.deepseek_instructor_adapter import DeepSeekInstructorAdapter
from app.etl.adapters.ollama_embedding_http_adapter import OllamaEmbeddingHttpAdapter

__all__ = [
    "LlmProviderAdapter",
    "EmbeddingProviderAdapter",
    "DeepSeekInstructorAdapter",
    "OllamaEmbeddingHttpAdapter",
]
