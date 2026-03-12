"""Factory helpers for constructing ETL provider adapters.

This module centralizes runtime provider selection and returns a typed
`ProviderBundle` consumed by the ETL orchestration layer. Concrete adapter
implementations live under `app.etl.adapters` and are intentionally kept out
of this file so provider wiring and provider behavior stay separated.
"""

from __future__ import annotations

from app.dataClasses.enrichment import ProviderBundle
from app.etl.adapters.base import EmbeddingProviderAdapter, LlmProviderAdapter
from app.etl.adapters.deepseek_instructor_adapter import DeepSeekInstructorAdapter
from app.etl.adapters.ollama_embedding_http_adapter import OllamaEmbeddingHttpAdapter


def build_provider_bundle(
    *,
    llm_provider: str,
    deepseek_api_key: str,
    deepseek_base_url: str,
    llm_model: str,
    ollama_base_url: str,
    ollama_model: str,
    ollama_timeout_seconds: int = 45,
) -> ProviderBundle:
    """Instantiate provider adapters from ETL runtime settings.

    Args:
        llm_provider: Logical LLM provider selector (for example, `deepseek`).
        deepseek_api_key: API key for DeepSeek's OpenAI-compatible endpoint.
        deepseek_base_url: Base URL for DeepSeek API requests.
        llm_model: Chat model id used for enrichment extraction.
        ollama_base_url: Base URL of local/remote Ollama server.
        ollama_model: Ollama embedding model name.
        ollama_timeout_seconds: Timeout per embedding HTTP request in seconds.

    Returns:
        ProviderBundle: Typed collection with LLM and embedding adapters.

    Raises:
        ValueError: If `llm_provider` is not supported by this runtime.
    """

    normalized_provider = llm_provider.strip().lower()

    if normalized_provider in {"deepseek", "deepseek_instructor", "instructor_deepseek"}:
        llm: LlmProviderAdapter = DeepSeekInstructorAdapter(
            api_key=deepseek_api_key,
            base_url=deepseek_base_url,
            model=llm_model,
        )
    else:
        raise ValueError(f"Unsupported LLM provider: {llm_provider}")

    embedding: EmbeddingProviderAdapter = OllamaEmbeddingHttpAdapter(
        base_url=ollama_base_url,
        model=ollama_model,
        timeout_seconds=ollama_timeout_seconds,
    )
    return ProviderBundle(llm=llm, embedding=embedding)
