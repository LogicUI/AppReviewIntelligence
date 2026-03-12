"""HTTP adapter for Ollama embedding generation.

This adapter exists so the ETL pipeline can connect to a locally hosted Ollama
instance over HTTP (`/api/embed`) rather than a managed embedding API.
For local development and stable runtime behavior, running Ollama via Docker
is the recommended setup.

The adapter supports both response formats (`embeddings` and `embedding`) for
compatibility across Ollama versions.
"""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request

from app.services.shared.logger import get_logger

logger = get_logger(__name__)


class OllamaEmbeddingHttpAdapter:
    """Embedding adapter using a local Ollama HTTP API endpoint.

    Args:
        base_url: Ollama host URL (for example `http://localhost:11434`), typically
            from a local Docker container.
        model: Ollama embedding model name.
        timeout_seconds: Request timeout in seconds.
    """

    def __init__(self, *, base_url: str, model: str, timeout_seconds: int = 45) -> None:
        """Configure connection details for local Ollama embedding requests.

        Args:
            base_url: Ollama host URL, usually from local Docker runtime.
            model: Embedding model name available in Ollama.
            timeout_seconds: Network timeout for each HTTP request.
        """
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_seconds = timeout_seconds

    async def embed(self, text: str) -> list[float] | None:
        """Generate embedding for input text.

        Args:
            text: Input text for vectorization.

        Returns:
            list[float] | None: Embedding vector, or `None` for empty input or
            non-fatal request/parse failures.
        """

        if not text.strip():
            return None
        return await asyncio.to_thread(self._post_embedding, text)

    def _post_embedding(self, text: str) -> list[float] | None:
        """Execute blocking HTTP call to Ollama and parse embedding payload.

        Args:
            text: Input text to send to Ollama's `/api/embed` endpoint.

        Returns:
            list[float] | None: Parsed embedding vector when successful,
            otherwise `None` for request/parsing failures.
        """

        # Use one endpoint and fail fast when Ollama is saturated to keep ETL
        # throughput stable. Current runtime is validated with `/api/embeddings`.
        body = self._try_post(path="/api/embeddings", payload={"model": self._model, "prompt": text})
        if body is None:
            return None

        embeddings = body.get("embeddings")
        if isinstance(embeddings, list) and embeddings and isinstance(embeddings[0], list):
            if all(isinstance(x, (int, float)) for x in embeddings[0]):
                return [float(x) for x in embeddings[0]]

        embedding = body.get("embedding")
        if isinstance(embedding, list) and all(isinstance(x, (int, float)) for x in embedding):
            return [float(x) for x in embedding]

        return None

    def _try_post(self, *, path: str, payload: dict[str, str]) -> dict[str, object] | None:
        """Perform one POST attempt to an Ollama embeddings endpoint.

        Args:
            path: Endpoint path (for example `/api/embed`).
            payload: JSON payload for the specific endpoint contract.

        Returns:
            dict[str, object] | None: Decoded JSON body on success; otherwise
            `None` when the endpoint is unavailable or the request fails.
        """
        req = urllib.request.Request(
            url=f"{self._base_url}{path}",
            headers={"Content-Type": "application/json"},
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout_seconds) as response:  # noqa: S310
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            logger.warning(
                "Ollama embedding HTTP error",
                endpoint=path,
                status_code=exc.code,
                detail=detail,
            )
            return None
        except Exception as exc:  # noqa: BLE001
            logger.warning("Ollama embedding request failed", endpoint=path, error=str(exc))
            return None
