"""Isolated LLM provider client protocol and Google Gemini Interactions implementation."""
import time
from typing import Protocol

from django.conf import settings
from google import genai

from core.ai.schemas import AISuggestOutput, LLMResponse

DEFAULT_AI_TIMEOUT_SECONDS = 10.0


class LLMClient(Protocol):
    """Protocol implemented by LLM providers and offline evaluation mocks."""

    def suggest(self, prompt_input: str, system_instruction: str) -> LLMResponse:
        ...


class GeminiInteractionsClient:
    """Google GenAI SDK wrapper isolated behind LLMClient using Interactions API."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = DEFAULT_AI_TIMEOUT_SECONDS,
    ):
        resolved_key = api_key if api_key is not None else getattr(settings, 'GEMINI_API_KEY', '')
        self.api_key = (resolved_key or '').strip()
        self.model = (model or getattr(settings, 'GEMINI_MODEL', 'gemini-3.5-flash-lite')).strip()
        self.timeout = float(timeout)
        if not self.api_key:
            raise ValueError('GEMINI_API_KEY is required to initialize GeminiInteractionsClient.')
        self._client = genai.Client(api_key=self.api_key)

    def suggest(self, prompt_input: str, system_instruction: str) -> LLMResponse:
        started = time.monotonic()
        interaction = self._client.interactions.create(
            model=self.model,
            input=prompt_input,
            system_instruction=system_instruction,
            generation_config={
                'max_output_tokens': 300,
                'thinking_level': 'minimal',
            },
            response_format={
                'type': 'text',
                'mime_type': 'application/json',
                'schema': AISuggestOutput.model_json_schema(),
            },
            store=False,
            timeout=self.timeout,
        )
        latency_ms = max(0, int((time.monotonic() - started) * 1000))

        usage = getattr(interaction, 'usage', None)
        prompt_tokens = max(0, int(getattr(usage, 'total_input_tokens', 0) or 0))
        output_tokens = max(0, int(getattr(usage, 'total_output_tokens', 0) or 0))
        total_tokens = max(
            0,
            int(getattr(usage, 'total_tokens', 0) or (prompt_tokens + output_tokens)),
        )
        raw_text = getattr(interaction, 'output_text', None) or ''

        return LLMResponse(
            raw_text=raw_text,
            model=self.model,
            prompt_tokens=prompt_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
        )
