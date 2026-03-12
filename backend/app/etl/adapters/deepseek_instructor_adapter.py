"""Instructor-based DeepSeek adapter for typed enrichment extraction.

This adapter calls DeepSeek's OpenAI-compatible chat completions API via the
`instructor` library and returns payloads validated by a Pydantic schema.
"""

from __future__ import annotations

from typing import Any

import instructor
from openai import AsyncOpenAI
from pydantic import ValidationError

from app.dataClasses.enrichment import SourceRecord
from app.pydanticSchemas.etl.llm_response_schema import EnrichmentLlmResponse
from app.etl.prompt_template import build_prompt_messages
from app.services.shared.logger import get_logger

logger = get_logger(__name__)


class DeepSeekInstructorAdapter:
    """DeepSeek enrichment adapter using `instructor` + Pydantic.

    Args:
        api_key: DeepSeek API key.
        base_url: OpenAI-compatible DeepSeek API base URL.
        model: DeepSeek model identifier.
    """

    def __init__(self, *, api_key: str, base_url: str, model: str) -> None:
        """Initialize instructor-wrapped async OpenAI-compatible client.

        Args:
            api_key: DeepSeek API key.
            base_url: OpenAI-compatible DeepSeek endpoint base URL.
            model: DeepSeek model identifier.
        """

        self._model = model
        self._client = instructor.from_openai(
            AsyncOpenAI(api_key=api_key, base_url=base_url),
            mode=instructor.Mode.JSON,
        )
        logger.info(
            "Initialized DeepSeek instructor adapter",
            model=model,
            api_base=base_url,
        )

    async def enrich(self, record: SourceRecord) -> dict[str, Any] | None:
        """Invoke DeepSeek and return schema-validated payload.

        Args:
            record: Normalized source payload for enrichment.

        Returns:
            dict[str, Any] | None: Pydantic-validated payload dictionary, or
            `None` when model output cannot be validated as structured data.
        """

        try:
            response: EnrichmentLlmResponse = await self._client.chat.completions.create(
                model=self._model,
                messages=build_prompt_messages(record),
                temperature=0,
                response_model=EnrichmentLlmResponse,
            )

            # Log successful enrichment with key extracted fields
            logger.info(
                "LLM enrichment successful",
                source_type=record.source_type,
                source_name=record.source_name,
                product_name=response.product_name,
                category=response.category,
                sentiment=response.sentiment_label,
                topics=response.topics,
                intents=response.intent_types,
            )

            # Log full payload at DEBUG level for detailed inspection
            logger.debug(
                "Full LLM enrichment payload",
                source_type=record.source_type,
                source_name=record.source_name,
                raw_text_length=len(record.raw_text),
                product_name=response.product_name,
                summary=response.summary,
                category=response.category,
                topics=response.topics,
                intent_types=response.intent_types,
                sentiment=response.sentiment_label,
            )

        except ValidationError as exc:
            logger.warning(
                "LLM output failed Pydantic validation",
                source_type=record.source_type,
                source_name=record.source_name,
                error_type="ValidationError",
                error_message=str(exc),
            )
            return None
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "DeepSeek instructor request failed",
                source_type=record.source_type,
                source_name=record.source_name,
                error_type=type(exc).__name__,
                error_message=str(exc),
            )
            return None

        return response.model_dump(mode="python")
