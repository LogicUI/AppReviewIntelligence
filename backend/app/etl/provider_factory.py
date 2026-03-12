"""LLM and embedding provider adapters for enrichment pipeline."""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from typing import Protocol

from app.dataClasses.enrichment import ProviderBundle, SourceRecord
from app.etl.prompt_template import SYSTEM_PROMPT, build_user_prompt
from app.services.shared.logger import get_logger

logger = get_logger(__name__)


class LlmProviderAdapter(Protocol):
    """Provider-neutral interface for enrichment LLM calls."""

    async def enrich(self, record: SourceRecord) -> str:
        """Return raw model response text for one record."""


class EmbeddingProviderAdapter(Protocol):
    """Provider-neutral interface for embedding generation calls."""

    async def embed(self, text: str) -> list[float] | None:
        """Return embedding vector for text or `None` on failure."""


class LlmflowsDeepSeekAdapter:
    """llmflows-backed adapter using OpenAI-compatible DeepSeek endpoint."""

    def __init__(self, *, api_key: str, base_url: str, model: str) -> None:
        try:
            import openai  # type: ignore
            from llmflows.llms import MessageHistory, OpenAIChat  # type: ignore
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "llmflows and openai packages are required for DeepSeek ETL adapter"
            ) from exc

        openai.api_key = api_key
        # llmflows OpenAI wrappers are OpenAI-compatible; route them to DeepSeek.
        openai.api_base = base_url

        self._message_history_cls = MessageHistory
        self._chat_llm = OpenAIChat(api_key=api_key, model=model, system_prompt=SYSTEM_PROMPT)
        logger.info("Using llmflows OpenAIChat adapter for DeepSeek", model=model, api_base=base_url)

    async def enrich(self, record: SourceRecord) -> str:
        message_history = self._message_history_cls()
        message_history.add_user_message(build_user_prompt(record))
        response = await asyncio.to_thread(self._chat_llm.generate, message_history)
        if isinstance(response, tuple):
            return str(response[0])
        return str(response)


class OllamaEmbeddingHttpAdapter:
    """Ollama embedding adapter using `/api/embed` endpoint."""

    def __init__(self, *, base_url: str, model: str, timeout_seconds: int = 45) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_seconds = timeout_seconds

    async def embed(self, text: str) -> list[float] | None:
        if not text.strip():
            return None
        return await asyncio.to_thread(self._post_embedding, text)

    def _post_embedding(self, text: str) -> list[float] | None:
        payload = {"model": self._model, "input": text}
        req = urllib.request.Request(
            url=f"{self._base_url}/api/embed",
            headers={"Content-Type": "application/json"},
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout_seconds) as response:  # noqa: S310
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            logger.warning("Ollama embedding HTTP error", status_code=exc.code, detail=detail)
            return None
        except Exception as exc:  # noqa: BLE001
            logger.warning("Ollama embedding failed", error=str(exc))
            return None

        embeddings = body.get("embeddings")
        if isinstance(embeddings, list) and embeddings and isinstance(embeddings[0], list):
            if all(isinstance(x, (int, float)) for x in embeddings[0]):
                return [float(x) for x in embeddings[0]]

        embedding = body.get("embedding")
        if isinstance(embedding, list) and all(isinstance(x, (int, float)) for x in embedding):
            return [float(x) for x in embedding]

        return None


def build_provider_bundle(
    *,
    llm_provider: str,
    deepseek_api_key: str,
    deepseek_base_url: str,
    llm_model: str,
    ollama_base_url: str,
    ollama_model: str,
) -> ProviderBundle:
    """Create provider adapters from ETL runtime config values."""

    normalized_provider = llm_provider.strip().lower()

    if normalized_provider in {"deepseek", "deepseek_llmflows", "llmflows_deepseek"}:
        llm: LlmProviderAdapter = LlmflowsDeepSeekAdapter(
            api_key=deepseek_api_key,
            base_url=deepseek_base_url,
            model=llm_model,
        )
    else:
        raise ValueError(f"Unsupported LLM provider: {llm_provider}")

    embedding: EmbeddingProviderAdapter = OllamaEmbeddingHttpAdapter(
        base_url=ollama_base_url,
        model=ollama_model,
    )
    return ProviderBundle(llm=llm, embedding=embedding)
